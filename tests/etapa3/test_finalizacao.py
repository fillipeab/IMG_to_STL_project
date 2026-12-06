"""Etapa 3: o STL é SEMPRE gravado aqui; sem ajustes, o relevo passa intacto; com ajustes, só a etapa 3 refaz."""
import os
import struct
import tempfile

import numpy as np

from helpers import _demo, _fast_cfg
from img_to_stl import ImageToStl
from img_to_stl.comum_a_todas.manifesto import impressao
from img_to_stl.etapa2_texturas.relevo import HeightField
from img_to_stl.etapa2_texturas.stl import HeightfieldMesher
from img_to_stl.etapa3_finalizacao import Etapa3Config
from img_to_stl.etapa3_finalizacao.pipeline import ajustar, analisar


def _dims(stl):
    data = open(stl, "rb").read()
    n = struct.unpack("<I", data[80:84])[0]
    v = np.frombuffer(data[84:84 + 50 * n], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))["v"]
    return v.reshape(-1, 3).max(0) - v.reshape(-1, 3).min(0)


def _prepara(d):
    app = ImageToStl(_fast_cfg(0.5, d))
    proj = app.project_dir("demo")
    app.run_etapa1(_demo(d), proj)
    app.run_etapa2(proj)
    return app, proj


def test_etapa2_nao_grava_stl_e_etapa3_grava():
    with tempfile.TemporaryDirectory() as d:
        app, proj = _prepara(d)
        assert not os.path.exists(os.path.join(d, "saidas"))                      # a etapa 2 entrega o relevo, não o STL
        assert os.path.isfile(os.path.join(proj, "etapa2_texturas", "relevo.npz"))
        app.run_etapa3(proj)
        assert os.listdir(os.path.join(d, "saidas")) == ["demo.stl"]


def test_sem_ajustes_o_stl_e_o_do_relevo_byte_a_byte():
    with tempfile.TemporaryDirectory() as d:
        app, proj = _prepara(d)
        hf, _ = HeightField.load(os.path.join(proj, "etapa2_texturas", "relevo.npz"))
        assert ajustar(hf, Etapa3Config()) is hf                                  # identidade: nada é copiado
        direto = os.path.join(d, "direto.stl")
        HeightfieldMesher().build(hf).save_stl(direto)
        app.run_etapa3(proj)
        assert open(direto, "rb").read() == open(os.path.join(d, "saidas", "demo.stl"), "rb").read()


def test_ajustes_finais_nao_refazem_a_etapa_2():
    with tempfile.TemporaryDirectory() as d:
        app, proj = _prepara(d)
        app.run_etapa3(proj)
        stl = os.path.join(d, "saidas", "demo.stl")
        w0, h0, z0 = _dims(stl)
        relevo = os.path.join(proj, "etapa2_texturas", "relevo.npz")
        antes = impressao([relevo])
        app.config.etapa3 = Etapa3Config(ampliar_fator=2.0)                       # 'ampliar tudo'
        app.run_etapa3(proj)
        w1, h1, z1 = _dims(stl)
        assert abs(w1 / w0 - 2) < 1e-3 and abs(h1 / h0 - 2) < 1e-3 and abs(z1 / z0 - 2) < 1e-3
        app.config.etapa3 = Etapa3Config(escala_z=0.5)                            # só as alturas
        app.run_etapa3(proj)
        w2, h2, z2 = _dims(stl)
        assert abs(w2 - w0) < 1e-3 and abs(z2 / z0 - 0.5) < 1e-3
        assert impressao([relevo]) == antes                                       # o relevo não foi tocado
        assert app.estados(proj) == {"etapa1": "ok", "etapa2": "ok", "etapa3": "ok"}


def test_espelho_e_analise_com_avisos():
    with tempfile.TemporaryDirectory() as d:
        app, proj = _prepara(d)
        hf, meta = HeightField.load(os.path.join(proj, "etapa2_texturas", "relevo.npz"))
        esp = ajustar(hf, Etapa3Config(espelhar_x=True))
        assert np.array_equal(esp.z, hf.z[:, ::-1]) and esp.dx == hf.dx
        a = analisar(hf, Etapa3Config(largura_max_mm=50.0, altura_camada_mm=0.4), meta)
        assert any("não cabe na mesa" in w for w in a["avisos"])
        assert any("camadas" in w for w in a["avisos"])                           # 0,6 mm de textura < 2 camadas de 0,4
        assert a["largura_mm"] == round(hf.size_mm[0], 3) and a["altura_max_mm"] > a["base_mm"]
        for ruim in (dict(ampliar_fator=0), dict(escala_z=-1), dict(altura_camada_mm=0)):
            try:
                Etapa3Config(**ruim).validate()
            except ValueError:
                continue
            raise AssertionError(ruim)


def test_mesma_entrada_mesmo_resultado():
    """Determinismo: a mesma imagem, a mesma semente e os mesmos parâmetros dão o mesmo relevo e o mesmo STL."""
    with tempfile.TemporaryDirectory() as d:
        saidas = []
        for nome in ("a", "b"):
            app = ImageToStl(_fast_cfg(0.5, os.path.join(d, nome)))
            proj = app.project_dir("demo")
            app.run(_demo(d), proj)
            hf, _ = HeightField.load(os.path.join(proj, "etapa2_texturas", "relevo.npz"))
            saidas.append((hf.z.tobytes(), open(os.path.join(d, nome, "saidas", "demo.stl"), "rb").read(),
                           open(os.path.join(proj, "etapa2_texturas", "texturas.json"), "rb").read()))
        assert saidas[0] == saidas[1]


def test_etapas_separadas_pelo_disco_dao_o_mesmo_stl_que_tudo_em_memoria():
    """Rodar 1, 2 e 3 em comandos separados (tudo passando pelo disco) não muda um byte em relação a rodar tudo de uma vez."""
    with tempfile.TemporaryDirectory() as d:
        a = ImageToStl(_fast_cfg(0.5, os.path.join(d, "a")))
        a.run(_demo(d), a.project_dir("demo"))                                   # o mapa da etapa 1 vai direto para a 2
        b = ImageToStl(_fast_cfg(0.5, os.path.join(d, "b")))
        proj = b.project_dir("demo")
        b.run_etapa1(_demo(d), proj)
        b2 = ImageToStl(_fast_cfg(0.5, os.path.join(d, "b")))                    # "outro processo": só lê o que está em disco
        b2.run_etapa2(proj)
        ImageToStl(_fast_cfg(0.5, os.path.join(d, "b"))).run_etapa3(proj)
        assert (open(os.path.join(d, "a", "saidas", "demo.stl"), "rb").read()
                == open(os.path.join(d, "b", "saidas", "demo.stl"), "rb").read())
