"""Testes de ponta a ponta e da linha de comando."""
import json
import os
import sys
import tempfile

import numpy as np

from helpers import _demo, _fast_cfg  # noqa: F401
from img_to_stl import (Etapa1Config, Etapa2Config, ImageReader, ImageToStl, PipelineConfig,  # noqa: F401,E402
                        PlanarMap, TextureLibrary, TextureTransform, TransformedTexture)
from img_to_stl.etapa2_texturas.relevo import HeightField  # noqa: F401,E402
from img_to_stl.etapa2_texturas.stl import HeightfieldMesher  # noqa: F401,E402


def test_pipeline_completo_e_texturas_json():
    with tempfile.TemporaryDirectory() as d:
        img = _demo(d, "peca.png")
        cfg = _fast_cfg(0.3, d)
        app = ImageToStl(cfg)
        mesh = app.run(img)
        e2 = os.path.join(d, "repositorio", "peca", "etapa2_texturas")
        stl = os.path.join(d, "saidas", "peca.stl")
        for f in ("parametros.json", "texturas.json", "texturas.base.json", "relevo.npz", "previa_relevo.png", "relatorio.txt", "relatorio.json"):
            assert os.path.isfile(os.path.join(e2, f)), f
        for f in ("parametros.json", "analise.json", "relatorio.txt"):
            assert os.path.isfile(os.path.join(d, "repositorio", "peca", "etapa3_finalizacao", f)), f
        assert os.listdir(os.path.join(d, "saidas")) == ["peca.stl"]          # a pasta de saídas só tem STL
        assert not any(f.endswith(".stl") for f in os.listdir(e2))            # sem cópia dentro do projeto
        assert os.path.getsize(stl) == 84 + 50 * len(mesh.faces)
        # editar texturas.json muda o resultado (refazendo só a etapa 2)
        path = os.path.join(e2, "texturas.json")
        data = json.load(open(path, encoding="utf-8"))
        first = next(iter(data["regioes"]))
        data["regioes"][first] = "ondas/3(escala=2, amp=0.9)"
        json.dump(data, open(path, "w", encoding="utf-8"))
        before = os.path.getsize(stl)
        app2 = ImageToStl(cfg)
        proj = os.path.join(d, "repositorio", "peca")
        app2.run_etapa2(proj)
        app2.run_etapa3(proj)
        rel = open(os.path.join(e2, "relatorio.txt"), encoding="utf-8").read()
        assert "ondas/3(escala=2, amp=0.9)" in rel and first in rel
        assert os.path.getsize(stl) > 0 and before > 0
        # entrada inválida dá mensagem clara
        data["regioes"][first] = "ondas/3(foo=1)"
        json.dump(data, open(path, "w", encoding="utf-8"))
        try:
            app2.run_etapa2(proj)
        except ValueError as e:
            assert first in str(e)
        else:
            raise AssertionError("deveria rejeitar distorção desconhecida")
