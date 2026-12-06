"""Configuração da etapa 1 (dataclass serializável em JSON)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..comum_a_todas.config_io import dataclass_from_dict, read_json, to_json_file
from . import parametros as P


@dataclass
class Etapa1Config:
    # --- imagem de trabalho ---
    # Lado maior (px) da imagem usada nos cálculos. Imagens maiores são reduzidas.
    work_max_px: int = 1200

    # --- pré-processamento (filtro bilateral: suaviza cores sem borrar bordas) ---
    denoise_iterations: int = 2
    denoise_sigma_color: float = 25.0
    denoise_sigma_space: float = 7.0

    # --- regiões ---
    # Cores iniciais do k-means (Lab); depois são fundidas. Deve ser >= max_regions.
    n_color_clusters: int = 16
    color_tolerance: float = P.TOLERANCIA_COR
    max_regions: int = P.MAX_REGIOES
    min_region_area_pct: float = P.AREA_MIN_REGIAO_PCT
    min_region_thickness_pct: float = P.ESPESSURA_MIN_REGIAO_PCT
    # Cor RGB do "fundo" (ex.: (255, 255, 255)): a região dessa cor fica lisa na etapa 2 e,
    # com base "silhueta", fica fora da peça. None = nenhuma.
    ignore_color: Optional[Tuple[int, int, int]] = None
    ignore_tolerance: float = 15.0

    # --- famílias ("regiões irmãs") ---
    family_tolerance: float = P.FAMILIA_TOLERANCIA_COR

    # --- fronteiras ---
    min_border_length_pct: float = P.COMPRIMENTO_MIN_FRONTEIRA_PCT
    smooth_sigma_pct: float = P.SUAVIZACAO_CURVAS_PCT
    simplify_tol_pct: float = P.SIMPLIFICACAO_CURVAS_PCT
    outer_frame: bool = P.MOLDURA_EXTERNA

    # --- pontos tríplices ---
    triple_min_regions: int = P.TRIPLICE_MIN_REGIOES
    triple_merge_dist_pct: float = P.TRIPLICE_DIST_FUSAO_PCT

    # --- pontos de interesse ---
    # Lista de {"classe": ..., "cor": [r,g,b], "tolerancia": ΔE}. Ver parametros.py.
    point_markers: List[Dict[str, Any]] = field(default_factory=lambda: list(P.MARCADORES_PONTOS))
    points_file: Optional[str] = P.ARQUIVO_PONTOS
    marker_max_area_pct: float = P.MARCADOR_AREA_MAX_PCT

    # --- negativos ---
    negatives_line_px: int = P.NEGATIVOS_LINHA_PX
    negatives_point_radius_px: int = P.NEGATIVOS_PONTO_RAIO_PX

    random_seed: int = 0

    # ---- JSON ---- #
    def to_json(self, path: str, comments: bool = False) -> None:
        to_json_file(self, path, AJUDA if comments else None)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Etapa1Config":
        return dataclass_from_dict(cls, converter_legado(data)[0], tuple_fields=("ignore_color",))

    @classmethod
    def from_json(cls, path: str) -> "Etapa1Config":
        return cls.from_dict(read_json(path))


AJUDA: Dict[str, str] = {
    "work_max_px": "Lado maior (pixels) da imagem usada nos cálculos. Maior = contornos mais finos, mais lento.",
    "denoise_iterations": "Passadas do filtro bilateral que suaviza cores sem borrar bordas. 0 desliga.",
    "denoise_sigma_color": "Quanto dois tons podem diferir e ainda serem misturados pelo filtro.",
    "denoise_sigma_space": "Tamanho (pixels) da vizinhança do filtro.",
    "n_color_clusters": "Cores iniciais do k-means, antes das fusões. Mantenha >= max_regions.",
    "color_tolerance": "Grau de semelhança (delta E, Lab): vizinhas mais parecidas que isso viram uma região.",
    "max_regions": "Teto de regiões; se houver mais, funde as mais parecidas até caber.",
    "min_region_area_pct": "Regiões menores (% da área da imagem) são absorvidas pela vizinha de cor mais próxima.",
    "min_region_thickness_pct": "Traços/regiões mais finos que isso (% da largura da imagem) são apagados e preenchidos pela vizinhança. 0 = desligado.",
    "ignore_color": "Cor RGB de fundo, ex.: [255, 255, 255]. null = nenhuma.",
    "ignore_tolerance": "Quão próxima (delta E) uma região precisa ser de ignore_color para contar como fundo.",
    "family_tolerance": "Regiões com delta E menor que isso (vizinhas ou não) são 'irmãs' (mesma família). 0 = sem famílias.",
    "min_border_length_pct": "Fronteira mais curta que isso (% da largura) é encolhida: as duas junções viram uma só.",
    "smooth_sigma_pct": "Suavização das curvas (% da largura). Maior = mais redondo.",
    "simplify_tol_pct": "Simplificação Douglas-Peucker (% da largura). Maior = menos pontos na curva.",
    "outer_frame": "true = fronteira também em volta de toda a peça.",
    "triple_min_regions": "Nº mínimo de regiões que se encontram num ponto tríplice (3 = junção em Y).",
    "triple_merge_dist_pct": "Junções mais próximas que isso (% da largura) viram um ponto só.",
    "point_markers": "Marcadores de pontos de interesse na imagem: [{\"classe\": \"capital\", \"cor\": [255,0,0], \"tolerancia\": 30}].",
    "points_file": "Arquivo .json/.csv com pontos de interesse (classe, nome, x_px, y_px da imagem original). null = nenhum.",
    "marker_max_area_pct": "Manchas de cor maiores que isso (% da área da imagem) não são tratadas como marcador.",
    "negatives_line_px": "Espessura (pixels) da linha nas imagens de fronteiras.",
    "negatives_point_radius_px": "Raio (pixels) da marca de cada ponto nas imagens de pontos.",
    "random_seed": "Semente do k-means: o mesmo valor repete o mesmo resultado.",
}


# --------------------------------------------------------------------------- #
# Parâmetros do programa antigo (medidas em mm) -> pixels/percentuais
# --------------------------------------------------------------------------- #
_LEGADO_COMPRIMENTO = {"min_region_thickness_mm": "min_region_thickness_pct", "min_border_length_mm": "min_border_length_pct",
                       "smooth_sigma_mm": "smooth_sigma_pct", "simplify_tol_mm": "simplify_tol_pct",
                       "triple_merge_dist_mm": "triple_merge_dist_pct"}


def converter_legado(data: Dict[str, Any], aspecto: float = 0.75) -> Tuple[Dict[str, Any], Optional[float]]:
    """Converte um parametros.json antigo da etapa 1 (medidas em mm, `width_mm`) para o formato atual.
    Retorna (parâmetros novos, width_mm antigo ou None). `aspecto` = altura/largura da peça (para áreas)."""
    if not any(k.endswith("_mm") or k.endswith("_mm2") or k in ("merge_regions", "negatives_px_per_mm") for k in data):
        return data, None
    d = {k: v for k, v in data.items() if not k.startswith("_")}
    largura = float(d.pop("width_mm", P_LARGURA_ANTIGA))
    d.pop("merge_regions", None)                       # agora fica em edicoes.json
    for old, new in _LEGADO_COMPRIMENTO.items():
        if old in d:
            d[new] = float(d.pop(old)) / largura * 100.0
    if "min_region_area_mm2" in d:
        d["min_region_area_pct"] = float(d.pop("min_region_area_mm2")) / (largura * largura * aspecto) * 100.0
    if "marker_max_area_mm2" in d:
        d["marker_max_area_pct"] = float(d.pop("marker_max_area_mm2")) / (largura * largura * aspecto) * 100.0
    d.pop("negatives_px_per_mm", None)
    if "negatives_line_mm" in d:
        d["negatives_line_px"] = max(1, int(round(float(d.pop("negatives_line_mm")) * 10)))
    if "negatives_point_radius_mm" in d:
        d["negatives_point_radius_px"] = max(2, int(round(float(d.pop("negatives_point_radius_mm")) * 10)))
    return d, largura


P_LARGURA_ANTIGA = 100.0
