"""Utilitários compartilhados pelos testes."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
for p in (ROOT, os.path.join(ROOT, "examples")):
    if p not in sys.path:
        sys.path.insert(0, p)

import make_demo_image  # noqa: E402
from img_to_stl import PipelineConfig  # noqa: E402

def _demo(d, name="demo.png"):
    img = os.path.join(d, name)
    make_demo_image.make(img)
    return img


def _fast_cfg(res=0.3, d=None):
    cfg = PipelineConfig()
    cfg.etapa2.resolution_mm = res
    if d:
        cfg.base_dir = os.path.join(d, "repositorio")
        cfg.stl_dir = os.path.join(d, "saidas")
    return cfg
