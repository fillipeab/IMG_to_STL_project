"""Comandos do terminal, pensados também para serem chamados por OUTROS programas.

    python -m img_to_stl COMANDO [PROJETO] [argumentos] [opções]

Etapas (os números 1, 2 e 3 valem como apelido):
    reconhecer IMAGEM|PROJETO    etapa 1 — regiões, famílias, fronteiras e pontos (só pixels)           (1)
    modelar PROJETO              etapa 2 — escala, mapa de texturas e relevo                            (2)
    finalizar PROJETO            etapa 3 — análise, ajustes finais e o STL                              (3)
    tudo IMAGEM|PROJETO          as três em sequência (com projeto: refaz as etapas 2 e 3)

Consulta:
    projetos · status [PROJETO] · ver PROJETO · regioes PROJETO · relatorio PROJETO [ETAPA]
    estimar PROJETO              escala, triângulos, memória e regiões improduzíveis, sem gerar nada
    texturas · parametros        o que existe para escolher / ajustar

Edições (todas desfazíveis; o resultado da etapa 1 nunca é reescrito):
    fundir PROJETO ESPEC...      3,7 | familia | parecidas=8 | menores=0.5 | cor=verde,lilas | improduziveis
    textura PROJETO REGIAO=ESPEC...      ex.: 3=ondas/3(1.5)  0=lisa      (sem argumentos: lista)
    trocar PROJETO A B           as regiões A e B trocam de textura
    fundo PROJETO [REGIAO...|nenhuma|auto]
    edicoes PROJETO · desfazer PROJETO [--alvo mapa|textura]

Para programas: `--json` imprime UM documento JSON no stdout (o andamento vai para o stderr) e o código de saída diz
o que houve: 0 ok · 2 uso inválido · 3 projeto/etapa que falta · 4 operação impossível · 1 erro inesperado.
O mesmo está em Python: `from img_to_stl.api import Programa`.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable, Dict, List, Optional

from .api import ErroImgToStl, ErroUso, Programa

ALIAS = {"1": "reconhecer", "2": "modelar", "3": "finalizar"}
COMANDOS = ("reconhecer", "modelar", "finalizar", "tudo", "projetos", "status", "ver", "regioes", "relatorio", "estimar",
            "texturas", "parametros", "fundir", "textura", "trocar", "fundo", "edicoes", "desfazer")


# --------------------------------------------------------------------------------------------- #
# Parser
# --------------------------------------------------------------------------------------------- #
def _comum() -> argparse.ArgumentParser:
    c = argparse.ArgumentParser(add_help=False)
    g = c.add_argument_group("onde ficam as coisas")
    g.add_argument("-o", "--repositorio", "--output", dest="repositorio", help="pasta do repositório (padrão: repositorio)")
    g.add_argument("--saidas", help="pasta dos STL prontos (padrão: saidas)")
    g.add_argument("--config", help="JSON de configuração completo (etapas 1, 2 e 3)")
    g = c.add_argument_group("ajustes")
    g.add_argument("-s", "--set", dest="ajustes", action="append", default=[], metavar="CHAVE=VALOR",
                   help="ajusta qualquer parâmetro (repetível), ex.: -s etapa2.width_mm=150 -s etapa1.ignore_color=[255,255,255]")
    g.add_argument("--largura", type=float, metavar="MM", help="atalho: etapa2.width_mm (largura da peça)")
    g.add_argument("--resolucao", type=float, metavar="MM", help="atalho: etapa2.resolution_mm (passo da grade)")
    g.add_argument("--rascunho", action="store_true", help="atalho: etapa2.rascunho (grade grossa; STL <nome>_rascunho.stl)")
    g.add_argument("--ampliar", type=float, metavar="FATOR", help="atalho: etapa3.ampliar_fator ('ampliar tudo')")
    g = c.add_argument_group("saída")
    g.add_argument("--json", action="store_true", help="imprime um único documento JSON no stdout (andamento no stderr)")
    g.add_argument("-q", "--quiet", action="store_true", help="não mostra o andamento")
    return c


def build_parser() -> argparse.ArgumentParser:
    comum = _comum()
    p = argparse.ArgumentParser(prog="img_to_stl", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", metavar="COMANDO")

    def cmd(nome, ajuda, *args, **kw):
        s = sub.add_parser(nome, parents=[comum], help=ajuda, description=ajuda)
        for a in args:
            a(s)
        return s

    proj = lambda s: s.add_argument("projeto", help="nome do projeto no repositório (ou o caminho da pasta)")
    projopc = lambda s: s.add_argument("projeto", nargs="?", help="nome do projeto (opcional)")
    nome = lambda s: s.add_argument("--nome", help="nome do projeto (padrão: nome do arquivo da imagem)")
    fundir = lambda s: s.add_argument("--fundir", action="append", default=[], metavar="ESPEC", help="fusão inicial (repetível)")
    texs = lambda s: s.add_argument("--textura", action="append", default=[], metavar="REGIAO=ESPEC", help="textura de uma região (repetível)")

    cmd("reconhecer", "etapa 1: reconhece regiões, famílias, fronteiras e pontos (só pixels)",
        lambda s: s.add_argument("alvo", metavar="IMAGEM|PROJETO"), nome, fundir)
    cmd("modelar", "etapa 2: escala, mapa de texturas e relevo", proj, texs)
    cmd("finalizar", "etapa 3: análise, ajustes finais e STL", proj)
    cmd("tudo", "as três etapas em sequência", lambda s: s.add_argument("alvo", metavar="IMAGEM|PROJETO"), nome, fundir, texs)
    cmd("projetos", "lista os projetos do repositório")
    cmd("status", "estado de cada etapa (ok / desatualizada / ausente)", projopc)
    cmd("ver", "resumo do projeto", proj)
    cmd("regioes", "regiões numeradas, famílias e vizinhas", proj)
    cmd("relatorio", "o que cada etapa encontrou/decidiu", proj,
        lambda s: s.add_argument("etapa", nargs="?", help="1, 2 ou 3 (padrão: todas as que existem)"))
    cmd("estimar", "escala, triângulos e improduzíveis, sem gerar nada", proj)
    cmd("texturas", "lista as texturas disponíveis")
    cmd("parametros", "lista os parâmetros ajustáveis (para -s etapaN.nome=valor)")
    cmd("fundir", "funde regiões (desfazível)", proj, lambda s: s.add_argument("especs", nargs="+", metavar="ESPEC"))
    cmd("textura", "muda a textura de regiões (desfazível); sem argumentos, lista", proj,
        lambda s: s.add_argument("pares", nargs="*", metavar="REGIAO=ESPEC"))
    cmd("trocar", "troca as texturas de duas regiões (desfazível)", proj,
        lambda s: s.add_argument("a"), lambda s: s.add_argument("b"))
    cmd("fundo", "mostra ou define o fundo (lisa)", proj, lambda s: s.add_argument("refs", nargs="*", metavar="REGIAO|nenhuma|auto"))
    cmd("edicoes", "lista as edições salvas (mapa e texturas)", proj)
    cmd("desfazer", "tira a última edição", proj,
        lambda s: s.add_argument("--alvo", choices=["mapa", "textura"], help="qual lista (padrão: a edição mais recente)"))
    return p


# --------------------------------------------------------------------------------------------- #
# Texto para pessoas
# --------------------------------------------------------------------------------------------- #
def _estados(r: Dict) -> str:
    return " · ".join(f"{k.replace('etapa', 'etapa ')} {v}" for k, v in r["estados"].items())


def formatar(c: str, r: Dict) -> List[str]:
    L: List[str] = []
    if c == "reconhecer":
        L += [f"✓ {r['projeto']}: {r['resumo']}"] + [f"  {g['nome']:<22}{g['area_pct']:>6.2f}%" for g in r["regioes"]]
    elif c == "modelar":
        e = r["escala"]
        L += [f"✓ {r['projeto']}: escala {e['modo']} → {e['largura_mm']:g} mm de largura ({e['mm_por_pixel']:g} mm/px)"
              f"{' · RASCUNHO' if r['rascunho'] else ''}", f"  relevo: {r['relevo']}"]
        L += [f"  {n:<22}{r['texturas'][n]:<20}{r['classes'][n]}" for n in r["texturas"]]
        L += [f"  improduzível: {i['nome']} ({i['motivo']})" for i in r["improduziveis"]]
    elif c == "finalizar":
        a, m = r["analise"], r["malha"]
        L += [f"✓ STL: {r['stl']} ({r['stl_mb']:.1f} MB){' · RASCUNHO' if r['rascunho'] else ''}",
              f"  {a['largura_mm']:g} x {a['profundidade_mm']:g} x {a['altura_max_mm']:g} mm · {m['triangulos']:,} triângulos · "
              f"{m['volume_mm3']:.0f} mm³ · estanque: {'sim' if m['estanque'] else 'NÃO'}"]
    elif c == "tudo":
        L += [f"✓ {r['projeto']}: STL {r['stl']}"]
    elif c == "projetos":
        L += [f"{p['projeto']:<24}" + "  ".join(f"{k.replace('etapa', 'e')} {v:<13}" for k, v in p["estados"].items())
              + f"  STL {'✓' if p['stl'] else '—'}" for p in r["projetos"]] or ["(repositório vazio)"]
    elif c in ("status", "ver"):
        if "projetos" in r:
            return formatar("projetos", r)
        L += [f"{r['projeto']}: {_estados(r)} · STL {r['stl'] or '—'}"]
        if c == "ver":
            L += [r.get("resumo", ""), f"escala: {r.get('escala', {}).get('largura_mm', '?')} mm de largura "
                  f"({r.get('escala', {}).get('modo', '?')})",
                  f"edições: {len(r['edicoes']['mapa'])} no mapa, {len(r['edicoes']['texturas'])} nas texturas"]
    elif c == "regioes":
        for g in r["regioes"]:
            L.append(f"{g['id']:3d}  {g['nome']:<22} {g['familia']:<18}{g['area_pct']:>6.2f}%"
                     + ("  [moldura]" if g["toca_moldura"] else "") + ("  [fundo]" if g["fundo_reconhecido"] else ""))
            L.append("       vizinhas: " + (", ".join(v["regiao"] for v in g["vizinhas"]) or "—"))
    elif c == "estimar":
        e, s = r["estimativa"], r["escala"]
        L += [f"escala {s['modo']}: {s['largura_mm']:g} mm de largura ({s['mm_por_pixel']:g} mm/px)",
              f"grade {e['nos'][0]}x{e['nos'][1]} a {e['resolucao_mm']:g} mm · ~{e['triangulos']:,} triângulos · "
              f"~{e['stl_mb']:.0f} MB de STL · ~{e['memoria_mb']:.0f} MB de memória"]
        L += [f"[aviso] {w}" for w in e["avisos"]] + [f"improduzível: {i['nome']} ({i['motivo']})" for i in r["improduziveis"]]
    elif c == "texturas":
        L += [f"{t['id']:>3}  {t['nome']:<18}{t['descricao']}" for t in r["texturas"]]
    elif c == "parametros":
        L += [f"{k:<42}{json.dumps(v['padrao'], ensure_ascii=False)[:30]:<32}{v['ajuda'][:90]}" for k, v in r["parametros"].items()]
    elif c == "fundir":
        for f in r["fusoes"]:
            L.append(f"✓ {f['espec']}: " + "; ".join(" + ".join(g) for g in f["grupos"]) +
                     f"  →  {f['regioes_antes']} → {f['regioes_depois']} regiões")
        L.append(f"Obs.: {r['aviso']}.")
    elif c == "textura":
        L += [f"✓ {e['regiao']} = {e['textura']}" for e in r["editadas"]] or ["Texturas atuais:"]
        L += [f"  {n:<22}{s}" for n, s in r["texturas"].items()]
    elif c == "trocar":
        L.append(f"✓ {r['trocadas'][0]} ⇄ {r['trocadas'][1]}")
    elif c == "fundo":
        L.append(f"Fundo: {', '.join(r['fundo']) or 'nenhum'}")
    elif c == "edicoes":
        L += [f"mapa {i}. {e['op']} {e['arg']}  ({e['data']})" for i, e in enumerate(r["mapa"], 1)]
        L += [f"texturas {i}. {e['op']} {json.dumps(e['arg'], ensure_ascii=False)}  ({e['data']})" for i, e in enumerate(r["texturas"], 1)]
        L = L or ["Nenhuma edição salva."]
    elif c == "desfazer":
        L.append(f"✓ desfeito ({r['alvo']}): {r['desfeito']['op']} {json.dumps(r['desfeito']['arg'], ensure_ascii=False)}"
                 if r["desfeito"] else r["aviso"])
    for w in r.get("avisos") or []:
        L.append(f"[aviso] {w}")
    return L


# --------------------------------------------------------------------------------------------- #
def _json_default(o: Any):
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
    except ImportError:                                           # pragma: no cover
        pass
    raise TypeError(f"{type(o).__name__} não serializável")


def executar(args: argparse.Namespace, out: Callable[[str], None], err: Callable[[str], None]) -> Dict:
    """Roda o comando e devolve o dict da API (levanta ErroImgToStl)."""
    ajustes = list(args.ajustes)
    if args.largura is not None:
        ajustes.append(f"etapa2.width_mm={args.largura}")
    if args.resolucao is not None:
        ajustes.append(f"etapa2.resolution_mm={args.resolucao}")
    if args.ampliar is not None:
        ajustes.append(f"etapa3.ampliar_fator={args.ampliar}")
    log = None if args.quiet else (err if args.json else out)
    p = Programa(repositorio=args.repositorio, saidas=args.saidas, config=args.config, log=log)
    c = args.comando
    rasc = True if args.rascunho else None
    if c == "reconhecer":
        return p.reconhecer(args.alvo, nome=args.nome, fundir=args.fundir, ajustes=ajustes)
    if c == "modelar":
        return p.modelar(args.projeto, texturas=args.textura, rascunho=rasc, ajustes=ajustes)
    if c == "finalizar":
        return p.finalizar(args.projeto, ajustes=ajustes)
    if c == "tudo":
        return p.tudo(args.alvo, nome=args.nome, fundir=args.fundir, texturas=args.textura, rascunho=rasc, ajustes=ajustes)
    if c == "projetos":
        return Programa(repositorio=args.repositorio, saidas=args.saidas, config=args.config, ajustes=ajustes).projetos()
    if c == "status":
        return Programa(repositorio=args.repositorio, saidas=args.saidas, config=args.config, ajustes=ajustes).status(args.projeto)
    # os demais usam os ajustes na própria sessão
    p = Programa(repositorio=args.repositorio, saidas=args.saidas, config=args.config, ajustes=ajustes, log=log)
    if c == "ver":
        return p.ver(args.projeto)
    if c == "regioes":
        return p.regioes(args.projeto)
    if c == "relatorio":
        return p.relatorio(args.projeto, args.etapa)
    if c == "estimar":
        return p.estimar(args.projeto, ajustes=(["etapa2.rascunho=true"] if rasc else None))
    if c == "texturas":
        return p.texturas_disponiveis()
    if c == "parametros":
        return p.parametros()
    if c == "fundir":
        return p.fundir(args.projeto, *args.especs)
    if c == "textura":
        return p.textura(args.projeto, *args.pares)
    if c == "trocar":
        return p.trocar(args.projeto, args.a, args.b)
    if c == "fundo":
        return p.fundo(args.projeto, *args.refs)
    if c == "edicoes":
        return p.edicoes(args.projeto)
    if c == "desfazer":
        return p.desfazer(args.projeto, args.alvo)
    raise ErroUso(f"comando desconhecido: {c}")


def main(argv: Optional[List[str]] = None, out: Callable[[str], None] = print, err: Optional[Callable[[str], None]] = None) -> int:
    """Roda um comando. Devolve o código de saída (veja o topo deste arquivo). `out`/`err`: para onde vai o texto."""
    err = err or (lambda m: print(m, file=sys.stderr))
    argv = [ALIAS.get(argv[0], argv[0])] + list(argv[1:]) if argv else []
    parser = build_parser()
    if not argv:
        parser.print_help()
        return 0
    try:
        args = parser.parse_args(argv)
    except SystemExit as e:                                       # argparse já escreveu a mensagem no stderr
        return int(e.code or 0)
    try:
        r = executar(args, out, err)
    except ErroImgToStl as e:
        if args.json:
            out(json.dumps({"ok": False, "comando": args.comando, "erro": str(e), "codigo": e.codigo}, ensure_ascii=False))
        else:
            err(f"Erro: {e}")
        return e.codigo
    except Exception as e:                                        # erro inesperado: não deixa a pilha quebrar quem chama
        if args.json:
            out(json.dumps({"ok": False, "comando": args.comando, "erro": f"{type(e).__name__}: {e}", "codigo": 1}, ensure_ascii=False))
        else:
            err(f"Erro inesperado: {type(e).__name__}: {e}")
        return 1
    if args.json:
        out(json.dumps(r, ensure_ascii=False, default=_json_default))
    elif args.comando == "relatorio":
        out(Programa(repositorio=args.repositorio, saidas=args.saidas, config=args.config)
            .relatorio_texto(args.projeto, args.etapa).rstrip())
    else:
        if not args.quiet:
            r = {**r, "avisos": []}                               # o andamento já mostrou os avisos
        for linha in formatar(args.comando, r):
            out(linha)
    return 0
