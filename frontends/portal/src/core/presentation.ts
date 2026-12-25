import type {AttentionCounts, PortalState} from './types';

// The service controls presentation only. Handlers, permission checks and
// routes come from this binary, including when an older app sees a new ID.
export const drawerItems = ['games','build','matches','chats','calls','daily-seed','streak','leaderboard',
  'record','notifications','store','account'] as const;
export type DrawerItemId = typeof drawerItems[number];

export function drawerItemCount(kind: DrawerItemId, attention: AttentionCounts | null, unread: number): number {
  switch (kind) {
    case 'notifications': return unread;
    case 'build': return attention?.feedback ?? 0;
    case 'matches': case 'chats': case 'calls': case 'streak': return attention?.[kind] ?? 0;
    default: return 0;
  }
}

export function menuBadgeCount(state: Pick<PortalState, 'account' | 'presentation' | 'attentionCounts' | 'unreadNotifications'>): number {
  if (!state.account) return 0;
  // Approvals is pinned separately from the configurable drawer rows.
  let total = state.attentionCounts?.approvals ?? 0;
  for (const kind of state.presentation?.menu ?? drawerItems) {
    total += drawerItemCount(kind, state.attentionCounts, state.unreadNotifications);
  }
  return total;
}

const playModes = ['randomOpponent', 'communityMatch', 'tournament'] as const;
type PlayMode = typeof playModes[number];
type PlayModeVisibility = Partial<Record<PlayMode, boolean>>;

function visibility(value: unknown): PlayModeVisibility {
  if (!value || typeof value !== 'object') return {};
  const configured = value as Record<string, unknown>;
  const result: PlayModeVisibility = {};
  for (const mode of playModes) {
    if (typeof configured[mode] === 'boolean') result[mode] = configured[mode];
  }
  return result;
}

export function playModeVisible(settings: Presentation | null | undefined, gameCode: string | undefined, mode: PlayMode) {
  const override = gameCode ? settings?.gamePlayModes?.[gameCode]?.[mode] : undefined;
  return override ?? settings?.playModes?.[mode] ?? true;
}

export type Presentation = {
  menu: DrawerItemId[];
  showWelcome: boolean;
  showSearch: boolean;
  showProposal: boolean;
  showFavorites: boolean;
  showRecent: boolean;
  playModes: PlayModeVisibility;
  gamePlayModes: Record<string, PlayModeVisibility>;
  carouselPageSize: number;
  rollingRows: string[];
  newStoreItems: string[];
};

export function presentation(raw: unknown): Presentation {
  const config = raw && typeof raw === 'object' ? raw as Record<string,unknown> : {};
  const hidden = new Set(Array.isArray(config.hidden) ? config.hidden : []);
  const order = Array.isArray(config.menu) ? config.menu : [];
  const known = (id: unknown): id is DrawerItemId => drawerItems.some(item => item === id);
  // A partial order moves the named items to the top. Only hidden suppresses an item.
  const menu = [...new Set([...order.filter(known), ...drawerItems])].filter(id => !hidden.has(id));
  const size = config.carouselPageSize;
  const gamePlayModes = config.gamePlayModes && typeof config.gamePlayModes === 'object'
    ? Object.entries(config.gamePlayModes).filter(([code]) => code.length <= 64 && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(code))
    : [];
  return {
    menu: menu.length ? menu : [...drawerItems],
    showWelcome: config.showWelcome !== false,
    showSearch: config.showSearch !== false,
    showProposal: config.showProposal !== false,
    showFavorites: config.showFavorites !== false,
    showRecent: config.showRecent !== false,
    playModes: visibility(config.playModes),
    gamePlayModes: Object.fromEntries(gamePlayModes.map(([code, modes]) => [code, visibility(modes)])),
    carouselPageSize: typeof size === 'number' && Number.isInteger(size) && size >= 4 && size <= 40 ? size : 10,
    newStoreItems: Array.isArray(config.newStoreItems) ? config.newStoreItems.filter(id => typeof id === 'string') : [],
    rollingRows: Array.isArray(config.rollingRows) ? config.rollingRows.filter(id => typeof id === 'string') : [],
  };
}
