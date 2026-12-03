# Protocolo de comunicação e delegação

Este documento é a "constituição operacional" dos agentes. Todo agente da AI
Office segue estas regras. A CLI (`npm run office -- ...`) faz valer as regras
que podem ser verificadas por código. As demais dependem das instruções dos agentes.

## 1. Hierarquia e canais

```
Fundador ──► Chief of Staff ──► Diretores ──► (futuro) Especialistas
   │                ▲                │
   └── fala direto ─┼────────────────┘   (permitido; o CoS é avisado)
                    └── colaboração entre departamentos passa pelo CoS
```

| Quem cria a tarefa | Para quem pode delegar                          |
|--------------------|-------------------------------------------------|
| `founder`          | qualquer agente ativo                           |
| `chief-of-staff`   | diretores (ou a si mesmo)                       |
| diretor            | especialistas **ativos** do próprio departamento |
| especialista       | ninguém                                         |

**Por que a colaboração entre departamentos passa pelo CoS?** Assim o CoS
controla prioridades e custo, e evita que dois diretores fiquem trocando
tarefas entre si sem fim. Um diretor que precisa de outro departamento escreve
o pedido em `pedidos_ao_cos` no relatório. O CoS decide e cria a tarefa.

**Limitação técnica (Claude Code):** subagentes não podem invocar outros
subagentes. Por isso:
- o CoS é a **thread principal** da sessão, e só ele invoca diretores;
- um diretor que queira usar um especialista pede ao CoS. O CoS invoca o
  especialista em nome do diretor, numa subtarefa criada pelo diretor.

## 2. Ciclo de vida da tarefa

```
pending ─► in_progress ─► review ─► done
               │  ▲          │  └─► awaiting_approval ─► done | rejected | changes_requested
               ▼  │          ▼                            (somente o fundador)
             blocked     changes_requested ─► in_progress
(pending, in_progress, blocked, changes_requested) ─► cancelled  (quem criou)
```

| Regra | Aplicada por |
|-------|--------------|
| Só o responsável inicia, entrega e bloqueia | CLI |
| Só quem criou a tarefa revisa (done / changes_requested) | CLI |
| `review` exige ao menos uma entrega registrada (arquivo + SHA-256) | CLI |
| Tarefa com ação externa ou criada pelo fundador exige aprovação do fundador | CLI |
| `done` exige todas as subtarefas encerradas | CLI |
| Profundidade máxima de delegação: 2 (missão → diretor → especialista) | CLI |
| Máx. 5 subtarefas por tarefa; máx. 10 tarefas abertas por agente | CLI |
| Máx. 2 rodadas de ajustes; na 3ª a tarefa é bloqueada e escalada | CLI |
| Dados/entregas de um negócio não podem ser usados em outro | CLI |
| `approve`/`reject` não executáveis por agentes | `.claude/settings.json` (deny) |
| Nenhuma ação externa sem aprovação | instruções + permissões |

## 3. Protocolo do Diretor (passo a passo)

Ao receber `negócio=<id>` e `tarefa=<T-xxxx>`:

1. `npm run office -- task show --business <id> --id <T-xxxx>`. Leia as **Lições** no
   topo (§4.3), a tarefa, a tarefa-mãe, `docs/MANUAL-DO-FUNDADOR.md` e `office/businesses/<id>/context.md`
   (inclusive a seção "Aprendizados" do negócio: lições que valem só para ele).
2. `npm run office -- task move --business <id> --id <T-xxxx> --to in_progress --by <seu-id>`
3. Execute o trabalho. Se for impossível (falta de dado, fora do escopo), mova
   para `blocked` com `--note` explicando e pule para o passo 7.
4. Salve as entregas em `office/businesses/<id>/deliverables/<T-xxxx>/`
   (código interno pode ficar em `src/tools/` e `tests/`).
5. Registre cada entrega:
   `npm run office -- deliver --business <id> --id <T-xxxx> --agent <seu-id> --file <caminho> --summary "..."`
6. Registre a execução, de forma honesta:
   `npm run office -- run log --business <id> --task <T-xxxx> --agent <seu-id> --mode real --summary "..."`
   (`--mode simulated` se algo foi suposto/simulado em vez de executado).
7. `npm run office -- task move --business <id> --id <T-xxxx> --to review --by <seu-id>`
8. Responda **somente** com o relatório abaixo:

```
## RELATÓRIO DO DIRETOR
tarefa: T-xxxx
negócio: <id>
status_final: review | blocked
resumo: <3–5 linhas>
entregas:
- <caminho> — <o que é>
como_verificar: <comandos ou passos objetivos>
executado_vs_simulado: <o que foi real; o que foi suposto/simulado>
pedidos_ao_cos: <colaboração com outro departamento, especialista, aprovação — ou "nenhum">
riscos_e_pendencias: <ou "nenhum">
```

Regras do diretor:
- Não invente dados. Marque suposições como **[suposição]**.
- Não execute ações externas, nem instale dependências ou crie contas.
- Não altere o registro (`office/registry/`) nem as tarefas de outros agentes.
- Não edite JSON de tarefas à mão: use a CLI.
- Faça uma única passada, bem feita. Não fique em ciclos de autorrevisão.

## 4. Protocolo do Chief of Staff (missão completa)

1. Registrar a missão: `task create --assignee chief-of-staff --created-by founder`
   (fica `requires_approval` automaticamente).
2. `task move --to in_progress --by chief-of-staff`.
3. Criar 1+ subtarefas (`--parent`) para o(s) diretor(es) **estritamente necessários**.
4. Invocar cada diretor (subagente) com negócio + id da tarefa.
5. Verificar as entregas de verdade (abrir arquivos, rodar testes/comandos).
6. Aceitar (`--to done`, `--lesson` opcional se houve um acerto que vale repetir) ou pedir
   ajustes (`--to changes_requested --lesson "..."` + `task note`).
7. Consolidar um relatório da missão em `deliverables/<missão>/`, registrar
   com `deliver`, mover para `review` e então `approval request`.
8. Reportar ao fundador: resultado, como verificar, real vs. simulado, decisões pendentes.

## 4.1 Controle de qualidade (Automação)

```
diretor entrega (review) ─► CoS invoca code-reviewer ─► qa record pass ─► CoS: done
                                                   └─► qa record fail ─► CoS: changes_requested ─► diretor corrige ─► nova revisão
```
O revisor só confere; não altera código. O veredito fica preso ao SHA-256 das
entregas: qualquer mudança posterior exige nova revisão. Aplicado pela CLI
(`quality_gate` do departamento em `departments.json`).

## 4.2 Limite de uso, metas e avaliação

- **Limite de uso por missão:** o fundador pode limitar quantas execuções de agentes
  (`run log`) uma missão gasta, somando todas as subtarefas
  (`task create --budget-runs N` ou `budget set --id <missão> --runs N --by founder`).
  A partir de 80% (`--warn-percent`) a CLI avisa; no limite, recusa novas execuções e
  subtarefas. **Aumentar é decisão do fundador** (o CoS só registra com `--by chief-of-staff
  --quote "<palavras exatas>"`); cada mudança fica no histórico da missão. Conta execuções,
  não dinheiro: rodamos na assinatura do fundador. `budget status` mostra o uso.
- **Metas:** `goal create` (fundador ou CoS) gera G-01, G-02…; a missão recebe `--goal` e as
  subtarefas herdam. Antes de trabalhar, o agente lê o "por quê" em `task show`.
  Progresso = concluídas / total (sem canceladas), em `goal list` e no `report`.
- **Avaliação:** `agent review` mostra, do histórico, entregas de primeira, rodadas de ajuste,
  reprovações do fundador, bloqueios e revisões do `code-reviewer`. Casos de teste ficam em
  `office/evals/<agente>/`; o CoS roda o caso na sessão e registra a nota (1–5) com
  `eval record --by chief-of-staff`.

## 4.3 Memória (lições dos agentes)

- **Antes de começar**, rode `task show` (ou `inbox`) e siga as **Lições** que aparecem no topo:
  são os erros e acertos anteriores do responsável, neste negócio (erros primeiro).
- **Ao pedir ajuste ou reprovar**, `--lesson` é obrigatório (`task move --to changes_requested`,
  `reject`, `qa record --verdict fail`): escreva a lição de forma concreta e reutilizável — o que
  fazer da próxima vez, em uma linha (10–300 caracteres), **sem dados sensíveis**. Ex.: "Entregar o
  e-mail já escrito, não um modelo para preencher". Ela vira um "erro" na memória do responsável.
  Depois de um `qa record --verdict fail` com lição, o `changes_requested` seguinte não precisa repetir.
- **Acerto** (`task move --to done`, `approve`): `--lesson` opcional; sem ela nada é gravado.
- **Faxina** (só CoS ou fundador): `memory add | archive | merge | promote`. Acima de 15 lições
  ativas a CLI avisa. Lição que se repete vira regra: `memory promote --to docs/receitas/<dept>.md`
  arquiva a lição e o CoS escreve a regra no arquivo à mão.
- Arquivo: `office/businesses/<id>/memory/<agente>.jsonl`, só acrescenta (nada é apagado).

## 5. Mensagens

Toda comunicação fica **ancorada numa tarefa** (`task note --from --to --body`),
para que o histórico seja auditável e possa no futuro alimentar o dashboard, o
chat do app e o escritório 3D sem mudança de modelo de dados.

## 6. Propostas de novos agentes ou departamentos

Agentes **não** criam funcionários nem departamentos. Para propor:
uma tarefa `--requires-approval` com a justificativa (problema, por que um
agente existente não resolve, custo esperado, definição sugerida). Só após
`approve` do fundador o arquivo é criado e o registro é atualizado.

## Skills obrigatórias (fundador, 2026-12-02)
- **Todos os agentes podem usar as skills** (ferramenta `Skill` na definição de cada um; antes só o CoS, o diretor de
  Automação, o revisor de código e o designer conseguiam, e os outros só "sabiam" a lista). Fundador: "a responsabilidade é do
  diretor".
- **O diretor escolhe:** ao planejar, para cada parte do trabalho ele indica em `pedidos_ao_cos` o especialista **e as skills**
  que esse especialista deve rodar (da lista "Skills" da definição do diretor e do livro de receitas do departamento). O CoS
  passa essas skills no pedido ao especialista. Se o diretor não indicar, o CoS indica.
- **O especialista roda de fato** a skill indicada antes de produzir a entrega; pode usar outra da própria área se couber e
  diz qual e por quê. Não usa skill de fora da área nem skill que faça ação externa (publicar, enviar, gastar).
- O diretor confere, na revisão, se cada especialista rodou a skill indicada e se ela foi bem aplicada.
- Todo pedido do CoS a um agente nomeia as skills a rodar (de `.claude/skills/`).
- O relatório lista em `skills_usadas` as que rodaram **de fato** (nome + o que apontaram). Skill pedida e não rodada
  = o CoS devolve para ajuste (`changes_requested --lesson`).
- Interfaces: `design-taste-frontend` (taste-skill, escolha do fundador; primeira da fila), `apple-design` + `emil-apple-motion` (estilo Apple), `frontend-design`, `impeccable`, `make-interfaces-feel-better`, `frontend-design-direction` e `accessibility`, além do
  `ui-designer`. Pesquisa: `market-research`/`research-ops`. Revisão de código: `security-scan` + `production-audit`.
