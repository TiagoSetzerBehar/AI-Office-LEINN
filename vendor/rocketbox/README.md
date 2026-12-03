# Microsoft Rocketbox (avatares e animações)

- Origem: https://github.com/microsoft/Microsoft-Rocketbox (licença MIT, ver `LICENSE`)
- Commit usado: `0943055db6ec570bcef9f2c8b41c9e5467c808f9` (2022-10-02)
- Uso: piloto de funcionários da AI Office (ai-office/T-0027, etapa E2 do `docs/PLANO-escritorio-final.md`),
  aprovado pelo fundador com condições: só personagens masculinos, com roupa profissional e elegante.
- **Nenhum arquivo bruto do Rocketbox está neste repositório** (nada de FBX/TGA). O clone fica fora dele (clone
  parcial, só os arquivos usados, buscados com `git checkout HEAD -- <caminhos>`). Os modelos **convertidos** para
  o navegador (etapa E3, T-0028) estão listados abaixo; a licença MIT vale para eles (manter `LICENSE` junto).

## O que foi usado no piloto (renders do Blender)
| Papel | Avatar | Roupa | Animação (quadro) | Ajuste |
|---|---|---|---|---|
| sentado, trabalhando | `Assets/Avatars/Professions/Business_Male_06` | camisa social branca, calça social preta | `m_sit_table_idle_neutral_01` (300) | nenhum |
| sentado, trabalhando | `Assets/Avatars/Adults/Male_Adult_03` | blazer de tweed | `m_sit_table_idle_neutral_01` (700) | camisa bordô recolorida para azul-clara |
| em pé, falando | `Assets/Avatars/Professions/Business_Male_02` | terno azul-marinho com gravata | `m_gestic_talk_neutral_01` (220) | nenhum |
| em pé, ouvindo | `Assets/Avatars/Professions/Business_Male_05` | terno grafite xadrez | `m_gestic_listen_accept_01` (160) | camisa roxa recolorida para branca |

Animações: `Assets/Animations/all_animations_max_motextr_static/*.max.fbx` (versão sem deslocamento da raiz).
Arquivos de cada avatar: `Export/<nome>.fbx` (sem a versão `_facial`) e `Textures/*.tga`
(cor, normal, especular e, quando há, `*_opacity_color.tga` para cabelo e cílios).

A conversão (materiais, pose e recoloração) está em `office/views/build3d/rocketbox_people.py`.
A licença MIT vai junto das cópias: `office/views/prototype/phase1b/people/LICENSE` no repositório e
`LICENSE-rocketbox.txt` no pacote publicado; a página mostra o crédito "Pessoas 3D: Microsoft Rocketbox (licença MIT)".
As texturas recoloridas são geradas na pasta de cache do build, fora do repositório.

## Candidatos avaliados e descartados
`Business_Male_01` (gravata vermelha, visual datado; na E5a voltou como o visual próprio do fundador, com a gravata
recolorida para grafite: o único rosto de cabelo escuro que nenhum funcionário usa), `Business_Male_03` (terno parecido com o 02; na E3 entrou
como 5º avatar-base, pelo rosto diferente e terno preto),
`Business_Male_04` (colete, visual de garçom), `Business_Male_07` (jeans), `Male_Adult_14` (camisa e calça cáqui:
reserva de business casual) e os demais `Male_Adult_*` (jeans, camiseta, moletom ou roupa tradicional).

## Arquivos convertidos no repositório (E3, T-0028)
Pasta `office/views/prototype/phase1b/people/`, gerada por `office/views/build3d/export_people_phase1b.py`
(função `export_avatar_glb` em `rocketbox_people.py`). Cada GLB tem a malha com pele (80 ossos do Biped), uma malha
reduzida (LOD, ~35% das faces) no mesmo esqueleto, texturas 1024 px em WebP (cor e normal do corpo e da cabeça;
cartões de cabelo 512 px) e 5 clipes em loop a 15 quadros/s.

| Arquivo | Avatar de origem | Roupa | Ajuste |
|---|---|---|---|
| `Business_Male_01.glb` | `Assets/Avatars/Professions/Business_Male_01` | **só o fundador** (E5a, T-0031): terno preto, camisa branca, gravata grafite | gravata vermelha recolorida para grafite-azulada; camisa clareada para branco; marcado `founder` no `people.json` (fora do catálogo dos funcionários) |
| `Business_Male_02.glb` | `Assets/Avatars/Professions/Business_Male_02` | terno azul-marinho com gravata | nenhum |
| `Business_Male_03.glb` | `Assets/Avatars/Professions/Business_Male_03` | terno preto com gravata | nenhum |
| `Business_Male_05.glb` | `Assets/Avatars/Professions/Business_Male_05` | terno grafite xadrez | camisa roxa recolorida para branca |
| `Business_Male_05_azul.webp` | idem | variante: camisa azul-clara | textura do corpo recolorida |
| `Business_Male_06.glb` | `Assets/Avatars/Professions/Business_Male_06` | camisa social branca, calça social preta | nenhum |
| `Business_Male_06_azul.webp` | idem | variante: camisa social azul-clara, sem paletó | camisa branca recolorida (recorte por pouca saturação) |
| `Male_Adult_03.glb` | `Assets/Avatars/Adults/Male_Adult_03` | blazer de tweed | camisa bordô recolorida para azul-clara; sem cartões de cabelo |
| `Male_Adult_03_branca.webp` | idem | variante: camisa branca | textura do corpo recolorida |
| `Male_Adult_03_areia.webp` | idem | variante: blazer areia, camisa azul-clara | tweed recolorido para areia (o desenho do tecido continua) |
| `Male_Adult_03_areia_branca.webp` | idem | variante: blazer areia, camisa branca | idem |
| `people.json` | — | manifesto (avatares, faces, clipes, variantes) | — |

Clipes (animações `Assets/Animations/all_animations_max_motextr_static/*.max.fbx`, retarget absoluto por osso):

| Clipe | Animação de origem (quadros) | Uso na página |
|---|---|---|
| `sit_type` | `m_sit_table_idle_neutral_01` (740–900) + digitação procedural (pulso e dedos) | trabalhando |
| `sit_idle` | `m_sit_table_breathe_01` (20–380) | na fila, em revisão, esperando, bloqueado; e livre (sentado relaxado: ritmo e cabeça próprios de cada um) |
| `talk` | `m_gestic_talk_neutral_01` (20–380) | em conversa (quem fala); também o par de livres em pé (no máximo um por sala) |
| `listen` | `m_gestic_listen_neutral_01` (20–380) | em conversa (quem ouve); idem |
| `idle` | `m_idle_neutral_01` (20–350) | sem uso na página desde a rodada 1 do T-0028 (ninguém fica em pé parado); fica no GLB como reserva |

O Rocketbox não tem animação de digitar: o `sit_type` é a pose sentada com as mãos na mesa mais um movimento
procedural de pulso e dedos, gerado no script. Caminhar ficou para depois (as animações de caminhada estão na pasta
`motextr_xy`, com deslocamento da raiz). Arquivos extras buscados no clone para a E5a (T-0031): `Assets/Avatars/Professions/Business_Male_01/{Export/Business_Male_01.fbx,Textures}`.
Arquivos extras buscados no clone para a E3:
`Assets/Avatars/Professions/Business_Male_03/{Export/Business_Male_03.fbx,Textures}`,
`.../m_idle_neutral_01.max.fbx` e `.../m_idle_breathe_01.max.fbx`.
