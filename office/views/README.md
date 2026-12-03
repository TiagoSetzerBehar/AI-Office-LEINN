# Escritório 3D (automação oficial — tarefa ai-office/T-0013)

O prédio de vidro da AI Office em 3D, ligado aos dados reais do registro e das
tarefas de todos os negócios ativos.

- `office.template.html`: a cena (three.js r160 via jsDelivr, com importmap) e a
  interface. Tem um único marcador `__DATA__`, onde a CLI injeta os dados.
- `office.html`: arquivo gerado. **Não edite à mão.** Para atualizar:
  `node src/cli.js office --write`
- `src/tools/office-view.js`: monta os dados (lê só via `src/lib/`) e grava o HTML.
  `node src/cli.js office` mostra um resumo; `--json` devolve os dados.
- `reference/office-reference.png`: a imagem de referência do fundador.
- `BRIEF-v2.md`: o briefing desta versão.
- `BRIEF-v3.md`: direção de arte da v3 (T-0014): piso grafite polido, vidro com moldura escura e LED âmbar,
  bloom, telas azuis/roxas, cantos arredondados, plantas tropicais, átrio-canteiro com logo, Direção no mezanino (3 m)
  com escada. Placas e etiquetas sempre de frente para a câmera (nunca espelhadas).
- `BRIEF-v4.md`: v4 (T-0016). Cor **neutra** (piso e vidro cinza-claro quente, reflexos frios, âmbar só nos LEDs,
  bloom contido); vidro alto (2,9 m) com montantes finos; **mesas = pessoas + 1 sobra** (sala vazia: 2; diretor: 1),
  calculadas pela CLI (`deskCount`); salas de Tecnologia com largura e fundo proporcionais à equipe; cada sala com
  identidade própria (racks de GPU em IA & Dados, 3 monitores com código e rack em Desenvolvimento, telas rosa/roxas em
  Design, luz fria e escudo em Segurança, testes verdes em Qualidade, diffs em Revisão, kanban em Produto, estantes em
  Docs, balcão e máquina de café no Café); placas com nível de detalhe pela distância; etiquetas sem sobreposição.
- `BRIEF-v5.md`: v5 (T-0018), visualização arquitetônica. Porcelanato 120 × 120 cm cinza-claro/bege com juntas
  (textura, rugosidade e normal map gerados em canvas); vidro incolor com perfis pretos finos e portas de vidro com
  puxador, **sem contornos luminosos**; luz quente 3000–3500 K (luminárias lineares, LED escondido no rodapé do perímetro,
  do mezanino, das floreiras, do balcão e sob os degraus); madeira natural nas salas de diretor e na Direção; cadeiras
  de malha com base de 5 pés e braços, mesas de madeira com estrutura preta, monitores 24", teclado e mouse; escada de
  dois lances com patamar, degraus de madeira e guarda-corpo de vidro; floreira do átrio com árvore; totem de
  sinalização; forro escuro com linhas de luz que só aparece de dentro (de cima não há teto).
  Ajustes da rodada 1 (v5.1): visão geral noturna conforme a câmera sobe (corredores mais escuros, poças de luz e pisos
  das salas mais quentes, telas azuis/roxas, fio claro e fosco na borda do vidro), enquadramento inicial maior, placas dos
  departamentos maiores de longe, mais floreiras e plantas. De dentro (vista interna e modo Andar) a luz não muda.

## O que a página mostra
- Direção (fundador + Chief of Staff), átrio com o logotipo, departamentos ao redor
  (sala do diretor + equipe + placa com 4 tópicos da missão), as 9 salas de
  Tecnologia + a sala do diretor, Salas de Reunião, Sala de Criação, Projetos e Café.
- Departamentos planejados ficam com luz fraca e a etiqueta "em breve".
- Cada agente ativo senta na sua mesa, na sala do campo `room` (`office/registry/agents.json`). Cada sala de equipe
  tem uma mesa por pessoa + 1 sobra; a página confere e avisa no console se alguém ficar sem mesa.
  Trabalhando = digitando, com o monitor aceso. Livre = às vezes levanta, vai ao
  lounge, à sala de reunião ou ao café, e volta.
- A barra mostra a **etapa** da tarefa atual (na fila 10, trabalhando 50, ajustes 40,
  revisão 85, esperando o fundador 92, concluída 100). Não é esforço medido.
  Tarefa bloqueada aparece como "Bloqueado", sem percentual.
- É um retrato do momento em que o arquivo foi gerado (a data aparece no topo).

## Controles
- Visão geral: arrastar para girar, rolar/pinça para aproximar, clicar numa pessoa,
  sala ou placa para ver a ficha.
- Andar (v5): **duplo clique** (no celular, toque duplo) em qualquer ponto do chão: aparece um marcador e a câmera desce
  suavemente até a altura dos olhos ali mesmo. O botão "Andar" entra no ponto que está no centro da vista. Dentro do
  modo Andar: WASD/setas + arrastar para olhar (Shift corre), duplo clique no chão leva até o ponto; Esc ou "Visão
  geral" sobem de volta para a vista de antes. No celular, joystick na tela. Colisão com paredes, portas e totem.
- Clique simples abre a ficha depois de 0,3 s; se vier o segundo clique (ou toque), é duplo clique e a ficha não abre.
- Totem do salão: cada linha abre a ficha (Direção, departamentos, áreas comuns, "Pessoas e salas").
- "Pessoas e salas": a mesma informação em lista (acessível por teclado e leitor de tela).
- Com `prefers-reduced-motion`, ninguém anda, sem digitação animada e sem voo de câmera.
- Placas (v4): departamentos e Direção em tamanho médio na visão geral; salas pequenas e discretas, que crescem ao
  aproximar e somem quando estão longe do foco (ou longe de quem anda). Tópicos da missão aparecem de perto, ao passar
  o mouse ou ao tocar no departamento. Etiquetas de pessoas só para diretores, CoS, fundador e quem está trabalhando;
  de longe ficam compactas, no máximo 12 (6 no celular), e nunca uma sobre a outra.
- Quem está livre às vezes levanta (transição sentar/levantar), vira antes de andar, acelera e freia suavemente.

## Decisão técnica (registro curto)
- three.js r160 (versão exata) via `cdn.jsdelivr.net/npm/`, sem dependências no repositório.
- v5, qualidade em dois níveis (sem trocar de engine):
  - **alta** (desktop): sombras PCF suaves, oclusão de ambiente GTAO em meia resolução, bloom sutil (limiar 1: só
    luminárias, LEDs e racks), MSAA 4× + SMAA, até 18 luzes pontuais quentes, DPR até 1,75. Se ficar abaixo de ~34 FPS,
    a página desliga sozinha o AO, depois o SMAA e por fim usa DPR 1.
  - **leve** (celular): sem sombras, sem AO, sem bloom e sem SMAA (antialiasing nativo do navegador), 6 luzes, texturas
    menores, DPR até 1,5.
  - `?qualidade=alta` ou `?qualidade=baixa` força o nível (e desliga o ajuste automático). `window.__office.quality`
    mostra nível, FPS medido, chamadas de desenho e triângulos.
  - Avaliado e não usado: `RectAreaLight` para cada luminária (custo por pixel alto com 30+ luminárias e sem sombras) e
    reflexo em tempo real do piso (SSR/espelho) — os reflexos vêm do mapa de ambiente com linhas de luz quente.
- Texturas, ícones e placas desenhados em canvas/SVG (nada de imagens externas).
- Desempenho: mesas, cadeiras, paredes, LEDs e plantas em `InstancedMesh`; as pessoas
  também (uma malha instanciada por parte do corpo). No celular: sem sombras, sem
  bloom e devicePixelRatio até 1,6. No desktop: sombras suaves, bloom e DPR até 2.
- Se a biblioteca 3D não carregar (sem internet ou sem WebGL), a página mostra um
  aviso e a lista de pessoas e salas continua funcionando.

## Escala (150+ agentes)
- Pessoas (uma InstancedMesh por parte do corpo), mesas, cadeiras, telas (uma por tipo de conteúdo), vidro, LEDs e
  plantas são instanciados. Sem limite fixo de pessoas por sala: as ilhas de mesas crescem (1 a 5 mesas por lado),
  as salas de Tecnologia ganham largura/fundo e o prédio cresce para o sul.
- Teste de carga: abra `office.html?carga=160`. Acrescenta pessoas **fictícias** nas salas de Tecnologia até o total
  pedido (máx. 400) e mostra o aviso "TESTE DE CARGA" no topo. Sem o parâmetro, só os dados reais aparecem.
- Para verificação automatizada: `window.__office` expõe contagens (pessoas, mesas por sala, quem ficou sem mesa) e
  `simulate(segundos)` para avançar a animação sem desenhar.

## Pré-visualização local (sem internet)
O navegador desta máquina não acessa CDNs: baixe `three@0.160.0` com `npm pack`
numa pasta de rascunho e sirva os arquivos interceptando as requisições no
Playwright (`page.route('**/three@0.160.0/**', ...)`).
