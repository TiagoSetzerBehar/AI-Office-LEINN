# AI Office — escritório pessoal do fundador

Uma empresa de agentes de IA que roda dentro do Claude Code: um Chief of Staff que conversa com o fundador, diretores
por departamento (Operações, Automação, Estratégia, Finanças, Comercial, Marketing), especialistas, um revisor de
código e uma sede 3D. Este repositório é um **escritório pessoal** do fundador, gerado do escritório principal dele
(`npm run office -- molde --pessoal`): o Chief of Staff vem inteiro (jeito, personalidade e o
`docs/MANUAL-DO-FUNDADOR.md` com o gosto, o rigor e os aprendizados dele). Os dados de cada negócio ficam só no
repositório dele.

## O que precisa
- **Claude Code** (a assinatura do fundador).
- **Node 20 ou mais novo**. Nada para instalar além disso: o escritório não usa pacotes de fora.

## Começar
1. `npm test` (tudo verde).
2. Abra a gaveta do negócio deste repositório (se ainda não existir):
   ```bash
   npm run office -- negocio novo --id <id> --nome "<nome>" --by founder
   ```
3. Abra o Claude Code na pasta e fale com o Chief of Staff. O `CLAUDE.md` diz de qual negócio é este repositório.
4. **(Recomendado)** Copie `docs/templates/settings.recommended.json` para `.claude/settings.json`.

## Comandos do dia a dia
```bash
npm run office -- help                              # todos os comandos
npm run office -- task list --business <id>         # tarefas
npm run office -- approval list --business <id>     # o que espera a decisão do fundador
npm run office -- verify --business <id>            # confere se nada foi alterado por fora
```

## Atualizações (ida e volta)
- As melhorias (agentes, ferramentas, docs, manual) chegam do escritório principal com
  `npm run office -- molde --pessoal --atualizar <esta pasta>`, rodado lá.
- A atualização **nunca** apaga nem altera `office/businesses/` nem `office/registry/businesses.json`, nem arquivos
  que não vieram do molde (ex.: `products/` feitos aqui). Ela recusa uma pasta sem a marca `.molde.json`.
- Lição nova do fundador escrita aqui no `docs/MANUAL-DO-FUNDADOR.md` volta para o manual principal na próxima
  atualização (com a origem marcada). Lição que só vale para este negócio vai no `context.md` da gaveta dele.
- Agentes, ferramentas e docs alterados aqui são substituídos na atualização: peça a mudança no escritório principal.

## Regras que já vêm prontas
- Nada externo (publicar, enviar, gastar, criar contas, instalar) sem o "sim" do fundador.
- As decisões são do fundador: os agentes pedem aprovação pela CLI.
- Toda automação passa pelo revisor de código antes de ser concluída.
- Detalhes: `CLAUDE.md`, `docs/PROTOCOL.md` e `docs/ARCHITECTURE.md`.

## Peças de terceiros
As skills em `.claude/skills/`, os bonecos da sede e alguns arquivos de `vendor/` vêm de projetos abertos, com licença
que permite redistribuir. A lista com a origem e a licença de cada um está em `TERCEIROS.md`.
