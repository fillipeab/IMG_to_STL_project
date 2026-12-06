"""Orquestra as três etapas e organiza o repositório e a pasta de STL.

repositorio/<nome>/                  um projeto por imagem
    identificacao.txt                identificação geral
    imagem_original.<ext>            cópia da imagem de entrada
    etapa1_reconhecimento/           parâmetros, resultados, previa.png, negativos/ ...
    etapa2_texturas/                 parametros.json, texturas.json (+ base e edições), relevo.npz, previa_relevo.png, relatorio
    etapa3_finalizacao/              parametros.json, analise.json, relatorio.txt
saidas/<nome>.stl                    só os STL prontos para imprimir (gravados SEMPRE pela etapa 3)
"""
from __future__ import annotations

import datetime
import time
import glob
import os
import shutil
from typing import Callable, Dict, List, Optional

from . import __version__
from .comum_a_todas.arquivos import ensure, image_stem, slug
from .comum_a_todas.edicoes import ListaEdicoes
from .comum_a_todas.manifesto import Manifesto
from .config import PipelineConfig
from .comum_a_todas.config_io import read_json
from .etapa1_reconhecimento import Etapa1, Etapa1Config, PlanarMap
from .etapa1_reconhecimento.config import converter_legado
from .etapa1_reconhecimento.leitor import ImageReader
from .etapa1_reconhecimento.saida import render_preview
from .etapa2_texturas import Etapa2, Etapa2Config
from .etapa2_texturas.mapa_fisico import para_fisico
from .etapa2_texturas.relevo import HeightField
from .etapa2_texturas.stl import Mesh
from .etapa3_finalizacao import Etapa3, Etapa3Config

PASTA_ETAPA1 = "etapa1_reconhecimento"
PASTA_ETAPA2 = "etapa2_texturas"
PASTA_ETAPA3 = "etapa3_finalizacao"


class ImageToStl:
    """Uso típico:

        app = ImageToStl(PipelineConfig(), log=print)
        pmap = app.run_etapa1("brasil.png")           # repositorio/brasil/etapa1_reconhecimento/...
        app.run_etapa2("repositorio/brasil")          # relevo (escala + texturas)
        app.run_etapa3("repositorio/brasil")          # análise, ajustes e saidas/brasil.stl
        app.run("brasil.png")                         # as três, em sequência
    """

    def __init__(self, config: Optional[PipelineConfig] = None, log: Optional[Callable[[str], None]] = None):
        self.config = config or PipelineConfig()
        self.log = log or (lambda msg: None)
        self.fundir_iniciais: List = []          # fusões pedidas na linha de comando (--fundir), aplicadas após a etapa 1
        self.avisos_edicoes: List[str] = []

    # ---- repositório ---- #
    def project_dir(self, name_or_image: str) -> str:
        """Pasta do projeto a partir do nome (ou do caminho da imagem)."""
        stem = image_stem(name_or_image) if os.path.splitext(name_or_image)[1] else name_or_image
        return os.path.join(self.config.base_dir, stem)

    def resolve_project(self, ref: str) -> str:
        """Aceita o nome do projeto ('brasil') ou o caminho da pasta."""
        if os.path.isdir(ref) and os.path.isdir(os.path.join(ref, PASTA_ETAPA1)):
            return ref
        cand = os.path.join(self.config.base_dir, ref)
        if os.path.isdir(cand):
            return cand
        raise FileNotFoundError(f"Projeto '{ref}' não encontrado em {self.config.base_dir}/ "
                                f"(existentes: {', '.join(self.list_projects()) or 'nenhum'})")

    def list_projects(self) -> List[str]:
        base = self.config.base_dir
        if not os.path.isdir(base):
            return []
        return sorted(n for n in os.listdir(base) if os.path.isdir(os.path.join(base, n)))

    def exists(self, name: str) -> bool:
        return os.path.isdir(os.path.join(self.config.base_dir, name))

    def unique_name(self, stem: str) -> str:
        base = slug(stem) if stem else "imagem"
        name, i = base, 2
        while self.exists(name):
            name, i = f"{base}_{i}", i + 1
        return name

    def _prefixo_stl(self, proj: str) -> str:
        return os.path.join(self.config.stl_dir, os.path.basename(os.path.normpath(proj)))

    def stl_novo(self, proj: str, rascunho: bool) -> str:
        """Caminho NOVO a cada exportação: <nome>_<AAAAMMDD-HHMMSS>_<largura>mm[_rascunho].stl. Nunca sobrescreve."""
        meta = HeightField.load(os.path.join(proj, PASTA_ETAPA2, "relevo.npz"))[1]
        f = self.config.etapa3.ampliar_fator                      # "ampliar tudo" vale para os dois lados
        dim = f"({meta['largura_mm'] * f:.0f}x{meta['altura_mm'] * f:.0f})mm"
        corpo = f"{self._prefixo_stl(proj)}_{time.strftime('%Y-%m-%d_%H-%M-%S')}_{dim}"
        suf = "_rascunho" if rascunho else ""
        caminho, i = corpo + suf + ".stl", 2
        while os.path.exists(caminho):                       # duas exportações no mesmo segundo
            caminho, i = f"{corpo}-{i}{suf}.stl", i + 1
        return caminho

    def stl_path(self, proj: str, rascunho: Optional[bool] = None) -> str:
        """Último STL exportado do projeto (o mais recente), ou o caminho legado se ainda não houver nenhum."""
        rascunho = self.config.etapa2.rascunho if rascunho is None else rascunho
        pref = self._prefixo_stl(proj)
        achados = [p for p in glob.glob(glob.escape(pref) + "_[0-9]*mm*.stl")
                   if p.endswith("_rascunho.stl") == bool(rascunho)]
        return max(achados, key=os.path.getmtime) if achados else pref + ("_rascunho" if rascunho else "") + ".stl"
    
    def status(self, proj: str) -> Dict[str, bool]:
        return {"etapa1": os.path.isfile(os.path.join(proj, PASTA_ETAPA1, "resultado.json")),
                "etapa2": os.path.isfile(os.path.join(proj, PASTA_ETAPA2, "relevo.npz")),
                "etapa3": os.path.isfile(os.path.join(proj, PASTA_ETAPA3, "analise.json")),
                "stl": os.path.isfile(self.stl_path(proj, False)) or os.path.isfile(self.stl_path(proj, True))}

    # ---- projeto.json: estado de cada etapa ---- #
    def manifesto(self, proj: str) -> Manifesto:
        return Manifesto(proj, {Etapa1.nome: Etapa1, Etapa2.nome: Etapa2, Etapa3.nome: Etapa3})

    def estados(self, proj: str) -> Dict[str, str]:
        """{'etapa1': 'ok'|'desatualizada'|'ausente', 'etapa2': ..., 'etapa3': ...}: se o resultado de cada etapa ainda vale."""
        m = self.manifesto(proj)
        return {n: m.estado(n, c.ARQUIVOS_PARAMETROS)
                for n, c in ((Etapa1.nome, Etapa1), (Etapa2.nome, Etapa2), (Etapa3.nome, Etapa3))}

    def _registrar(self, proj: str, etapa) -> None:
        m = self.manifesto(proj)
        extras = {"versao_programa": __version__}
        if etapa is Etapa1:
            extras["semente"] = self.config.etapa1.random_seed          # a mesma imagem + semente = o mesmo resultado
        m.registrar(etapa.nome, etapa.ARQUIVOS_PARAMETROS, extras)

    @staticmethod
    def original_image(proj: str) -> str:
        found = glob.glob(os.path.join(proj, "imagem_original.*"))
        if not found:
            raise FileNotFoundError(f"Sem imagem_original em {proj}")
        return found[0]

    def load_params(self, proj: str) -> None:
        """Volta os parâmetros ao que foi usado neste projeto (se gravados)."""
        p1 = os.path.join(proj, PASTA_ETAPA1, "parametros.json")
        p2 = os.path.join(proj, PASTA_ETAPA2, "parametros.json")
        p3 = os.path.join(proj, PASTA_ETAPA3, "parametros.json")
        legado_largura = None
        if os.path.isfile(p1):
            dados, legado_largura = converter_legado(read_json(p1))
            self.config.etapa1 = Etapa1Config.from_dict(dados)
        if os.path.isfile(p2):
            self.config.etapa2 = Etapa2Config.from_json(p2)
        if os.path.isfile(p3):
            self.config.etapa3 = Etapa3Config.from_json(p3)
        if legado_largura is not None and "width_mm" not in (read_json(p2) if os.path.isfile(p2) else {}):
            self.config.etapa2.width_mm = legado_largura          # projeto antigo: a largura morava na etapa 1

    # ---- etapa 1 ---- #
    def run_etapa1(self, image_path: str, proj: Optional[str] = None) -> PlanarMap:
        proj = proj or self.project_dir(image_path)
        ensure(proj)
        ext = os.path.splitext(image_path)[1] or ".png"
        dest = os.path.join(proj, "imagem_original" + ext)
        if not (os.path.exists(dest) and os.path.samefile(image_path, dest)):
            for old in glob.glob(os.path.join(proj, "imagem_original.*")):
                os.remove(old)
            shutil.copyfile(image_path, dest)
        base = Etapa1(self.config.etapa1, self.log).run(
            image_path, os.path.join(proj, PASTA_ETAPA1), negatives=self.config.negatives)
        self._write_identification(proj, image_path, base)
        self._registrar(proj, Etapa1)
        if self.fundir_iniciais:
            lista = ListaEdicoes(proj, base.assinatura())
            for entry in self.fundir_iniciais:
                arg = [int(i) for i in entry] if not isinstance(entry, str) else entry
                if not any(it["op"] == "fundir" and it["arg"] == arg for it in lista.itens):   # sem repetir
                    lista.adicionar("fundir", arg)
            self.fundir_iniciais = []
        return self.aplicar_edicoes(proj, base)

    # ---- edições (fusões) salvas como lista; o resultado da etapa 1 nunca é reescrito ---- #
    def aplicar_edicoes(self, proj: str, base: PlanarMap) -> PlanarMap:
        """Resultado da etapa 1 + as edições de `edicoes.json`, na ordem. Avisos ficam em `self.avisos_edicoes`."""
        lista = ListaEdicoes(proj, base.assinatura())
        reader = ImageReader(self.config.etapa1)
        self.avisos_edicoes: List[str] = []
        if lista.obsoleta:
            self.avisos_edicoes.append("edicoes.json é de outro resultado da etapa 1: não foi reaplicado")
        pmap = base
        for item in lista.itens:
            if item["op"] != "fundir":
                continue
            try:
                pmap = reader.apply_fusion(pmap, item["arg"])
            except ValueError as e:
                self.avisos_edicoes.append(f"fusão {item['arg']!r} ignorada: {e}")
        self.avisos_edicoes += reader.warnings
        for w in self.avisos_edicoes:
            self.log(f"[aviso] {w}")
        if lista.itens:
            render_preview(pmap, os.path.join(proj, PASTA_ETAPA2, "previa_mapa.png"))   # com as fusões feitas
        return pmap

    def load_base(self, proj: str) -> PlanarMap:
        """O resultado da etapa 1 como foi gerado (sem edições)."""
        return PlanarMap.load(os.path.join(proj, PASTA_ETAPA1))

    def fundir_regioes(self, proj: str, pmap: PlanarMap, entry) -> PlanarMap:
        """Funde regiões e guarda a fusão na lista de edições (o resultado da etapa 1 não é reescrito).
        `pmap`: o mapa de agora; `entry`: lista de números ([3, 7]) ou critério ("familia", "menores=0.5",
        "cor=verde"). Refazer a etapa 1 com o mesmo resultado reaplica as fusões."""
        reader = ImageReader(self.config.etapa1)
        new = reader.apply_fusion(pmap, entry)                  # ValueError se não houver o que fundir
        arg = [int(i) for i in entry] if not isinstance(entry, str) else entry
        ListaEdicoes(proj, self.load_base(proj).assinatura()).adicionar("fundir", arg)
        ensure(os.path.join(proj, PASTA_ETAPA2))
        render_preview(new, os.path.join(proj, PASTA_ETAPA2, "previa_mapa.png"))
        return new

    def desfazer_edicao(self, proj: str) -> Optional[dict]:
        """Tira a última edição. Retorna-a, ou None se não havia."""
        return ListaEdicoes(proj, self.load_base(proj).assinatura()).desfazer()

    def edicoes(self, proj: str) -> List[dict]:
        return ListaEdicoes(proj, self.load_base(proj).assinatura()).itens

    # ---- etapa 2 ---- #
    def load_etapa1(self, proj: str) -> PlanarMap:
        """O mapa de agora: resultado da etapa 1 + edições."""
        return self.aplicar_edicoes(proj, self.load_base(proj))

    def etapa2(self) -> Etapa2:
        return Etapa2(self.config.etapa2, self.log)

    def fundir_improduziveis(self, proj: str, pmap: PlanarMap) -> PlanarMap:
        """Funde (como edição desfazível) as regiões pequenas demais para a escala de agora; sem nenhuma, devolve `pmap`."""
        crit = self.etapa2().criterio_improduziveis(pmap)
        if crit is None:
            return pmap
        try:
            new = self.fundir_regioes(proj, pmap, crit)
        except ValueError:                                           # nada a fundir (sem vizinha, p.ex.)
            return pmap
        self.log(f"[etapa 2] improduzíveis fundidas ({crit}): {len(pmap.regions)} → {len(new.regions)} regiões "
                 f"(desfazer: projeto … desfazer)")
        return new

    def run_etapa2(self, proj: str, pmap: Optional[PlanarMap] = None, textures_file: Optional[str] = None,
                   texture_edits: Optional[List[str]] = None) -> HeightField:
        """Etapa 2 (escala, mapa de texturas, relevo). Grava `relevo.npz`; o STL é da etapa 3.
        `texture_edits`: linhas 'REGIAO=ESPEC' aplicadas ao mapa de texturas antes de povoar (entram na lista de edições)."""
        pmap = pmap or self.load_etapa1(proj)
        e2, out_dir = self.etapa2(), os.path.join(proj, PASTA_ETAPA2)
        if self.config.etapa2.unproducible_policy == "fundir":
            pmap = self.fundir_improduziveis(proj, pmap)
        for item in texture_edits or []:
            key, _, spec = item.partition("=")
            e2.editar_textura(pmap, out_dir, key.strip(), spec.strip())
        hf = e2.run(pmap, out_dir, textures_file)
        self._registrar(proj, Etapa2)
        return hf

    def run_etapa3(self, proj: str) -> Mesh:
        """Etapa 3: lê o relevo, analisa, aplica os ajustes (`etapa3`) e grava o STL em `saidas/`."""
        e3 = Etapa3(self.config.etapa3, self.log)
        relevo = os.path.join(proj, PASTA_ETAPA2, "relevo.npz")
        rascunho = self._relevo_rascunho(relevo)
        mesh, self.relatorio_etapa3 = e3.run(relevo, os.path.join(proj, PASTA_ETAPA3), self.stl_novo(proj, rascunho))
        self._registrar(proj, Etapa3)
        return mesh

    @staticmethod
    def _relevo_rascunho(relevo: str) -> bool:
        if not os.path.isfile(relevo):
            raise FileNotFoundError(f"sem {relevo}: rode antes a etapa 2")
        return bool(HeightField.load(relevo)[1].get("rascunho"))

    # ---- 2.1: edições do mapa de texturas ---- #
    def editar_textura(self, proj: str, pmap: PlanarMap, chave: str, spec: str) -> dict:
        return self.etapa2().editar_textura(pmap, os.path.join(proj, PASTA_ETAPA2), chave, spec)

    def trocar_texturas(self, proj: str, pmap: PlanarMap, a: str, b: str) -> dict:
        return self.etapa2().trocar_texturas(pmap, os.path.join(proj, PASTA_ETAPA2), a, b)

    def desfazer_textura(self, proj: str) -> Optional[dict]:
        return self.etapa2().desfazer_textura(os.path.join(proj, PASTA_ETAPA2))

    def edicoes_texturas(self, proj: str) -> List[dict]:
        return self.etapa2().edicoes_texturas(os.path.join(proj, PASTA_ETAPA2))

    # ---- tudo ---- #
    def run(self, image_path: str, proj: Optional[str] = None) -> Mesh:
        proj = proj or self.project_dir(image_path)
        pmap = self.run_etapa1(image_path, proj)
        self.run_etapa2(proj, pmap)
        mesh = self.run_etapa3(proj)
        self.log(f"[saída] projeto: {os.path.abspath(proj)}  ·  STL: {os.path.abspath(self.stl_path(proj))}")
        return mesh

    # ---- identificação ---- #
    def _write_identification(self, proj: str, image_path: str, pmap: PlanarMap) -> None:
        W, H = para_fisico(pmap, self.config.etapa2.width_mm).size_mm
        name = os.path.basename(os.path.normpath(proj))
        lines = [f"img_to_stl {__version__} — identificação do projeto", "",
                 f"projeto: {name}",
                 f"data: {datetime.datetime.now():%Y-%m-%d %H:%M}",
                 f"imagem de entrada: {os.path.abspath(image_path)}",
                 f"cópia da imagem: imagem_original{os.path.splitext(image_path)[1]}",
                 f"peça: {W:.1f} x {H:.1f} mm (largura da etapa 2; a etapa 1 é só pixels)", "",
                 "Conteúdo da pasta:",
                 f"  {PASTA_ETAPA1}/  parâmetros e resultados do reconhecimento (regiões, famílias, fronteiras, pontos),",
                 "                   prévia e negativos numerados/nomeados",
                 f"  {PASTA_ETAPA2}/    parâmetros, texturas.json (editável; as edições ficam em edicoes_texturas.json), relevo.npz, prévia e relatório",
                 f"  {PASTA_ETAPA3}/ análise do modelo, ajustes finais e relatório",
                 f"O STL fica em {self.config.stl_dir}/{name}.stl (pasta só de STL).", "",
                 "Para refazer só a etapa 2 (ex.: depois de editar texturas.json):",
                 f"  python -m img_to_stl modelar {name}      (e depois: python -m img_to_stl finalizar {name})"]
        with open(os.path.join(proj, "identificacao.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
