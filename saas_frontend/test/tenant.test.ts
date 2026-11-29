import test from 'node:test';
import assert from 'node:assert/strict';

import { getTenantId, registrationEnabled } from '../lib/tenant.ts';

function storageWith(value: string | null): Pick<Storage, 'getItem'> {
  return { getItem: () => value };
}

test('reads tenant from the stored user', () => {
  const storage = storageWith(JSON.stringify({ username: 'admin', role: 'admin', tenant_id: 'tenant-a' }));
  assert.equal(getTenantId(storage), 'tenant-a');
});

test('falls back safely for missing or malformed users', () => {
  assert.equal(getTenantId(storageWith(null)), 'default-tenant');
  assert.equal(getTenantId(storageWith('{bad json')), 'default-tenant');
  assert.equal(getTenantId(storageWith('{}')), 'default-tenant');
  assert.equal(getTenantId(undefined), 'default-tenant');
});

test('registration is enabled only by an explicit true value', () => {
  assert.equal(registrationEnabled('true'), true);
  assert.equal(registrationEnabled('false'), false);
  assert.equal(registrationEnabled(''), false);
  assert.equal(registrationEnabled(undefined), false);
});
