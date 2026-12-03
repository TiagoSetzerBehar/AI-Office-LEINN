// Abrir um negócio novo (uma "gaveta"): pasta isolada + entrada no registro.
// O registro só muda por decisão do fundador: --by founder, ou o Chief of Staff
// registrando a decisão dada no chat (--by chief-of-staff --quote "<palavras exatas>").
import fs from 'node:fs';
import path from 'node:path';
import { registryDir, businessDir, assertId, OfficeError } from './paths.js';
import { loadDepartments, FOUNDER, CHIEF_OF_STAFF } from './registry.js';
import { readJSON, writeJSON, now } from './store.js';

/** context.md em branco, com as perguntas que o CoS faz ao fundador no primeiro dia. */
export function contextTemplate(name) {
  return `# ${name} — contexto do negócio

> Fonte de verdade sobre este negócio para todos os agentes. Atualize somente com
> informações confirmadas pelo fundador. Marque suposições como **[suposição]**.

## O que é
<!-- Em uma ou duas frases: o que o negócio faz e para quem. -->

## Para quem (público e mercado)
<!-- Quem usa ou compra? Em que país/cidade? Em que idioma os materiais devem sair? -->

## Quem faz o quê
- **Fundador:** decisões e prioridades.
<!-- Outras pessoas (sócios, equipe, fornecedores) e o papel de cada uma, sem dados pessoais. -->

## Objetivo agora
<!-- O que precisa acontecer nos próximos 3 meses? Como saber que deu certo? -->

## Como ganha dinheiro
<!-- Assinatura, venda, comissão...? Ainda não sabe? Escreva "a definir". -->

## Restrições
- Nenhuma ação externa (publicar, enviar, gastar, alterar sistemas) sem aprovação do fundador.
<!-- O que a AI Office NÃO deve fazer neste negócio (ex.: não mexer no código feito por outra equipe). -->

## Informações ainda não confirmadas
<!-- Tudo o que for palpite fica aqui até o fundador confirmar. -->
`;
}

/**
 * Cria office/businesses/<id>/ (business.json, context.md, projects.json, tasks/, deliverables/)
 * e acrescenta o negócio em office/registry/businesses.json. Não altera nenhum negócio existente.
 */
export function createBusiness({ id, name, by, quote = '', description = '' } = {}) {
  assertId(id, 'business');
  if (by !== FOUNDER && by !== CHIEF_OF_STAFF) {
    throw new OfficeError('abrir um negócio novo é decisão do fundador: use --by founder ' +
      '(ou --by chief-of-staff --quote "<palavras exatas do fundador>")');
  }
  if (by === CHIEF_OF_STAFF && (!quote || quote === true)) {
    throw new OfficeError('registro em nome do fundador exige --quote com as palavras exatas dele');
  }
  if (typeof name !== 'string' || !name.trim() || name.trim().length > 80) {
    throw new OfficeError('--nome obrigatório (até 80 caracteres)');
  }
  if (description === true) description = '';
  const title = name.trim();
  const regFile = path.join(registryDir(), 'businesses.json');
  const reg = readJSON(regFile, { businesses: [] });
  if (!Array.isArray(reg.businesses)) throw new OfficeError(`registro inválido: ${regFile} (sem a lista "businesses")`);
  if (reg.businesses.some((b) => b.id === id)) throw new OfficeError(`o negócio "${id}" já existe no registro`);
  const dir = businessDir(id);
  if (fs.existsSync(dir)) throw new OfficeError(`a pasta do negócio "${id}" já existe: ${path.relative(process.cwd(), dir) || dir}`);

  const departments = loadDepartments().filter((d) => d.status === 'active').map((d) => d.id);
  const at = now();
  const business = {
    id,
    name: title,
    description: String(description || ''),
    departments_enabled: departments,
    permissions: {
      external_actions_require_approval: true,
      allowed_external_systems: [],
      notes: 'Publicar, enviar mensagens, gastar dinheiro ou alterar sistemas externos exige aprovação explícita do fundador.',
    },
    constraints: [],
    created: { at, by, ...(by === FOUNDER ? {} : { quote }) },
  };

  // primeiro a pasta, depois o registro: se algo falhar no meio, o registro não aponta para o vazio
  try {
    fs.mkdirSync(path.join(dir, 'tasks'), { recursive: true });
    fs.mkdirSync(path.join(dir, 'deliverables'), { recursive: true });
    writeJSON(path.join(dir, 'business.json'), business);
    writeJSON(path.join(dir, 'projects.json'), { projects: [] });
    fs.writeFileSync(path.join(dir, 'context.md'), contextTemplate(title));
    writeJSON(regFile, { ...reg, businesses: [...reg.businesses, { id, name: title, status: 'active' }] });
  } catch (err) {
    fs.rmSync(dir, { recursive: true, force: true });
    throw err;
  }
  return business;
}
