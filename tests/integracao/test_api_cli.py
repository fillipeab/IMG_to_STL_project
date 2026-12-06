"""Uso por outros programas: API Python e comandos de terminal com --json, códigos de saída estáveis e relatórios."""
import json
import os
import subprocess
import sys
import tempfile

import pytest

from helpers import ROOT, _demo
from img_to_stl.api import ErroNaoEncontrado, ErroProcessamento, ErroUso, Programa, aplicar_ajustes, listar_parametros
from img_to_stl.comandos import main as cmd
from img_to_stl import PipelineConfig


def _p(d, **kw):
    return Programa(repositorio=os.path.join(d, "rep"), saidas=os.path.join(d, "stl"),
                    ajustes={"etapa2.resolution_mm": 0.5, "etapa1.work_max_px": 300, **kw})


def test_api_fluxo_completo_tudo_serializavel():
    with tempfile.TemporaryDirectory() as d:
        p = _p(d)
        r1 = p.reconhecer(_demo(d, "mapa.png"))
        assert r1["ok"] and r1["projeto"] == "mapa" and r1["estados"]["etapa1"] == "ok" and r1["n_regioes"] == 7
        f = p.fundir("mapa", "menores=1.5")
        assert f["fusoes"][0]["regioes_depois"] < f["fusoes"][0]["regioes_antes"]
        t = p.textura("mapa", "1=ondas/3(1.5)")
        assert t["editadas"][0]["textura"] == "ondas/3(1.5)"
        m = p.modelar("mapa")
        assert m["escala"]["largura_mm"] == 100.0 and m["estimativa"]["triangulos"] > 0 and "lisa" not in m["classes"].values()
        fin = p.finalizar("mapa", ajustes={"etapa3.ampliar_fator": 1.5})
        assert os.path.isfile(fin["stl"]) and abs(fin["analise"]["largura_mm"] - 1.5 * 101) < 0.1
        assert p.status("mapa")["estados"] == {"etapa1": "ok", "etapa2": "ok", "etapa3": "ok"}
        assert [x["projeto"] for x in p.projetos()["projetos"]] == ["mapa"]
        for r in (r1, f, t, m, fin, p.ver("mapa"), p.regioes("mapa"), p.relatorio("mapa"), p.edicoes("mapa"), p.estimar("mapa"),
                  p.texturas_disponiveis(), p.parametros()):
            json.dumps(r)                                              # tudo é JSON puro
        # desfazer: a mais recente das duas listas (a textura veio depois da fusão)
        assert p.desfazer("mapa")["alvo"] == "textura" and p.desfazer("mapa")["alvo"] == "mapa"
        assert p.desfazer("mapa")["desfeito"] is None


def test_api_tudo_e_ajustes_pelo_projeto():
    with tempfile.TemporaryDirectory() as d:
        p = _p(d)
        r = p.tudo(_demo(d, "x.png"), ajustes={"etapa2.width_mm": 60})
        assert os.path.isfile(r["stl"]) and r["passos"]["modelar"]["escala"]["largura_mm"] == 60
        # o projeto lembra a largura que usou; refazer sem ajuste mantém 60
        assert p.modelar("x")["escala"]["largura_mm"] == 60
        # um ajuste novo vence o que o projeto lembrava
        assert p.modelar("x", ajustes={"etapa2.width_mm": 90})["escala"]["largura_mm"] == 90


def test_api_erros_tem_codigo():
    with tempfile.TemporaryDirectory() as d:
        p = _p(d)
        with pytest.raises(ErroNaoEncontrado) as e:
            p.modelar("nada")
        assert e.value.codigo == 3
        p.reconhecer(_demo(d, "x.png"))
        with pytest.raises(ErroNaoEncontrado):                         # etapa 2 antes da hora
            p.finalizar("x")
        with pytest.raises(ErroProcessamento) as e:
            p.fundir("x", "90,91")
        assert e.value.codigo == 4
        with pytest.raises(ErroProcessamento):
            p.textura("x", "1=ondas/3(foo=1)")
        with pytest.raises(ErroUso) as e:
            p.modelar("x", ajustes={"etapa2.nao_existe": 1})
        assert e.value.codigo == 2
        with pytest.raises(ErroUso):
            Programa(ajustes=["semigual"])
        with pytest.raises(ErroUso):
            p.modelar("x", ajustes={"etapa2.scale_mode": "fator"})     # fator sem scale_value
        with pytest.raises(ErroUso):
            p.relatorio("x", 7)


def test_ajustes_por_caminho_e_lista_de_parametros():
    cfg = PipelineConfig()
    aplicar_ajustes(cfg, ["etapa2.width_mm=150", "etapa1.ignore_color=[255,255,255]", "etapa3.espelhar_x=true", "stl_dir=out"])
    assert cfg.etapa2.width_mm == 150 and cfg.etapa1.ignore_color == [255, 255, 255] and cfg.etapa3.espelhar_x and cfg.stl_dir == "out"
    params = listar_parametros()
    assert {"etapa1.max_regions", "etapa2.scale_mode", "etapa3.ampliar_fator"} <= set(params) and params["etapa2.width_mm"]["ajuda"]


def test_relatorio_da_etapa_1_diz_quem_faz_fronteira_com_quem():
    with tempfile.TemporaryDirectory() as d:
        p = _p(d)
        p.reconhecer(_demo(d, "x.png"))
        rel = p.relatorio("x", 1)["etapa1"]
        nomes = {r["nome"] for r in rel["regioes"]}
        for r in rel["regioes"]:
            for v in r["vizinhas"]:                                    # simétrico, e só entre regiões que existem
                assert v["regiao"] in nomes
                assert r["nome"] in [w["regiao"] for w in next(x for x in rel["regioes"] if x["nome"] == v["regiao"])["vizinhas"]]
        assert any(r["vizinhas"] for r in rel["regioes"]) and rel["fronteiras"] and sum(r["area_pct"] for r in rel["regioes"]) > 99
        txt = p.relatorio_texto("x", 1)
        assert "faz fronteira com" in txt
        p.modelar("x")
        assert "etapa2" in p.relatorio("x") and "classe" in p.relatorio("x")["etapa2"]["regioes"][0]
        with pytest.raises(ErroNaoEncontrado):
            p.relatorio("x", 3)                                        # pedida e ainda inexistente


def _roda(d, *args):
    saida, erro = [], []
    code = cmd(list(args) + ["-o", os.path.join(d, "rep"), "--saidas", os.path.join(d, "stl")], out=saida.append, err=erro.append)
    return code, saida, erro


def test_cli_json_um_documento_e_codigos_de_saida():
    with tempfile.TemporaryDirectory() as d:
        img = _demo(d, "c.png")
        code, out, err = _roda(d, "reconhecer", img, "--json", "-s", "etapa1.work_max_px=300")
        assert code == 0 and len(out) == 1 and json.loads(out[0])["ok"] is True
        assert any("[etapa 1]" in m for m in err)                      # o andamento vai para o stderr, nunca para o JSON
        code, out, _ = _roda(d, "2", "c", "--json", "--resolucao", "0.5", "--largura", "70")
        assert code == 0 and json.loads(out[0])["escala"]["largura_mm"] == 70
        code, out, _ = _roda(d, "3", "c", "--json", "--ampliar", "2", "-q")
        r = json.loads(out[0])
        assert code == 0 and r["stl"].endswith("c.stl") and abs(r["analise"]["largura_mm"] - 2 * 71) < 0.1
        code, out, _ = _roda(d, "status", "c", "--json")
        assert code == 0 and json.loads(out[0])["estados"] == {"etapa1": "ok", "etapa2": "ok", "etapa3": "ok"}
        # erros: JSON com o mesmo código do processo
        for args, esperado in ((("modelar", "nada"), 3), (("fundir", "c", "90,91"), 4), (("modelar", "c", "-s", "etapa9.x=1"), 2)):
            code, out, _ = _roda(d, *args, "--json")
            r = json.loads(out[0])
            assert code == esperado and r["ok"] is False and r["codigo"] == esperado and r["erro"]
        assert _roda(d, "modelar")[0] == 2                               # faltou o projeto: uso inválido


def test_cli_texto_para_pessoas():
    with tempfile.TemporaryDirectory() as d:
        img = _demo(d, "t.png")
        assert _roda(d, "tudo", img, "-q", "--resolucao", "0.5", "-s", "etapa1.work_max_px=300")[0] == 0
        code, out, _ = _roda(d, "relatorio", "t", "1")
        assert code == 0 and "FRONTEIRA" in "\n".join(out).upper()
        code, out, _ = _roda(d, "textura", "t", "1=ondas/3")
        assert code == 0 and "✓" in out[0]
        code, out, _ = _roda(d, "edicoes", "t")
        assert "texturas 1. textura" in "\n".join(out)
        code, out, err = _roda(d, "fundir", "t", "90,91")
        assert code == 4 and err and err[0].startswith("Erro:")
        assert _roda(d, "projetos")[0] == 0 and _roda(d, "parametros")[0] == 0 and _roda(d, "texturas")[0] == 0


def test_cli_como_processo_stdout_so_json():
    """Como outro programa o chamaria: subprocesso, stdout = um JSON, código de saída = o do erro."""
    with tempfile.TemporaryDirectory() as d:
        img = _demo(d, "p.png")
        env = {**os.environ, "PYTHONPATH": ROOT}
        base = [sys.executable, "-m", "img_to_stl"]
        flags = ["-o", os.path.join(d, "rep"), "--saidas", os.path.join(d, "stl"), "--json"]
        r = subprocess.run(base + ["tudo", img, "--resolucao", "0.6", "-s", "etapa1.work_max_px=300"] + flags,
                           capture_output=True, text=True, env=env, cwd=d)
        assert r.returncode == 0, r.stderr
        doc = json.loads(r.stdout)                                      # parse direto: nada além do JSON no stdout
        assert doc["ok"] and os.path.isfile(doc["stl"]) and "[etapa 3]" in r.stderr
        r = subprocess.run(base + ["finalizar", "inexistente"] + flags, capture_output=True, text=True, env=env, cwd=d)
        assert r.returncode == 3 and json.loads(r.stdout)["codigo"] == 3
