import { Badge, Box, Portal, Select } from '@mantine/core';
import { useTranslation } from 'react-i18next';

import { ErrorAlert } from '../components/ErrorAlert';
import { useMe } from '../features/auth/useAuth';
import { useTenantChoice } from './useTenantChoice';

/**
 * Tenant activo en la cabecera (Fase 9): el admin de instancia elige en cuál actúa (decisión E2: va en la sesión);
 * el resto ve el nombre de su tenant solo si hay más de uno (la API no les deja listarlos: se muestra siempre).
 * Por debajo de `sm` no cabe: está en el menú de usuario.
 */
export function TenantSwitcher() {
  const { t } = useTranslation();
  const { data: me } = useMe();
  const instance = !!me?.is_instance_admin;
  const { tenants, switchTenant, choose } = useTenantChoice();

  if (!me) {
    return null;
  }
  if (!instance) {
    return (
      <Badge
        variant="light"
        color="gray"
        maw={200}
        visibleFrom="sm"
        aria-label={t('tenants.current', { name: me.tenant.name })}
      >
        {me.tenant.name}
      </Badge>
    );
  }
  return (
    <Box visibleFrom="sm">
      <Select
        aria-label={t('tenants.switch')}
        size="xs"
        w={200}
        data={tenants.map((tenant) => ({
          value: String(tenant.id),
          label: tenant.name,
        }))}
        value={String(me.acting_tenant.id)}
        onChange={(value) => value && choose(Number(value))}
        allowDeselect={false}
        disabled={switchTenant.isPending}
        comboboxProps={{ withinPortal: true }}
      />
      {/* Fuera del flujo de la cabecera (altura fija): flota bajo ella hasta cerrarlo o reintentar. */}
      {switchTenant.isError && (
        <Portal>
          <ErrorAlert
            error={switchTenant.error}
            withCloseButton
            closeButtonLabel={t('common.close')}
            onClose={() => switchTenant.reset()}
            style={{
              position: 'fixed',
              top: 64,
              right: 16,
              zIndex: 1000,
              width: 'min(420px, calc(100vw - 32px))',
            }}
          />
        </Portal>
      )}
    </Box>
  );
}
