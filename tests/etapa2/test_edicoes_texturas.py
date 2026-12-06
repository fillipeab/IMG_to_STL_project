"""Etapa 2.1: edições do mapa de texturas = lista ordenada, desfazível, sobre uma base que não é reescrita."""
import json
import os
import tempfile

from helpers import _demo, _fast_cfg
from img_to_stl import ImageToStl


def _prepara(d):
    app = ImageToStl(_fast_cfg(0.5, d))
    proj = app.project_dir("demo")
    pm = app.run_etapa1(_demo(d), proj)
    return app, proj, pm


def _tex(proj):
    return json.load(open(os.path.join(proj, "etapa2_texturas", "texturas.json"), encoding="utf-8"))["regioes"]


def test_editar_trocar_e_desfazer_sem_reescrever_a_base():
    with tempfile.TemporaryDirectory() as d:
        app, proj, pm = _prepara(d)
        n0, n1 = pm.regions[0].name, pm.regions[1].name
        app.editar_textura(proj, pm, "0", "ondas/3(1.5)")
        base = os.path.join(proj, "etapa2_texturas", "texturas.base.json")
        base_antes = open(base, "rb").read()
        original = json.load(open(base, encoding="utf-8"))["regioes"]
        assert _tex(proj)[n0] == "ondas/3(1.5)"
        a, b = _tex(proj)[n0], _tex(proj)[n1]
        app.trocar_texturas(proj, pm, n0, n1)
        assert (_tex(proj)[n0], _tex(proj)[n1]) == (b, a)
        assert [e["op"] for e in app.edicoes_texturas(proj)] == ["textura", "trocar"]
        assert app.desfazer_textura(proj)["op"] == "trocar" and _tex(proj)[n0] == a        # só a última
        assert app.desfazer_textura(proj)["op"] == "textura" and _tex(proj) == original    # volta à sugestão
        assert app.desfazer_textura(proj) is None                                          # nada mais a desfazer
        assert open(base, "rb").read() == base_antes                                       # a base nunca foi reescrita
        assert not os.path.exists(os.path.join(proj, "etapa2_texturas", "edicoes_texturas.json"))


def test_edicao_invalida_nao_grava_nada_e_edicao_a_mao_vira_edicao():
    with tempfile.TemporaryDirectory() as d:
        app, proj, pm = _prepara(d)
        n0 = pm.regions[0].name
        app.editar_textura(proj, pm, "0", "ondas/3")
        for ruim in (("0", "ondas/3(foo=1)"), ("zzz", "ondas/3")):
            try:
                app.editar_textura(proj, pm, *ruim)
            except ValueError:
                continue
            raise AssertionError(ruim)
        assert len(app.edicoes_texturas(proj)) == 1
        # alguém edita o texturas.json à mão: na próxima operação isso entra na lista e pode ser desfeito
        path = os.path.join(proj, "etapa2_texturas", "texturas.json")
        data = json.load(open(path, encoding="utf-8"))
        data["regioes"][n0] = "xadrez/7"
        json.dump(data, open(path, "w", encoding="utf-8"))
        assert [e["op"] for e in app.edicoes_texturas(proj)] == ["textura", "manual"]
        assert app.desfazer_textura(proj)["op"] == "manual" and _tex(proj)[n0] == "ondas/3"


def test_fundo_entra_na_lista_e_desfazer_restaura_a_configuracao():
    with tempfile.TemporaryDirectory() as d:
        app, proj, pm = _prepara(d)
        app.editar_textura(proj, pm, "1", "ondas/3")                 # cria a base
        e2 = app.etapa2()
        e2.set_background(pm, os.path.join(proj, "etapa2_texturas"), [pm.regions[3].name])
        assert _tex(proj)[pm.regions[3].name] == "lisa/0" and app.config.etapa2.background_regions == [pm.regions[3].name]
        app2 = app.etapa2()
        item = app2.desfazer_textura(os.path.join(proj, "etapa2_texturas"))
        assert item["op"] == "fundo" and app2.config.background_regions is None
        assert _tex(proj)[pm.regions[3].name] != "lisa/0"


def test_mapa_novo_comeca_lista_nova():
    with tempfile.TemporaryDirectory() as d:
        app, proj, pm = _prepara(d)
        app.editar_textura(proj, pm, "0", "ondas/3")
        pm2 = app.fundir_regioes(proj, pm, [1, 2])                   # mudou o mapa: as texturas antigas não valem
        app.etapa2().prepare_textures(pm2, os.path.join(proj, "etapa2_texturas"))
        assert app.edicoes_texturas(proj) == []
        assert os.path.isfile(os.path.join(proj, "etapa2_texturas", "edicoes_texturas.json.antigo"))
