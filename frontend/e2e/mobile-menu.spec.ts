import { expect, test } from '@playwright/test';

import { ADMIN_PASSWORD, ADMIN_USER, login } from './helpers';

// 3.0: el menú en pantallas estrechas. jsdom (31+) evalúa las media queries con un ancho fijo de 1024 px, así que en
// Vitest el botón (`hiddenFrom="sm"`) queda oculto: que se vea, abra y pliegue el menú se prueba aquí, con un móvil.
test.skip(!ADMIN_USER || !ADMIN_PASSWORD, 'Define DOW_E2E_ADMIN_USER y DOW_E2E_ADMIN_PASSWORD');
test.use({ viewport: { width: 375, height: 800 } });

test('en un móvil, el botón abre el menú y se pliega al navegar', async ({ page }) => {
  await login(page);

  const open = page.getByRole('button', { name: 'Abrir el menú' });
  await expect(open).toBeVisible();
  await expect(open).toHaveAttribute('aria-expanded', 'false');
  await expect(open).toHaveAttribute('aria-controls', 'app-navbar');

  await open.click();
  await expect(page.getByRole('button', { name: 'Cerrar el menú' })).toHaveAttribute('aria-expanded', 'true');
  const navigation = page.getByRole('navigation', { name: 'Navegación principal' });
  await expect(navigation).toBeVisible();

  await navigation.getByRole('link', { name: 'Ejecuciones' }).click();
  await expect(page).toHaveURL(/\/runs/);
  // Mantine pliega el menú desplazándolo fuera de la pantalla (sigue en el DOM): el estado lo da `aria-expanded`.
  await expect(page.getByRole('button', { name: 'Abrir el menú' })).toHaveAttribute('aria-expanded', 'false');
});

// 390 px es un móvil corriente; 320 px, el ancho que pide WCAG 1.4.10 (reajuste sin desplazamiento horizontal).
for (const width of [390, 320]) {
  test(`a ${width} px la cabecera cabe y el tenant está en el menú de usuario`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await login(page);

    const header = page.getByRole('banner');
    // A 320 px el título se recorta con puntos, pero no desaparece; su nombre accesible es siempre el completo.
    const title = header.getByRole('heading', { name: 'doc_organize web' });
    await expect(title).toBeInViewport({ ratio: 1 });
    expect((await title.boundingBox())?.width).toBeGreaterThan(80);
    await expect(header.getByRole('combobox', { name: 'Tenant activo' })).toBeHidden();
    const userMenu = header.getByRole('button', { name: /^Menú de usuario de/ });
    await expect(userMenu).toBeInViewport({ ratio: 1 });
    expect(await page.locator('html').evaluate((html) => html.scrollWidth)).toBeLessThanOrEqual(width);

    // Con el teclado: abrir, llegar al tenant activo, cerrar con Escape y recuperar el foco.
    await userMenu.focus();
    await page.keyboard.press('Enter');
    const menu = page.getByRole('menu');
    await expect(menu).toBeInViewport({ ratio: 1 });
    const tenants = menu.getByRole('group', { name: 'Tenant activo' });
    await expect(tenants.locator('[role="menuitem"][aria-current="true"]')).toHaveCount(1);
    await page.keyboard.press('ArrowDown');
    await expect(tenants.getByRole('menuitem').first()).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(menu).toBeHidden();
    await expect(userMenu).toBeFocused();
  });
}
