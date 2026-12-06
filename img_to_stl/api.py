"""API Python do img_to_stl, para usar o programa dentro de outros programas.

Cada método faz UMA coisa, recebe só tipos simples (str, números, listas, dicts) e devolve um dict que
pode virar JSON. A linha de comando (`python -m img_to_stl COMANDO ... --json`) é só uma casca fina sobre
esta API: o que o terminal imprime com --json é exatamente o dict devolvido aqui.

    from img_to_stl.api import Programa

    p = Programa(repositorio="repositorio", saidas="saidas",
                 ajustes={"etapa2.width_mm": 150, "etapa1.max_regions": 8})
    p.reconhecer("brasil.png")                      # etapa 1  -> {"ok": True, "projeto": "brasil", "regioes": [...], ...}
    p.fundir("brasil", "menores=0.5")               # edição do mapa (desfazível)
    p.textura("brasil", "3=ondas/3(1.5)")           # edição de textura (desfazível)
    p.modelar("brasil")                             # etapa 2  -> escala, mapa de texturas, relevo
    r = p.finalizar("brasil", ajustes={"etapa3.ampliar_fator": 1.2})
    r["stl"]                                        # caminho do STL (gravado sempre pela etapa 3)

Erros (todos têm `.codigo`, o mesmo número que a linha de comando devolve como código de saída):
    ErroUso            2  argumento inválido (parâmetro que não existe, valor fora do formato...)
    ErroNaoEncontrado  3  projeto, imagem ou etapa anterior que falta
    ErroProcessamento  4  a operação não pôde ser feita (ex.: fusão sem o que fundir, textura inválida)
"""
from __future__ import annotations

import copy
import dataclasses
import json
import os
from typing import Any, Callable, Dict, Iterable, List, Optional, Union

from . import __version__
from .comum_a_todas.config_io import read_json
from .config import PipelineConfig
from .etapa1_reconhecimento.criterios import parse_fusion, resolve_fusion
from .etapa1_reconhecimento.relatorio import relatorio as relatorio_etapa1, texto as texto_etapa1
from .etapa2_texturas.biblioteca import TextureLibrary
from .etapa2_texturas.pipeline import apply_background
from .pipeline import PASTA_ETAPA1, PASTA_ETAPA2, PASTA_ETAPA3, ImageToStl

Ajustes = Union[None, Dict[str, Any], Iterable[str]]


class ErroImgToStl(Exception):
    codigo = 1


class ErroUso(ErroImgToStl):
    codigo = 2


class ErroNaoEncontrado(ErroImgToStl):
    codigo = 3


class ErroProcessamento(ErroImgToStl):
    codigo = 4


# --------------------------------------------------------------------------------------------- #
# Ajustes de configuração por caminho ("etapa2.width_mm": 150)
# --------------------------------------------------------------------------------------------- #
def _valor(texto: str) -> Any:
    try:
        return json.loads(texto)
    except ValueError:
        return texto


def normalizar_ajustes(ajustes: Ajustes) -> Dict[str, Any]:
    """Aceita {"etapa2.width_mm": 150} ou ["etapa2.width_mm=150", "etapa1.ignore_color=[255,255,255]"]."""
    if not ajustes:
        return {}
    if isinstance(ajustes, dict):
        return dict(ajustes)
    out: Dict[str, Any] = {}
    for item in ajustes:
        chave, sep, valor = str(item).partition("=")
        if not sep:
            raise ErroUso(f"ajuste '{item}': use CHAVE=VALOR, ex.: etapa2.width_mm=150")
        out[chave.strip()] = _valor(valor.strip())
    return out


def aplicar_ajustes(cfg: PipelineConfig, ajustes: Ajustes) -> None:
    """Muda `cfg` conforme os ajustes. Chave inexistente é erro (nada de typo silencioso)."""
    for chave, valor in normalizar_ajustes(ajustes).items():
        secao, _, campo = chave.partition(".")
        if campo:
            alvo, nome = getattr(cfg, secao, None), campo
            ok = secao in ("etapa1", "etapa2", "etapa3") and alvo is not None and hasattr(alvo, nome) and not nome.startswith("_")
        else:
            alvo, nome = cfg, secao
            ok = nome in ("base_dir", "stl_dir", "negatives")
        if not ok:
            raise ErroUso(f"parâmetro '{chave}' não existe (formato etapaN.nome, ex.: etapa2.width_mm; "
                          f"a lista completa: python -m img_to_stl parametros)")
        setattr(alvo, nome, valor)
    for i in (1, 2, 3):
        validar = getattr(getattr(cfg, f"etapa{i}"), "validate", None)
        if validar:
            try:
                validar()
            except ValueError as e:
                raise ErroUso(str(e)) from None


def listar_parametros() -> Dict[str, Dict]:
    """Todos os parâmetros ajustáveis: {"etapa2.width_mm": {"padrao": 100.0, "ajuda": "..."}}."""
    from .etapa1_reconhecimento.config import AJUDA as A1
    from .etapa2_texturas.config import AJUDA as A2
    from .etapa3_finalizacao.config import AJUDA as A3
    cfg = PipelineConfig()
    out: Dict[str, Dict] = {}
    for i, ajuda in ((1, A1), (2, A2), (3, A3)):
        for f in dataclasses.fields(getattr(cfg, f"etapa{i}")):
            out[f"etapa{i}.{f.name}"] = {"padrao": getattr(getattr(cfg, f"etapa{i}"), f.name), "ajuda": ajuda.get(f.name, "")}
    return out


# --------------------------------------------------------------------------------------------- #
class Programa:
    """Uma sessão do programa: onde fica o repositório, onde saem os STL e quais ajustes valem."""

    def __init__(self, repositorio: Optional[str] = None, saidas: Optional[str] = None,
                 config: Union[None, str, dict, PipelineConfig] = None, ajustes: Ajustes = None,
                 log: Optional[Callable[[str], None]] = None):
        """`config`: arquivo JSON, dict ou PipelineConfig completos (opcional). `ajustes`: mudanças pontuais por caminho
        (valem sobre a config e sobre o que o projeto gravou). `log`: recebe as mensagens de andamento."""
        if isinstance(config, PipelineConfig):
            cfg = copy.deepcopy(config)
        elif isinstance(config, dict):
            cfg = PipelineConfig.from_dict(config)
        elif isinstance(config, str):
            try:
                cfg = PipelineConfig.from_json(config)
            except FileNotFoundError:
                raise ErroNaoEncontrado(f"arquivo de configuração não encontrado: {config}") from None
            except ValueError as e:
                raise ErroUso(f"configuração inválida: {e}") from None
        else:
            cfg = PipelineConfig()
        if repositorio:
            cfg.base_dir = repositorio
        if saidas:
            cfg.stl_dir = saidas
        self._config_explicita = config is not None
        self._cfg = cfg
        self._ajustes = normalizar_ajustes(ajustes)
        self.log = log or (lambda msg: None)
        aplicar_ajustes(copy.deepcopy(cfg), self._ajustes)       # valida já

    # ---- infraestrutura ---- #
    def _app(self, proj: Optional[str] = None, ajustes: Ajustes = None, capt: Optional[List[str]] = None) -> ImageToStl:
        cfg = copy.deepcopy(self._cfg)
        cap = capt if capt is not None else []

        def log(msg: str) -> None:
            cap.append(msg)
            self.log(msg)

        app = ImageToStl(cfg, log=log)
        if proj is not None and not self._config_explicita:
            app.load_params(proj)                                # o projeto lembra os parâmetros que usou
        aplicar_ajustes(cfg, self._ajustes)
        aplicar_ajustes(cfg, ajustes)
        return app

    def _projeto(self, app: ImageToStl, ref: str) -> str:
        try:
            return app.resolve_project(ref)
        except FileNotFoundError as e:
            raise ErroNaoEncontrado(str(e)) from None

    def _abrir(self, ref: str, ajustes: Ajustes = None, capt: Optional[List[str]] = None):
        """(app, pasta do projeto) com os parâmetros que o projeto gravou + ajustes."""
        base = ImageToStl(copy.deepcopy(self._cfg))
        proj = self._projeto(base, ref)
        return self._app(proj, ajustes, capt), proj

    @staticmethod
    def _avisos(capt: List[str]) -> List[str]:
        return [m[len("[aviso] "):] if m.startswith("[aviso] ") else m for m in capt if m.startswith("[aviso]")]

    def _base(self, comando: str, app: ImageToStl, proj: str) -> Dict:
        return {"ok": True, "comando": comando, "projeto": os.path.basename(os.path.normpath(proj)),
                "pasta": os.path.abspath(proj), "estados": app.estados(proj), "versao_programa": __version__}

    @staticmethod
    def _exigir(app: ImageToStl, proj: str, etapa: int) -> None:
        st = app.status(proj)
        nome = os.path.basename(os.path.normpath(proj))
        if etapa >= 2 and not st["etapa1"]:
            raise ErroNaoEncontrado(f"'{nome}' ainda não tem a etapa 1. Rode: python -m img_to_stl reconhecer {nome}")
        if etapa >= 3 and not st["etapa2"]:
            raise ErroNaoEncontrado(f"'{nome}' ainda não tem a etapa 2. Rode: python -m img_to_stl modelar {nome}")

    # ---- etapa 1 ---- #
    def reconhecer(self, alvo: str, nome: Optional[str] = None, fundir: Optional[List[str]] = None,
                   ajustes: Ajustes = None) -> Dict:
        """Etapa 1. `alvo`: arquivo de imagem (cria/refaz o projeto `nome`, padrão = nome do arquivo) ou projeto existente
        (refaz o reconhecimento da imagem guardada nele). `fundir`: fusões iniciais (entram na lista de edições)."""
        capt: List[str] = []
        if os.path.isfile(alvo):
            app = self._app(None, ajustes, capt)
            proj = os.path.join(app.config.base_dir, nome) if nome else app.project_dir(alvo)
            if os.path.isdir(proj) and not self._config_explicita:
                app = self._app(proj, ajustes, capt)             # refazer: parte do que o projeto usou
            imagem = alvo
        else:
            app, proj = self._abrir(alvo, ajustes, capt)
            imagem = app.original_image(proj)
        try:
            app.fundir_iniciais = [parse_fusion(f) for f in fundir or []]
            pmap = app.run_etapa1(imagem, proj)
        except (ValueError, KeyError, OSError) as e:
            raise ErroProcessamento(str(e)) from None
        r = self._base("reconhecer", app, proj)
        rel = relatorio_etapa1(pmap)
        r.update(resumo=rel["resumo"], imagem_px=rel["imagem_px"], n_regioes=len(pmap.regions), n_familias=len(pmap.families),
                 n_fronteiras=len(pmap.borders), pontos=rel["pontos_por_classe"],
                 regioes=[{"id": g["id"], "nome": g["nome"], "area_pct": g["area_pct"]} for g in rel["regioes"]],
                 avisos=self._avisos(capt))
        return r

    # ---- etapa 2 ---- #
    def modelar(self, projeto: str, texturas: Optional[List[str]] = None, rascunho: Optional[bool] = None,
                ajustes: Ajustes = None) -> Dict:
        """Etapa 2: escala, mapa de texturas e relevo (`relevo.npz`). `texturas`: ["REGIAO=ESPEC", ...] aplicadas antes."""
        capt: List[str] = []
        extra = dict(normalizar_ajustes(ajustes))
        if rascunho is not None:
            extra["etapa2.rascunho"] = bool(rascunho)
        app, proj = self._abrir(projeto, extra, capt)
        self._exigir(app, proj, 2)
        try:
            app.run_etapa2(proj, None, None, texturas)
        except (ValueError, KeyError) as e:
            raise ErroProcessamento(str(e)) from None
        r = self._base("modelar", app, proj)
        rel = read_json(os.path.join(proj, PASTA_ETAPA2, "relatorio.json"))
        r.update(escala=rel["escala"], dimensoes_mm=rel["dimensoes_mm"], estimativa=rel["estimativa"],
                 improduziveis=rel["improduziveis"], rascunho=app.config.etapa2.rascunho,
                 relevo=os.path.abspath(os.path.join(proj, PASTA_ETAPA2, "relevo.npz")),
                 texturas={g["nome"]: g["textura"] for g in rel["regioes"]},
                 classes={g["nome"]: g["classe"] for g in rel["regioes"]}, avisos=self._avisos(capt))
        return r

    # ---- etapa 3 ---- #
    def finalizar(self, projeto: str, ajustes: Ajustes = None) -> Dict:
        """Etapa 3: análise, ajustes finais (`etapa3.*`) e o STL."""
        capt: List[str] = []
        app, proj = self._abrir(projeto, ajustes, capt)
        self._exigir(app, proj, 3)
        try:
            app.run_etapa3(proj)
        except (ValueError, FileNotFoundError) as e:
            raise ErroProcessamento(str(e)) from None
        r = self._base("finalizar", app, proj)
        rel = app.relatorio_etapa3
        r.update(stl=rel["stl"], stl_mb=rel["stl_mb"], rascunho=rel["rascunho"], analise=rel["analise"], malha=rel["malha"],
                 ajustes_etapa3=rel["ajustes"], avisos=self._avisos(capt))
        return r

    def tudo(self, alvo: str, nome: Optional[str] = None, fundir: Optional[List[str]] = None,
             texturas: Optional[List[str]] = None, rascunho: Optional[bool] = None, ajustes: Ajustes = None) -> Dict:
        """Imagem -> STL. Com arquivo de imagem faz as 3 etapas; com projeto existente refaz só as etapas 2 e 3
        (as edições e a etapa 1 ficam como estão: para refazer a 1, use `reconhecer`)."""
        passos: Dict[str, Dict] = {}
        if os.path.isfile(alvo):
            passos["reconhecer"] = self.reconhecer(alvo, nome=nome, fundir=fundir, ajustes=ajustes)
            proj = passos["reconhecer"]["projeto"]
        else:
            proj = alvo
        passos["modelar"] = self.modelar(proj, texturas=texturas, rascunho=rascunho, ajustes=ajustes)
        passos["finalizar"] = self.finalizar(proj, ajustes=ajustes)
        fim = passos["finalizar"]
        return {"ok": True, "comando": "tudo", "projeto": fim["projeto"], "pasta": fim["pasta"], "stl": fim["stl"],
                "estados": fim["estados"], "passos": passos, "avisos": sum((p["avisos"] for p in passos.values()), [])}

    # ---- consulta ---- #
    def projetos(self) -> Dict:
        app = self._app()
        lista = []
        for n in app.list_projects():
            proj = os.path.join(app.config.base_dir, n)
            lista.append({"projeto": n, "estados": app.estados(proj), "stl": app.status(proj)["stl"]})
        return {"ok": True, "comando": "projetos", "repositorio": os.path.abspath(app.config.base_dir), "projetos": lista}

    def status(self, projeto: Optional[str] = None) -> Dict:
        if projeto is None:
            return self.projetos()
        app, proj = self._abrir(projeto)
        r = self._base("status", app, proj)
        r["existe"] = app.status(proj)
        r["stl"] = next((p for p in (app.stl_path(proj, False), app.stl_path(proj, True)) if os.path.isfile(p)), None)
        r["stl"] = os.path.abspath(r["stl"]) if r["stl"] else None
        return r

    def ver(self, projeto: str) -> Dict:
        app, proj = self._abrir(projeto)
        r = self.status(projeto)
        r["comando"] = "ver"
        if app.status(proj)["etapa1"]:
            pmap = app.load_etapa1(proj)
            r["resumo"] = pmap.summary()
            r["escala"] = app.etapa2().escala_de(pmap)
        r["edicoes"] = self.edicoes(projeto)
        return r

    def regioes(self, projeto: str) -> Dict:
        app, proj = self._abrir(projeto)
        self._exigir(app, proj, 2)
        rel = relatorio_etapa1(app.load_etapa1(proj))
        r = self._base("regioes", app, proj)
        r["regioes"] = rel["regioes"]
        return r

    def relatorio(self, projeto: str, etapa: Union[None, int, str] = None) -> Dict:
        """O que cada etapa encontrou/decidiu. `etapa`: 1, 2, 3 ou None (todas as que existem)."""
        app, proj = self._abrir(projeto)
        etapas = self._etapas(etapa)
        r = self._base("relatorio", app, proj)
        for e in etapas:
            if e == 1:
                self._exigir(app, proj, 2)
                r["etapa1"] = relatorio_etapa1(app.load_etapa1(proj))
            elif e == 2:
                p = os.path.join(proj, PASTA_ETAPA2, "relatorio.json")
                if os.path.isfile(p):
                    r["etapa2"] = read_json(p)
                elif etapa is not None:
                    raise ErroNaoEncontrado("a etapa 2 ainda não rodou: python -m img_to_stl modelar " + r["projeto"])
            else:
                p = os.path.join(proj, PASTA_ETAPA3, "analise.json")
                if os.path.isfile(p):
                    r["etapa3"] = read_json(p)
                elif etapa is not None:
                    raise ErroNaoEncontrado("a etapa 3 ainda não rodou: python -m img_to_stl finalizar " + r["projeto"])
        return r

    def relatorio_texto(self, projeto: str, etapa: Union[None, int, str] = None) -> str:
        """O mesmo relatório, em texto para pessoas."""
        from .etapa2_texturas.relatorio import texto as texto2
        from .etapa3_finalizacao.pipeline import texto as texto3
        rel = self.relatorio(projeto, etapa)
        partes = []
        if "etapa1" in rel:
            partes.append(texto_etapa1(rel["etapa1"]))
        if "etapa2" in rel:
            partes.append(texto2(rel["etapa2"]))
        if "etapa3" in rel:
            partes.append(texto3(rel["etapa3"]))
        return "\n".join(partes)

    @staticmethod
    def _etapas(etapa) -> List[int]:
        if etapa is None:
            return [1, 2, 3]
        try:
            e = int(str(etapa).lower().replace("etapa", ""))
        except ValueError:
            e = {"reconhecer": 1, "modelar": 2, "finalizar": 3}.get(str(etapa).lower(), 0)
        if e not in (1, 2, 3):
            raise ErroUso(f"etapa '{etapa}' não existe: use 1, 2 ou 3 (ou reconhecer, modelar, finalizar)")
        return [e]

    def estimar(self, projeto: str, ajustes: Ajustes = None) -> Dict:
        """Quanto o modelo vai custar (escala, triângulos, memória, STL) e o que fica improduzível — sem gerar nada."""
        app, proj = self._abrir(projeto, ajustes)
        self._exigir(app, proj, 2)
        pmap = app.load_etapa1(proj)
        e2 = app.etapa2()
        try:
            r = self._base("estimar", app, proj)
            r.update(escala=e2.escala_de(pmap), estimativa=e2.estimativa(pmap), improduziveis=e2.improduziveis(pmap))
        except ValueError as e:
            raise ErroProcessamento(str(e)) from None
        return r

    def texturas_disponiveis(self) -> Dict:
        return {"ok": True, "comando": "texturas", "texturas": [{"id": i, "nome": n, "descricao": d}
                                                                  for i, n, d in TextureLibrary.catalog()]}

    def parametros(self) -> Dict:
        return {"ok": True, "comando": "parametros", "parametros": listar_parametros()}

    # ---- edições do mapa (fusões) e das texturas ---- #
    def fundir(self, projeto: str, *especs: str, ajustes: Ajustes = None) -> Dict:
        """Funde regiões: "3,7" | "familia" | "parecidas=8" | "menores=0.5" | "cor=verde,lilas" | "improduziveis"."""
        if not especs:
            raise ErroUso("diga o que fundir. Ex.: 3,7 · familia · menores=0.5 · cor=verde,lilas · improduziveis")
        app, proj = self._abrir(projeto, ajustes)
        self._exigir(app, proj, 2)
        pmap = app.load_etapa1(proj)
        feitas = []
        try:
            for texto in especs:
                if texto.strip().lower() == "improduziveis":
                    entry = app.etapa2().criterio_improduziveis(pmap)
                    if entry is None:
                        raise ValueError("nenhuma região improduzível por área (defina etapa2.min_region_area_mm2 > 0)")
                else:
                    entry = parse_fusion(texto, pmap)
                grupos = resolve_fusion(pmap, entry)
                nomes = [[pmap.regions[i].name for i in g] for g in grupos]
                novo = app.fundir_regioes(proj, pmap, entry)
                feitas.append({"espec": texto, "grupos": nomes, "regioes_antes": len(pmap.regions), "regioes_depois": len(novo.regions)})
                pmap = novo
        except (ValueError, KeyError) as e:
            raise ErroProcessamento(str(e)) from None
        r = self._base("fundir", app, proj)
        r.update(fusoes=feitas, n_regioes=len(pmap.regions),
                 aviso="o mapa de texturas foi refeito (o anterior ficou como texturas.json.antigo, se existia)")
        return r

    def fundo(self, projeto: str, *refs: str, ajustes: Ajustes = None) -> Dict:
        """Sem `refs`: mostra o fundo atual. Com: números/nomes de região, "nenhuma" ou "auto" (o reconhecido na etapa 1)."""
        app, proj = self._abrir(projeto, ajustes)
        self._exigir(app, proj, 2)
        pmap = app.load_etapa1(proj)
        e2 = app.etapa2()
        apply_background(pmap, app.config.etapa2)
        r = self._base("fundo", app, proj)
        if refs:
            alvo = None if list(refs) == ["auto"] else [] if refs[0].lower() in ("nenhuma", "nenhum") else list(refs)
            try:
                e2.set_background(pmap, os.path.join(proj, PASTA_ETAPA2), alvo)
            except ValueError as e:
                raise ErroProcessamento(str(e)) from None
        r["fundo"] = [x.name for x in pmap.regions if x.ignored]
        return r

    def textura(self, projeto: str, *pares: str, ajustes: Ajustes = None) -> Dict:
        """Sem `pares`: lista o mapa de texturas. Com "REGIAO=ESPEC" (ex.: "3=ondas/3(1.5)", "0=lisa"): edita (desfazível)."""
        app, proj = self._abrir(projeto, ajustes)
        self._exigir(app, proj, 2)
        pmap = app.load_etapa1(proj)
        r = self._base("textura", app, proj)
        feitas = []
        try:
            for par in pares:
                chave, sep, spec = par.partition("=")
                if not sep or not spec.strip():
                    raise ValueError(f"'{par}': use REGIAO=ESPEC, ex.: 3=ondas/3(1.5)")
                feitas.append(app.editar_textura(proj, pmap, chave.strip(), spec.strip()))
            path, _ = app.etapa2().prepare_textures(pmap, os.path.join(proj, PASTA_ETAPA2))
        except (ValueError, KeyError) as e:
            raise ErroProcessamento(str(e)) from None
        r["editadas"] = [{"regiao": f["arg"]["chave"], "textura": f["arg"]["spec"]} for f in feitas]
        r["texturas"] = read_json(path)["regioes"]
        r["estados"] = app.estados(proj)
        return r

    def trocar(self, projeto: str, a: str, b: str, ajustes: Ajustes = None) -> Dict:
        """As regiões `a` e `b` trocam de textura (desfazível)."""
        app, proj = self._abrir(projeto, ajustes)
        self._exigir(app, proj, 2)
        try:
            item = app.trocar_texturas(proj, app.load_etapa1(proj), a, b)
        except (ValueError, KeyError) as e:
            raise ErroProcessamento(str(e)) from None
        r = self._base("trocar", app, proj)
        r["trocadas"] = [item["arg"]["a"], item["arg"]["b"]]
        return r

    def edicoes(self, projeto: str) -> Dict:
        """As duas listas de edições, em ordem: `mapa` (fusões, etapa 1→2) e `texturas` (2.1)."""
        app, proj = self._abrir(projeto)
        r = self._base("edicoes", app, proj)
        r["mapa"] = app.edicoes(proj) if app.status(proj)["etapa1"] else []
        r["texturas"] = app.edicoes_texturas(proj) if os.path.isdir(os.path.join(proj, PASTA_ETAPA2)) else []
        return r

    def desfazer(self, projeto: str, alvo: Optional[str] = None) -> Dict:
        """Tira a última edição. `alvo`: "mapa", "textura" ou None (a mais recente das duas listas)."""
        if alvo not in (None, "mapa", "textura"):
            raise ErroUso("alvo deve ser 'mapa' (fusões) ou 'textura'")
        app, proj = self._abrir(projeto)
        self._exigir(app, proj, 2)
        ed = self.edicoes(projeto)
        if alvo is None:
            ult_mapa = max((e["data"] for e in ed["mapa"]), default="")
            ult_tex = max((e["data"] for e in ed["texturas"]), default="")
            if not ult_mapa and not ult_tex:
                alvo = "mapa"
            else:
                alvo = "mapa" if ult_mapa > ult_tex else "textura"
        item = app.desfazer_edicao(proj) if alvo == "mapa" else app.desfazer_textura(proj)
        r = self._base("desfazer", app, proj)
        r.update(alvo=alvo, desfeito=item, aviso=None if item else "não havia edições para desfazer")
        return r
