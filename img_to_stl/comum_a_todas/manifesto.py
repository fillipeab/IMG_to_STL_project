"""`projeto.json`: o estado de cada etapa de um projeto (repositorio/<nome>/projeto.json).

Guarda, por etapa, quando rodou, com quais parâmetros e sobre qual entrada. O estado é CALCULADO
na leitura, comparando as impressões digitais (SHA-1) gravadas com os arquivos de agora:

    ausente        a etapa nunca rodou (ou seus arquivos sumiram)
    ok             a entrada e os parâmetros são os mesmos de quando rodou
    desatualizada  a entrada ou os parâmetros mudaram depois (ou uma etapa anterior está assim)

Assim nenhuma etapa precisa avisar as seguintes: basta olhar.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from typing import Dict, Iterable, List, Optional

from .etapa import ORDEM

FORMATO_VERSAO = 1
ARQUIVO = "projeto.json"
AUSENTE, OK, DESATUALIZADA = "ausente", "ok", "desatualizada"


def impressao(paths: Iterable[str]) -> str:
    """SHA-1 do conteúdo de uma lista de arquivos (a ordem dos nomes não importa; os que não existem são ignorados)."""
    h = hashlib.sha1()
    for p in sorted(p for p in paths if os.path.isfile(p)):
        h.update(os.path.basename(p).encode())
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


class Manifesto:
    def __init__(self, proj: str, etapas: Dict[str, type]):
        """`etapas`: {"etapa1": Etapa1, ...} (classes que dizem de onde leem e o que gravam)."""
        self.proj = proj
        self.etapas = etapas
        self.path = os.path.join(proj, ARQUIVO)
        self.dados: Dict = {"versao": FORMATO_VERSAO, "etapas": {}}
        if os.path.isfile(self.path):
            with open(self.path, encoding="utf-8") as f:
                self.dados = json.load(f)
            self.dados.setdefault("etapas", {})

    # ---- gravação ---- #
    def registrar(self, nome: str, params_files: Iterable[str] = (), extras: Optional[dict] = None) -> None:
        """Anota que `nome` acabou de rodar agora, sobre as entradas e parâmetros de agora."""
        cls = self.etapas[nome]
        self.dados["etapas"][nome] = {
            "data": datetime.datetime.now().isoformat(timespec="seconds"),
            "entrada": impressao(cls.entradas(self.proj)),
            "parametros": impressao(os.path.join(self.proj, p) for p in params_files),
            "saidas": [os.path.relpath(p, self.proj) for p in cls.saidas(self.proj)],
            **(extras or {})}
        self.salvar()

    def salvar(self) -> None:
        os.makedirs(self.proj, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.dados, f, indent=1, ensure_ascii=False)

    # ---- consulta ---- #
    def estado(self, nome: str, params_files: Iterable[str] = ()) -> str:
        reg = self.dados["etapas"].get(nome)
        cls = self.etapas[nome]
        if reg is None or not cls.tem_saida(self.proj):
            return AUSENTE
        if reg["entrada"] != impressao(cls.entradas(self.proj)):
            return DESATUALIZADA
        params = list(params_files)
        if params and reg.get("parametros") != impressao(os.path.join(self.proj, p) for p in params):
            return DESATUALIZADA
        i = ORDEM.index(nome)
        for anterior in ORDEM[:i]:
            if anterior in self.etapas and self.estado(anterior, self.etapas[anterior].ARQUIVOS_PARAMETROS) != OK:
                return DESATUALIZADA                       # a anterior mudou ou sumiu: esta não vale mais
        return OK

    def estados(self) -> Dict[str, str]:
        return {n: self.estado(n, self.etapas[n].ARQUIVOS_PARAMETROS) for n in ORDEM if n in self.etapas}

    def registro(self, nome: str) -> Optional[dict]:
        return self.dados["etapas"].get(nome)
