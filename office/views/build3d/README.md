# build3d: o prédio gerado no Blender (Fase 1, tarefa ai-office/T-0020)

Método aprovado pelo fundador para substituir as primitivas de código das v2 a v5:
o **Blender (bpy + Cycles)** gera a arquitetura por código, posiciona modelos reais (Poly Haven, CC0),
**pré-calcula a luz** (bake de luz direta + indireta em lightmaps no 2º UV) e exporta **GLB**.
O **three.js r160** (`office/views/prototype/phase1.html`) carrega o GLB e põe por cima o que é vivo:
pessoas, placas, fichas, duplo clique para entrar, forro só no modo Andar e reflexos (sondas HDR).

Escopo da Fase 1: **um trecho** do prédio (átrio de 7,8 m, mezanino a 3,8 m com a Direção, escada
com patamar, Automação & Tecnologia, Dados & IA e lounge). O prédio inteiro é a Fase 2, depois da
validação do fundador.

## Arquivos
- `fetch_assets.py`: baixa os assets CC0 da Poly Haven (API pública) para uma pasta **fora** do repositório
  e grava `manifest.json` com a origem de cada um.
- `build_phase1.py`: monta a cena, faz o bake, renderiza as sondas e o fundo, exporta tudo.
- Licença e origem de cada asset: `office/views/prototype/ASSETS.md`.

## Como reproduzir
Precisa de um Python com o módulo `bpy` (Blender 5.x). Nesta sessão: `scratchpad/blender-venv/bin/python`.

```bash
python3 office/views/build3d/fetch_assets.py /caminho/rascunho/assets
PY=/caminho/blender-venv/bin/python
# teste rápido do pipeline (~1 min, lightmaps 512 px, 8 amostras)
$PY office/views/build3d/build_phase1.py --assets /caminho/rascunho/assets --out /tmp/p1 --cache /tmp/p1c --quick
# versão publicada (~40 min em 4 CPUs): lightmaps 2048 px, 48 amostras + denoiser OIDN, render ideal
$PY office/views/build3d/build_phase1.py --assets /caminho/rascunho/assets --out office/views/prototype \
    --cache /caminho/rascunho/cache --samples 48 --lm 2048 --probe-samples 48 --ideal --ideal-samples 128
```
Opções úteis: `--test-cam ref|over|close|walk` (render Cycles rápido de uma câmera, sem bake),
`--ideal-only` (só o render ideal), `--skip-bake` (reaproveita lightmaps já gravados).

## Como funciona a luz
- Luzes: linhas no forro (luzes de área), focos sobre lounge, canteiro e totem, downlights sob a laje,
  LED na borda da laje e sob cada degrau, lâmpadas das salas, pendentes; cor 3300 a 3800 K. O HDRI
  noturno (`shanghai_bund`) entra pelas fachadas de vidro.
- Os LEDs aparentes só aparecem para a câmera e reflexos; a luz real vem das luzes de área (bake limpo).
- Bake `DIFFUSE` (direta + indireta, sem cor) em 5 atlas: piso, arquitetura, mobiliário grande, forro e
  fachada da frente. O denoiser OIDN do Cycles limpa o ruído (truque: o lightmap é renderizado como
  um plano emissivo numa câmera ortográfica). Gravado em WebP sRGB 8 bits com faixa `VMAX`.
- No three.js: `lightMap` no canal 1 (`uv1`), `lightMapIntensity = π × VMAX`, sem luz difusa do
  ambiente nas superfícies com lightmap (só o reflexo especular, atenuado pelo próprio lightmap).
  O mobiliário pequeno (cadeiras, monitores, plantas, modelos da Poly Haven) usa a sonda HDR mais
  próxima (átrio, Automação, Dados & IA, mezanino), renderizada no Cycles.
- Tom: AgX nos dois lados (Blender e three.js r160).

## Camadas (userData do glTF)
- `layer: "ceiling"`: forro, vigas, tetos das salas, linhas de luz do forro, pendentes da Direção.
  Escondido na visão geral e na aproximação; aparece no modo Andar e no ângulo da referência.
- `layer: "front"`: fachada da frente (lado da câmera). Só aparece no modo Andar.
- `role: "walk"`: pisos, laje e degraus (o modo Andar segue a altura deles; degrau máximo 0,5 m).
- `collide: 1`: paredes, vidros, guarda-corpos, pilares, mobiliário grande.

## Verificação
`npm test` inclui `tests/prototype-phase1.test.js` (tamanho dos arquivos, GLB sem Draco/KTX2, 2º UV
nos lightmaps, referências entre página, JSON e arquivos, pessoas do registro e mesas = pessoas + 1).

## Correção da Fase 1, etapa 1 (T-0021): `build_phase1b.py`
Look-dev só no Blender (Cycles), **sem exportação para o navegador**. A cena foi refeita pela direção de
arte de `office/views/reference/alvo-fase1-v2.webp`: base escura com poucas fontes quentes (2700–3300 K),
piso de porcelanato grafite acetinado (cor + rugosidade + normal da Poly Haven, rugosidade 0,03–0,12
vinda do mapa), forro escuro com vigas e lineares suspensas, laje grossa com sanca, salas de vidro com
cantos curvos, perfis pretos e rodapé de luz, Direção de vidro com ripado, estante iluminada e pendente,
escada diagonal com degraus de madeira e LED, canteiro com ripas e anel de luz, figuras de arquitetura
(Skin + Subdivision) e jardim noturno com árvores, balizadores e luz de paisagismo (sem foto de fundo).

```bash
python3 office/views/build3d/fetch_assets.py /caminho/rascunho/assets          # assets da Fase 1
python3 office/views/build3d/fetch_assets_phase1b.py /caminho/rascunho/assets  # extras (CC0)
PY=/caminho/blender-venv/bin/python
# pré-visualização (≈20 s por câmera em 4 CPUs)
$PY office/views/build3d/build_phase1b.py --assets /caminho/rascunho/assets --out /tmp/p1b --cache /tmp/p1bc \
    --cams ref --width 800 --samples 16 --draft
# renders do gate (≈4–8 min por câmera): alvo-angulo, visao-geral, sala, andar
# (--mood night é obrigatório: desde o T-0027 o padrão é a luz final, e a r2 do gate foi feita na luz noturna)
$PY office/views/build3d/build_phase1b.py --assets /caminho/rascunho/assets --mood night \
    --out office/businesses/<id>/deliverables/T-0021 --cache /tmp/p1bc --cams ref,over,room,walk --width 1600 --samples 128
```
Câmeras: `ref` (ângulo do alvo, lente com deslocamento para verticais retas), `over` (visão geral sem forro),
`room` (dentro de Automação & Tecnologia), `walk` (1,65 m no átrio, olhando para a escada).
Cada câmera tem uma exposição base (AgX, look "Medium High Contrast"); `--exposure` soma um ajuste.

### Atmosfera: noite × blue hour (T-0023)
`--mood night` (era o padrão até o T-0027) não muda nada na cena: reproduz a r2 do gate (a diferença para um render do script original
é só o ruído normal do Cycles entre execuções, máx. 1–9 níveis em 255, média 0,01). `--mood bluehour` aplica, depois de
montar a cena, a direção de arte de `BRIEF-atmosfera.md` (tudo na função `apply_bluehour`, parâmetros em `BH`/`BH_EXPO`):
- céu procedural (Sky Texture, espalhamento múltiplo), sol 3° abaixo do horizonte, brilho pêssego no fundo/direita; sem lua;
- luz natural: painéis de área azuis (10 000 K) logo atrás das fachadas de vidro, voltados para dentro (o painel do
  andar de cima é mais fraco, para o forro aparecer sem lavar);
- luzes internas em corpo negro real (2700–3000 K), como acento; preenchimentos dourados a 35%; LEDs aparentes mais
  baixos (dourados, não brancos); Direção reforçada (destaque); jardim com uplights a 30%;
- uplights suaves e invisíveis sob o forro (4800 K) e balanço de branco da câmera em 4500 K;
- na câmera do alvo, a parede da frente fica invisível só para a câmera e os reflexos (continua barrando o céu).

Rodada 1 de ajustes do fundador (blue hour v2, renders em `deliverables/T-0023/r2/`):
- **visão geral**: o forro e a parede da frente ficam invisíveis só para a câmera (continuam barrando o céu), então a
  luz interna é a mesma das outras câmeras e o tom lilás some; ajustes só de câmera em `BH_CAM` (balanço 4800 K e
  céu a 50% no que a câmera vê do exterior: anoitecer azul-esverdeado escuro, sem ciano);
- **átrio**: sem os preenchimentos dourados de cima, sanca e uplights da árvore a 55%, poças de luz quente 5× e piso
  mais polido (rugosidade 0,035–0,07): poças com queda escura entre elas e reflexos mais fortes;
- **Direção**: luz geral a 40% e acentos (pendente, estante, ripado) a 4×, tudo em 2500 K: "joia" dourada;
- **equilíbrio**: focos do mezanino 2,4×, downlights e ripado sob a laje 2,2× e preenchimento quente no fundo sob a laje
  (lado esquerdo da sala legível);
- **plantas**: saem as fileiras da frente, as floreiras do guarda-corpo e os vasos soltos (67 objetos); ficam a árvore
  central com o canteiro, o estar, os vasos grandes dos cantos e poucas plantas de propósito. Só no blue hour.

```bash
# coluna "Atual (noite)" (a r2): --mood night é obrigatório, porque o padrão agora é a luz final
$PY office/views/build3d/build_phase1b.py --assets <assets> --out <saída> --cache <cache> --mood night \
    --prefix night- --cams ref,over,room,walk --width 1600 --samples 128
$PY office/views/build3d/build_phase1b.py --assets <assets> --out <saída> --cache <cache> --mood bluehour \
    --prefix bluehour- --cams ref,over,room,walk --width 1600 --samples 128
python3 office/views/build3d/compare_mood.py --dir <saída com night-*.png e bluehour-*.png> \
    --alvo office/views/reference/alvo-fase1-v2.webp
```

### Luz final do projeto e piloto de funcionários (T-0027, etapas E1 e E2)
**`--mood final` é o padrão do script** e a luz do projeto daqui em diante (decisão do fundador: a blue hour v1 é a base,
da v2 entram só os melhores reflexos e pontos de luz quente). Os parâmetros estão em `BH_FINAL`, `BH_EXPO_FINAL` e
`SKY_VEIL`, aplicados por cima de `apply_bluehour`:
- **da v1**: janelas a 1100 W, uplights do forro a 25 W, preenchimentos dourados do átrio a 35%, exposições e a
  **visão geral em corte** (forro e fachada da frente fora do render, o céu entrando: o clima da v1). Para tirar o
  lilás forte do interior visto de cima, um véu invisível para a câmera e os reflexos barra 30% do céu (`SKY_VEIL`).
  Nada da troca de balanço de branco e de céu por câmera da v2;
- **da v2, em dose menor**: piso mais polido (rugosidade 0,035–0,07), poças quentes no átrio (3,2×; v2 5×), sanca a
  85%, Direção "joia" dourada (acentos 4× a 2500 K, luz geral a 55%), lado esquerdo legível (focos do mezanino 1,7×,
  downlights e ripado sob a laje 1,6×, preenchimentos sob a laje 1,0×, fundo quente 900 W) e menos plantas (67 objetos).
- `--mood bluehour` continua reproduzindo a v2 e `--mood night` a r2 do gate. Desde a E3 (T-0028), `export_phase1b.py`
  também usa a luz final por padrão (`--mood night` reproduz a página da etapa 2).

**Móveis premium** (só no modo final; substituem os protótipos antes da distribuição, valem em todo o prédio):
cadeira ergonômica (base de 5 pés de alumínio polido com rodízios duplos, pistão cromado, mecanismo, assento
estofado, braços com apoio, encosto curvo de malha técnica com moldura e apoio lombar), mesa de 1,6 × 0,8 m (tampo de
carvalho, pés em T de aço 40 × 80, travessa, calha de cabos em U e coluna de cabos articulada) e sofá greige de 2,6 m
(base de madeira recuada, caixa e braços estofados, 3 + 3 almofadas com volume e 3 almofadas soltas).

**Piloto Rocketbox** (`--rocketbox <clone>`; sem ele ficam as figuras de arquitetura): 4 homens na sala de Automação,
2 sentados trabalhando nos computadores e 2 em pé conversando na ponta da bancada. Só as figuras dessa sala saem; as
outras ficam para a E5. `rocketbox_people.py` importa o FBX, monta os materiais (cor, normal e especular no Principled;
pele com SSS leve; cabelo e cílios com a máscara `*_opacity_color.tga`), copia a orientação de cada osso de um quadro
de uma animação do próprio Rocketbox (mantendo o comprimento dos ossos do avatar) e congela a pose numa malha
estática. Recoloração de roupa por faixa de matiz (camisas). Quem é quem: `vendor/rocketbox/README.md`.
Novas câmeras: `pilot` (`piloto-close.png`) e `furn_a` + `furn_b` (meia largura cada; juntas viram `moveis-close.png`).

```bash
# clone parcial do Rocketbox (só os arquivos usados; não use `git ls-tree -l`, ele baixa tudo)
git clone --filter=blob:none --no-checkout https://github.com/microsoft/Microsoft-Rocketbox <rb>
git -C <rb> checkout HEAD -- LICENSE.md Assets/Avatars/Professions/Business_Male_02 ...   # ver vendor/rocketbox
# pré-visualização (~20 s por câmera) e renders finais (1600 px, 128 amostras)
$PY office/views/build3d/build_phase1b.py --assets <assets> --out <saída> --cache <cache> --rocketbox <rb> \
    --cams ref,over,room,walk,pilot,furn_a,furn_b --width 800 --samples 16 --draft
$PY office/views/build3d/build_phase1b.py --assets <assets> --out <saída> --cache <cache> --rocketbox <rb> \
    --cams ref,over,room,walk,pilot,furn_a,furn_b --width 1600 --samples 128
```

## Correção da Fase 1, etapa 2 (T-0022): o look-dev no navegador
O 3D interativo (`office/views/prototype/phase1b.html`) usa a cena aprovada do look-dev (`build_phase1b.py`, renders r2)
com os ajustes do gate: meios-tons +0,5 a +1 stop mais claros e dourados (preenchimento do átrio e do térreo), poça larga
no centro do átrio e piso um pouco mais liso, sofá greige, tapete mais escuro e linhas do forro mais discretas.
`phase1.html` (versão reprovada) não foi alterada.

### Arquivos
- `export_phase1b.py` (bpy): monta a cena do look-dev, aplica os ajustes, troca as árvores por versões leves (copa de cartões
  com textura de folhas gerada no script), deixa as plantas da Poly Haven, cadeiras e figuras mais leves, faz o **bake HDR**
  e exporta GLB + `data_raw.json` + LUT do tone mapping. Opcional: renders Cycles de teste e o **panorama 360°**.
- `pack_phase1b.py` (Python do sistema, numpy + Pillow): codifica os lightmaps, prepara as texturas, gera o piso e grava
  `office/views/prototype/phase1b/` (GLB quantizado, `data.json`, `lm_*.webp`, `tex/*.webp`, `lut_agx.png`, `atrio360.jpg`).
- `glb_quantize.py`: normais em int8, cores por vértice e UVs 0..1 em uint16 (`KHR_mesh_quantization`, lido nativamente
  pelo GLTFLoader; nada de Draco/meshopt/KTX2).
- `compare_phase1b.py`: folhas de comparação (alvo × Cycles r2 × app × 360°).
- Publicação: `office/views/prototype/publish/make_publish_phase1b.py` (GLB em base64 num `.json`, tudo numa pasta só).

```bash
PY=/caminho/blender-venv/bin/python
# pré-visualização (~2 min): lightmaps 1/4, poucas amostras
$PY office/views/build3d/export_phase1b.py --assets <assets> --out /tmp/p1c/prev --cache /tmp/p1c/pcache \
    --lookdev-cache <cache do build_phase1b> --preview
# versão final (~70 min em 4 CPUs): lightmaps 2048, 64 amostras + OIDN, por vértice 128, panorama 4096x2048
$PY office/views/build3d/export_phase1b.py --assets <assets> --out /tmp/p1c/final --cache /tmp/p1c/fcache \
    --lookdev-cache <cache> --lm 2048 --samples 64 --vsamples 128 --pano 4096 --pano-samples 64
python3 office/views/build3d/pack_phase1b.py --cache /tmp/p1c/fcache --assets <assets> --out office/views/prototype/phase1b
python3 office/views/prototype/publish/make_publish_phase1b.py office/views/prototype /tmp/site-phase1b   # só monta a pasta
```
`--test-cams ref,over,room,walk --test-only` renderiza as câmeras do look-dev no Cycles com os ajustes (calibração).

### Como a luz chega ao navegador (o que corrige as causas 1, 4, 5 e 6 do diagnóstico)
- **Luz em HDR**: bake `DIFFUSE` (direta + indireta, sem a cor) por grupo (piso do térreo, piso do mezanino, arquitetura,
  ripados, forro, parede da frente, mobiliário grande, chão externo), denoiser OIDN, gravado em float e codificado em
  **LogRGB** 8 bits: `e = log2(1 + 32x) / log2(1 + 32·64)`, decodificado no shader. Faixa de ~0,005 a 64 sem normalizar
  por imagem (fim da cena "lavada"). Árvores, sebes e balizadores: luz por vértice (bake `VERTEX_COLORS`).
- **Tone mapping igual ao do Blender**: a LUT 33³ é gerada pelo próprio OCIO do Blender (AgX + "Medium High Contrast"),
  e a página aplica a mesma exposição em stops de cada câmera do look-dev. Bloom só acima de 1,5 (fontes de luz).
- **Piso**: porcelanato grafite em placas de 1,2 × 0,6 m (cor, rugosidade 0,055–0,10 e normal das juntas) num ladrilho
  de 6 m; **reflexo planar** do andar onde está a câmera, desfocado pela rugosidade e pesado por Fresnel (não é espelho).
- **Vidro**: mesma receita do Cycles (reflexo = 0,8·Fresnel + ajuste, as duas faces da lâmina), quase sem cor,
  desenhado depois dos opacos; perfis pretos. O reflexo vem da sonda da zona onde está a câmera.
- **Sondas de ambiente**: 7 panoramas PMREM renderizados pela própria página a partir da cena já iluminada
  (átrio, salas, mezanino, Direção, sob o mezanino); nenhum HDRI externo. **Exterior**: jardim noturno simplificado
  e céu em gradiente; **sem foto de cidade**.
- Página leve automática no celular (`?lite=1` força): sem reflexo planar, sem MSAA, 4 sondas, resolução menor.
  `?fps=1` mostra quadros por segundo, desenhos e triângulos.

## E3 (T-0028): o trecho no navegador com a luz final e funcionários animados
`phase1b.html` (a mesma página da etapa 2, retomada) agora usa a **luz final** (T-0027) e os **funcionários
Rocketbox animados**, cada um ligado a um agente real.

### Cena com a luz final
`export_phase1b.py` usa `--mood final` por padrão (`--mood night` reproduz a página da etapa 2). Com a luz final:
- a cena vem pronta do `build_phase1b.py` (`apply_bluehour` + `BH_FINAL`); os ajustes do gate da etapa 2
  (`lookdev_deltas`) só valem para `night`; o **véu do céu da visão geral fica fora do bake** (a luz do navegador é a
  do prédio fechado; o corte da visão geral é só de câmera);
- os emissores com cor de corpo negro (nó Blackbody) têm a cor avaliada no próprio Cycles (`emit_rgb`: um plano com o
  material, câmera ortográfica, 8×8 px) e vão para o `data.json` já em RGB linear;
- a LUT do tone mapping inclui o balanço de branco da câmera (4500 K) e as exposições são as do `BH_EXPO_FINAL`;
- móveis premium mais leves: cadeira com `--chair-faces` faces (padrão 1800; no Cycles ~21 mil), mesa 50%,
  estrutura do sofá 35% e almofadas 15% (Decimate); as pessoas de arquitetura não vão mais para o GLB.
- o primeiro bake logo depois de um render de teste podia voltar vazio (estado do Cycles): agora é repetido uma vez.

### Funcionários (Rocketbox, MIT)
`export_people_phase1b.py` (bpy) grava `office/views/prototype/phase1b/people/`: um GLB por avatar-base (5 homens de
roupa profissional) com pele e esqueleto (80 ossos), LOD (35% das faces) no mesmo esqueleto, texturas 1024 WebP e 5
clipes em loop, mais as variantes de roupa (WebP: camisa e blazer recoloridos por região de cor, com `sat_max`/`val_*`
para não pegar a pele) e `people.json` (com a marca `dark` de terno escuro). Detalhes e origem: `vendor/rocketbox/README.md`.
```bash
$PY office/views/build3d/export_people_phase1b.py --rocketbox <clone> --cache <rascunho> \
    --out office/views/prototype/phase1b/people
```
(Os GLB das pessoas não passam pelo `glb_quantize.py`: nelas a malha é a menor parte e o arquivo não diminui.)
O retarget é o mesmo do piloto (orientação absoluta de cada osso vinda da animação, comprimentos do avatar), feito por
matrizes, quadro a quadro, a 15 quadros/s; cada clipe é recentralizado (quadril no centro da cadeira) e apoiado no chão,
e os últimos 10 quadros se fundem com os anteriores ao início (loop sem salto). O Rocketbox não tem "digitar": o clipe
`sit_type` é a pose sentada com as mãos na mesa mais pulso e dedos em movimento procedural.

### Estado real → animação (a página lê `phase1b/agents.json`)
`npm run office -- office --data-out office/views/prototype/phase1b/agents.json` grava os dados do `buildOfficeData` da
página principal **na versão enxuta** (`leanOfficeData`): só `generated_at`, departamentos, salas e pessoas (id, nome,
função, departamento, sala, estado, % e a própria tarefa atual com a tarefa mãe). Projetos, metas, negócios,
estatísticas e tarefas recentes não vão (nem no repositório nem no pacote: `make_publish_phase1b.py` filtra de novo).
Na página, as regras ficam no bloco `// <lógica-pura>` (`CLIP_OF`, `conversations`, `freePair`, `assignLooks`), sem
THREE nem DOM: os testes executam esse trecho em `node:vm`. `conversations` só recebe quem tem mesa na sala.

| Estado real | Na cena |
|---|---|
| trabalhando (`in_progress`, `changes_requested`) | sentado, digitando |
| na fila, em revisão, esperando o fundador, bloqueado | sentado, parado |
| livre (sem tarefa aberta) | sentado, relaxado na própria mesa (mesmo clipe de "parado", com ritmo 0,8–1,2× e cabeça olhando em volta devagar, com fase própria de cada um) |
| em conversa: duas pessoas da mesma sala com tarefas abertas ligadas (uma é mãe da outra, ou irmãs) e as duas trabalhando ou em revisão | em pé, uma falando e a outra ouvindo (na Automação, na ponta da bancada, como no piloto) |
| sem conversa real na sala | **no máximo um par** de livres conversa em pé, frente a frente (os dois livres com menor hash do id) |

Ninguém fica em pé parado (rodada 1 do T-0028: a sala parecia de manequins). Cada agente fica na sua mesa (o diretor de
Automação na mesa do diretor).

**Roupas** (`assignLooks`): catálogo = 5 avatares × variantes (10 roupas: azul-marinho, preto, grafite com camisa branca
ou azul-clara, camisa branca ou azul-clara sem paletó, tweed ou blazer areia com camisa branca ou azul-clara). Por sala,
cada pessoa tenta as roupas na ordem do hash do próprio id; no máximo ~40% de terno escuro; vizinhos de mesa (< 1,9 m)
nunca com a mesma roupa; e ninguém repete enquanto houver roupa livre. Mesmo agente na mesma sala = mesma roupa. Clicar numa pessoa abre a ficha com nome, departamento, função, estado e tarefa atual.
`?demo=1` simula estados só para mostrar todos os clipes (a ficha avisa "demonstração"). As pessoas não entram no
bake: a luz delas é a sonda HDR da zona (`?penv=` ajusta) mais uma sombra de contato.

## E5a (T-0031): ajustes rápidos no trecho, pedidos do fundador de 2026-11-14
Só a página (`phase1b.html`) e os dados mudaram; **não houve novo bake** (a cena, os lightmaps e o `scene.glb` são os
mesmos da E3). O que precisava mudar no Blender foi anotado nos scripts para o próximo bake (E5b).
- **Giro clássico na vista de cima:** o alvo da visão geral é o **centro do prédio** (antes era um ponto no ar, 10 m à
  frente da câmera: por isso o giro parecia torto). OrbitControls com botão esquerdo = girar, direito = arrastar, roda =
  aproximar; toque: um dedo gira, dois aproximam/arrastam; amortecimento; limites por vista (`ORBIT_LIMITS_DEG`, lógica pura testada: visão geral
  e Aproximar de 3° a 75° do zênite, ou seja, até 15° acima do horizonte); o pan não leva o alvo para longe do prédio.
  O deslocamento de lente (`setViewOffset`, só no "Ângulo da referência") sai quando o giro começa (`dropShift`: o centro
  da imagem vira o alvo, sem pulo). Distância máxima de 70 m (a borda do gramado, a 60 m do centro, quase não aparece).
- **"Árvore voando":** vista do átrio, a copa de árvores do jardim leste aparecia solta pelo vidro alto atrás da sala
  Dados & IA (a sala e a laje do mezanino escondem o tronco, e o pedaço que sobra é escuro contra o gramado à noite).
  Conferido por raios (24 pontos do átrio) e capturas: saem `exttree_0`, `exttree_9` e `exttree_10`
  (`EXT_TREES_SKIP`, igual na página e em `export_phase1b.py`). Na varredura apareceu também a pachira do canto da
  Direção, com o vaso escondido atrás do vidro curvo (parecia flutuar no mezanino): sai na página e no build
  (`BH_PLANT_DROP_XY`).
- **Etiqueta ao passar o mouse** numa pessoa (nome, função e sala, estado, uma linha do que está fazendo); no celular o
  toque abre a ficha.
- **Ficha com "Conversar"**, sem servidor próprio, em dois modos (tudo passa por `sendToAgent()`):
  - **bate-papo ao vivo** quando a página está publicada como Artifact no claude.ai: `window.claude.use("sample")` e
    `sample(turnos, { model: "claude-haiku-5-5", modelTier: "quick", cache: false, onText })`, com a conta de quem está
    vendo (o runtime pede a autorização dele na 1ª mensagem). A persona (`personaPrompt`, só dados reais: nome, função,
    departamento, sala, estado e tarefa) vai na 1ª mensagem; seguem as últimas 12 mensagens (`chatTurns`). É conversa:
    não abre tarefas. Quando o fundador pede trabalho de verdade, o agente diz que passa ao Chief of Staff e termina com
    `[[COS]]` (`parseReply`), e a página destaca "Copiar para o Chief of Staff". Só chama no envio (botão ou Enter);
    erros pelo código (`sampleErrorAction`): sem autorização = volta ao modo copiar; limite = "espere um pouco"; nunca
    repete sozinho. Botão "Parar" (AbortController).
  - **modo copiar** (arquivo local, outro site, sem autorização): a mensagem fica neste navegador e o botão copia
    `Para <agente> (<id>): <mensagem>` para colar no chat com o CoS.
  Histórico por agente no `localStorage` (últimas 20 mensagens, tudo em `try/catch`: `chatStore`).
- **Estado ao vivo (preparado; o CoS liga depois):** `window.claude.use("db")` e `db.doc("office/state").onSnapshot`,
  com o mesmo formato enxuto do `agents.json`. Quando chega, `mergeLiveState` + `applyOffice` atualizam estados,
  animações (troca suave do clipe sentado), etiquetas e fichas sem recarregar (quem está em pé conversando só muda ao
  recarregar). Sem `db`, sem o documento ou sem resposta em 10 s, fica o `agents.json` empacotado.
  Publicação: declarar `capabilities: {sample: {}, db: {rules: [{path: "office", read: "view", write: "owner"}]}}`
  (o `make_publish_phase1b.py` só monta a pasta). Quem escreve `office/state` é o CoS (ArtifactData).
- **Nomes A:** a sala de vidro oeste é "Desenvolvimento (Core)" e a leste "Dados & IA" (sala IA & Dados da Tecnologia);
  as placas usam o nome do registro e o departamento como subtítulo. O Diretor de Automação continua na mesa de ponta
  da sala de Desenvolvimento até a sala dele existir (E5b).
- **Totem gerado do registro** (`totemRows`): Direção, os 6 departamentos (os planejados com "em breve"), Áreas comuns e
  Pessoas e salas, na face do totem e na ficha dele. Um 7º departamento aparece sozinho.
- **Fundador:** visual próprio de "executivo elegante" (nenhum personagem nem ator copiado): `Business_Male_01`, o
  único rosto de cabelo escuro que nenhum funcionário usa, terno preto, camisa branca e gravata grafite (recolorida).
  Marcado `founder` no `people.json`; `splitLooks` o tira do catálogo dos funcionários.
  `$PY office/views/build3d/export_people_phase1b.py --rocketbox <clone> --cache <rascunho> --out office/views/prototype/phase1b/people --only Business_Male_01`

## E5b (T-0032), parte 1: a casca da sede e a ala de Tecnologia
A planta aprovada (`deliverables/T-0029/layout.json`) vira cena por código, sem desenho à mão:
- `hq_build.py` (bpy): monta a cena do trecho (luz final, mesmos materiais e móveis do `build_phase1b.py`), tira o jardim
  em volta do coração (agora é o interior do prédio) e constrói, a partir do layout:
  - **casca**: piso do prédio menos o coração, forro e cobertura das alas (4,2 m), fachadas de vidro com montantes
    pretos e fascia de concreto, as duas entradas da planta abertas, terreno (gramado, calçada e os caminhos das
    entradas), blocos de apoio (sanitários, copa), linhas de luz nos corredores e as **salas de todas as zonas**
    (vidro curvo, perfis, rodapé de luz, porta do lado da circulação, teto da sala e luz própria);
  - **ala de Tecnologia** mobiliada: mesas em ilhas (pessoas + 1), cadeiras, monitores e a identidade da v3 de cada
    sala (kanban e mesa colaborativa; diagrama e telas azuis; mural rosa/roxo e mesa de desenho; diffs e painel de PRs;
    testes verdes; escudo e luz fria; estantes e poltrona de leitura; sala do diretor com piso de madeira, mesa de
    nogueira, ripado, tapete, poltronas, estante e luminária). As telas são desenhadas no próprio script.
  - **varredura de objetos soltos** (`float_scan`): cada objeto novo precisa apoiar a base (ou o topo, no forro) em
    outra superfície a até 3 cm; o resultado vai em `hq/data.json` (`meta.floatCheck`) e o teste exige zero.
  - bake HDR por grupo (piso planar, forro, arquitetura, terreno e móveis da Tecnologia), um GLB por zona
    (`casca.glb`, `tecnologia.glb`) e `data_raw.json` (salas, assentos, colisão, sondas, materiais, lightmaps).
- `hq_describe.py`: o manifesto de materiais (mesma regra do export do trecho).
- `hq_pack.py` (Python do sistema): LogRGB dos lightmaps, GLBs quantizados e `phase1b/hq/data.json`; as texturas da
  Poly Haven e o porcelanato são os mesmos arquivos do trecho (`phase1b/tex/`).
- A página carrega o coração e depois as zonas (`hq/`), junta tudo no mesmo grupo (sondas, materiais, colisão do modo
  Andar, salas, assentos e placas), põe o Diretor de Automação na sala dele e mostra a sede inteira na visão geral.
  Com `?hq=0`, ou sem a pasta `hq/`, mostra só o trecho.

```bash
$PY office/views/build3d/hq_build.py --assets <assets> --cache <rascunho>/hq --lookdev-cache <cache do look-dev> \
    --layout office/views/prototype/phase1b/hq/layout.json --lm 2048 --samples 64     # ~30 min em 4 CPUs
python3 office/views/build3d/hq_pack.py --cache <rascunho>/hq --assets <assets> --phase1b office/views/prototype/phase1b
```
`--preview` (lightmaps 1/4, poucas amostras, ~40 s) e `--test-render over,tec --test-only` (render Cycles sem bake) para
conferir a geometria antes do bake final.

## E5b (T-0032), parte 2: a sede inteira
- **Zonas** (`hq/<zona>.glb`, uma por área, baixadas em paralelo): `casca` (piso, forro, fachada, entorno), `tecnologia`,
  `oeste` (Gestão & Operações, Estratégia & Inteligência e Finanças), `leste` (Comercial e Marketing) e `comuns`
  (Criação, Reuniões, Projetos, Café & Lounge e recepção). Cada zona tem o seu lightmap 2048.
- **Departamentos ativos** (Operações, Estratégia) mobiliados como a Tecnologia: o diretor na sala dele (mesa de nogueira,
  poltronas, tapete, estante) e a sala da equipe com as mesas da planta. **Planejados** (Finanças, Comercial, Marketing):
  salas prontas, luz baixa e o selo "EM BREVE" na placa, sem ninguém.
- **Áreas comuns** com a identidade da v3: Criação (quadro branco com post-its, mesa redonda, pufes), Reuniões (mesa
  grande, 8 cadeiras, tela), Projetos (painel na parede com os **projetos reais** de `agents.json`), Café & Lounge
  (balcão de nogueira, banquetas, sofás) e a recepção (balcão com ripado e placa fixa). As reservas de expansão e as
  pontas das alas ganharam cantos de estar e plantas: nenhuma área de piso vazia.
- **Entorno**: praça de granito, calçada e caminhos com lightmap próprio (em cima da praça, com o mesmo UV planar, o bake
  saía preto; o caminho começa onde a calçada termina), canteiros com sebe e luz quente rasante a cada 8 m em volta do
  prédio, balizadores com luz e céu com névoa no horizonte (no lugar do gramado verde e do céu liso). No `hq_pack.py`,
  a luz de fora perde 60% do azul onde o azul domina (praça, calçada, fascia): na visão geral liam como azul-marinho. Blocos de apoio: paredes de concreto lavadas de luz quente (antes ficavam azuladas, só
  com a luz de fora), platibanda, cobertura de concreto com casas de máquinas (fora do bake: embaixo do forro ela saía
  preta, e só aparece de cima) e luz de borda. Os objetos de cada grupo de lightmap entram em ordem de nome: o UV sai
  igual a cada build, e dá para refazer o bake de um grupo só (`--only`). Montantes do vidro
  finos a cada 3 m (a 1,5 m tinham cara de grade). Alameda: ripado de nogueira com fundo escuro na frente da parede do coração (a parede
  do trecho tem 0,4 m; o ripado da parte 1 tinha ficado dentro dela), faixas de ripas de nogueira no forro dos dois
  lados da linha de luz, luz para cima e portas no coração (o modo Andar passa por elas).
- **Varredura de objetos soltos** mais rígida (`float_scan`): quem está no chão precisa de piso embaixo (raio); quem está
  em cima de algo precisa de pelo menos 3 contatos e o centro de massa dentro do apoio; o que fica no forro encosta
  no forro. O teste também lê os **próprios GLB** das zonas e confere o apoio de cada cadeira, monitor, teclado,
  luminária e poltrona por raios (`supportReport` em `tests/prototype-phase1b.test.js`).
- **Peso**: `glb_quantize.py` agora também quantiza as posições (int16 com escala uniforme no nó; erro máximo medido
  0,3 mm) em malhas de até 48 m. `scene.glb` 7,2 -> 6,0 MB.
- **Página** (desempenho, `desempenho.md` R1-R8; `?perf=0` desliga tudo, para as capturas A/B no mesmo conteúdo):
  - R1: o reflexo do piso só tem arquitetura e móveis grandes (detalhes pequenos e pessoas na camada 1), vai até 25 m no
    modo Andar, não é refeito com a câmera parada e fica desligado na órbita de longe (> 70 m do alvo, visão geral);
  - R3: peças repetidas da mesma sala viram `InstancedMesh`; o resto se junta por material em pedaços de 28 m (o descarte
    fora da vista volta a funcionar no modo Andar);
  - R2/R4: de longe, as cópias de todas as salas com a mesma aparência se juntam numa malha só, com a sonda do corredor
    mais próximo (cadeira e poltrona com a versão simplificada a mais de 16 m; teclado, monitor e luminária a mais de 30 m);
    materiais iguais viram um só;
  - R6: coração, plantas e zonas baixam em paralelo; pessoas a mais de 45 m animam a cada 8 quadros;
  - R8: no celular, lightmaps com metade da resolução (`*_s.webp`) e sem bloom.
- **Interface**: os 5 números do topo e a data dos dados, "Pessoas e salas" agrupado por departamento, ficha do
  departamento (missão, foco, salas), últimas 4 tarefas e decisões do fundador na ficha da pessoa, barra da etapa,
  anel no chão de quem está selecionado e a lista de pessoas quando o navegador não abre o 3D.
- **Busca** digitável de pessoas e salas (sem acento, por cargo, nome ou sala; setas, Enter, Esc e "/"), "Entrar na
  sala" em todas as salas e áreas, "Ir até lá" nas áreas sem porta.

## E5b (T-0032), rodada final (revisão do CoS 2 de 2)
- **Recepção** (`furnish_reception`):
  - parede de fundo de nogueira, do piso ao forro, com rodapé de luz e o letreiro "AI Office" iluminado (texto vira malha; o nome `txt_logo_*` mantém a luz no bake);
  - ripado espaçado só nas laterais;
  - balcão com tampo de pedra clara (`M_stone_light`), frente de ripas de nogueira e base recuada com luz;
  - espera com duas poltronas, mesa lateral e luminária; planta grande com o vaso no piso;
  - luz quente rasante no painel e de destaque no balcão.
  - Balcões e painel entram na colisão do modo Andar.
- **Entorno em blue hour:**
  - luz do céu azul mais forte e praça mais clara;
  - no `hq_pack.py`, praça e calçada sobem 2,2x (a luz do bake cobre bem só o entorno próximo);
  - céu da página em degradê de blue hour (`SKY_HQ`), com o chão sob o horizonte azul-acinzentado, não preto;
  - floreiras soltas de 3 m a cada 7 m, cada uma com a sua luz quente, no lugar do anel contínuo que parecia faixa de estrada;
  - sebe mais verde.
- **Coberturas dos blocos de apoio:** laje de placas de concreto (`M_rooftile`, com junta) e casas de máquinas de metal claro. Ficam fora do bake e recebem mais luz da sonda (de dentro, a sonda deixava a laje quase preta).
- **Plantas de vaso, versão leve:**
  - `plant_check.py --decim potted_plant_01=0.1,potted_plant_02=0.14 --export-plants ...`, depois `glb_quantize.py`, gera `phase1b/plants-far.glb`;
  - varredura: 0 partes soltas, 0 esticadas (`plant-check-far.json`);
  - a página troca para a versão leve a mais de 30 m.
- **Página (desempenho):**
  - pessoas distantes numa malha só (corpo e cabeça com as texturas lado a lado);
  - geometrias e materiais iguais vindos de GLBs diferentes viram um só;
  - cópias distantes numa sonda única;
  - cadeira e poltrona distantes com 20% dos vértices.
  - Visão geral: 415 chamadas e 0,885 M triângulos.
- **Selo de alertas** no topo ("N esperando você · N bloqueado"): abre a lista e a ficha; acompanha o estado ao vivo.

## T-0041: Finanças, Marketing e Comercial ativos, 16 agentes novos, boletim, lições e metas (sem novo bake)
O Blender não estava disponível nesta sessão (instalar o `bpy` não foi autorizado), então **nada foi re-assado**: os GLB e
os lightmaps da sede são os do T-0032. O que mudou fica na página (`phase1b.html`) e nos dados gerados pela CLI:
- **Status das salas pelo registro** (`liveRoomStatus`): o "em breve" sai das placas, do totem, das fichas e da lista
  quando o departamento está ativo em `office/registry/departments.json` (o `status` do bake fica em `bakedStatus`).
- **Luz**: as 6 salas que estavam "em breve" no bake (luz de 170 contra 520) recebem a luz pré-calculada multiplicada por
  2,5 dentro da caixa da sala, até o forro dela, com borda suave de 25 cm (`LM_BOOST`, no shader do lightmap). O fator
  vem da medição do próprio `lm_hq_floor`: mediana 3,23 nas equipes ativas contra 1,24–1,38 nas "em breve". As
  luminárias são as mesmas; só a potência mudava, então a distribuição da luz fica igual à das salas ativas.
- **Mesas novas** (uma por pessoa + 1 sobra, `deskCount` da CLI): `planDeskSlots` (lógica pura, testada) põe colunas a
  mais na ilha do bake (passo 1,72 m), primeiro do lado oposto ao canto de conversa, dentro da sala, a 1,3 m da porta e
  sem encostar em nada. Cada mesa nova é a **cópia dos triângulos de uma mesa do bake** da mesma sala, com o 2º UV: ela
  traz a luz e a sombra pré-calculadas da original. Cadeira, monitor e teclado são cópias das peças da mesa original.
  Sombra de contato suave no piso (o piso do bake não tem a sombra das mesas novas).
- **Identidade** (painéis na parede do fundo, sobre pés, como o de Projetos; conteúdo ilustrativo, sem números):
  Finanças (planilha e fluxo de caixa), Marketing (campanhas e funil), Comercial (parcerias e propostas e mesa redonda de
  reunião com 4 cadeiras, longe da porta: `planRoundTable`), Operações (kanban) e Estratégia (tendências e matriz).
- **Ficha**: Boletim (concluídas, % de primeira, rodadas de ajuste, do mesmo cálculo do `agent review`) e Lições ativas
  (até 3, erros primeiro), só quando há dado. **Totem** e ficha do totem: Metas com o progresso.
- **Varredura**: `__office.rtExport()` devolve os triângulos de tudo o que a página acrescenta; a verificação junta com os
  objetos das 5 zonas e roda o mesmo `supportReport` do T-0032 (apoio real) + sobreposição com o que já está na sala
  (caixas e pontos dos móveis do bake) + ninguém sem mesa. Resultado em `deliverables/T-0041/varredura-cena.json`.
- Quando o Blender voltar: `hq_build.py` já lê o `agents.json` (mesas = pessoas + 1) e o status do layout; refazer o bake
  de `hq_floor`, `hq_oeste` e `hq_leste` com o layout atual (`office layout --out`) deixa o `LM_BOOST` sem salas e as
  mesas novas passam a vir do bake (a página só acrescenta o que faltar).
