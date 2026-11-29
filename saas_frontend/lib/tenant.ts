export interface StoredUser {
  username?: string;
  role?: string;
  tenant_id?: string;
}

function browserStorage(): Pick<Storage, 'getItem'> | undefined {
  return typeof window === 'undefined' ? undefined : window.localStorage;
}

export function getTenantId(storage: Pick<Storage, 'getItem'> | undefined = browserStorage()): string {
  if (!storage) return 'default-tenant';
  try {
    const raw = storage.getItem('ascs_user');
    if (!raw) return 'default-tenant';
    const user = JSON.parse(raw) as StoredUser;
    return typeof user.tenant_id === 'string' && user.tenant_id ? user.tenant_id : 'default-tenant';
  } catch {
    return 'default-tenant';
  }
}

export function registrationEnabled(value: string | undefined = process.env.NEXT_PUBLIC_ALLOW_REGISTRATION): boolean {
  return value === 'true';
}
