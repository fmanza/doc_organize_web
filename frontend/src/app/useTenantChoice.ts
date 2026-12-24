import { useSwitchTenant, useTenants } from '../features/admin/useTenancy';
import { useMe } from '../features/auth/useAuth';

/** Tenants entre los que elige el admin de instancia, el activo y cómo cambiarlo (cabecera y menú de usuario). */
export function useTenantChoice() {
  const { data: me } = useMe();
  const tenants = useTenants(!!me?.is_instance_admin);
  const switchTenant = useSwitchTenant();
  return {
    tenants: tenants.data?.items ?? (me ? [me.acting_tenant] : []),
    activeId: me?.acting_tenant.id,
    switchTenant,
    choose: (id: number, onError?: (error: unknown) => void) =>
      switchTenant.mutate(id === me?.tenant.id ? null : id, onError ? { onError } : undefined),
  };
}
