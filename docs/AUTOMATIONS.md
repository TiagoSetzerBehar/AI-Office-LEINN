# Automações do AI Office

> Gerado por `node src/cli.js automations --write`. Não edite à mão.

Total: 5

## Relatório semanal
Mostra em uma página o que está andando, parado ou esperando decisão no negócio.

- **Como usar:** `node src/cli.js report --business <id>`
- **Revisão de código:** criada antes do revisor existir
- **Responsável:** director-automation
- **Tarefa de origem:** ai-office/T-0003

## Vitrine de automações
Lista todas as automações do escritório e mostra se cada uma foi aprovada na revisão de código.

- **Como usar:** `node src/cli.js automations`
- **Revisão de código:** aprovada pelo revisor
- **Responsável:** director-automation
- **Tarefa de origem:** ai-office/T-0005

## Escritório 3D
Mostra a empresa como um prédio 3D: cada agente na sua sala, quem está trabalhando e em que etapa está a tarefa.

- **Como usar:** `node src/cli.js office --write`
- **Revisão de código:** aprovada pelo revisor
- **Responsável:** director-automation
- **Tarefa de origem:** ai-office/T-0013

## Planta da sede
Gera a planta da sede completa a partir do registro: zonas por departamento, salas, circulação, áreas comuns e expansão.

- **Como usar:** `npm run office -- office layout [--json] [--out <arquivo.json>] [--svg <arquivo.svg>]`
- **Revisão de código:** aprovada pelo revisor
- **Responsável:** director-automation
- **Tarefa de origem:** ai-office/T-0029

## Molde do escritório
Gera uma cópia limpa do escritório (sem dados de negócio) para usar em outros projetos; confere que nada do negócio vazou.

- **Como usar:** `node src/cli.js molde [--pessoal] [--out <pasta>] | molde --pessoal --atualizar <pasta>`
- **Revisão de código:** pendente
- **Responsável:** director-automation
- **Tarefa de origem:** ai-office/T-0077, ai-office/T-0079
