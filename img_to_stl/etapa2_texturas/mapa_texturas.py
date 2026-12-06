"""Etapa 2.0 — mapa de texturas: escala, regiões improduzíveis, fundo, classificação e estimativa.

Tudo aqui trabalha SEM gerar relevo: dado o mapa em pixels da etapa 1 e a configuração, decide
  1. a escala (quantos mm vale um pixel);
  2. quais regiões ficam improduzíveis nessa escala;
  3. qual região é o fundo e como cada região é classificada (`classificar`);
  4. quanto o modelo vai custar (triângulos, memória, tamanho do STL) — a estimativa prévia.

Os parâmetros que mudam o comportamento ficam no topo, como constantes, para virarem arquivo de
configuração depois (sem motor de regras: é uma função com ifs, e só).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from .config import Etapa2Config

# ----------------------------------------------------------------------------------------------
# Parâmetros da classificação (viram configuração depois)
# ----------------------------------------------------------------------------------------------
#: Rascunho usa no mínimo esta resolução de grade (mm).
RASCUNHO_RESOLUCAO_MM = 0.3
#: O pós-processo de ressalto está DESLIGADO: com False, `aplicar_ressalto` devolve o mapa como veio.
RESSALTO_ATIVO = False
#: Região mais fina que isso (mm) é candidata a ressalto quando RESSALTO_ATIVO = True.
RESSALTO_ESPESSURA_MAX_MM = 3.0
#: Texturas de ressalto (pool PRÓPRIO, separado do comum). Vazio = ainda não existem; ver README, "Futuro".
RESSALTO_POOL = {"plano": [], "1ranhura": [], "2ranhuras": []}
#: Num grafo planar, 4 texturas bastam para vizinhas nunca repetirem; abaixo disso o alocador avisa.
TEXTURAS_MIN_PLANAR = 4

LISA, RESSALTO, AUTO = "lisa", "ressalto", "auto"


# ----------------------------------------------------------------------------------------------
# Escala
# ----------------------------------------------------------------------------------------------
def espessuras_px(pmap) -> Dict[int, float]:
    """Espessura de cada região em pixels = diâmetro do maior círculo que cabe nela (2 × transformada de distância)."""
    out: Dict[int, float] = {}
    lab = pmap.labels
    for r in pmap.regions:
        ys, xs = np.nonzero(lab == r.id)
        if len(xs) == 0:
            out[r.id] = 0.0
            continue
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        mask = np.pad((lab[y0:y1, x0:x1] == r.id).astype(np.uint8), 1)      # a borda da imagem também limita
        out[r.id] = float(2.0 * cv2.distanceTransform(mask, cv2.DIST_L2, 3).max() - 1.0)
    return out


def resolver_escala(pmap, cfg: Etapa2Config) -> Tuple[float, Dict]:
    """(largura da peça em mm, detalhes) para o modo de escala escolhido. `pmap` está em pixels."""
    w_px, h_px = pmap.size_px
    modo = cfg.scale_mode
    info: Dict = {"modo": modo}
    if modo == "largura":
        largura = cfg.width_mm
    elif modo == "fator":
        largura = cfg.scale_value * w_px
        info["mm_por_pixel_pedido"] = cfg.scale_value
    elif modo == "menor_trecho":
        esp = espessuras_px(pmap)
        validas = {i: v for i, v in esp.items() if v > 0}
        if not validas:
            raise ValueError("menor_trecho: nenhuma região com área.")
        rid = min(validas, key=validas.get)
        largura = cfg.scale_value / validas[rid] * w_px
        info.update(regiao_mais_fina=pmap.regions[rid].name, espessura_px=round(validas[rid], 2), alvo_mm=cfg.scale_value)
    else:                                                                    # caber
        margem = cfg.border_width_mm if cfg.frame_cord and pmap.outer_frame else 0.0
        bw, bh = cfg.bed_mm
        largura = min(bw - margem, (bh - margem) * w_px / h_px)
        if largura <= 0:
            raise ValueError("caber: a mesa é menor que o cordão da moldura.")
        info["mesa_mm"] = list(cfg.bed_mm)
    info["largura_mm"] = round(float(largura), 4)
    info["mm_por_pixel"] = round(float(largura) / w_px, 6)
    return float(largura), info


def resolucao_efetiva(cfg: Etapa2Config) -> float:
    """Passo da grade realmente usado: o do rascunho (>= 0,3 mm) ou o configurado."""
    return max(cfg.resolution_mm, RASCUNHO_RESOLUCAO_MM) if cfg.rascunho else cfg.resolution_mm


# ----------------------------------------------------------------------------------------------
# Exclusão física
# ----------------------------------------------------------------------------------------------
def improduziveis(pmap, cfg: Etapa2Config, largura_mm: float) -> List[Dict]:
    """Regiões que não dá para produzir nesta escala. `pmap` em pixels.
    Motivos: área menor que `min_region_area_mm2`; ou mais fina que o cordão (não cabe nem a linha)."""
    w_px, _ = pmap.size_px
    mm_px = largura_mm / w_px
    esp = espessuras_px(pmap)
    out = []
    for r in pmap.regions:
        area = r.area_px * mm_px ** 2
        motivos = []
        if cfg.min_region_area_mm2 > 0 and area < cfg.min_region_area_mm2:
            motivos.append(f"área {area:.1f} mm² < {cfg.min_region_area_mm2:g} mm²")
        if esp[r.id] * mm_px < cfg.border_width_mm:
            motivos.append(f"espessura {esp[r.id] * mm_px:.2f} mm < cordão de {cfg.border_width_mm:g} mm")
        if motivos:
            out.append({"id": r.id, "nome": r.name, "area_mm2": round(area, 2),
                        "espessura_mm": round(esp[r.id] * mm_px, 2), "motivo": "; ".join(motivos),
                        "por_area": any(m.startswith("área") for m in motivos)})
    return out


def criterio_fusao_improduziveis(pmap, cfg: Etapa2Config, largura_mm: float) -> Optional[str]:
    """Critério de fusão da etapa 1 ("menores=<% da área>") que absorve as regiões pequenas demais; None se não há."""
    if cfg.min_region_area_mm2 <= 0 or not any(i["por_area"] for i in improduziveis(pmap, cfg, largura_mm)):
        return None
    w_px, h_px = pmap.size_px
    pct = cfg.min_region_area_mm2 / (largura_mm * largura_mm * h_px / w_px) * 100.0
    return f"menores={pct:.4f}"


# ----------------------------------------------------------------------------------------------
# Fundo e classificação
# ----------------------------------------------------------------------------------------------
@dataclass
class Contexto:
    """O que `classificar` precisa saber além da região."""
    fundo_id: Optional[int]
    fundo_motivo: str
    cfg: Etapa2Config
    area_total: float                  # mm² (ou px²): a mesma unidade de `area` das regiões do mapa


def _area(r) -> float:
    return getattr(r, "area_mm2", None) or getattr(r, "area_px")


def detectar_fundo(pmap, cfg: Etapa2Config) -> Tuple[Optional[int], str]:
    """Fundo = maior região que toca a moldura e ocupa >= `fundo_min_pct` % da imagem.
    `smooth_region`: 'nenhuma' = sem fundo automático; nome/número = essa região é o fundo."""
    modo = str(cfg.smooth_region).strip()
    if modo.lower() in ("nenhuma", "nenhum", "none"):
        return None, "lisa automática desligada (smooth_region = nenhuma)"
    if modo.lower() not in ("auto", "externa", "maior"):                    # externa/maior: nomes antigos de "auto"
        for r in pmap.regions:
            if modo == r.name or modo == str(r.id):
                return r.id, f"escolhida como fundo (smooth_region = {modo})"
        return None, f"smooth_region '{modo}' não é nome/número de região"
    total = float(sum(_area(r) for r in pmap.regions)) or 1.0
    cand = [r for r in pmap.regions if r.touches_frame and not r.ignored]
    if not cand:
        return None, "nenhuma região toca a moldura"
    r = max(cand, key=_area)
    pct = 100.0 * _area(r) / total
    if pct < cfg.fundo_min_pct:
        return None, f"a maior região que toca a moldura tem {pct:.1f}% (< {cfg.fundo_min_pct:g}%): sem fundo"
    return r.id, f"maior região que toca a moldura, com {pct:.1f}% da área (>= {cfg.fundo_min_pct:g}%)"


def contexto(pmap, cfg: Etapa2Config) -> Contexto:
    fid, motivo = detectar_fundo(pmap, cfg)
    return Contexto(fid, motivo, cfg, float(sum(_area(r) for r in pmap.regions)) or 1.0)


def classificar(r, ctx: Contexto) -> Tuple[str, str]:
    """Diz que tipo de região é `r` e por quê: (classe, motivo).

    - "lisa":     textura 0. SÓ o fundo é lisa: o escolhido/reconhecido (região `ignored`) ou o detectado
                  por `detectar_fundo`. A lisa pertence de preferência ao fundo; sem fundo ela vira textura comum do pool (a classe segue "auto").
    - "ressalto": região fina que pede textura de ressalto. Só existe com RESSALTO_ATIVO.
    - "auto":     o alocador escolhe do pool comum, sem repetir textura entre vizinhas.
    """
    if r.ignored:
        return LISA, "fundo escolhido (ou reconhecido pela cor na etapa 1)"
    if ctx.fundo_id is not None and r.id == ctx.fundo_id:
        return LISA, f"fundo: {ctx.fundo_motivo}"
    if RESSALTO_ATIVO:
        esp = getattr(r, "espessura_mm", None)
        if esp is not None and esp <= RESSALTO_ESPESSURA_MAX_MM:
            return RESSALTO, f"espessura {esp:.1f} mm <= {RESSALTO_ESPESSURA_MAX_MM:g} mm"
    return AUTO, "região comum"


def aplicar_ressalto(atribuicoes: Dict, pmap, ctx: Contexto, classes: Dict[int, Tuple[str, str]]) -> Dict:
    """Pós-passo opcional: troca a textura das regiões de classe "ressalto" por texturas do pool de ressalto,
    sem repetir entre vizinhas e sem tocar fundo nem escolhas manuais. DESLIGADO (RESSALTO_ATIVO = False):
    devolve `atribuicoes` exatamente como veio. Ligado e com o pool vazio, também não muda nada (a função só avisa
    por quem a chamou: o pool de ressalto ainda não tem texturas)."""
    if not RESSALTO_ATIVO:
        return atribuicoes
    pool = [t for lista in RESSALTO_POOL.values() for t in lista]
    if not pool:
        return atribuicoes
    adj = pmap.adjacency()
    out = dict(atribuicoes)
    for rid, (classe, _) in sorted(classes.items()):
        if classe != RESSALTO:
            continue
        proibidas = {out[n].texture_id for n in adj[rid]}
        livres = [t for t in pool if t not in proibidas] or pool
        out[rid] = type(out[rid])(livres[0], amplitude_mm=out[rid].amplitude_mm)
    return out


# ----------------------------------------------------------------------------------------------
# Estimativa prévia
# ----------------------------------------------------------------------------------------------
def estimar(pmap, cfg: Etapa2Config, largura_mm: float) -> Dict:
    """Tamanho do trabalho ANTES de rodar: nós da grade, memória, triângulos e tamanho do STL. `pmap` em pixels."""
    w_px, h_px = pmap.size_px
    W, H = largura_mm, largura_mm * h_px / w_px
    tem_moldura = cfg.frame_cord and pmap.outer_frame
    margem = cfg.border_width_mm / 2.0 if tem_moldura else 0.0
    res = resolucao_efetiva(cfg)
    nx = int(round((W + 2 * margem) / res)) + 1
    ny = int(round((H + 2 * margem) / res)) + 1
    tri = 2 * (nx - 1) * (ny - 1) + 6 * (nx + ny - 2)
    if cfg.base_mode == "silhueta":
        tri = int(tri * 1.6)                                                 # topo + fundo por célula (limite superior)
    memoria_mb = nx * ny * 4 * 14 / 1e6                                      # ~14 camadas float32 na construção do relevo
    stl_mb = (tri * 50 + 84) / 1e6
    avisos = []
    if tri > cfg.max_triangles_warn:
        avisos.append(f"{tri:,} triângulos previstos (> {cfg.max_triangles_warn:,}): arquivo grande e lento. "
                      f"Aumente resolution_mm ou use o modo rascunho.")
    return {"largura_mm": round(W, 2), "altura_mm": round(H, 2), "resolucao_mm": res, "rascunho": cfg.rascunho,
            "nos": [nx, ny], "triangulos": int(tri), "memoria_mb": round(memoria_mb, 1),
            "stl_mb": round(stl_mb, 1), "avisos": avisos}
