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


def test_cli_por_objeto_e_interface_auxiliar():
    from img_to_stl.cli import main as cli_main
    from img_to_stl.cli_projeto import main as projeto_main
    from img_to_stl.cli_auxiliar import main_menu as menu_aux
    with tempfile.TemporaryDirectory() as d:
        repo, saidas = os.path.join(d, "repositorio"), os.path.join(d, "saidas")
        img = _demo(d, "obj.png")
        assert cli_main([img, "--etapa", "1", "--auto", "-o", repo, "--saidas", saidas, "--no-negatives"]) == 0
        log = []
        run = lambda *a: projeto_main(["projeto", "obj", *a, "-o", repo, "--saidas", saidas, "--resolution", "0.5"], out=log.append)
        assert projeto_main(["projetos", "-o", repo], out=log.append) == 0 and "obj" in log[-1]
        assert run("regioes") == 0 and "00_" in log[-1] or "06_" in "\n".join(log)
        assert run("fundir", "menores=1.5", "cor=laranja+rosa") == 0 and any("✓" in m for m in log)
        assert run("fundir", "9,10") == 2 and "inexistente" in log[-1]       # erro claro, sem quebrar
        assert run("textura", "1=ondas/3(1.5)") == 0
        assert run("gerar") == 0 and os.path.isfile(os.path.join(saidas, "obj.stl"))
        assert projeto_main(["projeto", "nada", "ver", "-o", repo], out=log.append) == 2
        # interface auxiliar: parâmetros em abas
        cfg = _fast_cfg(0.5, d)
        cfg.base_dir, cfg.stl_dir = repo, saidas
        app = ImageToStl(cfg)
        respostas = iter(["2", "1", "2",                  # operar em existente > #1 > etapa 2
                          "a", "1", "3", "1.5", "", "",   # ajustar > grupo 1 > base_thickness_mm = 1.5 > voltar > pronto
                          "f", "n", "",                   # fundo: escolher > nenhuma
                          "", "", "0"])                   # texturas, gerar, sair
        log = []
        menu_aux(app, ask=lambda m: next(respostas), out=log.append)
        assert cfg.etapa2.base_thickness_mm == 1.5 and "Grupos de parâmetros" in "\n".join(log)
        assert cfg.etapa2.background_regions == [] and "Fundo: nenhuma" in "\n".join(log)


def test_cli_automatico_menu_e_repositorio():
    from img_to_stl.cli import main
    from img_to_stl.interativo import edit_params, main_menu
    with tempfile.TemporaryDirectory() as d:
        repo, saidas = os.path.join(d, "repositorio"), os.path.join(d, "saidas")
        flags = ["-o", repo, "--saidas", saidas, "--resolution", "0.4"]
        img = _demo(d, "cli.png")
        assert main([img, "--auto", "--textura", "0=ondas/3(1.5)"] + flags) == 0
        tj = os.path.join(repo, "cli", "etapa2_texturas", "texturas.json")
        assert next(iter(json.load(open(tj, encoding="utf-8"))["regioes"].values())) == "ondas/3(1.5)"
        assert os.listdir(saidas) == ["cli.stl"]
        # só a etapa 2 em projeto existente (por nome), parâmetros recarregados do projeto
        os.remove(os.path.join(saidas, "cli.stl"))
        assert main(["--projeto", "cli", "--etapa", "2", "--auto", "-o", repo, "--saidas", saidas]) == 0
        assert os.path.isfile(os.path.join(saidas, "cli.stl"))

        # explicação ?<número> e comandos inválidos
        saida = []
        cfg = _fast_cfg(0.5, d)
        respostas = iter(["?3", "abc", "99", ""])
        edit_params(cfg.etapa1, ["max_regions", "min_region_area_pct", "color_tolerance"], {"color_tolerance": "Grau de semelhança"},
                    lambda m: next(respostas), saida.append)
        txt = "\n".join(saida)
        assert "Grau de semelhança" in txt and "padrão: 10" in txt and "não reconhecido" in txt

        # menu: 1) importar (com conflito de nome) e 2) operar em existente
        app = ImageToStl(cfg)
        cfg.base_dir, cfg.stl_dir = repo, saidas
        novo = _demo(d, "outra.png")
        respostas = iter([
            "1", novo,                              # importar nova imagem
            "1", "8", "",                           # etapa 1: parâmetro 1 (max_regions) = 8 > continuar
            "",                                     # seguir para a etapa 2
            "",                                     # parâmetros da etapa 2: continuar
            "",                                     # região de fundo: manter
            "1", "escamas/4", "",                   # região 1 > textura > aceitar
            "",                                     # gerar agora
            "1", novo, "n", "outra_v2",             # importa de novo: conflito -> novo nome
            "", "", "", "", "", "",                 # tudo com padrões
            "2", "2", "2",                          # operar em existente: lista, escolhe #2 (outra) -> etapa 2
            "", "", "", "",                         # parâmetros, fundo, texturas, gerar
            "3", "x", "l", "a", "", "",             # menu Texturas: comando inválido, lista, atualizar (pasta padrão), voltar
            "4", "0",                               # troca de interface e sai
        ])
        log = []
        main_menu(app, ask=lambda m: next(respostas), out=log.append)
        txt = "\n".join(log)
        assert "Importar nova imagem" in txt and "Operar em uma imagem já existente" in txt
        assert "Texturas disponíveis" in txt and "zigue-zague" in txt and "  0  lisa" in txt   # lista ao escolher a textura
        assert {"cli", "outra", "outra_v2"} <= set(app.list_projects())
        assert os.path.isfile(os.path.join(saidas, "outra.stl"))
        assert cfg.etapa1.max_regions == 8
        assert "Parâmetros principais" in txt and "Lista gravada em" in txt and "Comando não reconhecido: 'x'" in txt
        assert "Interface: auxiliar (versão 2)" in txt
