import { expect, test } from '@playwright/test';

import { ADMIN_PASSWORD, ADMIN_USER, createProject, login } from './helpers';

// Fase 12 (3.9.0) con el worker de compose: escanear los documentos sintéticos de /mnt/e2e/proyectos/2024, buscar
// desde el chat sin IA (el proyecto no tiene contexto: «Todos los convertidos», explícito) y abrir una fuente en el
// visor con la cita resaltada.
test.skip(!ADMIN_USER || !ADMIN_PASSWORD, 'Define DOW_E2E_ADMIN_USER y DOW_E2E_ADMIN_PASSWORD');

test('chat: buscar sin IA y abrir una fuente en el visor', async ({ page }) => {
  test.setTimeout(300_000);
  const project = `Chat ${Date.now()}`;
  await login(page);
  const id = await createProject(page, project);

  await page.goto(`/projects/${id}/scan`);
  await page.getByRole('button', { name: 'Escanear todas las carpetas' }).click();
  await expect(page.getByText('Terminada')).toBeVisible({ timeout: 180_000 });

  await page.goto(`/projects/${id}`);
  await page
    .getByRole('navigation', { name: 'Navegación principal' })
    .getByRole('link', { name: 'Chat', exact: true })
    .click();
  await page.getByRole('button', { name: 'Nueva conversación' }).click();
  await expect(page.getByText('Haz la primera consulta con el formulario de abajo.')).toBeVisible();
  await expect(page.getByText(/aún no tiene contexto organizado/)).toBeVisible();

  await page.getByText('Todos los convertidos', { exact: true }).click();
  await page.getByRole('textbox', { name: /Qué buscar/ }).fill('sintetica');
  await page.getByRole('button', { name: 'Buscar', exact: true }).click();

  const turn = page.getByRole('article', { name: 'Consulta 1' });
  await expect(turn.getByText(/documentos? con coincidencias/)).toBeVisible();
  await expect(turn.getByText('Todos los convertidos', { exact: false })).toBeVisible();
  // El nombre de la conversación sale de la primera búsqueda.
  await expect(page.getByRole('heading', { name: 'sintetica' })).toBeVisible();

  await turn.getByRole('link', { name: 'Nota sintética' }).click();
  await expect(page.getByRole('heading', { name: 'Nota sintética' })).toBeVisible();
  await expect(page.locator('mark#dow-quote')).toBeVisible();
  await expect(page.getByText('La cita de la fuente está resaltada.')).toBeVisible();
});
