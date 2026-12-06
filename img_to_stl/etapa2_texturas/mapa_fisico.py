"""Mapa FÍSICO: o resultado da etapa 1 (pixels) depois de aplicada a escala (mm).

É aqui, e só aqui, que pixel vira milímetro. A etapa 1 não conhece largura de peça; a etapa 2 recebe
`width_mm` e converte uma vez, com a convenção do modelo: x para a direita, y PARA CIMA, origem no canto
inferior esquerdo da peça (a única inversão de eixo do programa, `y_mm = (H_px - y_px) * mm_por_px`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from ..etapa1_reconhecimento.modelos import (CLASSE_MULTIPLO, CLASSE_TRIPLICE, Family, PlanarMap,  # noqa: F401
                                             adjacency)


@dataclass
class Region:
    id: int
    area_mm2: float
    color_rgb: Tuple[int, int, int]
    centroid_mm: Tuple[float, float]
    name: str = ""
    color_name: str = ""
    family: int = 0
    touches_frame: bool = False
    ignored: bool = False          # região "de fundo": lisa na etapa 2 e fora da base "silhueta"


@dataclass
class Border:
    id: int
    region_a: int                  # -1 = fora da peça (moldura)
    region_b: int
    points_mm: np.ndarray          # (N, 2)
    closed: bool = False
    outer: bool = False
    name: str = ""

    @property
    def length_mm(self) -> float:
        d = np.diff(self.points_mm, axis=0)
        return float(np.hypot(d[:, 0], d[:, 1]).sum())


@dataclass
class InterestPoint:
    id: int
    xy_mm: Tuple[float, float]
    classe: str = "ponto"
    nome: Optional[str] = None
    regions: Tuple[int, ...] = ()
    shape: Optional[str] = None

    @property
    def is_junction(self) -> bool:
        return self.classe in (CLASSE_TRIPLICE, CLASSE_MULTIPLO)


@dataclass
class MapaFisico:
    """O mapa da etapa 1 em milímetros (entrada do relevo)."""
    labels: np.ndarray                         # (H, W) int32, linha 0 = topo da imagem
    mm_per_px: float
    regions: List[Region] = field(default_factory=list)
    families: List[Family] = field(default_factory=list)
    borders: List[Border] = field(default_factory=list)
    points: List[InterestPoint] = field(default_factory=list)
    outer_frame: bool = True

    @property
    def size_mm(self) -> Tuple[float, float]:
        h, w = self.labels.shape
        return w * self.mm_per_px, h * self.mm_per_px

    def label_at(self, x_mm, y_mm) -> np.ndarray:
        """Id da região em coordenadas do modelo (fora da imagem usa o pixel mais próximo)."""
        h, w = self.labels.shape
        ix = np.clip((np.asarray(x_mm) / self.mm_per_px).astype(int), 0, w - 1)
        iy = np.clip(((h * self.mm_per_px - np.asarray(y_mm)) / self.mm_per_px).astype(int), 0, h - 1)
        return self.labels[iy, ix]

    def region(self, region_id: int) -> Region:
        return self.regions[region_id]

    def adjacency(self) -> Dict[int, set]:
        return adjacency(self.labels, [r.id for r in self.regions])

    def points_of(self, classe: str) -> List[InterestPoint]:
        return [p for p in self.points if p.classe == classe]

    def classes(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for p in self.points:
            out[p.classe] = out.get(p.classe, 0) + 1
        return out

    def summary(self) -> str:
        w, h = self.size_mm
        cls = ", ".join(f"{n} {c}" for c, n in self.classes().items()) or "nenhum"
        return (f"{len(self.regions)} regiões em {len(self.families)} famílias, {len(self.borders)} fronteiras "
                f"({sum(b.length_mm for b in self.borders):.0f} mm no total), pontos: {cls}; peça {w:.1f} x {h:.1f} mm")


def para_fisico(pmap, width_mm: float) -> MapaFisico:
    """Aplica a escala: `width_mm` é a largura final da peça; a altura segue a proporção da imagem.
    Se `pmap` já é físico, devolve o mesmo objeto."""
    if isinstance(pmap, MapaFisico):
        return pmap
    if width_mm <= 0:
        raise ValueError("width_mm deve ser > 0.")
    w_px, h_px = pmap.size_px
    s = float(width_mm) / w_px                                     # mm por pixel

    def xy(p) -> Tuple[float, float]:
        return (float(p[0]) * s, (h_px - float(p[1])) * s)         # inversão do eixo y: aqui e só aqui

    out = MapaFisico(labels=pmap.labels, mm_per_px=s, outer_frame=pmap.outer_frame)
    out.regions = [Region(id=r.id, area_mm2=r.area_px * s * s, color_rgb=r.color_rgb, centroid_mm=xy(r.centroid_px),
                          name=r.name, color_name=r.color_name, family=r.family, touches_frame=r.touches_frame,
                          ignored=r.ignored) for r in pmap.regions]
    out.families = pmap.families
    out.borders = [Border(id=b.id, region_a=b.region_a, region_b=b.region_b,
                          points_mm=np.stack([b.points_px[:, 0] * s, (h_px - b.points_px[:, 1]) * s], axis=1),
                          closed=b.closed, outer=b.outer, name=b.name) for b in pmap.borders]
    out.points = [InterestPoint(id=p.id, xy_mm=xy(p.xy_px), classe=p.classe, nome=p.nome, regions=p.regions,
                                shape=p.shape) for p in pmap.points]
    return out
