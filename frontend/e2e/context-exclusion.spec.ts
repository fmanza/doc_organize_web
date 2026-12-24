import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import { expect, test } from '@playwright/test';

import {
  ADMIN_PASSWORD,
  ADMIN_USER,
  choose,
  DESTINATION,
  ensureLocation,
  locationId,
  login,
} from './helpers';
import { api, runOperation } from './w9';

// 3.20.0 (doc_organize 4.1.0): excluir un documento con confirmación, que siga fuera al cambiar el original, y comparar
// las dos formas de buscar palabras clave. Cada ejecución usa su propia subcarpeta sintética.
test.skip(!ADMIN_USER || !ADMIN_PASSWORD, 'Define DOW_E2E_ADMIN_USER y DOW_E2E_ADMIN_PASSWORD');

/** La carpeta en el host (los E2E corren en frontend/; la crea scripts/e2e_data.sh y compose la monta en /mnt/e2e). */
const FOLDER = join(process.cwd(), '..', 'dev-data', 'e2e', 'exclusiones');
const SOURCE = 'Exclusiones origen';

/** «acta» está dentro de «contacta»: solo cuenta si se busca también dentro de otras palabras. */
const TEMPLATE = `---
schema: 2
title: Palabras E2E
axes:
  - key: domains
    name: Dominios
    organizes: folder
    entries:
      - slug: actas
        name: Actas
        keywords: [acta]
  - key: material_types
    name: Tipos de material
    organizes: subfolder
    entries:
      - slug: original
        name: Original
---
Plantilla sintética de los E2E.
`;

test('una exclusión se mantiene al cambiar el original y «Calidad» compara las palabras clave', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const stamp = `${Date.now()}`;
  const folder = join(FOLDER, stamp);
  mkdirSync(folder, { recursive: true });
  writeFileSync(join(folder, 'reunion.txt'), 'Acta sintética de la sesión.\n');
  writeFileSync(join(folder, 'aviso.txt'), 'Contacta con el equipo de soporte sintético.\n');
  writeFileSync(join(folder, 'receta.txt'), 'Receta sintética de cocina.\n');
  try {
    await login(page);
    await ensureLocation(page, SOURCE, [/^e2e$/, /^exclusiones$/], { usage: 'Origen', rw: false });
    await ensureLocation(page, DESTINATION, [/^e2e-out$/], { usage: 'Destino', rw: true });
    const template = await api(page, 'PUT', '/api/v1/taxonomy-templates/palabras-e2e', {
      markdown: TEMPLATE,
    });
    expect([200, 201]).toContain(template.status());
    const created = await api(page, 'POST', '/api/v1/projects', {
      name: `Exclusiones ${stamp}`,
      source_location_id: await locationId(page, SOURCE),
      source_subpaths: [stamp],
      destination_location_id: await locationId(page, DESTINATION),
      destination_parent: '',
      new_folder: `Exclusiones ${stamp}`,
    });
    expect(created.status(), await created.text()).toBe(201);
    const id = ((await created.json()) as { id: number }).id;
    const build = {
      operation: 'context_build',
      catalog: 'template',
      template_name: 'palabras-e2e',
      build_site: false,
    };
    await runOperation(page, id, { operation: 'scan' }, 300_000);
    await runOperation(page, id, build);

    // Excluir: dice hasta dónde llega y pide confirmación.
    await page.goto(`/projects/${id}/context/review`);
    const receta = page.getByRole('row', { name: /receta\.txt/ }).first(); // la otra es la de «Decisiones»
    await receta.getByRole('button', { name: 'Excluir' }).click();
    const dialog = page.getByRole('dialog', { name: 'Excluir del contexto' });
    await expect(dialog).toContainText('«Todos los convertidos» no miran estas decisiones');
    await dialog.getByRole('textbox', { name: 'Motivo (opcional)' }).fill('No es del proyecto');
    await dialog.getByRole('button', { name: 'Excluir' }).click();
    await expect(dialog).toBeHidden();

    // Cambia el original: sigue fuera y la cola lo dice.
    writeFileSync(join(folder, 'receta.txt'), 'Receta sintética de cocina, segunda edición corregida.\n');
    await runOperation(page, id, { operation: 'scan' }, 300_000);
    const rebuilt = await runOperation(page, id, build);
    expect(rebuilt.result).toMatchObject({
      excluded_by_decision: 1,
      excluded_changed: 1,
      unreadable_json: 0,
    });
    await page.reload();
    await expect(receta).toContainText('Excluido, el original cambió');
    await receta.getByRole('button', { name: /Mantener excluido/ }).click();
    await expect(receta.getByRole('button', { name: /Mantener excluido/ })).toBeHidden();
    await runOperation(page, id, build);
    await page.reload();
    await expect(page.getByRole('region', { name: 'Decisiones' })).toContainText('No es del proyecto');
    await expect(page.getByText('Excluido, el original cambió')).toBeHidden();

    // Calidad: «aviso.txt» solo va a «Actas» porque «acta» está dentro de «contacta».
    await page.goto(`/projects/${id}/context/quality`);
    const card = page.getByRole('region', { name: 'Palabras clave: dentro de otras o completas' });
    await card.getByRole('button', { name: 'Comparar las dos formas' }).click();
    await expect(card.getByText(/^1 documento de 2 cambia$/)).toBeVisible({ timeout: 120_000 });
    const changes = card.getByRole('table', { name: 'Documentos que cambian según las palabras clave' });
    await expect(changes).toContainText('aviso.txt');

    // El propietario cambia el ajuste y la siguiente construcción lo usa.
    await page.goto(`/projects/${id}`);
    await page.getByRole('button', { name: 'Editar', exact: true }).click();
    await choose(page, /Buscar las palabras clave/, 'Solo palabras y frases completas');
    await page.getByRole('dialog').getByRole('button', { name: 'Guardar' }).click();
    await expect(page.getByRole('dialog')).toBeHidden();
    const whole = await runOperation(page, id, build);
    expect(whole.result).toMatchObject({ keyword_match: 'word' });
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});
