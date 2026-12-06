"""Testes da etapa 2 (mapa de texturas, edição e relevo)."""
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


def test_fundir_regioes():
    with tempfile.TemporaryDirectory() as d:
        cfg = _fast_cfg(d=d)
        app = ImageToStl(cfg)
        proj = app.project_dir("demo")
        pm = app.run_etapa1(_demo(d), proj)
        n, area = len(pm.regions), pm.regions[1].area_px + pm.regions[2].area_px
        new = app.fundir_regioes(proj, pm, [1, 2])
        assert len(new.regions) == n - 1 and abs(max(r.area_px for r in new.regions) - max(area, pm.regions[0].area_px)) < 1e-6
        assert new.labels.max() == n - 2
        # a fusão fica numa LISTA de edições; o resultado da etapa 1 em disco não é reescrito
        assert [e["arg"] for e in app.edicoes(proj)] == [[1, 2]]
        assert app.load_base(proj).summary() == pm.summary()
        assert app.load_etapa1(proj).summary() == new.summary()       # base + edições reaplicadas
        assert app.run_etapa1(_demo(d), proj).summary() == new.summary()   # refazer a etapa 1 repete a fusão
        for bad in ([1], [1, 1], [1, 99]):
            try:
                app.fundir_regioes(proj, new, bad)
            except ValueError:
                continue
            raise AssertionError(bad)
        assert len(app.edicoes(proj)) == 1                              # fusão inválida não entra na lista
        from img_to_stl.etapa1_reconhecimento.criterios import parse_fusion
        assert parse_fusion("1, 2 " + new.regions[3].name, new) == [1, 2, 3]
        # desfazer: tira a última edição e o mapa volta ao original
        assert app.desfazer_edicao(proj)["arg"] == [1, 2]
        assert app.edicoes(proj) == [] and app.load_etapa1(proj).summary() == pm.summary()
        assert app.desfazer_edicao(proj) is None
        assert not os.path.exists(os.path.join(proj, "edicoes.json"))   # sem edições, o arquivo some


def test_edicoes_de_outro_resultado_nao_sao_reaplicadas():
    with tempfile.TemporaryDirectory() as d:
        app = ImageToStl(_fast_cfg(d=d))
        proj = app.project_dir("demo")
        img = _demo(d)
        pm = app.run_etapa1(img, proj)
        app.fundir_regioes(proj, pm, [1, 2])
        app.config.etapa1.max_regions = 4                              # refaz a etapa 1: outro resultado
        pm2 = app.run_etapa1(img, proj)
        assert any("outro resultado" in w for w in app.avisos_edicoes)
        assert len(pm2.regions) == len(app.load_base(proj).regions) == 4   # [1, 2] NÃO foi aplicado ao mapa novo
        app.fundir_regioes(proj, pm2, [0, 1])                          # nova edição recomeça a lista...
        assert os.path.isfile(os.path.join(proj, "edicoes.json.antigo"))   # ...e a antiga fica guardada
        assert [e["arg"] for e in app.edicoes(proj)] == [[0, 1]]


def test_fusao_por_criterio():
    from img_to_stl.etapa1_reconhecimento.criterios import parse_fusion, resolve_fusion
    with tempfile.TemporaryDirectory() as d:
        pm = ImageReader(Etapa1Config()).read(_demo(d))
        assert parse_fusion("menores 1.5") == "menores=1.5" and parse_fusion("cor verde lilas") == "cor=verde,lilas"
        assert parse_fusion("familia") == "familia" and parse_fusion("3,7") == [3, 7]
        total = sum(r.area_px for r in pm.regions)
        small = [r.id for r in pm.regions if 100 * r.area_px / total < 1.5]      # "menores=1.5": % da área da imagem
        groups = resolve_fusion(pm, "menores=1.5")
        assert small and all(set(small) <= set(g) or not set(small) & set(g) for g in groups)
        assert sum(len(g) - 1 for g in groups) == len(small)        # cada pequena some numa vizinha
        assert len(ImageReader(Etapa1Config()).apply_fusion(pm, "menores=1.5").regions) == len(pm.regions) - len(small)
        # cor: usa o nome da cor das regiões
        a, b = pm.regions[0], pm.regions[1]
        assert resolve_fusion(pm, f"cor={a.color_name.split()[0]}+{b.color_name.split()[0]}")[0][:2] == [0, 1]
        for bad in ("familia=zzz", "cor=azulbebe", "menores=0.001", "xyz"):
            try:
                resolve_fusion(pm, bad)
            except ValueError:
                continue
            raise AssertionError(bad)
        # parecidas=ΔE e o diálogo que deixa mudar o limite
        from img_to_stl.interativo import confirm_fusion
        assert parse_fusion("semelhantes 8") == "parecidas=8"
        assert resolve_fusion(pm, "parecidas=60")[0] == [0, 2]            # laranja e amarelo: ΔE ~35
        ans, log = iter(["l", "abc", "l", "60", "", ]), []
        final = confirm_fusion(pm, "parecidas=5", lambda m: next(ans), log.append)
        assert final == "parecidas=60" and any("Vai fundir 1 região" in m for m in log)
        assert any("não é um número" in m for m in log)
        assert confirm_fusion(pm, "parecidas=60", lambda m: "c", log.append) is None
        # fusões em sequência (como na lista de edições): o critério e depois números
        rd = ImageReader(Etapa1Config())
        n = len(rd.apply_fusion(rd.apply_fusion(pm, "menores=1.5"), [0, 1]).regions)
        assert n == len(pm.regions) - len(small) - 1


def test_editar_texturas_json_e_regerar():
    from img_to_stl.cli_projeto import main as projeto_main
    from img_to_stl.cli import main as cli_main
    with tempfile.TemporaryDirectory() as d:
        repo, saidas = os.path.join(d, "repositorio"), os.path.join(d, "saidas")
        assert cli_main([_demo(d, "e.png"), "--auto", "-o", repo, "--saidas", saidas, "--resolution", "0.5", "--no-negatives"]) == 0
        stl = os.path.join(saidas, "e.stl")
        antes = open(stl, "rb").read()
        tj = os.path.join(repo, "e", "etapa2_texturas", "texturas.json")
        data = json.load(open(tj, encoding="utf-8"))
        nome = list(data["regioes"])[1]
        data["regioes"][nome] = "tijolos/11(escala=1.5)"
        json.dump(data, open(tj, "w", encoding="utf-8"), ensure_ascii=False)
        log = []
        assert projeto_main(["projeto", "e", "gerar", "-o", repo, "--saidas", saidas, "--resolution", "0.5"], out=log.append) == 0
        assert open(stl, "rb").read() != antes                              # regerou com a textura nova
        data["regioes"][nome] = "tijolos/11(escalaa=1.5)"                   # erro de digitação: mensagem clara, STL intacto
        json.dump(data, open(tj, "w", encoding="utf-8"), ensure_ascii=False)
        depois = open(stl, "rb").read()
        assert projeto_main(["projeto", "e", "gerar", "-o", repo, "--saidas", saidas], out=log.append) == 2
        assert "escalaa" in log[-1] and open(stl, "rb").read() == depois
