"""Etapa 2.1 — edições do mapa de texturas: uma lista ordenada e desfazível, aplicada sobre a sugestão original.

Arquivos em `etapa2_texturas/`:
    texturas.base.json       a sugestão da etapa 2.0, como foi gerada (nunca é reescrita por uma edição)
    edicoes_texturas.json    as edições, em ordem: {"op": ..., "arg": ..., "data": ...}
    texturas.json            o mapa EM VIGOR = base + edições (é o que a etapa 2.2 lê; pode ser editado à mão)

Operações:
    textura   {"chave": "03_verde" | "3" | "familia_01_verde", "spec": "ondas/3(1.5)"}
    trocar    {"a": "03_verde", "b": "05_azul"}          as duas regiões trocam de textura
    fundo     {"nomes": [...], "antes": [...]|None}      regiões de fundo (viram lisa/0); `antes` restaura no desfazer
    manual    {"regioes": {...}, "familias": {...}}      foto do arquivo quando alguém o editou À MÃO (para poder desfazer)

Se o texturas.json for editado fora do programa, a edição manual é detectada na próxima operação e entra
na lista como `manual`: nada se perde e tudo pode ser desfeito passo a passo.
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import shutil
from typing import Dict, List, Optional

from .especificacao import parse_spec

BASE = "texturas.base.json"
JORNAL = "edicoes_texturas.json"
EFETIVO = "texturas.json"
OPS = ("textura", "trocar", "fundo", "manual")


def _ler(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _gravar(path: str, data: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _miolo(data: dict) -> dict:
    """O que importa para comparar: as escolhas (sem as notas '_...')."""
    return {"regioes": dict(data.get("regioes", {})), "familias": dict(data.get("familias", {}))}


class EditorTexturas:
    def __init__(self, out_dir: str):
        self.dir = out_dir
        self.p_base = os.path.join(out_dir, BASE)
        self.p_jornal = os.path.join(out_dir, JORNAL)
        self.p_efetivo = os.path.join(out_dir, EFETIVO)
        self.itens: List[dict] = _ler(self.p_jornal)["edicoes"] if os.path.isfile(self.p_jornal) else []

    # ---- base ---- #
    def nova_base(self) -> None:
        """Chamado quando uma sugestão nova acaba de ser gravada em texturas.json: ela vira a base e a lista recomeça."""
        if os.path.isfile(self.p_jornal):
            os.replace(self.p_jornal, self.p_jornal + ".antigo")
        shutil.copyfile(self.p_efetivo, self.p_base)
        self.itens = []

    def tem_base(self) -> bool:
        return os.path.isfile(self.p_base) and os.path.isfile(self.p_efetivo)

    # ---- reaplicação ---- #
    @staticmethod
    def _aplicar_item(data: dict, item: dict) -> None:
        op, arg = item["op"], item["arg"]
        regs, fams = data.setdefault("regioes", {}), data.setdefault("familias", {})
        if op == "textura":
            (fams if arg["chave"].startswith("familia_") else regs)[arg["chave"]] = arg["spec"]
        elif op == "trocar":
            regs[arg["a"]], regs[arg["b"]] = regs[arg["b"]], regs[arg["a"]]
        elif op == "fundo":
            for n in arg["nomes"]:
                regs[n] = "lisa/0"
        elif op == "manual":
            data["regioes"], data["familias"] = copy.deepcopy(arg["regioes"]), copy.deepcopy(arg["familias"])
        else:
            raise ValueError(f"edição de textura desconhecida: {op}")

    def reconstruir(self) -> dict:
        """Base + edições, na ordem."""
        data = _ler(self.p_base)
        for item in self.itens:
            self._aplicar_item(data, item)
        return data

    def _salvar(self) -> None:
        data = self.reconstruir()
        efetivo = _ler(self.p_efetivo) if os.path.isfile(self.p_efetivo) else {}
        for k, v in efetivo.items():
            if k.startswith("_"):
                data.setdefault(k, v)                                   # preserva notas e assinatura
        _gravar(self.p_efetivo, data)
        if self.itens:
            _gravar(self.p_jornal, {"versao": 1, "edicoes": self.itens})
        elif os.path.isfile(self.p_jornal):
            os.remove(self.p_jornal)

    def sincronizar(self) -> bool:
        """Se o texturas.json foi editado à mão depois da última operação, guarda isso como edição `manual`."""
        if not self.tem_base():
            return False
        esperado = _miolo(self.reconstruir())
        atual = _miolo(_ler(self.p_efetivo))
        if esperado == atual:
            return False
        self.itens.append(self._item("manual", atual))
        self._salvar()
        return True

    @staticmethod
    def _item(op: str, arg: dict) -> dict:
        return {"op": op, "arg": arg, "data": datetime.datetime.now().isoformat(timespec="seconds")}

    # ---- operações ---- #
    def _nome_regiao(self, chave: str, nomes: List[str], familias: List[str]) -> str:
        chave = str(chave).strip()
        if chave in nomes or chave in familias:
            return chave
        if chave.isdigit() and int(chave) < len(nomes):
            return nomes[int(chave)]
        raise ValueError(f"região '{chave}' não existe. Regiões: {', '.join(nomes)}")

    def textura(self, chave: str, spec: str, nomes: List[str], familias: List[str], amplitude_mm: float) -> dict:
        parse_spec(spec, amplitude_mm)                                  # ValueError se inválida: nada é gravado
        self.sincronizar()
        item = self._item("textura", {"chave": self._nome_regiao(chave, nomes, familias), "spec": spec})
        return self._adicionar(item)

    def trocar(self, a: str, b: str, nomes: List[str], familias: List[str]) -> dict:
        na, nb = self._nome_regiao(a, nomes, []), self._nome_regiao(b, nomes, [])
        if na == nb:
            raise ValueError("trocar: informe duas regiões diferentes.")
        self.sincronizar()
        return self._adicionar(self._item("trocar", {"a": na, "b": nb}))

    def fundo(self, nomes_fundo: List[str], antes: Optional[List]) -> dict:
        self.sincronizar()
        return self._adicionar(self._item("fundo", {"nomes": list(nomes_fundo), "antes": antes}))

    def _adicionar(self, item: dict) -> dict:
        self.itens.append(item)
        try:
            self._salvar()
        except KeyError as e:                                           # ex.: trocar região que não está no arquivo
            self.itens.pop()
            raise ValueError(f"região {e} não está no mapa de texturas") from None
        return item

    def desfazer(self) -> Optional[dict]:
        """Tira a última edição (inclusive uma `manual` detectada agora). Retorna-a, ou None."""
        if not self.tem_base():
            return None
        self.sincronizar()
        if not self.itens:
            return None
        item = self.itens.pop()
        self._salvar()
        return item
