"""Modelos de dados do resultado da etapa 1: regiões, famílias, fronteiras, pontos e o `PlanarMap`.

A etapa 1 é só imagem: nada aqui é físico. Todas as medidas estão em PIXELS da imagem de trabalho,
com a convenção da própria imagem: x para a direita, y PARA BAIXO, origem no canto superior esquerdo
(a mesma de `labels[linha, coluna]`). A conversão para mm (escala) é da etapa 2: `mapa_fisico.py`.
Fronteira com `region_a == -1` é a moldura externa.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

CLASSE_TRIPLICE = "triplice"      # 3 regiões se encontram
CLASSE_MULTIPLO = "multiplo"      # 4 ou mais regiões se encontram

#: versão do formato de resultado.json. 1 = mm (programa antigo, migrado ao ler); 2 = pixels
FORMATO_VERSAO = 2


@dataclass
class Region:
    id: int
    area_px: float                              # área em pixels
    color_rgb: Tuple[int, int, int]
    centroid_px: Tuple[float, float]            # (x, y) em pixels, y para baixo
    name: str = ""                 # "03_verde_2": número + cor (+ ordinal entre regiões da mesma cor)
    color_name: str = ""           # "verde"
    family: int = 0                # id da família ("regiões irmãs")
    touches_frame: bool = False
    ignored: bool = False          # região "de fundo": lisa na etapa 2 e fora da base "silhueta"


@dataclass
class Family:
    """Conjunto de regiões de cor parecida (irmãs), vizinhas ou não."""
    id: int
    name: str                      # "familia_01_verde"
    region_ids: List[int]
    color_rgb: Tuple[int, int, int]


@dataclass
class Border:
    id: int
    region_a: int                  # -1 = fora da peça (moldura)
    region_b: int
    points_px: np.ndarray          # (N, 2): x, y em pixels (y para baixo)
    closed: bool = False
    outer: bool = False            # fronteira com o exterior (moldura da peça)
    name: str = ""

    @property
    def length_px(self) -> float:
        d = np.diff(self.points_px, axis=0)
        return float(np.hypot(d[:, 0], d[:, 1]).sum())


@dataclass
class InterestPoint:
    """Ponto marcado no mapa. `classe`: "triplice", "multiplo" ou a classe dada pelo usuário
    ("capital", "cidade"...). `regions`: nos pontos tríplices, as regiões que se encontram ali."""
    id: int
    xy_px: Tuple[float, float]
    classe: str = "ponto"
    nome: Optional[str] = None
    regions: Tuple[int, ...] = ()
    shape: Optional[str] = None    # força uma forma ("circle", "square", "triangle"); None = pela classe (etapa 2)

    @property
    def is_junction(self) -> bool:
        return self.classe in (CLASSE_TRIPLICE, CLASSE_MULTIPLO)


def adjacency(labels: np.ndarray, ids) -> Dict[int, set]:
    """Regiões que se tocam (pixels vizinhos com rótulos diferentes): {id: {ids vizinhos}}."""
    pairs = set()
    for a, b in ((labels[:, :-1], labels[:, 1:]), (labels[:-1, :], labels[1:, :])):
        m = a != b
        lo, hi = np.minimum(a[m], b[m]), np.maximum(a[m], b[m])
        pairs.update(zip(lo.tolist(), hi.tolist()))
    adj: Dict[int, set] = {i: set() for i in ids}
    for x, y in pairs:
        adj[x].add(y)
        adj[y].add(x)
    return adj


@dataclass
class PlanarMap:
    """Resultado da etapa 1 (em pixels)."""
    labels: np.ndarray                         # (H, W) int32: id da região de cada pixel
    regions: List[Region] = field(default_factory=list)
    families: List[Family] = field(default_factory=list)
    borders: List[Border] = field(default_factory=list)
    points: List[InterestPoint] = field(default_factory=list)
    outer_frame: bool = True

    @property
    def size_px(self) -> Tuple[int, int]:
        h, w = self.labels.shape
        return w, h

    def region(self, region_id: int) -> Region:
        return self.regions[region_id]

    def assinatura(self) -> str:
        """Identifica ESTE resultado (tamanho e regiões): muda se a etapa 1 for refeita com outro resultado."""
        txt = f"{self.size_px}|" + "|".join(f"{r.name}:{int(round(r.area_px))}" for r in self.regions)
        return hashlib.sha1(txt.encode()).hexdigest()[:10]

    def adjacency(self) -> Dict[int, set]:
        return adjacency(self.labels, [r.id for r in self.regions])

    def points_of(self, classe: str) -> List[InterestPoint]:
        return [p for p in self.points if p.classe == classe]

    def classes(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for p in self.points:
            out[p.classe] = out.get(p.classe, 0) + 1
        return out

    # ---- resumo ---- #
    def summary(self) -> str:
        w, h = self.size_px
        cls = ", ".join(f"{n} {c}" for c, n in self.classes().items()) or "nenhum"
        return (f"{len(self.regions)} regiões em {len(self.families)} famílias, {len(self.borders)} fronteiras "
                f"({sum(b.length_px for b in self.borders):.0f} px no total), pontos: {cls}; imagem {w} x {h} px")

    # ---- persistência (resultado.json + rotulos.png) ---- #
    def to_dict(self, include_geometry: bool = True) -> dict:
        w, h = self.size_px
        out = {
            "versao": FORMATO_VERSAO,
            "unidade": "px",
            "size_px": [w, h],
            "outer_frame": self.outer_frame,
            "regioes": [
                {"id": r.id, "nome": r.name, "cor": r.color_name, "rgb": list(r.color_rgb), "familia": r.family,
                 "area_px": int(round(r.area_px)), "centroide_px": [float(c) for c in r.centroid_px],
                 "toca_moldura": r.touches_frame, "fundo": r.ignored}
                for r in self.regions],
            "familias": [{"id": f.id, "nome": f.name, "regioes": f.region_ids, "rgb": list(f.color_rgb)}
                         for f in self.families],
            "fronteiras": [],
            "pontos": [{"id": p.id, "classe": p.classe, "nome": p.nome,
                        "xy_px": [float(c) for c in p.xy_px], "regioes": list(p.regions), "forma": p.shape}
                       for p in self.points],
        }
        for b in self.borders:
            item = {"id": b.id, "nome": b.name, "regioes": [b.region_a, b.region_b],
                    "comprimento_px": round(b.length_px, 1), "fechada": b.closed, "externa": b.outer}
            if include_geometry:
                item["pontos_px"] = np.asarray(b.points_px, dtype=np.float64).tolist()   # sem arredondar: o que se grava é o que se lê
            out["fronteiras"].append(item)
        return out

    def save(self, directory: str) -> None:
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, "resultado.json"), "w", encoding="utf-8") as f:
            json.dump(self.to_dict(True), f, indent=1, ensure_ascii=False)
        cv2.imwrite(os.path.join(directory, "rotulos.png"), self.labels.astype(np.uint16))

    @classmethod
    def load(cls, directory: str) -> "PlanarMap":
        """Recarrega o resultado gravado por `save` (permite rodar a etapa 2 sem refazer a 1).
        Resultados do formato antigo (em mm, versão 1) são convertidos para pixels ao ler."""
        with open(os.path.join(directory, "resultado.json"), encoding="utf-8") as f:
            d = json.load(f)
        labels = cv2.imread(os.path.join(directory, "rotulos.png"), cv2.IMREAD_UNCHANGED).astype(np.int32)
        if int(d.get("versao", 1)) < 2:
            d = _migrar_v1(d, labels.shape[0])
        pm = cls(labels=labels, outer_frame=bool(d.get("outer_frame", True)))
        pm.regions = [Region(id=r["id"], area_px=r["area_px"], color_rgb=tuple(r["rgb"]),
                             centroid_px=tuple(r["centroide_px"]), name=r["nome"], color_name=r["cor"],
                             family=r["familia"], touches_frame=r["toca_moldura"], ignored=r["fundo"])
                      for r in d["regioes"]]
        pm.families = [Family(f["id"], f["nome"], list(f["regioes"]), tuple(f["rgb"])) for f in d["familias"]]
        pm.borders = [Border(id=b["id"], region_a=b["regioes"][0], region_b=b["regioes"][1],
                             points_px=np.array(b["pontos_px"], dtype=float), closed=b["fechada"],
                             outer=b["externa"], name=b["nome"]) for b in d["fronteiras"]]
        pm.points = [InterestPoint(id=p["id"], xy_px=tuple(p["xy_px"]), classe=p["classe"], nome=p["nome"],
                                   regions=tuple(p["regioes"]), shape=p["forma"]) for p in d["pontos"]]
        return pm


def _migrar_v1(d: dict, h_px: int) -> dict:
    """resultado.json antigo (mm, y para cima) -> dicionário do formato 2 (px, y para baixo)."""
    mpp = float(d["mm_per_px"])

    def xy(p):
        return [p[0] / mpp, h_px - p[1] / mpp]

    out = dict(d)
    out.update(versao=2, unidade="px", size_px=[round(v / mpp) for v in d["size_mm"]])
    out["regioes"] = [dict({k: v for k, v in r.items() if k not in ("area_mm2", "centroide_mm")},
                           area_px=r["area_mm2"] / mpp ** 2, centroide_px=xy(r["centroide_mm"]))
                      for r in d["regioes"]]
    out["fronteiras"] = [dict({k: v for k, v in b.items() if k not in ("pontos_mm", "comprimento_mm")},
                              pontos_px=[xy(p) for p in b["pontos_mm"]],
                              comprimento_px=b["comprimento_mm"] / mpp) for b in d["fronteiras"]]
    out["pontos"] = [dict({k: v for k, v in p.items() if k != "xy_mm"}, xy_px=xy(p["xy_mm"])) for p in d["pontos"]]
    return out
