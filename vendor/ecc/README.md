# Conteúdo importado do ECC

- Origem: https://github.com/affaan-m/ECC (licença MIT, ver `LICENSE`)
- Commit importado: `d2ef2680594f9a17526a6e1a2e18b3d242c5d17b`
- Data da importação: 2026-11-11, autorizada pelo fundador ("instala tudo que usaríamos")
- Importado: 125 skills em `.claude/skills/` e 39 agentes em `.claude/agents/eng-*.md`
  (renomeados com prefixo `eng-` para não colidir com `chief-of-staff` e `code-reviewer` da AI Office).
- **Não importado:** hooks globais, regras sempre ativas, comandos legados e o plugin.
  Eles rodariam em todos os departamentos; podem ser avaliados depois, um a um.
- Checagem feita na importação: busca por padrões de risco (curl|sh, prompt injection,
  exfiltração de segredos) e leitura dos scripts incluídos. Nada perigoso encontrado.
- Para atualizar: reimportar a partir de um commit novo e revisar o diff.
