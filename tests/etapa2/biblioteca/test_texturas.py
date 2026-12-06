"""Testes da biblioteca de texturas."""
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


def test_textures_periodic_and_normalized():
    res = 0.05
    xs = (np.arange(400) + 0.5) * res
    X, Y = np.meshgrid(xs, xs)
    for tid in TextureLibrary.describe():
        tex = TextureLibrary.create(tid)
        full = tex.height(X, Y)
        tiled = np.tile(tex.tile(10.0, res), (2, 2))
        assert np.abs(full - tiled).max() < 1e-9, f"textura {tid} não é periódica em 10 mm"
        assert full.min() >= 0.0 and full.max() <= 1.0


def test_transform_scale_stretch_rotation():
    rng = np.random.default_rng(0)
    x, y = rng.uniform(0, 30, 5000), rng.uniform(0, 30, 5000)
    base = TextureLibrary.create(3)
    assert np.allclose(TransformedTexture(base, TextureTransform()).height(x, y), base.height(x, y))
    big = TransformedTexture(base, TextureTransform(scale=2.0))
    assert np.allclose(big.height(x, y), base.height(x / 2.0, y / 2.0))
    rot = TransformedTexture(base, TextureTransform(rotation_deg=90))
    assert np.allclose(rot.height(x, y), base.height(y, -x))
    st = TextureTransform(stretch=2.0, stretch_angle_deg=0.0)
    assert np.allclose(st.apply(x, y)[0], x / 2.0) and np.allclose(st.apply(x, y)[1], y)
    assert TransformedTexture(TextureLibrary.create(1), TextureTransform(scale=0.4)).min_feature_mm < 0.4


def test_cad_roundtrip_stl_and_png():
    from img_to_stl.etapa2_texturas.biblioteca import TileTexture, export_texture_templates
    with tempfile.TemporaryDirectory() as d:
        export_texture_templates(d)
        rng = np.random.default_rng(1)
        x, y = rng.uniform(0, 40, 5000), rng.uniform(0, 40, 5000)
        for tid, fname in ((2, "02_Xs"), (5, "05_losangos")):
            ref = TextureLibrary.create(tid).height(x, y)
            stl = TileTexture.from_file(os.path.join(d, fname + ".stl"))
            assert abs(stl.native_amplitude_mm - 0.6) < 1e-3 and stl.tile_mm == (10.0, 10.0)
            assert np.abs(stl.height(x, y) - ref).mean() < 0.02
            png = TileTexture.from_file(os.path.join(d, fname + ".png"))
            assert np.abs(png.height(x, y) - ref).mean() < 0.08


def test_catalogo_e_texturas_novas():
    cat = TextureLibrary.catalog()
    assert [c[0] for c in cat][:13] == list(range(13)) and all(desc for _, _, desc in cat)
    assert cat[0][1] == "lisa"                                    # a textura lisa existe (id 0)
    assert TextureLibrary.resolve("zigue-zague") == 9 and TextureLibrary.resolve("aneis") == 10
    assert not np.any(TextureLibrary.create(0).height(np.zeros(5), np.zeros(5)))
    for tid in range(6, 13):                                      # cada nova tem relevo de verdade
        h = TextureLibrary.create(tid).tile(10.0, 0.1)
        assert h.max() - h.min() > 0.5, tid


def test_atualizar_texturas():
    from img_to_stl.etapa2_texturas.biblioteca import update_textures
    with tempfile.TemporaryDirectory() as d:
        pasta = os.path.join(d, "minhas")
        os.makedirs(pasta)
        tile = TextureLibrary.create(5).tile(10.0, 0.1)                 # um PNG de tile válido
        import cv2
        cv2.imwrite(os.path.join(pasta, "100_meu.png"), (tile * 255).astype(np.uint8))
        open(os.path.join(pasta, "101_quebrada.png"), "w").write("x")
        open(os.path.join(pasta, "sem_id.png"), "w").write("x")
        log = []
        ids, problemas = update_textures(pasta, log.append, os.path.join(d, "lista.txt"))
        assert ids == [100] and len(problemas) == 2 and 101 not in TextureLibrary.describe()
        assert "meu" in open(os.path.join(d, "lista.txt"), encoding="utf-8").read()
        os.remove(os.path.join(pasta, "100_meu.png"))                   # saiu da pasta: some da lista
        ids, _ = update_textures(pasta, log.append, os.path.join(d, "lista.txt"))
        assert ids == [] and 100 not in TextureLibrary.describe()
        update_textures(None, log.append, os.path.join(d, "lista.txt"))
