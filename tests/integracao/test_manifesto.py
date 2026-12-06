"""projeto.json: o estado de cada etapa é calculado comparando impressões digitais."""
import json
import os
import tempfile

from helpers import _demo, _fast_cfg
from img_to_stl import ImageToStl


def test_manifesto_estados_e_desatualizacao():
    with tempfile.TemporaryDirectory() as d:
        app = ImageToStl(_fast_cfg(0.5, d))
        proj = app.project_dir("demo")
        assert app.estados(proj) == {"etapa1": "ausente", "etapa2": "ausente", "etapa3": "ausente"}
        app.run(_demo(d), proj)
        assert app.estados(proj) == {"etapa1": "ok", "etapa2": "ok", "etapa3": "ok"}
        reg = json.load(open(os.path.join(proj, "projeto.json"), encoding="utf-8"))
        assert reg["versao"] == 1 and set(reg["etapas"]) == {"etapa1", "etapa2", "etapa3"} and reg["etapas"]["etapa1"]["semente"] == 0

        # editar o texturas.json: o STL já não o reflete -> só a etapa 2 fica desatualizada
        tj = os.path.join(proj, "etapa2_texturas", "texturas.json")
        data = json.load(open(tj, encoding="utf-8"))
        data["_nota"] = "mudou"
        json.dump(data, open(tj, "w", encoding="utf-8"))
        assert app.estados(proj) == {"etapa1": "ok", "etapa2": "desatualizada", "etapa3": "desatualizada"}

        # regerar a etapa 2 devolve o estado ok; como o relevo sai byte a byte igual (a nota não muda nada),
        # o STL da etapa 3 continua valendo — o estado depende do CONTEÚDO da entrada, não de quando ela foi escrita
        app.run_etapa2(proj)
        assert app.estados(proj) == {"etapa1": "ok", "etapa2": "ok", "etapa3": "ok"}

        # mudar o resultado da etapa 1 invalida a etapa 2 (a 1 continua valendo: a imagem é a mesma)
        rj = os.path.join(proj, "etapa1_reconhecimento", "resultado.json")
        open(rj, "a", encoding="utf-8").write(" ")
        assert app.estados(proj) == {"etapa1": "ok", "etapa2": "desatualizada", "etapa3": "desatualizada"}


def test_edicoes_invalidam_a_etapa_2_e_desfazer_restaura():
    with tempfile.TemporaryDirectory() as d:
        app = ImageToStl(_fast_cfg(0.5, d))
        proj = app.project_dir("demo")
        pm = app.run(_demo(d), proj) and app.load_etapa1(proj)
        assert app.estados(proj) == {"etapa1": "ok", "etapa2": "ok", "etapa3": "ok"}
        app.fundir_regioes(proj, pm, [1, 2])                           # a edição entra na lista; a etapa 1 segue valendo
        assert app.estados(proj) == {"etapa1": "ok", "etapa2": "desatualizada", "etapa3": "desatualizada"}
        app.desfazer_edicao(proj)                                      # sem edições o estado volta ao de antes
        assert app.estados(proj) == {"etapa1": "ok", "etapa2": "ok", "etapa3": "ok"}
