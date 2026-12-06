"""Etapa 2: mapa em pixels + escala (mm) -> mapa de texturas (2.0) -> edições (2.1) -> relevo (2.2).

O STL NÃO sai daqui: a etapa 2 entrega o relevo (`relevo.npz`) e a etapa 3 o transforma em STL."""
from __future__ import annotations

import dataclasses
import json
import os
import time
from typing import Callable, Dict, List, Optional, Tuple

from ..comum_a_todas.arquivos import ensure
from ..comum_a_todas.etapa import Etapa
from .mapa_fisico import MapaFisico, para_fisico
from .atribuicao import TextureAssigner, TextureAssignment
from .biblioteca import TextureLibrary
from .config import Etapa2Config
from .edicoes_texturas import EditorTexturas
from .mapa_texturas import (criterio_fusao_improduziveis, estimar, improduziveis, resolucao_efetiva,
                            resolver_escala)
from .relatorio import relatorio as montar_relatorio, texto as texto_relatorio
from .relevo import HeightField, ReliefBuilder
from .texturas_arquivo import load_texture_file, save_texture_file, signature

TEXTURE_FILE = "texturas.json"


def resolve_regions(pmap, refs) -> Tuple[List[int], List[str]]:
    """Nomes ou números de região -> (ids, referências que não existem)."""
    by_name = {r.name: r.id for r in pmap.regions}
    ids, missing = [], []
    for ref in refs:
        t = str(ref).strip()
        if t in by_name:
            ids.append(by_name[t])
        elif t.isdigit() and int(t) < len(pmap.regions):
            ids.append(int(t))
        else:
            missing.append(t)
    return list(dict.fromkeys(ids)), missing


def apply_background(pmap, cfg: Etapa2Config) -> List[str]:
    """Marca as regiões de fundo conforme `background_regions` (None = o que a etapa 1 reconheceu).
    Retorna avisos (referências que não existem mais)."""
    if not hasattr(pmap, "_fundo_etapa1"):
        pmap._fundo_etapa1 = [r.ignored for r in pmap.regions]       # guarda o reconhecido na etapa 1
    warns: List[str] = []
    if cfg.background_regions is None:
        flags = pmap._fundo_etapa1
    else:
        ids, missing = resolve_regions(pmap, cfg.background_regions)
        warns = [f"região de fundo '{m}' não existe (a etapa 1 foi refeita?): ignorada" for m in missing]
        flags = [r.id in ids for r in pmap.regions]
    for r, f in zip(pmap.regions, flags):
        r.ignored = bool(f)
    return warns


class Etapa2(Etapa):
    """Uso típico:

        e2 = Etapa2(cfg, log=print)
        e2.prepare_textures(pmap, out_dir)          # 2.0: sugere e grava texturas.json (ou lê o existente)
        # 2.1: a pessoa edita (CLI: textura/trocar/fundo, com desfazer) ou mexe no texturas.json
        hf = e2.run(pmap, out_dir)                  # 2.2: povoa o mapa -> relevo.npz (o STL é da etapa 3)
    """

    nome = "etapa2"
    pasta = "etapa2_texturas"
    titulo = "Etapa 2 — mapa de texturas e relevo"
    ARQUIVOS_ENTRADA = ("etapa1_reconhecimento/resultado.json", "etapa1_reconhecimento/rotulos.png", "edicoes.json")
    ARQUIVOS_SAIDA = ("etapa2_texturas/texturas.json", "etapa2_texturas/relevo.npz")
    # o texturas.json é editado (por comando ou à mão): se mudar depois da geração, o relevo já não o reflete
    ARQUIVOS_PARAMETROS = ("etapa2_texturas/parametros.json", "etapa2_texturas/texturas.json")

    def __init__(self, config: Optional[Etapa2Config] = None, log: Optional[Callable[[str], None]] = None):
        self.config = config or Etapa2Config()
        self.log = log or (lambda msg: None)
        self.warnings: List[str] = []
        self.escala: Dict = {}
        self.classes: Dict = {}

    # ---- 2.0: escala — o pixel vira milímetro aqui ---- #
    def escala_de(self, pmap) -> Dict:
        """Detalhes da escala (modo, largura, mm/pixel) para um mapa em pixels."""
        self.config.validate()
        _, info = resolver_escala(pmap, self.config)
        return info

    def fisico(self, pmap) -> MapaFisico:
        """Mapa da etapa 1 (pixels) -> mapa em mm, na escala escolhida (`scale_mode`). Já físico: devolve o mesmo."""
        if isinstance(pmap, MapaFisico):
            return pmap
        apply_background(pmap, self.config)          # o fundo escolhido vale antes da conversão (guarda o da etapa 1)
        largura, self.escala = resolver_escala(pmap, self.config)
        return para_fisico(pmap, largura)

    def improduziveis(self, pmap) -> List[dict]:
        """Regiões que não dá para produzir na escala de agora (mapa em pixels)."""
        largura, _ = resolver_escala(pmap, self.config)
        return improduziveis(pmap, self.config, largura)

    def criterio_improduziveis(self, pmap) -> Optional[str]:
        largura, _ = resolver_escala(pmap, self.config)
        return criterio_fusao_improduziveis(pmap, self.config, largura)

    def estimativa(self, pmap) -> Dict:
        """Tamanho previsto do trabalho (triângulos, memória, STL) antes de rodar."""
        largura, _ = resolver_escala(pmap, self.config)
        return estimar(pmap, self.config, largura)

    # ---- região de fundo ---- #
    def set_background(self, pmap, out_dir: str, refs) -> List[int]:
        """Define o fundo: `refs` = nomes/números de região; [] = nenhum; None = o reconhecido na etapa 1.
        Se o texturas.json já existe, a edição entra na lista de 2.1 (desfazível). Retorna os ids de fundo."""
        antes = None if self.config.background_regions is None else list(self.config.background_regions)
        if refs is None:
            self.config.background_regions = None
        else:
            ids, missing = resolve_regions(pmap, refs)
            if missing:
                raise ValueError(f"região inexistente: {missing}. Regiões: {', '.join(r.name for r in pmap.regions)}")
            self.config.background_regions = [pmap.regions[i].name for i in ids]
        apply_background(pmap, self.config)
        ensure(out_dir)
        self.config.to_json(os.path.join(out_dir, "parametros.json"))     # fica gravado para as próximas execuções
        fundo = [r.id for r in pmap.regions if r.ignored]
        editor = EditorTexturas(out_dir)
        if editor.tem_base() and fundo:
            editor.fundo([pmap.regions[i].name for i in fundo], antes)
        return fundo

    # ---- 2.0 / 2.1: texturas.json ---- #
    def prepare_textures(self, pmap, out_dir: str,
                         textures_file: Optional[str] = None) -> Tuple[str, Dict[int, TextureAssignment]]:
        """Garante o arquivo de texturas. Existe e combina com a etapa 1 -> lê. Senão -> sugere e grava.
        Retorna (caminho, atribuição manual lida/sugerida por região)."""
        pmap = self.fisico(pmap)
        cfg = self.config
        ensure(out_dir)
        for w in apply_background(pmap, cfg):
            self.log(f"[aviso] {w}")
        if cfg.texture_dir:
            TextureLibrary.load_directory(cfg.texture_dir)
        path = textures_file or os.path.join(out_dir, TEXTURE_FILE)
        usa_padrao = textures_file is None
        if os.path.exists(path):
            editor = EditorTexturas(out_dir)
            if usa_padrao and editor.tem_base():
                editor.sincronizar()                                   # edição à mão entra na lista (desfazível)
            manual, warns = load_texture_file(path, pmap, cfg.texture_amplitude_mm)
            if not any("outro resultado" in w for w in warns):
                if usa_padrao and not editor.tem_base():
                    editor.nova_base()                                 # arquivo sem base (antigo ou escrito à mão)
                for w in warns:
                    self.log(f"[aviso] {w}")
                assigner = TextureAssigner(cfg)
                full = assigner.assign(pmap, manual)
                self.classes = assigner.classes
                return path, full
            self.log(f"[aviso] {TEXTURE_FILE} era de outro resultado da etapa 1: gerando nova sugestão "
                     f"(o antigo foi guardado como {os.path.basename(path)}.antigo)")
            os.replace(path, path + ".antigo")
        assigner = TextureAssigner(cfg)
        suggestion = assigner.assign(pmap)
        self.classes = assigner.classes
        for w in assigner.warnings:
            self.log(f"[aviso] {w}")
        save_texture_file(path, pmap, suggestion, cfg.texture_amplitude_mm)
        if usa_padrao:
            EditorTexturas(out_dir).nova_base()                        # a sugestão vira a base imutável das edições
        self.log(f"[etapa 2] sugestão de texturas gravada em {path}")
        return path, suggestion

    # ---- 2.1: editar o mapa de texturas (lista de edições, desfazível) ---- #
    def _editor(self, pmap, out_dir: str):
        """Garante o texturas.json (e a base das edições) e devolve (editor, nomes das regiões, nomes das famílias)."""
        fm = self.fisico(pmap)
        self.prepare_textures(fm, out_dir)
        return EditorTexturas(out_dir), [r.name for r in fm.regions], [f.name for f in fm.families]

    def editar_textura(self, pmap, out_dir: str, chave: str, spec: str) -> dict:
        ed, nomes, fams = self._editor(pmap, out_dir)
        return ed.textura(chave, spec, nomes, fams, self.config.texture_amplitude_mm)

    def trocar_texturas(self, pmap, out_dir: str, a: str, b: str) -> dict:
        ed, nomes, fams = self._editor(pmap, out_dir)
        return ed.trocar(a, b, nomes, fams)

    def desfazer_textura(self, out_dir: str) -> Optional[dict]:
        """Tira a última edição de textura (e, se era a escolha do fundo, devolve o fundo ao que era antes)."""
        item = EditorTexturas(out_dir).desfazer()
        if item and item["op"] == "fundo":
            self.config.background_regions = item["arg"]["antes"]
            self.config.to_json(os.path.join(out_dir, "parametros.json"))
        return item

    def edicoes_texturas(self, out_dir: str) -> List[dict]:
        ed = EditorTexturas(out_dir)
        if ed.tem_base():
            ed.sincronizar()
        return ed.itens

    # ---- 2.2: povoar ---- #
    def config_efetiva(self) -> Etapa2Config:
        """A configuração com a resolução realmente usada (rascunho = grade grossa)."""
        res = resolucao_efetiva(self.config)
        return self.config if res == self.config.resolution_mm else dataclasses.replace(self.config, resolution_mm=res)

    def build_heightfield(self, pmap, assignments: Dict[int, TextureAssignment]) -> HeightField:
        t0 = time.time()
        pmap = self.fisico(pmap)
        builder = ReliefBuilder(pmap, self.config_efetiva(), assignments)
        for w in builder.warnings:
            self.log(f"[aviso] {w}")
        self.warnings = list(builder.warnings)
        hf = builder.build()
        w, h = hf.size_mm
        self.log(f"[etapa 2] campo de alturas {hf.z.shape[1]}x{hf.z.shape[0]} nós, {w:.1f} x {h:.1f} mm, "
                 f"altura máx {hf.z.max():.2f} mm  ({time.time() - t0:.1f}s)")
        self.assignments = builder.assignments
        return hf

    def run(self, pmap, out_dir: str, textures_file: Optional[str] = None) -> HeightField:
        """Etapas 2.0 a 2.2: escala, mapa de texturas e relevo. Grava `relevo.npz`, prévia e relatório; devolve o relevo."""
        self.config.validate()
        px = pmap if not isinstance(pmap, MapaFisico) else None
        fm = self.fisico(pmap)
        ensure(out_dir)
        estimativa = estimar(px, self.config, self.escala["largura_mm"]) if px is not None else {
            "largura_mm": fm.size_mm[0], "altura_mm": fm.size_mm[1], "resolucao_mm": resolucao_efetiva(self.config),
            "rascunho": self.config.rascunho, "nos": [0, 0], "triangulos": 0, "memoria_mb": 0.0, "stl_mb": 0.0, "avisos": []}
        for w in estimativa["avisos"]:
            self.log(f"[aviso] {w}")
        self.log(f"[etapa 2] escala: {self.escala.get('modo', '?')} → largura {fm.size_mm[0]:.1f} mm; "
                 f"previsto ~{estimativa['triangulos']:,} triângulos (~{estimativa['stl_mb']:.0f} MB)"
                 + (" · RASCUNHO" if self.config.rascunho else ""))
        improd = improduziveis(px, self.config, self.escala["largura_mm"]) if px is not None else []
        for i in improd:
            self.log(f"[aviso] região {i['nome']} improduzível nesta escala: {i['motivo']} "
                     f"(para fundir: projeto … fundir improduziveis)")
        _, manual = self.prepare_textures(fm, out_dir, textures_file)
        self.config.to_json(os.path.join(out_dir, "parametros.json"))
        hf = self.build_heightfield(fm, manual)
        hf.save_shaded_preview(os.path.join(out_dir, "previa_relevo.png"))
        meta = {"largura_mm": fm.size_mm[0], "altura_mm": fm.size_mm[1], "escala": self.escala,
                "rascunho": self.config.rascunho, "resolucao_mm": resolucao_efetiva(self.config),
                "base_mode": self.config.base_mode, "base_thickness_mm": self.config.base_thickness_mm,
                "texture_amplitude_mm": self.config.texture_amplitude_mm, "avisos": self.warnings}
        hf.save(os.path.join(out_dir, "relevo.npz"), meta)
        conflitos = TextureAssigner(self.config).neighbour_conflicts(fm, self.assignments)
        rel = montar_relatorio(fm, self.config, self.assignments, self.classes, self.escala, improd, estimativa,
                               self.warnings, conflitos)
        with open(os.path.join(out_dir, "relatorio.json"), "w", encoding="utf-8") as f:
            json.dump(rel, f, indent=1, ensure_ascii=False)
        with open(os.path.join(out_dir, "relatorio.txt"), "w", encoding="utf-8") as f:
            f.write(texto_relatorio(rel))
        return hf
