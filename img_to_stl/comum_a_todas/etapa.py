"""Contrato comum das etapas do programa.

O programa é uma cadeia de etapas separadas; cada uma lê o resultado da anterior e grava o seu:

    etapa1  imagem -> mapa de regiões em PIXELS (nada físico)         etapa1_reconhecimento/
    etapa2  mapa + escala -> mapa de texturas -> relevo               etapa2_texturas/
    etapa3  relevo -> análise, ajustes finais e STL                   etapa3_finalizacao/

Uma `Etapa` só declara quem ela é, de onde lê e o que grava; o `Manifesto` (projeto.json) usa isso
para saber, em qualquer momento, se o resultado de cada etapa ainda vale.
"""
from __future__ import annotations

import glob
import os
from typing import List

#: ordem fixa da cadeia (a etapa N lê o que a N-1 gravou)
ORDEM = ("etapa1", "etapa2", "etapa3")


class Etapa:
    """Identidade de uma etapa. As subclasses preenchem `nome` e `pasta` e, se precisarem,
    sobrescrevem `entradas` e `saidas` (caminhos relativos à pasta do projeto)."""

    nome: str = ""                 # "etapa1" | "etapa2" | "etapa3"
    pasta: str = ""                # subpasta do projeto
    titulo: str = ""               # texto para relatórios e mensagens

    #: arquivos (relativos ao projeto) que a etapa lê; aceita curingas
    ARQUIVOS_ENTRADA: tuple = ()
    #: arquivos (relativos ao projeto) que a etapa grava; aceita curingas
    ARQUIVOS_SAIDA: tuple = ()
    #: arquivos de parâmetros (relativos ao projeto) cuja mudança torna o resultado desatualizado
    ARQUIVOS_PARAMETROS: tuple = ()

    @classmethod
    def entradas(cls, proj: str) -> List[str]:
        return _expandir(proj, cls.ARQUIVOS_ENTRADA)

    @classmethod
    def saidas(cls, proj: str) -> List[str]:
        return _expandir(proj, cls.ARQUIVOS_SAIDA)

    @classmethod
    def tem_saida(cls, proj: str) -> bool:
        """True se todos os arquivos obrigatórios da saída existem (os com curinga contam se achar algum)."""
        return all(glob.glob(os.path.join(proj, p)) for p in cls.ARQUIVOS_SAIDA)


def _expandir(proj: str, padroes) -> List[str]:
    out: List[str] = []
    for p in padroes:
        out += sorted(glob.glob(os.path.join(proj, p)))
    return out
