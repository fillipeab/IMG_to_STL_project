"""Lista de edições: as modificações do usuário são SALVAS como uma lista, não reescrevem o resultado.

O resultado de uma etapa (por exemplo, o mapa de regiões da etapa 1) fica como foi gerado. O que a pessoa
muda depois (fundir regiões, e mais adiante trocar texturas) entra no fim de `edicoes.json`, em ordem:

    {"base": "<assinatura do resultado em que valem>",
     "edicoes": [{"op": "fundir", "arg": [3, 7], "data": "..."}, {"op": "fundir", "arg": "menores=0.5", ...}]}

Para obter o mapa de agora, parte-se do resultado original e reaplicam-se as edições, na ordem.
Isso dá, sem esforço extra: desfazer (tira a última), refazer o resultado base sem perder o trabalho,
e saber exatamente o que foi mudado. Se o resultado base mudar (a etapa 1 foi refeita com outro resultado),
a assinatura deixa de bater e as edições antigas não são reaplicadas (ficam guardadas em `.antigo`).
"""
from __future__ import annotations

import datetime
import json
import os
from typing import Any, List, Optional

ARQUIVO = "edicoes.json"


class ListaEdicoes:
    def __init__(self, proj: str, base: str):
        """`base`: assinatura do resultado original (ex.: `PlanarMap.assinatura()`)."""
        self.proj, self.base = proj, base
        self.path = os.path.join(proj, ARQUIVO)
        self.itens: List[dict] = []
        self.obsoleta = False                      # há edições, mas de outro resultado base
        if os.path.isfile(self.path):
            with open(self.path, encoding="utf-8") as f:
                dados = json.load(f)
            if dados.get("base") == base:
                self.itens = list(dados.get("edicoes", []))
            elif dados.get("edicoes"):
                self.obsoleta = True

    def adicionar(self, op: str, arg: Any) -> dict:
        if self.obsoleta:                          # recomeça: guarda a lista antiga
            os.replace(self.path, self.path + ".antigo")
            self.obsoleta = False
        item = {"op": op, "arg": arg, "data": datetime.datetime.now().isoformat(timespec="seconds")}
        self.itens.append(item)
        self.salvar()
        return item

    def desfazer(self) -> Optional[dict]:
        """Tira a última edição. Retorna-a (ou None se não havia nenhuma)."""
        if not self.itens:
            return None
        item = self.itens.pop()
        self.salvar()
        return item

    def salvar(self) -> None:
        if not self.itens:                         # sem edições: o arquivo some (o estado volta ao original)
            if os.path.isfile(self.path):
                os.remove(self.path)
            return
        os.makedirs(self.proj, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"base": self.base, "edicoes": self.itens}, f, indent=1, ensure_ascii=False)
