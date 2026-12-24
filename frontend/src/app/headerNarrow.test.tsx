import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { ADMIN, callsTo, session, stubApi, USER } from '../test/api';
import { renderRoute } from '../test/render';

const OTHER = { id: 2, slug: 'otro', name: 'Tenant de prueba' };
const TENANTS = { body: { items: [ADMIN.tenant, OTHER], total: 2 } };

// El mock de `matchMedia` de los tests responde siempre «no casa»: para el menú de usuario, una pantalla estrecha. Que
// la cabecera quepa a 390 y 320 px lo prueba Playwright (e2e/mobile-menu.spec.ts).
async function openMenu(name: string) {
  const user = userEvent.setup();
  await user.click(await screen.findByRole('button', { name: `Menú de usuario de ${name}` }));
  return { user, menu: await screen.findByRole('menu') };
}

describe('Menú de usuario en pantallas estrechas', () => {
  it('el admin de instancia cambia de tenant con el teclado y el menú sigue abierto', async () => {
    let me: unknown = ADMIN;
    const fetchMock = stubApi({
      ...session(ADMIN),
      'GET /api/v1/auth/me': () => ({ body: me }),
      'GET /api/v1/tenants': TENANTS,
      'PUT /api/v1/auth/tenant': () => {
        me = { ...ADMIN, acting_tenant: OTHER };
        return { body: me };
      },
    });
    renderRoute('/');
    const { user, menu } = await openMenu('Admin');
    const group = within(menu).getByRole('group', { name: 'Tenant activo' });
    const target = await within(group).findByRole('menuitem', { name: OTHER.name });
    const current = within(group).getByRole('menuitem', { name: ADMIN.tenant.name });
    expect(current).toHaveAttribute('aria-current', 'true');

    current.focus();
    await user.keyboard('{ArrowDown}');
    expect(target).toHaveFocus();
    await user.keyboard('{Enter}');

    await waitFor(() =>
      expect(within(group).getByRole('menuitem', { name: OTHER.name })).toHaveAttribute(
        'aria-current',
        'true',
      ),
    );
    const [request] = callsTo(fetchMock, 'PUT', '/api/v1/auth/tenant');
    expect(await request?.clone().json()).toEqual({ tenant_id: OTHER.id });
  });

  it('si el cambio falla, lo avisa', async () => {
    stubApi({
      ...session(ADMIN),
      'GET /api/v1/tenants': TENANTS,
      'PUT /api/v1/auth/tenant': { status: 500, body: { title: 'Error', status: 500 } },
    });
    renderRoute('/');
    const { user, menu } = await openMenu('Admin');
    await user.click(await within(menu).findByRole('menuitem', { name: OTHER.name }));
    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo cambiar de tenant');
  });

  it('el resto de usuarios ve su tenant, sin poder cambiarlo', async () => {
    stubApi(session(USER));
    renderRoute('/');
    const { menu } = await openMenu('Ana');
    expect(within(menu).getByText('ana · Predeterminado')).toBeInTheDocument();
    expect(within(menu).queryByRole('group', { name: 'Tenant activo' })).not.toBeInTheDocument();
  });

  it('en una pantalla ancha el menú no repite el selector de la cabecera', async () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn().mockImplementation((query: string) => ({
        matches: query.includes('min-width'),
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    );
    stubApi({ ...session(ADMIN), 'GET /api/v1/tenants': TENANTS });
    renderRoute('/');
    const { menu } = await openMenu('Admin');
    expect(within(menu).queryByRole('group', { name: 'Tenant activo' })).not.toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Tenant activo' })).toBeInTheDocument();
  });
});
