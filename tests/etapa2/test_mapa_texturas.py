"""Testes da etapa 2 (mapa de texturas, edição e relevo)."""
import json
import os
import sys
import tempfile

import numpy as np

from img_to_stl.etapa2_texturas.mapa_fisico import para_fisico  # noqa: E402
from helpers import ROOT, _demo, _fast_cfg  # noqa: F401
from img_to_stl import (Etapa1Config, Etapa2Config, ImageReader, ImageToStl, PipelineConfig,  # noqa: F401,E402
                        PlanarMap, TextureLibrary, TextureTransform, TransformedTexture)
from img_to_stl.etapa2_texturas.relevo import HeightField  # noqa: F401,E402
from img_to_stl.etapa2_texturas.stl import HeightfieldMesher  # noqa: F401,E402


def test_especificacao_de_textura():
    from img_to_stl.etapa2_texturas.especificacao import format_spec, parse_spec
    a = parse_spec("ondas/3(1.5, 2, 30)", 0.6)
    assert a.texture_id == 3 and a.transform.scale == 1.5 and a.transform.stretch == 2 \
        and a.transform.stretch_angle_deg == 30 and a.amplitude_mm == 0.6
    b = parse_spec("escamas(escala=0.8, amp=0.9, desloc_x=2)", 0.6)
    assert b.texture_id == 4 and b.amplitude_mm == 0.9 and b.transform.offset_mm == (2.0, 0.0)
    assert parse_spec("lisa/0", 0.6).texture_id == 0 and parse_spec("5", 0.6).texture_id == 5
    assert parse_spec("Xs/2", 0.6).texture_id == 2 and parse_spec("X's", 0.6).texture_id == 2
    for bad in ("ondas/3(foo=1)", "inexistente", "ondas/3(a)", "3(1,2,3,4,5,6,7,8,9,10)"):
        try:
            parse_spec(bad, 0.6)
        except (ValueError, KeyError):
            pass
        else:
            raise AssertionError(f"deveria rejeitar: {bad}")
    for spec in ("ondas/3", "escamas/4(escala=1.5, alongar=2, angulo=30, amp=0.8)"):
        assert parse_spec(format_spec(parse_spec(spec, 0.6), 0.6), 0.6) == parse_spec(spec, 0.6)


def test_texturas_sugeridas_vizinhas_distintas():
    from img_to_stl.etapa2_texturas.atribuicao import TextureAssigner
    with tempfile.TemporaryDirectory() as d:
        pm = para_fisico(ImageReader(Etapa1Config()).read(_demo(d)), 100.0)    # mapa em mm: entrada da etapa 2
        cfg = Etapa2Config()
        adj = TextureAssigner.adjacency(pm)
        asg = TextureAssigner(cfg).assign(pm)
        for a, vizinhas in adj.items():
            for b in vizinhas:
                assert asg[a].texture_id != asg[b].texture_id
        ids = [a.texture_id for a in asg.values()]
        assert len(set(ids)) == min(len(ids), len(cfg.default_textures))
        # escolha manual pode repetir entre vizinhas, sem alteração
        from img_to_stl.etapa2_texturas.atribuicao import TextureAssignment
        a, b = next((a, b) for a, v in adj.items() for b in v)
        asg = TextureAssigner(cfg).assign(pm, {a: TextureAssignment(3), b: TextureAssignment(3)})
        assert asg[a].texture_id == asg[b].texture_id == 3


def test_so_o_fundo_e_lisa():
    """Regra: só o fundo (maior região que toca a moldura, com >= fundo_min_pct % da área) é lisa; sem fundo, ninguém é."""
    from img_to_stl.etapa2_texturas.atribuicao import TextureAssigner, TextureAssignment
    from img_to_stl.etapa2_texturas.mapa_texturas import classificar, contexto, detectar_fundo
    with tempfile.TemporaryDirectory() as d:
        pm = para_fisico(ImageReader(Etapa1Config()).read(_demo(d)), 100.0)    # mapa em mm: entrada da etapa 2
        cfg = Etapa2Config()
        total = sum(r.area_mm2 for r in pm.regions)
        outer = max((r for r in pm.regions if r.touches_frame), key=lambda r: r.area_mm2)
        pct = 100 * outer.area_mm2 / total
        # sem fundo (a maior região da moldura não atinge o limite): ninguém é lisa; a lisa volta ao pool comum
        cfg.fundo_min_pct = pct + 1
        assert detectar_fundo(pm, cfg)[0] is None
        assert all(a.texture_id != 0 for a in TextureAssigner(cfg).assign(pm).values())
        # com fundo: só ele é lisa, e o motivo diz por quê
        cfg.fundo_min_pct = pct - 1
        asg = TextureAssigner(cfg).assign(pm)
        assert [i for i, a in asg.items() if a.texture_id == 0] == [outer.id]
        classe, motivo = classificar(outer, contexto(pm, cfg))
        assert classe == "lisa" and "moldura" in motivo
        assert all(classificar(r, contexto(pm, cfg))[0] == "auto" for r in pm.regions if r.id != outer.id)
        # 'nenhuma' desliga; nome/número escolhe; nomes antigos (externa/maior) valem como 'auto'
        cfg.smooth_region = "nenhuma"
        assert all(a.texture_id != 0 for a in TextureAssigner(cfg).assign(pm).values())
        cfg.smooth_region = pm.regions[3].name                       # por nome
        assert [i for i, a in TextureAssigner(cfg).assign(pm).items() if a.texture_id == 0] == [3]
        cfg.smooth_region = "externa"
        assert [i for i, a in TextureAssigner(cfg).assign(pm).items() if a.texture_id == 0] == [outer.id]
        manual = {2: TextureAssignment(0)}                           # lisa à mão: vale, e o fundo continua lisa (a regra é do fundo)
        assert 2 in [i for i, a in TextureAssigner(cfg).assign(pm, manual).items() if a.texture_id == 0]
        cfg.smooth_region = "auto"
        pm.regions[0].ignored = True                                 # fundo escolhido: lisa sempre
        assert 0 in [i for i, a in TextureAssigner(cfg).assign(pm).items() if a.texture_id == 0]


def test_ressalto_desligado_nao_muda_nada():
    from img_to_stl.etapa2_texturas.atribuicao import TextureAssigner
    from img_to_stl.etapa2_texturas.mapa_texturas import RESSALTO_ATIVO, aplicar_ressalto, contexto
    with tempfile.TemporaryDirectory() as d:
        pm = para_fisico(ImageReader(Etapa1Config()).read(_demo(d)), 100.0)
        cfg = Etapa2Config()
        ass = TextureAssigner(cfg)
        asg = ass.assign(pm)
        assert RESSALTO_ATIVO is False
        assert aplicar_ressalto(asg, pm, contexto(pm, cfg), ass.classes) is asg      # identidade, mesmo objeto
        assert {c for c, _ in ass.classes.values()} <= {"lisa", "auto", "manual"}   # nunca "ressalto" enquanto desligado


def test_alocador_nunca_repete_vizinhas_com_poucas_texturas():
    """Mapa plano: com 4 texturas as vizinhas não repetem; com menos, o alocador avisa."""
    from img_to_stl.etapa2_texturas.atribuicao import TextureAssigner
    with tempfile.TemporaryDirectory() as d:
        pm = para_fisico(ImageReader(Etapa1Config()).read(_demo(d)), 100.0)
        cfg = Etapa2Config(default_textures=[1, 2, 3, 4])
        ass = TextureAssigner(cfg)
        asg = ass.assign(pm)
        for a, vs in pm.adjacency().items():
            assert all(asg[a].texture_id != asg[b].texture_id for b in vs if asg[a].texture_id != 0)
        cfg.default_textures = [1, 2]
        ass = TextureAssigner(cfg)
        ass.assign(pm)
        assert any("bastam 4" in w for w in ass.warnings)


def test_fundo_na_etapa2_e_catalogo_de_texturas(tmp_path=None):
    from img_to_stl.etapa2_texturas.pipeline import Etapa2, apply_background
    with tempfile.TemporaryDirectory() as d:
        pm = para_fisico(ImageReader(Etapa1Config()).read(_demo(d)), 100.0)    # mapa em mm: entrada da etapa 2
        cfg = Etapa2Config(resolution_mm=0.5)
        e2, out_dir = Etapa2(cfg), os.path.join(d, "e2")
        assert not any(r.ignored for r in pm.regions)
        fundo = e2.set_background(pm, out_dir, [pm.regions[3].name])       # por nome
        assert fundo == [3] and pm.regions[3].ignored and cfg.background_regions == [pm.regions[3].name]
        assert Etapa2Config.from_json(os.path.join(out_dir, "parametros.json")).background_regions == cfg.background_regions
        path, asg = e2.prepare_textures(pm, out_dir)
        assert asg[3].texture_id == 0                                      # fundo = lisa
        assert e2.set_background(pm, out_dir, ["5"]) == [5] and json.load(open(path))["regioes"][pm.regions[5].name] == "lisa/0"
        assert e2.set_background(pm, out_dir, []) == [] and e2.set_background(pm, out_dir, None) == []   # nenhuma / reconhecido (nada)
        try:
            e2.set_background(pm, out_dir, ["zzz"])
        except ValueError:
            pass
        else:
            raise AssertionError("região inexistente deveria falhar")
        # base silhueta deixa o fundo de fora
        cfg.base_mode = "silhueta"
        e2.set_background(pm, out_dir, ["0"])
        from img_to_stl.etapa2_texturas.relevo import ReliefBuilder
        assert 0 not in ReliefBuilder(pm, cfg, asg)._base_region_ids()
    # arquivo de catálogo de texturas
    txt = TextureLibrary.catalog_text()
    assert "zigue-zague" in txt and "pitch=2.5" in txt and "lisa" in txt
    here = os.path.join(ROOT, "texturas_disponiveis.txt")
    assert os.path.isfile(here) and open(here, encoding="utf-8").read() == txt   # o arquivo da pasta principal está em dia


def test_sem_fundo_a_lisa_e_textura_comum_do_pool():
    """A lisa é do fundo; sem fundo ela entra no fim do pool como textura comum (vizinhas nunca a repetem)."""
    from img_to_stl.etapa2_texturas.atribuicao import TextureAssigner
    from img_to_stl.etapa2_texturas.mapa_texturas import detectar_fundo
    with tempfile.TemporaryDirectory() as d:
        pm = para_fisico(ImageReader(Etapa1Config()).read(_demo(d)), 100.0)
        total = sum(r.area_mm2 for r in pm.regions)
        outer = max((r for r in pm.regions if r.touches_frame), key=lambda r: r.area_mm2)
        pct = 100 * outer.area_mm2 / total
        cfg = Etapa2Config()
        cfg.default_textures = [1, 2]                      # pool curto: força o uso da lisa quando ela é comum
        # com fundo: só o fundo é lisa (os outros nunca recebem 0)
        cfg.fundo_min_pct = pct - 1
        assert [i for i, a in TextureAssigner(cfg).assign(pm).items() if a.texture_id == 0] == [outer.id]
        # sem fundo: a lisa participa do pool, é usada, e vizinhas nunca repetem textura
        cfg.fundo_min_pct = pct + 1
        assert detectar_fundo(pm, cfg)[0] is None
        asg = TextureAssigner(cfg)
        out = asg.assign(pm)
        assert any(a.texture_id == 0 for a in out.values())
        assert not asg.neighbour_conflicts(pm, out)
        # 'nenhuma' continua desligando a lisa automática
        cfg.smooth_region = "nenhuma"
        assert all(a.texture_id != 0 for a in TextureAssigner(cfg).assign(pm).values())
