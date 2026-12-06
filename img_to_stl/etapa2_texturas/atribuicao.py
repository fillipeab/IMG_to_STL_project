"""Quem recebe qual textura: sugestão automática (vizinhas nunca repetem) e escolhas manuais."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from .mapa_fisico import MapaFisico
from .biblioteca import TextureTransform
from .config import Etapa2Config
from .mapa_texturas import AUTO, LISA, TEXTURAS_MIN_PLANAR, aplicar_ressalto, classificar, contexto


@dataclass
class TextureAssignment:
    texture_id: int
    amplitude_mm: float = 0.6
    transform: TextureTransform = field(default_factory=TextureTransform)


class TextureAssigner:
    """Decide a textura de cada região.

    Prioridade: escolha manual > `classificar` ("lisa": o fundo) > automática. Sem fundo, a lisa é textura comum do pool.
    Automática: regiões vizinhas NUNCA recebem a mesma textura e, enquanto houver textura livre,
    nenhuma textura se repete. Só repete quando há mais regiões que texturas em `default_textures`
    (e, mesmo assim, nunca entre vizinhas, se possível). Repetições manuais são respeitadas, mas avisadas.
    Depois da alocação roda `aplicar_ressalto` (desligado: devolve tudo como veio).
    `classes` guarda, por região, (classe, motivo) — o relatório da etapa 2 mostra isso.
    """

    def __init__(self, cfg: Etapa2Config):
        self.cfg = cfg
        self.warnings: List[str] = []
        self.classes: Dict[int, Tuple[str, str]] = {}
        self.contexto = None

    @staticmethod
    def adjacency(pmap: MapaFisico) -> Dict[int, set]:
        """Regiões que se tocam (pixels vizinhos com rótulos diferentes)."""
        return pmap.adjacency()

    def assign(self, pmap: MapaFisico, manual: Optional[Dict[int, TextureAssignment]] = None) -> Dict[int, TextureAssignment]:
        """Atribuição final: `manual` (id da região -> TextureAssignment) vale; o resto é sugerido."""
        cfg = self.cfg
        manual = manual or {}
        self.warnings = []
        ctx = self.contexto = contexto(pmap, cfg)
        if ctx.fundo_id is None and "não é nome/número" in ctx.fundo_motivo:
            self.warnings.append(ctx.fundo_motivo + ": ignorado")
        out: Dict[int, TextureAssignment] = {}
        auto: List[int] = []
        self.classes = {}
        for r in pmap.regions:
            self.classes[r.id] = classificar(r, ctx)
            if r.id in manual:
                out[r.id] = manual[r.id]
                self.classes[r.id] = ("manual", "textura escolhida à mão")
            elif self.classes[r.id][0] == LISA:
                out[r.id] = TextureAssignment(0, amplitude_mm=cfg.texture_amplitude_mm)
            else:
                auto.append(r.id)
        if not auto:
            return dict(sorted(out.items()))

        pool = [t for t in cfg.default_textures if t != 0]
        # A lisa (0) pertence de preferência ao fundo. Sem fundo (nenhuma região virou lisa) ela é uma textura
        # comum: entra no fim do pool (menos prioritária) e vizinhas não a repetem. 'nenhuma' = usuário a desligou.
        lisa_no_pool = (not any(c == LISA for c, _ in self.classes.values())
                        and str(cfg.smooth_region).strip().lower() != "nenhuma")
        if lisa_no_pool or not pool:
            pool.append(0)
        if len(pool) < TEXTURAS_MIN_PLANAR:
            self.warnings.append(f"só {len(pool)} texturas em default_textures: num mapa plano bastam {TEXTURAS_MIN_PLANAR} "
                                 f"para vizinhas nunca repetirem; com menos pode haver repetição")
        adj = self.adjacency(pmap)
        usage = Counter(a.texture_id for a in out.values() if a.texture_id != 0 or lisa_no_pool)
        chosen: Dict[int, int] = {}
        pending = set(auto)
        names = {r.id: r.name for r in pmap.regions}

        def neighbour_textures(rid: int) -> set:
            ts = {out[n].texture_id for n in adj[rid] if n in out}
            ts |= {chosen[n] for n in adj[rid] if n in chosen}
            if not lisa_no_pool:
                ts.discard(0)                       # a lisa do fundo não impede ninguém (ninguém mais a recebe)
            return ts

        while pending:
            # a mais "apertada" primeiro: mais texturas já usadas por vizinhas, depois mais vizinhas
            rid = max(sorted(pending), key=lambda i: (len(neighbour_textures(i)), len(adj[i])))
            forbidden = neighbour_textures(rid)
            free = [t for t in pool if t not in forbidden]
            if free:
                tex = min(free, key=lambda t: (usage[t], pool.index(t)))
            else:
                tex = min(pool, key=lambda t: (sum(1 for n in adj[rid] if (chosen.get(n) or (out[n].texture_id if n in out else None)) == t),
                                               usage[t], pool.index(t)))
                self.warnings.append(
                    f"região {names[rid]}: todas as texturas sugeridas já são usadas por vizinhas; "
                    f"repetiu a textura {tex} (acrescente texturas em default_textures ou escolha à mão)")
            chosen[rid] = tex
            usage[tex] += 1
            pending.discard(rid)
        for rid, tex in chosen.items():
            out[rid] = TextureAssignment(tex, amplitude_mm=cfg.texture_amplitude_mm)
        out = aplicar_ressalto(out, pmap, ctx, self.classes)
        if len(auto) > len(pool):
            self.warnings.append(
                f"{len(auto)} regiões e só {len(pool)} texturas sugeridas: algumas se repetem "
                f"(nunca entre vizinhas, quando possível).")
        return dict(sorted(out.items()))

    def neighbour_conflicts(self, pmap: MapaFisico, assignments: Dict[int, TextureAssignment]) -> List[str]:
        """Avisos para vizinhas com a mesma textura (permitido se for escolha manual, mas vale avisar)."""
        adj = self.adjacency(pmap)
        names = {r.id: r.name for r in pmap.regions}
        out = []
        for a, ns in adj.items():
            for b in ns:
                if a < b and assignments[a].texture_id == assignments[b].texture_id != 0 \
                        and assignments[a].transform == assignments[b].transform:
                    out.append(f"regiões vizinhas {names[a]} e {names[b]} com a mesma textura ({assignments[a].texture_id})")
        return out
