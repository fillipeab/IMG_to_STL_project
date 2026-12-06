"""Relatório da etapa 2: escala, classificação, texturas por região e estimativa. Um dict (para programas) e um texto (para pessoas)."""
from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List

from .atribuicao import TextureAssignment
from .biblioteca import TextureLibrary
from .config import AJUDA, Etapa2Config
from .especificacao import format_spec


def relatorio(fm, cfg: Etapa2Config, assignments: Dict[int, TextureAssignment], classes: Dict[int, tuple],
              escala: dict, improd: List[dict], estimativa: dict, avisos: List[str], vizinhas_repetidas: List[str]) -> dict:
    """`fm`: o mapa em mm que alimentou o relevo."""
    nomes = TextureLibrary.describe()
    regioes = []
    for r in fm.regions:
        a = assignments[r.id]
        classe, motivo = classes.get(r.id, ("auto", ""))
        regioes.append({"id": r.id, "nome": r.name, "area_mm2": round(r.area_mm2, 2), "classe": classe, "motivo": motivo,
                        "textura": format_spec(a, cfg.texture_amplitude_mm), "textura_nome": nomes.get(a.texture_id, "?"),
                        "vizinhas": [fm.regions[n].name for n in sorted(fm.adjacency()[r.id])]})
    return {"etapa": 2, "escala": escala, "dimensoes_mm": list(fm.size_mm), "regioes": regioes,
            "improduziveis": improd, "estimativa": estimativa, "vizinhas_com_mesma_textura": vizinhas_repetidas,
            "avisos": avisos, "parametros": asdict(cfg)}


def texto(rel: dict) -> str:
    esc = rel["escala"]
    L = ["ETAPA 2 — MAPA DE TEXTURAS E RELEVO", "=" * 50, "", "ESCALA", "-" * 40,
         f"modo: {esc['modo']} · largura {esc['largura_mm']:g} mm · {esc['mm_por_pixel']:g} mm/pixel · "
         f"peça {rel['dimensoes_mm'][0]:.1f} x {rel['dimensoes_mm'][1]:.1f} mm"]
    for k in ("regiao_mais_fina", "espessura_px", "alvo_mm", "mesa_mm"):
        if k in esc:
            L.append(f"  {k}: {esc[k]}")
    L += ["", "REGIÕES  (classe · textura · vizinhas)", "-" * 40]
    for r in rel["regioes"]:
        L.append(f"  {r['nome']:<22}{r['area_mm2']:>9.1f} mm²  {r['classe']:<8} {r['textura']:<22}{', '.join(r['vizinhas'])}")
        L.append(f"      porque: {r['motivo']}")
    if rel["improduziveis"]:
        L += ["", "IMPRODUZÍVEIS NESTA ESCALA", "-" * 40]
        L += [f"  {i['nome']}: {i['motivo']}" for i in rel["improduziveis"]]
    est = rel["estimativa"]
    L += ["", "ESTIMATIVA", "-" * 40,
          f"grade {est['nos'][0]}x{est['nos'][1]} nós a {est['resolucao_mm']:g} mm{' (rascunho)' if est['rascunho'] else ''} · "
          f"~{est['triangulos']:,} triângulos · ~{est['stl_mb']:.0f} MB de STL · ~{est['memoria_mb']:.0f} MB de memória"]
    if rel["vizinhas_com_mesma_textura"]:
        L += ["", "VIZINHAS COM A MESMA TEXTURA (escolha manual)"] + [f"  {w}" for w in rel["vizinhas_com_mesma_textura"]]
    if rel["avisos"]:
        L += ["", "AVISOS"] + [f"  {w}" for w in rel["avisos"]]
    L += ["", "PARÂMETROS UTILIZADOS", "-" * 40]
    for k, v in rel["parametros"].items():
        L.append(f"{k} = {v}")
        if k in AJUDA:
            L.append(f"    # {AJUDA[k]}")
    return "\n".join(L) + "\n"
