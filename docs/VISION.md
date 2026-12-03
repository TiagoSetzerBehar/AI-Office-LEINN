# Visão — AI Office

Uma empresa digital operada por agentes de IA, na qual o fundador administra
vários negócios por meio de um **Chief of Staff** de IA, que coordena
departamentos e funcionários digitais capazes de executar trabalho real.

## Hierarquia
1. **Fundador**: decisões e prioridades; aprova tudo o que for externo ou irreversível.
2. **Chief of Staff** (nome a definir): braço direito e principal ponto de
   contato. Entende objetivos, planeja, delega, supervisiona, verifica e reporta.
3. **Diretores**: um por departamento; recebem missões do CoS, coordenam seus
   especialistas e reportam. O fundador pode falar com eles diretamente.
4. **Especialistas**: executam tarefas dentro de um departamento, sob coordenação do diretor.

## Departamentos
| # | Departamento | Status | Observação |
|---|---|---|---|
| 1 | Gestão & Operações | ativo | |
| 2 | Automação & Tecnologia | ativo | não mexe em código de produto de outra equipe |
| 3 | Estratégia & Inteligência | ativo | |
| 4 | Finanças & Administração | planejado | |
| 5 | Comercial & Business Development | planejado | |
| 6 | Marketing & Growth | planejado | sem conteúdo orgânico para redes sociais |

## Multi-negócio
A plataforma atende vários negócios separados, cada um com seus dados,
projetos e permissões. Cada negócio novo é aberto com
`npm run office -- negocio novo --id <id> --nome "<nome>" --by founder`.

## Visão de longo prazo (não implementada agora)
- **Escritório virtual 3D**, com salas por departamento e agentes como
  personagens, ligado às atividades reais (tarefas, progresso, comunicações).
- **Dashboard de gestão**: projetos, departamentos, funcionários, tarefas,
  indicadores, relatórios, histórico e aprovações, para vários negócios.
- **App mobile**: chat com memória e **ligação por voz** com o CoS;
  notificações, aprovações e conversa com diretores.
- **Funcionamento autônomo**: tarefas agendadas ou disparadas por eventos,
  mesmo com o computador desligado; o CoS acompanha os departamentos e reporta
  o que importa.

Como chegar lá: `docs/ROADMAP.md`.

## Princípios
- Começar pequeno, com trabalho real, e não com documentos sobre o que se faria.
- Baixo custo: nada pago sem necessidade e sem aprovação.
- Humano no controle: aprovação para qualquer ação externa e para "contratar" agentes.
- Honestidade operacional: sempre separar o executado, o simulado e o inexistente.

## Direção definida pelo fundador (2026-11-11)
- **Automação & Tecnologia será o maior departamento.** Ele vai criar
  automações, sistemas internos e vários SaaS para os negócios, com muitos
  agentes e skills (incluindo o que fizer sentido do repositório ECC). O
  fundador manda a ideia ao Chief of Staff (ou direto ao diretor), e o
  departamento tem capacidade para construir.
- **Escritório 3D de verdade:** um prédio de vidro com andares ou setores por
  departamento. Cada diretor tem a própria sala, e há salas com os
  funcionários. Os personagens se movem enquanto trabalham, ao vivo. Cada
  personagem é uma conversa: dá para falar só com um funcionário, que conhece
  apenas a própria parte. Não é prioridade agora, mas é para onde vamos.
