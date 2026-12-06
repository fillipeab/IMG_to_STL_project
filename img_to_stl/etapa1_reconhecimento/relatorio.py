"""Relatório da etapa 1 para programas (dict) e pessoas (texto): o que foi encontrado na imagem e quem faz fronteira com quem."""
from __future__ import annotations

from typing import Dict

from .modelos import PlanarMap


def relatorio(pmap: PlanarMap) -> Dict:
    W, H = pmap.size_px
    total = float(W * H)
    nome = {r.id: r.name for r in pmap.regions}
    familia = {f.id: f.name for f in pmap.families}
    vizinhas: Dict[int, Dict[int, float]] = {r.id: {} for r in pmap.regions}
    for b in pmap.borders:
        if b.region_a >= 0 and b.region_b >= 0:
            pct = 100.0 * b.length_px / W
            vizinhas[b.region_a][b.region_b] = vizinhas[b.region_a].get(b.region_b, 0.0) + pct
            vizinhas[b.region_b][b.region_a] = vizinhas[b.region_b].get(b.region_a, 0.0) + pct
    for a, ns in pmap.adjacency().items():                                  # vizinhança por pixels, mesmo sem fronteira longa
        for n in ns:
            vizinhas[a].setdefault(n, 0.0)
    regioes = [{"id": r.id, "nome": r.name, "cor": r.color_name, "rgb": list(r.color_rgb), "familia": familia[r.family],
                "area_pct": round(100 * r.area_px / total, 2), "area_px": int(r.area_px),
                "toca_moldura": bool(r.touches_frame), "fundo_reconhecido": bool(r.ignored),
                "vizinhas": [{"regiao": nome[n], "id": n, "fronteira_pct_largura": round(v, 2)}
                             for n, v in sorted(vizinhas[r.id].items())]} for r in pmap.regions]
    fronteiras = [{"nome": b.name, "entre": [nome.get(b.region_a, "moldura"), nome.get(b.region_b, "moldura")],
                   "externa": bool(b.outer), "comprimento_pct_largura": round(100 * b.length_px / W, 2)} for b in pmap.borders]
    return {"etapa": 1, "imagem_px": [W, H], "resumo": pmap.summary(), "regioes": regioes,
            "familias": [{"nome": f.name, "regioes": [nome[i] for i in f.region_ids]} for f in pmap.families],
            "fronteiras": fronteiras, "pontos_por_classe": pmap.classes(),
            "pontos_de_interesse": [{"id": p.id, "classe": p.classe, "nome": p.nome, "xy_px": [round(p.xy_px[0], 1), round(p.xy_px[1], 1)],
                                     "regioes": [nome[i] for i in p.regions if i in nome]}
                                    for p in pmap.points if p.classe not in ("triplice", "multiplo")]}


def texto(rel: Dict) -> str:
    W, H = rel["imagem_px"]
    L = ["ETAPA 1 — O QUE FOI ENCONTRADO NA IMAGEM", "=" * 50, rel["resumo"], "", "REGIÕES E QUEM FAZ FRONTEIRA COM QUEM", "-" * 40]
    for r in rel["regioes"]:
        marc = (" [toca a moldura]" if r["toca_moldura"] else "") + (" [fundo reconhecido]" if r["fundo_reconhecido"] else "")
        L.append(f"  {r['nome']:<22}{r['area_pct']:>6.2f}%  {r['familia']}{marc}")
        L.append("      faz fronteira com: " + (", ".join(f"{v['regiao']} ({v['fronteira_pct_largura']:g}%)" for v in r["vizinhas"]) or "ninguém"))
    L += ["", "FAMÍLIAS", "-" * 40] + [f"  {f['nome']}: {', '.join(f['regioes'])}" for f in rel["familias"]]
    L += ["", f"PONTOS: {rel['pontos_por_classe'] or 'nenhum'}"]
    return "\n".join(L) + "\n"
