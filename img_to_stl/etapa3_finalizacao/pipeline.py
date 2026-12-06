"""Etapa 3: relevo (`relevo.npz`) -> análise -> ajustes finos e escala final -> STL.

É SEMPRE aqui que o STL é gravado. Com os padrões (fator 1, z 1, sem espelho) o relevo não é tocado
e o STL é exatamente o do relevo recebido.
"""
from __future__ import annotations

import dataclasses
import json
import os
import time
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np

from ..comum_a_todas.arquivos import ensure
from ..comum_a_todas.etapa import Etapa
from ..etapa2_texturas.relevo import HeightField
from ..etapa2_texturas.stl import HeightfieldMesher, Mesh
from .config import AJUDA, Etapa3Config


def ajustar(hf: HeightField, cfg: Etapa3Config) -> HeightField:
    """Aplica espelho, escala z e ampliação. Sem ajustes devolve o MESMO objeto (nada é copiado nem alterado)."""
    if cfg.ampliar_fator == 1.0 and cfg.escala_z == 1.0 and not cfg.espelhar_x:
        return hf
    z, cells = hf.z, hf.cells
    if cfg.espelhar_x:
        z = z[:, ::-1]
        cells = cells[:, ::-1] if cells is not None else None
    fz = cfg.ampliar_fator * cfg.escala_z
    if fz != 1.0:
        z = z * np.float32(fz)
    return HeightField(z=np.ascontiguousarray(z), dx=hf.dx * cfg.ampliar_fator, dy=hf.dy * cfg.ampliar_fator,
                       cells=np.ascontiguousarray(cells) if cells is not None else None)


def analisar(hf: HeightField, cfg: Etapa3Config, meta: dict) -> Dict:
    """Medidas do modelo final e avisos de impressão (sem gerar a malha)."""
    W, H = hf.size_mm
    z = hf.z
    base = float(meta.get("base_thickness_mm", 0.0)) * cfg.ampliar_fator * cfg.escala_z
    zmax, zmin = float(z.max()), float(z.min())
    amp = float(meta.get("texture_amplitude_mm", 0.0)) * cfg.ampliar_fator * cfg.escala_z
    texturizado = float((z > base + 0.05).mean()) * 100.0 if base > 0 else 0.0
    avisos: List[str] = []
    if cfg.largura_max_mm and W > cfg.largura_max_mm:
        avisos.append(f"largura {W:.1f} mm não cabe na mesa ({cfg.largura_max_mm:g} mm)")
    if cfg.altura_max_mm and H > cfg.altura_max_mm:
        avisos.append(f"profundidade {H:.1f} mm não cabe na mesa ({cfg.altura_max_mm:g} mm)")
    if 0 < amp < 2 * cfg.altura_camada_mm:
        avisos.append(f"textura de {amp:.2f} mm tem menos de 2 camadas de {cfg.altura_camada_mm:g} mm: pode sair sem definição")
    if base and base < 2 * cfg.altura_camada_mm:
        avisos.append(f"base de {base:.2f} mm tem menos de 2 camadas de {cfg.altura_camada_mm:g} mm")
    avisos += list(meta.get("avisos", []))
    return {"largura_mm": round(W, 3), "profundidade_mm": round(H, 3), "altura_max_mm": round(zmax, 3),
            "altura_min_mm": round(zmin, 3), "base_mm": round(base, 3), "amplitude_textura_mm": round(amp, 3),
            "area_relevo_pct": round(texturizado, 1), "triangulos_previstos": hf.estimate_triangles(),
            "avisos": avisos}


class Etapa3(Etapa):
    """Uso típico:

        e3 = Etapa3(Etapa3Config(ampliar_fator=1.5), log=print)
        mesh, rel = e3.run("repositorio/brasil/etapa2_texturas/relevo.npz", "repositorio/brasil/etapa3_finalizacao", "saidas/brasil.stl")
    """

    nome = "etapa3"
    pasta = "etapa3_finalizacao"
    titulo = "Etapa 3 — análise, ajustes e STL"
    ARQUIVOS_ENTRADA = ("etapa2_texturas/relevo.npz",)
    ARQUIVOS_SAIDA = ("etapa3_finalizacao/analise.json",)
    ARQUIVOS_PARAMETROS = ("etapa3_finalizacao/parametros.json",)

    def __init__(self, config: Optional[Etapa3Config] = None, log: Optional[Callable[[str], None]] = None):
        self.config = config or Etapa3Config()
        self.log = log or (lambda msg: None)

    def run(self, relevo_path: str, out_dir: str, stl_path: str) -> Tuple[Mesh, Dict]:
        """Lê o relevo, analisa, ajusta e grava o STL em `stl_path`. Devolve (malha, relatório)."""
        self.config.validate()
        if not os.path.isfile(relevo_path):
            raise FileNotFoundError(f"sem {relevo_path}: rode antes a etapa 2")
        ensure(out_dir)
        ensure(os.path.dirname(os.path.abspath(stl_path)))
        self.config.to_json(os.path.join(out_dir, "parametros.json"))
        hf0, meta = HeightField.load(relevo_path)
        hf = ajustar(hf0, self.config)
        analise = analisar(hf, self.config, meta)
        for w in analise["avisos"]:
            self.log(f"[aviso] {w}")
        t0 = time.time()
        mesh = HeightfieldMesher().build(hf)
        info = mesh.validate()
        if not info["estanque"]:
            raise RuntimeError("A malha gerada não é estanque (bug); STL não salvo.")
        mesh.save_stl(stl_path)
        self.log(f"[etapa 3] {info['triangulos']:,} triângulos, volume {info['volume_mm3']:.0f} mm³, "
                 f"{os.path.getsize(stl_path) / 1e6:.1f} MB -> {stl_path}  ({time.time() - t0:.1f}s)")
        rel = {"etapa": 3, "stl": os.path.abspath(stl_path), "stl_mb": round(os.path.getsize(stl_path) / 1e6, 2),
               "rascunho": bool(meta.get("rascunho")), "escala": meta.get("escala", {}),
               "ajustes": dataclasses.asdict(self.config), "analise": analise,
               "malha": {"triangulos": int(info["triangulos"]), "volume_mm3": round(float(info["volume_mm3"]), 1),
                         "estanque": bool(info["estanque"])}}
        with open(os.path.join(out_dir, "analise.json"), "w", encoding="utf-8") as f:
            json.dump(rel, f, indent=1, ensure_ascii=False)
        with open(os.path.join(out_dir, "relatorio.txt"), "w", encoding="utf-8") as f:
            f.write(texto(rel))
        return mesh, rel


def texto(rel: dict) -> str:
    a, m = rel["analise"], rel["malha"]
    L = ["ETAPA 3 — ANÁLISE, AJUSTES E STL", "=" * 50, "", "MODELO", "-" * 40,
         f"arquivo STL: {rel['stl']} ({rel['stl_mb']:.1f} MB){' — RASCUNHO' if rel['rascunho'] else ''}",
         f"dimensões (X x Y x Z): {a['largura_mm']:.1f} x {a['profundidade_mm']:.1f} x {a['altura_max_mm']:.2f} mm",
         f"base: {a['base_mm']:.2f} mm · textura: {a['amplitude_textura_mm']:.2f} mm · relevo sobre {a['area_relevo_pct']:.0f}% dos nós",
         f"triângulos: {m['triangulos']:,} · volume: {m['volume_mm3']:.0f} mm³ · malha estanque: {'sim' if m['estanque'] else 'NÃO'}",
         "", "AJUSTES", "-" * 40]
    for k, v in rel["ajustes"].items():
        L.append(f"{k} = {v}")
        if k in AJUDA:
            L.append(f"    # {AJUDA[k]}")
    if a["avisos"]:
        L += ["", "AVISOS"] + [f"  {w}" for w in a["avisos"]]
    return "\n".join(L) + "\n"
