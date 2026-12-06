"""Testes da etapa 3 (malha, análise, STL)."""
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


def test_mesh_is_watertight_and_volume_matches():
    z = np.random.default_rng(0).uniform(1, 2, (30, 40)).astype(np.float32)
    info = HeightfieldMesher().build(HeightField(z=z, dx=0.5, dy=0.5)).validate()
    assert info["estanque"]
    cell = (z[:-1, :-1] + z[:-1, 1:] + z[1:, :-1] + z[1:, 1:]) / 4.0 * 0.25
    assert abs(info["volume_mm3"] - cell.sum()) / cell.sum() < 0.02


def test_mesh_silhueta_estanque():
    z = np.random.default_rng(0).uniform(1, 2, (30, 40)).astype(np.float32)
    cells = np.zeros((29, 39), bool)
    cells[3:20, 5:30] = True
    cells[8:12, 10:15] = False                       # buraco no meio
    cells[22:27, 32:37] = True                       # ilha separada
    mesh = HeightfieldMesher().build(HeightField(z=z, dx=0.5, dy=0.5, cells=cells))
    info = mesh.validate()
    assert info["estanque"] and info["volume_mm3"] > 0
