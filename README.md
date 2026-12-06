# img_to_stl

Imagem → **etapa 1: reconhecimento** (regiões, famílias, fronteiras e pontos, só em pixels) → **etapa 2: escala, mapa de texturas e relevo** → **etapa 3: análise, ajustes finais e STL** para impressão 3D.

## Instalação
```
pip install -r requirements.txt     # numpy, scipy, opencv-python, Pillow
```

## Em 30 segundos
```
python -m img_to_stl tudo mapa.png                    # as três etapas: saidas/mapa.stl
python -m img_to_stl reconhecer mapa.png              # (1) só o reconhecimento
python -m img_to_stl modelar mapa --largura 150       # (2) escala + texturas + relevo
python -m img_to_stl finalizar mapa --ampliar 1.2     # (3) análise, ajustes e STL (SEMPRE gravado aqui)
python -m img_to_stl -h                               # todos os comandos
```
`1`, `2` e `3` valem como apelidos (`python -m img_to_stl 2 mapa`). Sem argumentos, num terminal, abre o menu interativo (`python run.py` também).

## As etapas e o que passa entre elas
| Etapa | Faz | Grava | Muda de escala sem refazer? |
|---|---|---|---|
| **1 · reconhecer** | só a imagem, nada físico: regiões, famílias, fronteiras, pontos, negativos. Tudo em **pixels** (y para baixo); limites em **% da imagem** | `etapa1_reconhecimento/resultado.json` (`versao: 2`, `unidade: "px"`) + `rotulos.png` | — (é a base) |
| **2 · modelar** | **2.0** escala (px→mm) e mapa de texturas · **2.1** edições (fundir, trocar texturas) · **2.2** povoa o mapa → relevo | `etapa2_texturas/texturas.json`, `relevo.npz`, prévia e relatório | sim: a etapa 1 não é tocada |
| **3 · finalizar** | análise, ajustes finos, escala final (`ampliar tudo`) e **o STL** | `saidas/<nome>.stl`, `etapa3_finalizacao/analise.json` | sim: o relevo não é tocado |

- **Escala (2.0).** `etapa2.scale_mode`: `largura` (padrão, usa `width_mm`) · `fator` (mm por pixel) · `menor_trecho` (a região mais fina passa a ter *n* mm) · `caber` (a maior peça que cabe na mesa `bed_mm`).
  A textura **mantém o tamanho físico** ao mudar a escala (é isso que `modelar --largura` faz). `finalizar --ampliar F` é outra coisa: multiplica a malha inteira, textura inclusa.
- **Improduzíveis.** Na escala escolhida, regiões menores que `min_region_area_mm2` (ou mais finas que o cordão) são listadas. Com `unproducible_policy = "fundir"` cada uma é fundida na vizinha mais parecida, como edição desfazível; ou à mão: `fundir PROJETO improduziveis`.
- **Estimativa e rascunho.** `estimar PROJETO` diz triângulos, memória e tamanho do STL **antes** de gerar (e `modelar` avisa acima de `max_triangles_warn`). `--rascunho` usa grade de 0,3 mm e grava `<nome>_rascunho.stl`, sem mexer no STL de verdade.
- **Estado de cada etapa.** `projeto.json` guarda as impressões digitais de entradas e parâmetros: `status` mostra `ok`, `desatualizada` (algo mudou depois, ou uma etapa anterior mudou) ou `ausente`. A semente do k-means também fica lá: mesma imagem, parâmetros e semente = mesmo resultado, byte a byte.
- Projetos antigos (resultado em mm) migram para pixels ao ler; parâmetros antigos (`*_mm`, `width_mm` na etapa 1) são convertidos para % sozinhos. Pontos por arquivo usam `x_px, y_px` (pixels da imagem original).

## Usar de dentro de outros programas
Os comandos foram feitos para serem chamados por scripts e programas, sem terminal interativo:
```
python -m img_to_stl tudo mapa.png --json              # um único documento JSON no stdout; o andamento vai para o stderr
python -m img_to_stl status mapa --json                # {"estados": {"etapa1": "ok", "etapa2": "desatualizada", ...}}
python -m img_to_stl modelar mapa -s etapa2.width_mm=150 -s etapa2.scale_mode=largura --json
```
- **`--json`**: stdout traz **só** o JSON (um documento por comando). `-q` silencia o andamento.
- **Códigos de saída**: `0` ok · `2` uso inválido (parâmetro que não existe, argumento errado) · `3` projeto, imagem ou etapa anterior que falta · `4` operação impossível (fusão sem o que fundir, textura inválida) · `1` erro inesperado.
  Com `--json`, o erro também vem no documento: `{"ok": false, "erro": "...", "codigo": 3}`.
- **Ajustar qualquer parâmetro**: `-s etapaN.nome=valor` (repetível; o valor é JSON: `-s etapa1.ignore_color=[255,255,255]`). Atalhos: `--largura`, `--resolucao`, `--rascunho`, `--ampliar`. A lista completa: `python -m img_to_stl parametros --json`. Chave que não existe dá erro `2` (nada de erro de digitação silencioso). O que vale sobre o que o projeto gravou é o que você passa agora.
- **Onde ficam as coisas**: `-o REPOSITORIO`, `--saidas PASTA`, `--config arquivo.json`.
- **Em Python**, a mesma coisa sem subprocesso (os comandos são só uma casca sobre ela):
```python
from img_to_stl.api import Programa, ErroNaoEncontrado

p = Programa(repositorio="repositorio", saidas="saidas", ajustes={"etapa2.width_mm": 150})
p.reconhecer("mapa.png")                        # -> dict: projeto, regioes, estados...
p.fundir("mapa", "menores=0.5")                 # edição desfazível
p.textura("mapa", "3=ondas/3(1.5)")             # edição desfazível
p.modelar("mapa")                               # -> escala, estimativa, improduziveis, texturas, classes
r = p.finalizar("mapa", ajustes={"etapa3.ampliar_fator": 1.2})
print(r["stl"], r["analise"]["avisos"])         # caminho do STL e avisos de impressão
```
  Todo método devolve um `dict` serializável em JSON; os erros são `ErroUso` (2), `ErroNaoEncontrado` (3) e `ErroProcessamento` (4), cada um com `.codigo`.

## Comandos
| Comando | O que faz |
|---|---|
| `reconhecer IMAGEM\|PROJETO` · `1` | etapa 1 (com projeto, refaz o reconhecimento da imagem guardada). `--fundir ESPEC` aplica fusões iniciais |
| `modelar PROJETO` · `2` | etapa 2. `--textura REGIAO=ESPEC` (repetível), `--largura`, `--resolucao`, `--rascunho` |
| `finalizar PROJETO` · `3` | etapa 3. `--ampliar F`; `-s etapa3.escala_z=0.8`, `-s etapa3.espelhar_x=true` |
| `tudo IMAGEM\|PROJETO` | as três (com projeto, refaz a 2 e a 3) |
| `projetos` · `status [PROJETO]` · `ver PROJETO` | o que existe e em que estado |
| `regioes PROJETO` | regiões numeradas, família, área e **quem faz fronteira com quem** |
| `relatorio PROJETO [1\|2\|3]` | o que cada etapa encontrou/decidiu (texto, ou JSON com `--json`) |
| `estimar PROJETO` | escala, triângulos, memória, STL e improduzíveis, sem gerar nada |
| `fundir PROJETO ESPEC...` | `3,7` · `familia` · `parecidas=8` · `menores=0.5` · `cor=verde,lilas` · `improduziveis` |
| `textura PROJETO REGIAO=ESPEC...` · `trocar PROJETO A B` · `fundo PROJETO [REGIAO\|nenhuma\|auto]` | edições do mapa de texturas |
| `edicoes PROJETO` · `desfazer PROJETO [--alvo mapa\|textura]` | lista / tira a última edição (por padrão, a mais recente das duas listas) |
| `texturas` · `parametros` | as texturas disponíveis · os parâmetros ajustáveis |

Também continuam valendo o menu interativo (`python run.py`, interface principal ou auxiliar com `--interface auxiliar`), `python -m img_to_stl imagem.png [--auto] [--etapa 1|2|3|tudo]` e `python -m img_to_stl projeto NOME AÇÃO`.

## Editar o mapa (nada é reescrito, tudo se desfaz)
- **Fusões** (mapa da etapa 1 → 2): entram em `edicoes.json`, uma lista ordenada reaplicada sobre o resultado **original** da etapa 1, que nunca é reescrito.
  Se a etapa 1 for refeita e o resultado mudar, a lista antiga não é reaplicada (vira `edicoes.json.antigo`): os números das regiões já não valem.
- **Texturas** (2.1): `texturas.base.json` guarda a sugestão da etapa 2.0 como saiu; as edições (`textura`, `trocar`, `fundo`) entram em `edicoes_texturas.json`; `texturas.json` é a base + edições (o que a etapa 2.2 lê).
  Se você editar o `texturas.json` à mão, a mudança é detectada na próxima operação e entra na lista como edição `manual` — nada se perde e dá para desfazer passo a passo.
  Mudou o mapa (fusão, desfazer)? As texturas antigas não valem mais: o arquivo vira `.antigo` e sai uma nova sugestão.
- Critérios de fusão: `familia` (irmãs que se tocam; `familia=2` só a 2) · `parecidas=8` (vizinhas com ΔE < 8, as mais parecidas primeiro) · `menores=0.5` (regiões com menos de 0,5 % da área da imagem vão para a vizinha mais parecida) ·
  `cor=verde,lilas` (cada cor numa região; `cor=verde+lilas` as duas juntas) · números ou nomes (`3,7`, `03_verde 07_azul`). No terminal interativo, os critérios mostram o plano (ex.: 7 → 6 regiões) e deixam mudar o limite (`l`) ou cancelar (`c`).
  A região fundida soma as áreas e usa a cor média; nomes, famílias, fronteiras e pontos tríplices são refeitos (pontos de interesse ficam).

## Fundo e região lisa
- **A lisa pertence de preferência ao fundo.** Fundo = a maior região que **toca a moldura** e ocupa pelo menos `fundo_min_pct` % da imagem (padrão 25). Se nenhuma atende, **não há fundo** e a lisa vira uma textura comum: entra no fim do pool (menos prioritária) e vizinhas nunca a repetem. `smooth_region = nenhuma` a desliga.
  Cada região recebe uma classe e o motivo, visíveis em `relatorio PROJETO 2`: `lisa` (fundo), `auto` (comum) ou `manual`.
- Fundo escolhido: `fundo PROJETO 3` (ou `nenhuma`, ou `auto` = o reconhecido pela cor na etapa 1 / `ignore_color`). Vira `lisa/0` e, na base `silhueta`, fica de fora da placa. `etapa2.smooth_region` = `auto` (regra acima), `nenhuma` ou o nome/número de uma região.
- **Vizinhas nunca repetem textura.** Num mapa plano, 4 texturas bastam (o alocador avisa se `default_textures` tiver menos); escolhas manuais podem repetir, mas avisam.
- **Ressalto (desativado).** Há um pós-passo `aplicar_ressalto` com pool próprio de texturas (`ressalto_plano`, `ressalto_1ranhura`, `ressalto_2ranhuras`), que não toca fundo nem escolhas manuais e também respeita vizinhas. Está **desligado** (`RESSALTO_ATIVO = False` em `mapa_texturas.py`): ligado ou não, hoje devolve o mapa como veio.

## Texturas disponíveis
A lista completa, com os parâmetros de cada uma, fica em **`texturas_disponiveis.txt`** (pasta principal). **Atualizar texturas** (releitura da pasta de texturas próprias, conferência de cada arquivo e regravação da lista): no menu inicial, `3) Texturas` (mostra a lista e tem a opção `a` = atualizar),
ou `python -m img_to_stl --atualizar-texturas [PASTA]` (padrão: a pasta `texturas/`). Arquivos fora do padrão `<id>_<nome>.stl|png` ou ilegíveis viram aviso.
A pasta usada fica em `texture_dir` e vale nas próximas execuções. `--list-textures` só mostra a lista no terminal.
Todas periódicas em tile de 10 mm (continuam sem emenda entre regiões). `0` (lisa) vai para o **fundo** (regra em *Fundo e região lisa*); sem fundo, é textura comum; em qualquer caso você pode escolher `lisa/0` à mão.
| id | nome | descrição |
|---|---|---|
| `0` | lisa | sem relevo: superfície lisa |
| `1` | linhas diagonais | linhas diagonais a 45° |
| `2` | X's | X grande em cada célula, com mini-X entre eles |
| `3` | ondas | ondas tortinhas, em fileiras |
| `4` | escamas | escamas sobrepostas (arcos) |
| `5` | losangos | losangos em pirâmide |
| `6` | pontos | cúpulas pequenas em grade |
| `7` | xadrez | quadrados altos e baixos alternados |
| `8` | grade | traços cruzados na horizontal e vertical |
| `9` | zigue-zague | traços em V, como espinha de peixe |
| `10` | aneis | anéis concêntricos com ponto central |
| `11` | tijolos | tijolos em fileiras desencontradas |
| `12` | colinas | ondulado suave nos dois sentidos |

Parâmetros próprios de cada uma em `texture_params` (ex.: `{"6": {"pitch": 5.0, "diameter": 2.4}}`): 2 `mini_ratio`, `corner_height` · 6 `pitch`, `diameter` ·
7 `cell`, `bevel` · 8 `pitch`, `width` · 9 `pitch`, `amp`, `period`, `width` · 10 `cell`, `radius`, `width` · 11 `brick_w`, `brick_h`, `mortar`, `bevel` · 12 `period`.
Valores de passo/célula devem dividir 10 mm para o tile fechar. Prévia de todas: `examples/texturas_preview.png`.

### Especificação de textura: `nome/numero(distorções)`
Como uma função: textura e distorções entre parênteses, em ordem ou por nome.
```
ondas/3                          textura 3, sem distorção          (também vale só "3" ou só "ondas")
ondas/3(1.5)                     escala 1,5
ondas/3(1.5, 2, 30)              escala 1,5 · alongada 2x na direção de 30°
escamas/4(escala=0.8, amp=0.9)   por nome, ordem livre; amp = altura própria (mm)
lisa/0                           sem textura
```
Ordem posicional: `escala, alongar, angulo, cisalhar, rotacao, desloc_x, desloc_y, onda_amp, onda_comp`; mais `amp` (só por nome).
Texturas: veja a tabela abaixo (ou `python -m img_to_stl --list-textures`); `>= 100` = as suas (pasta `--texture-dir`).

### `texturas.json` (arquivo de geração)
```json
{"regioes":  {"00_azul": "ondas/3", "01_verde_1": "escamas/4(escala=1.5)"},
  "familias": {"familia_01_verde": "linhas_diagonais/1"}}
```
`familias` vale para as regiões irmãs sem linha própria em `regioes`. Erros dizem qual linha está errada.
Depois de editar à mão, `modelar` usa o arquivo como está; a edição entra na lista e pode ser desfeita (ver *Editar o mapa*).
Por comando: `textura PROJETO 3=ondas/3(1.5,2,30)`.


## Texturas no CAD (FreeCAD ↔ Python)
- **Exportar modelos:** `python -m img_to_stl --export-textures texturas_modelo` (tile 10×10 mm em STL, PNG e JSON; já em `texturas_modelo/`).
- **Editar:** abra o STL no FreeCAD ou pinte o PNG (preto = baixo, branco = alto; tornar contínuo/seamless).
- **Trazer de volta:** exporte STL (mesh) para `texturas/100_meu_padrao.stl` (id ≥ 100) e use `--texture-dir texturas` e `"100_meu_padrao/100"` (ou `100`) no `texturas.json`.
- Regras do STL: XY = plano do tile; Z para cima, mm; fundo plano; topo sem cavidades; bordas que se encaixam.


## Pastas: repositório e saídas
```
repositorio/<nome_da_imagem>/        um projeto por imagem (tudo sobre ela)
  identificacao.txt   projeto.json   imagem_original.<ext>
  edicoes.json                       fusões, em ordem (desfazíveis)
  etapa1_reconhecimento/
    parametros.json  resultado.json  rotulos.png  previa.png  parametros_e_resultados.txt
    negativos/                       regiões, famílias, fronteiras e pontos (1 px = 1 px da imagem)
  etapa2_texturas/
    parametros.json                  escala e demais parâmetros usados (editável)
    texturas.base.json  edicoes_texturas.json  texturas.json     a sugestão, as edições e o mapa em vigor (editável)
    relevo.npz                       o resultado da etapa 2, que a etapa 3 lê
    previa_relevo.png  relatorio.txt  relatorio.json
  etapa3_finalizacao/
    parametros.json  analise.json  relatorio.txt

saidas/<nome_da_imagem>.stl          só os STL prontos (gravados sempre pela etapa 3; sem cópia no projeto: um STL fino pode ter 100–200 MB)
```
Mudar de pasta: `-o PASTA` e `--saidas PASTA`, ou `base_dir` / `stl_dir` no JSON. Gerar de novo sobrescreve o STL de mesmo nome.

## Parâmetros: onde mudar (o de baixo vence o de cima)
1. `etapa1_reconhecimento/parametros.py`, `etapa2_texturas/parametros.py` — padrões, comentados um a um.
2. `--config arquivo.json` (ver `config_exemplo.json`) ou os `parametros.json` / `texturas.json` da pasta do projeto.
3. Linha de comando (`-s etapaN.nome=valor`, `--largura`, `--resolucao`...) ou o modo interativo.

## Estrutura do código
| Pasta / arquivo | Conteúdo |
|---|---|
| `etapa1_reconhecimento/` | `config.py` (`Etapa1Config`), `leitor.py` (`ImageReader`), `fusao.py`, `fronteiras.py`, `cores.py`, `pontos.py`, `modelos.py` (`PlanarMap` em pixels), `relatorio.py` |
| `etapa2_texturas/` | `config.py` (`Etapa2Config`), `mapa_fisico.py` (px→mm, o único lugar da conversão), `mapa_texturas.py` (2.0: escala, improduzíveis, `classificar`, ressalto, estimativa), `atribuicao.py`, `edicoes_texturas.py` (2.1), `relevo.py` (2.2), `texturas_arquivo.py`, `stl.py`, `relatorio.py`, biblioteca de texturas |
| `etapa3_finalizacao/` | `config.py` (`Etapa3Config`), `pipeline.py` (análise, ajustes, STL) |
| `comum/` | `etapa.py` (contrato das etapas), `manifesto.py` (`projeto.json`), `edicoes.py` (lista de edições) |
| `api.py` | **API Python** (`Programa`), base de tudo o que o terminal faz |
| `comandos.py` | comandos de terminal (`--json`, códigos de saída) |
| `config.py`, `pipeline.py` | `PipelineConfig`, `ImageToStl` (orquestra as três etapas) |
| `cli.py`, `cli_projeto.py`, `interativo.py`, `cli_auxiliar.py` | entrada do terminal, comando antigo `projeto NOME AÇÃO`, menu interativo e interface auxiliar |

Nova textura: herde de `Texture`, implemente `height(x, y)` (0..1, x/y em mm), defina `texture_id`, `name` e `description` e registre com `TextureLibrary.register` (ela aparece sozinha na lista).

## Limites e futuro
- A grade é regular: áreas lisas também geram triângulos. A base "silhueta" gera mais triângulos por célula (topo + fundo); aumente `resolution_mm` ou use `--rascunho`.
- Regiões de mesma cor não vizinhas são regiões separadas (mas ficam na mesma família).
- Pensado para imagens de áreas de cor definidas (mapas, ilustrações). Fotos precisam de `max_regions` baixo.
- Ainda não existe: ativar o ressalto e as ranhuras; dividir a peça em placas com furos de montagem (modelos maiores que a mesa).

Testes: `python -m pytest tests` (separados por etapa: `tests/etapa1`, `etapa2`, `etapa3`, `integracao`).

## Anexo — Referência de parâmetros
Os mesmos nomes valem nos JSON (`parametros.json`, `--config`) e em `-s etapaN.nome=valor`.

### Etapa 1 (`Etapa1Config`) — só a imagem: nada em mm
Comprimentos em **% da largura da imagem**, áreas em **% da área da imagem**, espessuras de linha em pixels do original: os mesmos valores servem para uma foto de qualquer tamanho.

| Parâmetro | Padrão | O que faz |
|---|---|---|
| `work_max_px` | `1200` | Lado maior (pixels) da imagem usada nos cálculos. Maior = contornos mais finos, mais lento. |
| `denoise_iterations` | `2` | Passadas do filtro bilateral que suaviza cores sem borrar bordas. 0 desliga. |
| `denoise_sigma_color` | `25.0` | Quanto dois tons podem diferir e ainda serem misturados pelo filtro. |
| `denoise_sigma_space` | `7.0` | Tamanho (pixels) da vizinhança do filtro. |
| `n_color_clusters` | `16` | Cores iniciais do k-means, antes das fusões. Mantenha >= max_regions. |
| `color_tolerance` | `10.0` | Grau de semelhança (delta E, Lab): vizinhas mais parecidas que isso viram uma região. |
| `max_regions` | `12` | Teto de regiões; se houver mais, funde as mais parecidas até caber. |
| `min_region_area_pct` | `0.2` | Regiões menores (% da área da imagem) são absorvidas pela vizinha de cor mais próxima. |
| `min_region_thickness_pct` | `1.0` | Traços/regiões mais finos que isso (% da largura da imagem) são apagados e preenchidos pela vizinhança. 0 = desligado. |
| `ignore_color` | `null` | Cor RGB de fundo, ex.: [255, 255, 255]. null = nenhuma. |
| `ignore_tolerance` | `15.0` | Quão próxima (delta E) uma região precisa ser de ignore_color para contar como fundo. |
| `family_tolerance` | `25.0` | Regiões com delta E menor que isso (vizinhas ou não) são 'irmãs' (mesma família). 0 = sem famílias. |
| `min_border_length_pct` | `4.0` | Fronteira mais curta que isso (% da largura) é encolhida: as duas junções viram uma só. |
| `smooth_sigma_pct` | `0.5` | Suavização das curvas (% da largura). Maior = mais redondo. |
| `simplify_tol_pct` | `0.12` | Simplificação Douglas-Peucker (% da largura). Maior = menos pontos na curva. |
| `outer_frame` | `true` | true = fronteira também em volta de toda a peça. |
| `triple_min_regions` | `3` | Nº mínimo de regiões que se encontram num ponto tríplice (3 = junção em Y). |
| `triple_merge_dist_pct` | `1.5` | Junções mais próximas que isso (% da largura) viram um ponto só. |
| `point_markers` | `[]` | Marcadores de pontos de interesse na imagem: [{"classe": "capital", "cor": [255,0,0], "tolerancia": 30}]. |
| `points_file` | `null` | Arquivo .json/.csv com pontos de interesse (classe, nome, x_px, y_px da imagem original). null = nenhum. |
| `marker_max_area_pct` | `1.0` | Manchas de cor maiores que isso (% da área da imagem) não são tratadas como marcador. |
| `negatives_line_px` | `5` | Espessura (pixels) da linha nas imagens de fronteiras. |
| `negatives_point_radius_px` | `12` | Raio (pixels) da marca de cada ponto nas imagens de pontos. |
| `random_seed` | `0` | Semente do k-means: o mesmo valor repete o mesmo resultado. |

### Etapa 2 (`Etapa2Config`) — medidas em mm; `width_mm` é a escala
| Parâmetro | Padrão | O que faz |
|---|---|---|
| `width_mm` | `100.0` | Largura final da peça em mm; a altura segue a proporção da imagem. É a escala do modelo: a etapa 1 não a conhece. |
| `scale_mode` | `"largura"` | Como a escala é decidida: 'largura' (usa width_mm), 'fator' (scale_value = mm por pixel), 'menor_trecho' (a região mais fina passa a ter scale_value mm) ou 'caber' (a maior peça que cabe em bed_mm). |
| `scale_value` | `null` | Valor do modo de escala: mm por pixel (fator) ou mm do menor trecho (menor_trecho). Ignorado nos outros modos. |
| `bed_mm` | `[220.0, 220.0]` | Mesa de impressão [largura, altura] em mm, usada no modo 'caber' (já desconta o cordão da moldura). |
| `min_region_area_mm2` | `0.0` | Exclusão física: região com menos área (mm²), na escala escolhida, é improduzível. 0 = desligado. |
| `unproducible_policy` | `"avisar"` | Improduzíveis: 'avisar' (só lista) ou 'fundir' (funde na vizinha mais parecida, como edição desfazível). |
| `rascunho` | `false` | true = modo rascunho: grade grossa (0,3 mm) para conferir rápido; o STL sai como <nome>_rascunho.stl. |
| `max_triangles_warn` | `8000000` | Avisa (só avisa) se o STL previsto passar deste número de triângulos. |
| `resolution_mm` | `0.1` | Passo da grade (mm). Menor = mais detalhe e STL maior (100x100 mm a 0,1 = ~200 MB; teste com 0,2-0,3). |
| `base_thickness_mm` | `1.0` | Espessura (mm) da placa lisa sob todo o relevo. Deve ser > 0. |
| `base_mode` | `"retangular"` | 'retangular' = placa inteira; 'silhueta' = a base segue o contorno das regiões escolhidas (o resto fica de fora). |
| `base_regions` | `null` | Modo silhueta: ids das regiões que formam a base. null = todas as que não são fundo. |
| `frame_cord` | `true` | true = cordão também em volta de toda a peça (moldura). |
| `background_regions` | `null` | Regiões de FUNDO (lisas; fora da base 'silhueta'). null = as reconhecidas na etapa 1 (cor de fundo); lista de nomes ou números = só estas; [] = nenhuma. |
| `texture_amplitude_mm` | `0.6` | Altura (mm) dos relevos de textura acima da base. |
| `ridge_profile` | `"triangular"` | Seção dos traços: 'triangular' (ponta arredondada) ou 'round'. |
| `apex_round_mm` | `0.1` | Raio (mm) do arredondamento da ponta triangular. 0 = ponta viva. |
| `default_textures` | `[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]` | Texturas usadas na SUGESTÃO inicial (texturas.json). Lista completa: python -m img_to_stl --list-textures. A lisa (0) não entra aqui: só o fundo é lisa (veja smooth_region). |
| `smooth_region` | `"auto"` | Lisa automática: 'auto' = só o fundo (maior região que toca a moldura com >= fundo_min_pct % da área; sem fundo, nenhuma é lisa); 'nenhuma'; ou nome/número de uma região escolhida como fundo lisa. |
| `fundo_min_pct` | `25.0` | Área mínima (% da imagem) para a maior região que toca a moldura contar como FUNDO (a única lisa automática). |
| `texture_dir` | `null` | Pasta com texturas de CAD/PNG '<id>_<nome>.stl/png' (id >= 100). null = nenhuma. |
| `min_feature_warn_mm` | `0.4` | Avisa se o menor traço, após distorção, ficar menor que isso (mm). |
| `texture_params` | `{}` | Parâmetros próprios por textura, ex.: {"2": {"mini_ratio": 0.625}}. Nomes por textura no README. |
| `border_width_mm` | `1.0` | Largura (mm) do cordão da fronteira. |
| `border_height_mm` | `1.2` | Altura (mm) do cordão (semi-elipse). Ignorada se border_semicircle = true. |
| `border_semicircle` | `false` | true = semicírculo perfeito (altura = largura/2). |
| `border_exclusion_mm` | `1.0` | Faixa sem textura de cada lado, contada a partir da BORDA do cordão. |
| `exclusion_fade_mm` | `0.3` | Rampa suave (mm) na saída da exclusão. 0 = degrau. |
| `exclusion_texture_scale` | `0.5` | Escala da textura reduzida na zona de exclusão (0,5 = metade). 0 = faixa lisa. |
| `exclusion_texture_height_factor` | `0.6` | Altura da textura reduzida relativa à normal (0,6 = 60%). |
| `point_height_mm` | `1.4` | Altura (mm) do ponto acima da base. |
| `point_size_mm` | `1.2` | Diâmetro (círculo) ou lado (quadrado/triângulo), em mm. |
| `point_flank_mm` | `0.4` | Largura (mm) da rampa inclinada em volta da forma do ponto. |
| `point_exclusion_mm` | `1.0` | Raio (mm) sem textura a partir do CENTRO do ponto. |
| `point_shape` | `"circle"` | Forma padrão dos pontos: circle, square ou triangle. |
| `point_shape_by_class` | `{"triplice": "triangle", "multiplo": "square"}` | Forma por classe de ponto, ex.: {"capital": "circle", "triplice": "triangle"}. |
| `model_triple_points` | `false` | true = pontos tríplices viram relevo (desligado por padrão). |
| `model_multiple_points` | `false` | true = pontos de 4+ regiões viram relevo (desligado por padrão). |

### Etapa 3 (`Etapa3Config`) — ajustes finais (os padrões não mudam nada)
| Parâmetro | Padrão | O que faz |
|---|---|---|
| `ampliar_fator` | `1.0` | Escala final 'ampliar tudo': multiplica a malha inteira (largura, altura e relevo, incluindo o tamanho das texturas). 1 = sem mudança. Para manter o tamanho físico das texturas ao mudar a peça, refaça a etapa 2 com outra escala. |
| `escala_z` | `1.0` | Ajuste fino: multiplica só as alturas (z). 1 = sem mudança. A base também cresce; para mudar só o relevo, use texture_amplitude_mm na etapa 2. |
| `espelhar_x` | `false` | true = espelha a peça no eixo X (útil para moldes e carimbos). |
| `altura_camada_mm` | `0.2` | Altura de camada da sua impressora (mm): a análise avisa se as texturas ficarem com menos de 2 camadas. |
| `largura_max_mm` | `0.0` | Mesa de impressão, largura (mm): a análise avisa se a peça não couber. 0 = não confere. |
| `altura_max_mm` | `0.0` | Mesa de impressão, profundidade (mm): a análise avisa se a peça não couber. 0 = não confere. |

### Distorções de textura (em `texturas.json`)
| Nome (posição) | Padrão | Efeito |
|---|---|---|
| `escala` (1) | 1 | >1 amplia, <1 reduz o padrão |
| `alongar` (2) | 1 | alonga ao longo de `angulo` |
| `angulo` (3) | 0 | direção do alongamento (°) |
| `cisalhar` (4) | 0 | inclina o padrão |
| `rotacao` (5) | 0 | gira (°, anti-horário) |
| `desloc_x`, `desloc_y` (6, 7) | 0 | desloca o padrão (mm) |
| `onda_amp`, `onda_comp` (8, 9) | 0 / 20 | ondula o padrão: amplitude e comprimento de onda (mm) |
| `amp` (só por nome) | `texture_amplitude_mm` | altura própria da região (mm) |

A distorção é geométrica: a largura dos traços muda junto. Para manter a largura e mudar só o espaçamento use `texture_params`
(ex.: `{"2": {"mini_ratio": 0.625}}`). O código avisa se algum traço ficar menor que `min_feature_warn_mm`.
