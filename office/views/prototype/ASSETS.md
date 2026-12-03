# Assets da Fase 1 (T-0020): origem e licença

Todos os assets de terceiros vêm da **Poly Haven** (https://polyhaven.com) e estão sob **CC0 1.0** (domínio público:
uso livre, inclusive comercial, sem atribuição obrigatória; https://polyhaven.com/license). Foram baixados pela API
pública por `office/views/build3d/fetch_assets.py` para uma pasta de rascunho fora do repositório; só o resultado
processado (GLB, lightmaps, sondas, fundo) fica nesta pasta.

| Asset | Tipo | Resolução baixada | Origem | Uso no protótipo |
|---|---|---|---|---|
| `sofa_02` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/sofa_02 | Sofá (sob o mezanino e no mezanino direito) |
| `modern_arm_chair_01` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/modern_arm_chair_01 | Poltrona do lounge e do mezanino |
| `mid_century_lounge_chair` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/mid_century_lounge_chair | Poltronas de estar (térreo e mezanino) |
| `coffee_table_round_01` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/coffee_table_round_01 | Mesas de centro (tampo de mármore) |
| `side_table_01` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/side_table_01 | Mesa lateral do lounge e do mezanino |
| `potted_plant_01` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/potted_plant_01 | Plantas altas em vaso (decimada a 18%) |
| `potted_plant_02` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/potted_plant_02 | Plantas médias em vaso (decimada a 30%) |
| `potted_plant_04` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/potted_plant_04 | Suculentas pequenas |
| `fern_02` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/fern_02 | Forração do canteiro e das floreiras |
| `shrub_04` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/shrub_04 | Arbustos das floreiras (decimado a 35%) |
| `dining_chair_02` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/dining_chair_02 | Cadeiras da Direção e da mesa coletiva |
| `ceramic_vase_01` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/ceramic_vase_01 | Vasos decorativos |
| `classic_laptop` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/classic_laptop | Notebooks (mesa do primeiro plano e Direção) |
| `desk_lamp_arm_01` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/desk_lamp_arm_01 | Luminárias de mesa |
| `modern_ceiling_lamp_01` | modelo 3D (glTF) | 1k | https://polyhaven.com/a/modern_ceiling_lamp_01 | Pendentes da Direção e da mesa coletiva |
| `large_floor_tiles_02` | textura PBR | 2k | https://polyhaven.com/a/large_floor_tiles_02 | Porcelanato 120 x 120 cm (cor ajustada por código: cinza quente) |
| `oak_veneer_01` | textura PBR | 1k | https://polyhaven.com/a/oak_veneer_01 | Degraus da escada, floreiras, mesas de trabalho |
| `natural_walnut_veneer` | textura PBR | 1k | https://polyhaven.com/a/natural_walnut_veneer | Mesas de reunião e aparador (cor ajustada: nogueira) |
| `black_oak_veneer` | textura PBR | 1k | https://polyhaven.com/a/black_oak_veneer | Painel escuro da parede do logotipo (cor ajustada) |
| `rough_linen` | textura PBR | 1k | https://polyhaven.com/a/rough_linen | Tecido dos sofás, assentos, pufe e tapete (só o relevo; cor ajustada) |
| `white_plaster_02` | textura PBR | 1k | https://polyhaven.com/a/white_plaster_02 | Reboco das paredes claras e do forro escuro (cor ajustada) |
| `concrete_tile_facade` | textura PBR | 1k | https://polyhaven.com/a/concrete_tile_facade | Parede do telão na sala de Dados & IA (cor ajustada) |
| `shanghai_bund` | HDRI | 2k | https://polyhaven.com/a/shanghai_bund | HDRI noturno da cidade: vista pelas janelas e reflexos |

## Feito por código (sem asset externo)
- Arquitetura inteira (piso, laje do mezanino, pilares, paredes, fachada, forro, vigas, escada com patamar, guarda-corpos,
  salas de vidro com cantos curvos e perfis, canteiro, totem): `build_phase1.py`.
- Cadeira ergonômica (base de 5 pés com rodízios, pistão, assento, encosto de tela, braços), monitor 24" de moldura fina,
  teclado, mouse, mesa de trabalho com painel acústico, mesa de reunião, aparador, sofá curvo modular, pufe, tapete,
  floreira, telão e a árvore do canteiro (tronco, galhos e ~8 mil folhas).
- Imagens das telas (código e painéis de dados), desenhadas com numpy.
- Placas, logotipo e totem: desenhados em canvas pelo three.js (`phase1.html`).

## Arquivos publicados ao lado da página
- `phase1.glb`: geometria, materiais e texturas (WebP via EXT_texture_webp). Sem Draco/KTX2/Basis.
- `lm_*.webp`: lightmaps (luz direta + indireta do Cycles, codificada em sRGB 8 bits com faixa VMAX, ver `phase1.json`).
- `probe_*.hdr`: sondas de ambiente (panoramas HDR renderizados no Cycles a partir de 4 pontos do prédio).
- `bg.jpg`: o HDRI `shanghai_bund` girado e convertido para a vista das janelas.
- `phase1.json`: câmeras, salas, assentos, lightmaps e sondas, gerados pelo mesmo script.
- `ideal.png` (entregas da tarefa): render Cycles do ângulo da referência, o teto de qualidade do método.
