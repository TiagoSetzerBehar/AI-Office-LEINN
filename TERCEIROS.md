# Peças de terceiros: origem e licença

Tudo o que está nesta lista veio de projetos abertos cuja licença permite copiar e redistribuir, inclusive em uso
comercial, desde que o aviso de licença vá junto. Os avisos estão nos caminhos indicados: **não apague esses arquivos.**

| O quê | Onde está | Origem | Licença | Aviso de licença |
|---|---|---|---|---|
| ~125 skills de engenharia e 39 especialistas `eng-*` | `.claude/skills/`, `.claude/agents/eng-*.md` | github.com/affaan-m/ECC (commit `d2ef268`) | MIT | `vendor/ecc/LICENSE` |
| Skill `impeccable` | `.claude/skills/impeccable/` | github.com/pbakaus/impeccable | Apache 2.0 | `vendor/impeccable/LICENSE` |
| Skill `frontend-design` | `.claude/skills/frontend-design/` | github.com/anthropics/skills | Apache 2.0 | `.claude/skills/frontend-design/LICENSE.txt` |
| Skill `design-taste-frontend` | `.claude/skills/design-taste-frontend/` | github.com/Leonxlnx/taste-skill | MIT | `.claude/skills/design-taste-frontend/LICENSE-taste-skill` |
| Skill `apple-design` | `.claude/skills/apple-design/` | github.com/dickwu/apple-design-skill | MIT | `.claude/skills/apple-design/LICENSE` |
| Skill `apple-hig-expert` | `.claude/skills/apple-hig-expert/` | github.com/alirezarezvani/claude-skills | MIT | `.claude/skills/apple-hig-expert/LICENSE` |
| Skill `context-and-decisions` | `.claude/skills/context-and-decisions/` | (Matt Pocock) | MIT | `.claude/skills/context-and-decisions/LICENSE` |
| 20 skills `emil-*` | `.claude/skills/emil-*/` | github.com/emilkowalski/skill | MIT | `.claude/skills/emil-emil-design-eng/LICENSE` (vale para todas as `emil-*`) |
| Pessoas da sede 3D (Microsoft Rocketbox) | `office/views/prototype/phase1b/people/` | github.com/microsoft/Microsoft-Rocketbox | MIT | `vendor/rocketbox/LICENSE` e `office/views/prototype/phase1b/people/LICENSE` |
| Móveis, plantas, texturas e céu da sede 3D | `office/views/prototype/` | polyhaven.com | CC0 (domínio público) | lista em `office/views/prototype/ASSETS.md` |
| Biblioteca 3D three.js | carregada da internet (jsDelivr), não vem na pasta | threejs.org | MIT | — |

## O que ficou de fora (instalar depois, se quiser)
- **`liquid-glass`** (github.com/haider-nawaz/liquid-glass-skill): a origem diz MIT, mas o texto da licença não veio
  junto com a cópia do escritório original. Para usar, instale direto da origem (com o arquivo de licença).
- **O resto do catálogo do ECC** (hooks, regras sempre ativas, comandos e skills que não eram úteis): lista em
  `vendor/ecc/NOT-INSTALLED.md`.
