"""Configuração da etapa 3 (dataclass serializável em JSON).

Tudo aqui vale para o relevo JÁ pronto; mudar um destes valores NÃO refaz a etapa 2.
Os valores padrão (1, 1, falso) deixam o relevo exatamente como veio: o STL é o da etapa 2.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from ..comum_a_todas.config_io import dataclass_from_dict, read_json, to_json_file

AJUDA: Dict[str, str] = {
    "ampliar_fator": "Escala final 'ampliar tudo': multiplica a malha inteira (largura, altura e relevo, incluindo o tamanho das texturas). "
                     "1 = sem mudança. Para manter o tamanho físico das texturas ao mudar a peça, refaça a etapa 2 com outra escala.",
    "escala_z": "Ajuste fino: multiplica só as alturas (z). 1 = sem mudança. A base também cresce; para mudar só o relevo, use texture_amplitude_mm na etapa 2.",
    "espelhar_x": "true = espelha a peça no eixo X (útil para moldes e carimbos).",
    "altura_camada_mm": "Altura de camada da sua impressora (mm): a análise avisa se as texturas ficarem com menos de 2 camadas.",
    "largura_max_mm": "Mesa de impressão, largura (mm): a análise avisa se a peça não couber. 0 = não confere.",
    "altura_max_mm": "Mesa de impressão, profundidade (mm): a análise avisa se a peça não couber. 0 = não confere.",
}


@dataclass
class Etapa3Config:
    ampliar_fator: float = 1.0
    escala_z: float = 1.0
    espelhar_x: bool = False
    altura_camada_mm: float = 0.2
    largura_max_mm: float = 0.0
    altura_max_mm: float = 0.0

    def validate(self) -> None:
        if self.ampliar_fator <= 0 or self.escala_z <= 0:
            raise ValueError("ampliar_fator e escala_z devem ser > 0.")
        if self.altura_camada_mm <= 0:
            raise ValueError("altura_camada_mm deve ser > 0.")
        if self.largura_max_mm < 0 or self.altura_max_mm < 0:
            raise ValueError("largura_max_mm e altura_max_mm devem ser >= 0.")

    def to_json(self, path: str, comments: bool = False) -> None:
        to_json_file(self, path, AJUDA if comments else None)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Etapa3Config":
        return dataclass_from_dict(cls, data)

    @classmethod
    def from_json(cls, path: str) -> "Etapa3Config":
        return cls.from_dict(read_json(path))
