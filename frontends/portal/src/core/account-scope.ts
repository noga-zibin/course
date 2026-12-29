import type {Account} from './types';

export function hasVerifiedPlayerLogin(account:Account|null|undefined) {
  const links=account?.linked??account?.linked_accounts;
  return Array.isArray(links)?links.some(link=>typeof link?.kind==='string'&&link.kind!=='review'):account?.is_verified===true;
}

// Work started under an older account must stop before it updates the current UI.
export class AccountScopeChangedError extends Error {
  constructor() { super('Account changed'); }
}

export function visibleErrorMessage(error: unknown): string | null {
  if (error instanceof AccountScopeChangedError) return null;
  return error instanceof Error ? error.message : String(error);
}
