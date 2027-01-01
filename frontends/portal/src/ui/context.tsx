import type {TournamentTier} from '../core/links';
import React, {createContext, useContext} from 'react';
import {usePortal} from '../core';
import type {Match} from '../core/types';
import {t} from '../platform/i18n';
import type {NotificationDelivery} from './useNotificationDelivery';

export type Portal = ReturnType<typeof usePortal>;
export type Screen = 'games' | 'matches' | 'chats' | 'calls' | 'store' | 'local' | 'daily-seed' | 'streak' | 'leaderboard' | 'record' | 'build' | 'feedback' | 'approvals' | 'analytics';
export type AppContext = { p: Portal; setReadableChatRoom?:(room:string)=>void; openPuzzle?:(path:string)=>void; openAgent?:(room:string)=>void; openTournament?: (code:string,tier?:TournamentTier,edition?:string)=>void; openPlayerUrl?: (url:string)=>Promise<void>; callGame?: {room:string; ready:boolean; start:(gameId:string,target?:number)=>Promise<void>}; notificationDelivery: NotificationDelivery; notify: (message: string) => void; notifyStatus: (message: string) => void; run: (task: () => Promise<unknown>) => Promise<void>; openAccount: () => void; navigate: (screen: Screen) => void; openGame: (id: string, code?: string) => Promise<void>; openMatch: (id: string, initialMatch?: Match) => Promise<void>; showSelectedMatch:(id:string,code?:string|null)=>void; scrollContentTo?:(y:number)=>void };
export const Context = createContext<AppContext | null>(null);
export function useApp() { const value = useContext(Context); if (!value) throw new Error('App context missing'); return value; }

// Keep the established locale keys so the same translation catalog serves every client.
export function text(p: Portal, key: string, fallback: string, params: Record<string, unknown> = {}) {
  return t(key, params, fallback);
}
