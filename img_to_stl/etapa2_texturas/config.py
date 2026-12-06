"""Configuração da etapa 2 (dataclass serializável em JSON)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..comum_a_todas.config_io import dataclass_from_dict, read_json, to_json_file
from . import parametros as P


@dataclass
class Etapa2Config:
    # --- escala / peça / base ---
    # Largura final da peça em mm (a altura segue a proporção da imagem). Aqui o pixel vira milímetro.
    width_mm: float = P.LARGURA_PECA_MM
    scale_mode: str = P.ESCALA_MODO                     # "largura" | "fator" | "menor_trecho" | "caber"
    scale_value: Optional[float] = P.ESCALA_VALOR       # mm/px (fator) ou mm (menor_trecho)
    bed_mm: List[float] = field(default_factory=lambda: list(P.MESA_MM))
    min_region_area_mm2: float = P.AREA_MIN_REGIAO_MM2
    unproducible_policy: str = P.POLITICA_IMPRODUZIVEL  # "avisar" | "fundir"
    rascunho: bool = P.RASCUNHO
    max_triangles_warn: int = P.LIMITE_TRIANGULOS_AVISO
    resolution_mm: float = P.RESOLUCAO_MM
    base_thickness_mm: float = P.ESPESSURA_BASE_MM
    base_mode: str = P.BASE_MODO                       # "retangular" | "silhueta"
    base_regions: Optional[List[int]] = P.BASE_REGIOES
    frame_cord: bool = P.CORDAO_MOLDURA
    background_regions: Optional[List[Any]] = P.REGIOES_FUNDO   # None = fundo da etapa 1 | nomes/números | [] = nenhum

    # --- texturas ---
    texture_amplitude_mm: float = P.AMPLITUDE_TEXTURA_MM
    ridge_profile: str = "triangular"
    apex_round_mm: float = P.RAIO_APICE_MM
    default_textures: List[int] = field(default_factory=lambda: list(P.TEXTURAS_PADRAO))
    smooth_region: str = P.REGIAO_LISA                 # "auto" | "nenhuma" | nome/número da região
    fundo_min_pct: float = P.FUNDO_MIN_PCT             # área mínima (% da imagem) para uma região ser o fundo
    texture_dir: Optional[str] = None
    min_feature_warn_mm: float = P.AVISO_TRACO_MIN_MM
    texture_params: Dict[int, Dict[str, Any]] = field(default_factory=dict)

    # --- fronteiras ---
    border_width_mm: float = P.FRONTEIRA_LARGURA_MM
    border_height_mm: float = P.FRONTEIRA_ALTURA_MM
    border_semicircle: bool = P.FRONTEIRA_SEMICIRCULAR
    border_exclusion_mm: float = P.FRONTEIRA_EXCLUSAO_MM
    exclusion_fade_mm: float = P.EXCLUSAO_TRANSICAO_MM

    # --- suavização da zona de exclusão ---
    exclusion_texture_scale: float = P.EXCLUSAO_ESCALA_TEXTURA
    exclusion_texture_height_factor: float = P.EXCLUSAO_ALTURA_FATOR

    # --- pontos ---
    point_height_mm: float = P.PONTO_ALTURA_MM
    point_size_mm: float = P.PONTO_TAMANHO_MM
    point_flank_mm: float = P.PONTO_FLANCO_MM
    point_exclusion_mm: float = P.PONTO_EXCLUSAO_MM
    point_shape: str = P.PONTO_FORMA
    point_shape_by_class: Dict[str, str] = field(default_factory=lambda: dict(P.PONTO_FORMA_POR_CLASSE))
    model_triple_points: bool = P.MODELAR_TRIPLICES
    model_multiple_points: bool = P.MODELAR_MULTIPLOS

    def validate(self) -> None:
        if self.base_thickness_mm <= 0:
            raise ValueError("base_thickness_mm deve ser > 0 (placa sob o relevo).")
        if self.width_mm <= 0:
            raise ValueError("width_mm deve ser > 0.")
        if self.resolution_mm <= 0:
            raise ValueError("resolution_mm deve ser > 0.")
        if self.border_width_mm <= 0 or self.point_size_mm <= 0:
            raise ValueError("border_width_mm e point_size_mm devem ser > 0.")
        if self.exclusion_texture_scale < 0 or self.exclusion_texture_height_factor < 0:
            raise ValueError("exclusion_texture_scale e exclusion_texture_height_factor devem ser >= 0.")
        if not str(self.smooth_region).strip():
            raise ValueError("smooth_region deve ser 'auto', 'nenhuma' ou o nome/número de uma região.")
        if self.scale_mode not in ("largura", "fator", "menor_trecho", "caber"):
            raise ValueError("scale_mode deve ser 'largura', 'fator', 'menor_trecho' ou 'caber'.")
        if self.scale_mode in ("fator", "menor_trecho") and not (self.scale_value and self.scale_value > 0):
            raise ValueError(f"scale_mode '{self.scale_mode}' precisa de scale_value > 0.")
        if len(self.bed_mm) != 2 or min(self.bed_mm) <= 0:
            raise ValueError("bed_mm deve ser [largura, altura] em mm, ambos > 0.")
        if self.unproducible_policy not in ("avisar", "fundir"):
            raise ValueError("unproducible_policy deve ser 'avisar' ou 'fundir'.")
        if self.min_region_area_mm2 < 0 or not (0 <= self.fundo_min_pct <= 100):
            raise ValueError("min_region_area_mm2 deve ser >= 0 e fundo_min_pct entre 0 e 100.")
        if self.base_mode not in ("retangular", "silhueta"):
            raise ValueError("base_mode deve ser 'retangular' ou 'silhueta'.")

    # ---- JSON ---- #
    def to_json(self, path: str, comments: bool = False) -> None:
        to_json_file(self, path, AJUDA if comments else None)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Etapa2Config":
        return dataclass_from_dict(cls, data, int_key_fields=("texture_params",))

    @classmethod
    def from_json(cls, path: str) -> "Etapa2Config":
        return cls.from_dict(read_json(path))


AJUDA: Dict[str, str] = {
    "scale_mode": "Como a escala é decidida: 'largura' (usa width_mm), 'fator' (scale_value = mm por pixel), 'menor_trecho' (a região mais fina passa a ter scale_value mm) ou 'caber' (a maior peça que cabe em bed_mm).",
    "scale_value": "Valor do modo de escala: mm por pixel (fator) ou mm do menor trecho (menor_trecho). Ignorado nos outros modos.",
    "bed_mm": "Mesa de impressão [largura, altura] em mm, usada no modo 'caber' (já desconta o cordão da moldura).",
    "min_region_area_mm2": "Exclusão física: região com menos área (mm²), na escala escolhida, é improduzível. 0 = desligado.",
    "unproducible_policy": "Improduzíveis: 'avisar' (só lista) ou 'fundir' (funde na vizinha mais parecida, como edição desfazível).",
    "rascunho": "true = modo rascunho: grade grossa (0,3 mm) para conferir rápido; o STL sai como <nome>_rascunho.stl.",
    "max_triangles_warn": "Avisa (só avisa) se o STL previsto passar deste número de triângulos.",
    "fundo_min_pct": "Área mínima (% da imagem) para a maior região que toca a moldura contar como FUNDO (a única lisa automática).",
    "width_mm": "Largura final da peça em mm; a altura segue a proporção da imagem. É a escala do modelo: a etapa 1 não a conhece.",
    "resolution_mm": "Passo da grade (mm). Menor = mais detalhe e STL maior (100x100 mm a 0,1 = ~200 MB; teste com 0,2-0,3).",
    "base_thickness_mm": "Espessura (mm) da placa lisa sob todo o relevo. Deve ser > 0.",
    "base_mode": "'retangular' = placa inteira; 'silhueta' = a base segue o contorno das regiões escolhidas (o resto fica de fora).",
    "base_regions": "Modo silhueta: ids das regiões que formam a base. null = todas as que não são fundo.",
    "background_regions": "Regiões de FUNDO (lisas; fora da base 'silhueta'). null = as reconhecidas na etapa 1 (cor de fundo); lista de nomes ou números = só estas; [] = nenhuma.",
    "frame_cord": "true = cordão também em volta de toda a peça (moldura).",
    "texture_amplitude_mm": "Altura (mm) dos relevos de textura acima da base.",
    "ridge_profile": "Seção dos traços: 'triangular' (ponta arredondada) ou 'round'.",
    "apex_round_mm": "Raio (mm) do arredondamento da ponta triangular. 0 = ponta viva.",
    "default_textures": "Texturas usadas na SUGESTÃO inicial (texturas.json). Lista completa: python -m img_to_stl --list-textures. A lisa (0) não entra aqui: ela é do fundo e, sem fundo, entra sozinha no fim do pool (veja smooth_region).",
    "smooth_region": "Lisa automática: 'auto' = só o fundo (maior região que toca a moldura com >= fundo_min_pct % da área; sem fundo, a lisa entra no fim do pool como textura comum); 'nenhuma'; ou nome/número de uma região escolhida como fundo lisa.",
    "texture_dir": "Pasta com texturas de CAD/PNG '<id>_<nome>.stl|png' (id >= 100). null = nenhuma.",
    "min_feature_warn_mm": "Avisa se o menor traço, após distorção, ficar menor que isso (mm).",
    "texture_params": "Parâmetros próprios por textura, ex.: {\"2\": {\"mini_ratio\": 0.625}}. Nomes por textura no README.",
    "border_width_mm": "Largura (mm) do cordão da fronteira.",
    "border_height_mm": "Altura (mm) do cordão (semi-elipse). Ignorada se border_semicircle = true.",
    "border_semicircle": "true = semicírculo perfeito (altura = largura/2).",
    "border_exclusion_mm": "Faixa sem textura de cada lado, contada a partir da BORDA do cordão.",
    "exclusion_fade_mm": "Rampa suave (mm) na saída da exclusão. 0 = degrau.",
    "exclusion_texture_scale": "Escala da textura reduzida na zona de exclusão (0,5 = metade). 0 = faixa lisa.",
    "exclusion_texture_height_factor": "Altura da textura reduzida relativa à normal (0,6 = 60%).",
    "point_height_mm": "Altura (mm) do ponto acima da base.",
    "point_size_mm": "Diâmetro (círculo) ou lado (quadrado/triângulo), em mm.",
    "point_flank_mm": "Largura (mm) da rampa inclinada em volta da forma do ponto.",
    "point_exclusion_mm": "Raio (mm) sem textura a partir do CENTRO do ponto.",
    "point_shape": "Forma padrão dos pontos: circle, square ou triangle.",
    "point_shape_by_class": "Forma por classe de ponto, ex.: {\"capital\": \"circle\", \"triplice\": \"triangle\"}.",
    "model_triple_points": "true = pontos tríplices viram relevo (desligado por padrão).",
    "model_multiple_points": "true = pontos de 4+ regiões viram relevo (desligado por padrão).",
}
