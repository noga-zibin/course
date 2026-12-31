import {offlineText} from './offlineText';
import {gameCopy} from '../core/game-copy';
import * as storage from './storage';
import {isQuotaError,touchTranslationCache,translationEvictions} from './recoverable-cache';
import {reportCacheFailure} from './cache-diagnostics';
let locale = 'en';
let messages: Record<string, string> = {};
let interfaceCopy: Record<string,string> = {};
let bundle: any = null;
let direction: 'ltr' | 'rtl' = 'ltr';
let baseUrl = '';
let offlineOnly = false;
let localeRequest = 0;
let locales: any[] = [{ code: 'en', name: 'English', direction: 'ltr' }, { code: 'es', name: 'Español', direction: 'ltr' }, { code: 'fr', name: 'Français', direction: 'ltr' }, { code: 'de', name: 'Deutsch', direction: 'ltr' }, { code: 'pt', name: 'Português', direction: 'ltr' }, { code: 'zh', name: '中文', direction: 'ltr' }, { code: 'hi', name: 'हिन्दी', direction: 'ltr' }, { code: 'ar', name: 'العربية', direction: 'rtl' }];
const listeners = new Set<() => void>();
// Renderer terminology can survive in older game packages and cached catalogs.
// Clean only displayed copy; source packages, identifiers and move values stay intact.
export function playerText(source: string): string {
  if (!/declarative/i.test(source)) return source;
  return source.replace(/[\[(]\s*declarative\s*[\])]/gi, '')
    .replace(/declarative/gi, '')
    .replace(/[ \t]{2,}/g, ' ')
    .replace(/[ \t]+([.,;:!?])/g, '$1')
    .replace(/^[ \t]*[-–—:|]+[ \t]*|[ \t]*[-–—:|]+[ \t]*$/g, '')
    .trim();
}
// Explicitly authored interface copy only. Game text and account names enter
// through parameters and are never used as translation keys.
export function copyText(source: string, params: Record<string, any> = {}, fallback = source): string {
  const override=Object.hasOwn(interfaceCopy,source)?interfaceCopy[source]:undefined;
  const localized = locale === 'en' ? undefined : offlineText.copy[source]?.[locale];
  const value = typeof override==='string' ? override : localized ?? fallback;
  return playerText(value.replace(/\{(\w+)\}/g, (match, name) => Object.hasOwn(params, name) ? String(params[name]) : match));
}
export function playerCountLabel(count: number | string): string {
  return count === 1 ? copyText('1 player') : copyText('{count} players', {count});
}

export function unreadMessageLabel(count: number): string {
  return count === 1 ? copyText('1 unread message') : copyText('{v0} unread messages', {v0:count});
}

export function moveCountLabel(count: number): string {
  return count === 1 ? copyText('1 move') : copyText('{count} moves', {count});
}

export function puzzleGoalLabel(card: Pick<import('../game/puzzle').PuzzleCard, 'goal' | 'limit'>): string {
  if (!card.goal) return copyText('Win in {count} moves', {count: card.limit});
  const text = card.goal.text[getLocale()] || card.goal.text.en;
  return text + ' · ' + moveCountLabel(card.limit);
}

export function tokenCountLabel(count: number): string {
  return count === 1 ? copyText('1 token') : `${count} ${copyText('tokens')}`;
}

export function leaderboardRecordLabel(wins: number, ties: number, losses: number): string {
  const summary = copyText('{wins} wins · {ties} ties · {losses} losses', {wins, ties, losses});
  if (locale !== 'en' || summary !== `${wins} wins · ${ties} ties · ${losses} losses`) return summary;
  return [
    `${wins} ${wins === 1 ? 'win' : 'wins'}`,
    `${ties} ${ties === 1 ? 'tie' : 'ties'}`,
    `${losses} ${losses === 1 ? 'loss' : 'losses'}`,
  ].join(' · ');
}

export function tokensEarnedLabel(tokens: number): string {
  return tokens === 1 ? copyText('1 token earned') : copyText('{tokens} tokens earned', {tokens});
}

export function rematchCostLabel(tokens: number): string {
  return tokens === 1 ? copyText('Rematch · 1 token') : copyText('Rematch · {v0} tokens', {v0: tokens});
}

export function t(key: string, params: Record<string, any> = {}, fallback = key): string {
  let value: string | undefined = messages[key];
  if (value === undefined && locale !== 'en' && !Object.hasOwn(interfaceCopy, fallback)) {
    const bundled = offlineText.messages;
    value = bundled[locale]?.[key];
  }
  return playerText((value ?? copyText(fallback)).replace(/\{(\w+)\}/g, (match, name) => Object.hasOwn(params, name) ? String(params[name]) : match));
}
export function plural(key: string, count: number, params: Record<string, any> = {}, fallbacks: Record<string, string> = {}): string {
  const form = new Intl.PluralRules(locale).select(count); return t(`${key}_${form}`, { count, ...params }, fallbacks[form] ?? fallbacks.many ?? key);
}
export const getLocale = () => locale;
export const getDirection = () => direction;
export const getLocales = () => locales;
export const subscribeI18n = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };
// Metadata-only renames keep the playable version. A cached bundle or the
// original board can still carry the former name. Match only title labels,
// never action names, rules, IDs or arbitrary occurrences inside a string.
function titleKey(value:string) {
  return playerText(value).normalize('NFC').toLowerCase().trim();
}
export function gameTexts(game: any): any {
  const translated = bundle?.games?.[game?.id];
  const pinned = game?.translations?.[locale];
  const aliases:string[] = game?.hidden_alternative_names ?? [];
  const hidden = (name:string) => aliases.some(alias=>titleKey(alias)===titleKey(name));
  const bundleName=translated?.name || translated?.display_name;
  const current = translated && translated.version===game?.version && !(bundleName && hidden(bundleName));
  // A stale localized title should not displace a current public name.
  // Keep using the locale's instructions and client strings.
  const entry = current ? translated : pinned && typeof pinned==='object'
    ? {...pinned,strings:pinned.client_strings ?? pinned.strings ?? {}} : null;
  const candidate=entry?.name || entry?.display_name;
  const texts=candidate && hidden(candidate)
    ? {...entry,name:game.name,display_name:game.name} : entry;
  const source = game?.declarative_ui?.strings;
  const name = texts?.name || texts?.display_name || game?.name;
  if(!source || !name)return texts;
  // Offline packages downloaded before a rename have no search aliases.
  // A current bundle can still identify their exact former title.
  const cachedName=game._sourceText?.name ?? game.name;
  const oldPackage=current && cachedName && cachedName!==name;
  if(!aliases.length && !oldPackage)return texts;
  const strings = texts?.strings ?? source;
  const replacements:Record<string,string> = {};
  for(const key of Object.keys(source)){
    if(key!=='title' && !/^(loc|text)_\d+$/.test(key))continue;
    const label=source[key];
    if(typeof label!=='string'||!label.trim()||!strings[key])continue;
    // Some editions print just the series or subtitle on the board.
    const match=hidden(label) || (oldPackage && titleKey(cachedName)===titleKey(label)) ||
      (key==='title' && aliases.some(alias=>
        alias.split(': ').some(part=>titleKey(part)===titleKey(label))));
    if(match && strings[key]!==name)replacements[key]=name;
  }
  return Object.keys(replacements).length ? {...texts,strings:{...strings,...replacements}} : texts;
}
export function localizeGame<T extends { id: string; version: number; name: string; description: string; [key: string]: any }>(game: T): T {
  const previous=game._sourceText||{},original=(key:string,fallback:any)=>Object.hasOwn(previous,key)?previous[key]:fallback;
  const source={name:original('name',game.name),description:original('description',game.description),
    game_logic_rules:original('game_logic_rules',game.game_logic_rules??game.rules),
    game_ui_rules:original('game_ui_rules',game.game_ui_rules??game.ui_instructions),
    tutorial_text:original('tutorial_text',game.tutorial_text??game.tutorial?.text)};
  const texts=gameTexts(game),authored=locale==='en'?null:game.translations?.[locale];
  const translated=(value:unknown)=>typeof value==='string'&&value.trim()?value:undefined;
  const name=playerText(translated(texts?.name)||translated(texts?.display_name)||source.name);
  const copy=gameCopy({name,hidden_alternative_names:game.hidden_alternative_names});
  const display=(value:any)=>typeof value==='string'?copy(playerText(value)):value;
  return {...game,_sourceText:source,name,description:display(translated(texts?.description)||translated(texts?.short_description)||source.description),
    game_logic_rules:display(translated(authored?.game_logic_rules)||source.game_logic_rules),
    game_ui_rules:display(translated(authored?.game_ui_rules)||source.game_ui_rules),
    tutorial_text:display(translateTutorial(source.tutorial_text,authored?.tutorial_strings))};
}
function translateTutorial(source:unknown,table:unknown):unknown {
  if(typeof source!=='string'||!table||typeof table!=='object')return source;
  const entries=Object.entries(table).filter(([key,value])=>key&&typeof value==='string'&&value&&source.includes(key));
  if(!entries.length)return source;
  const values=Object.fromEntries(entries),pattern=entries.map(([key])=>key).sort((a,b)=>b.length-a.length).map(key=>key.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|');
  // One literal pass: translated output must never become another source key.
  return source.replace(new RegExp(pattern,'g'),key=>values[key] as string);
}
async function cacheGet(key: string) { try { const text = await storage.getItem(key); if (!text) return null; const value = JSON.parse(text); await touchTranslationCache(storage,key); return value; } catch(error) { reportCacheFailure('translation-read',error);return null; } }
async function cacheSet(key: string, value: any) {
  let candidates:Awaited<ReturnType<typeof translationEvictions>>|null=null;
  for(;;){
    try {await storage.setItem(key,JSON.stringify(value));await touchTranslationCache(storage,key);return;}
    catch(error){
      if(!isQuotaError(error)){reportCacheFailure('translation-write',error);return;}
      candidates??=(await translationEvictions(storage)).filter(entry=>entry.key!==key).sort((a,b)=>a.at-b.at||a.key.localeCompare(b.key));
      const oldest=candidates.shift();
      if(!oldest){reportCacheFailure('translation-write',error);return;}
      try{await storage.removeItem(oldest.key);}catch(cleanupError){reportCacheFailure('eviction',cleanupError);}
    }
  }
}
function adopt(value: any) { bundle = value; interfaceCopy=value.catalog?.interface_copy??{}; messages = value.catalog?.messages ?? value.messages ?? {}; direction = value.direction ?? value.catalog?.direction ?? 'ltr'; listeners.forEach(fn => fn()); }
const LOCALE_CHOICE_KEY = 'game-platform.locale.v1';
function savedLocale(raw: string | null): string | undefined {
  if (!raw) return undefined;
  let value: unknown = raw;
  try { value = JSON.parse(raw); } catch { /* Older Portal versions stored a bare locale. */ }
  // The cached locale list can be incomplete at startup.
  return typeof value === 'string' && /^[a-z]{2,3}(?:[-_][a-z0-9]{2,8})*$/i.test(value) ? value : undefined;
}
export async function configureI18n(base: string, preferred?: string, localOnly = false, onCached?:()=>void, background?:Promise<void>): Promise<void> {
  baseUrl = base; offlineOnly = localOnly;
  const [savedLocales,stored] = await Promise.all([cacheGet('game-platform.i18n-locales.v1'),storage.getItem(LOCALE_CHOICE_KEY).catch(()=>null)]);
  const cachedList = Array.isArray(savedLocales) ? savedLocales : savedLocales?.locales;
  if (Array.isArray(cachedList) && cachedList.length) locales = cachedList;
  const value = preferred || savedLocale(stored) || 'en';
  async function updateLocales() {
    if(localOnly)return;
    if(background)await background;
    if(baseUrl!==base||offlineOnly)return;
    try {
      const response=await fetch(`${base}/i18n/locales`);
      if(!response.ok)return;
      const data=await response.json();
      if(baseUrl!==base||offlineOnly||!Array.isArray(data.locales)||!data.locales.length)return;
      locales=data.locales;
      if(!bundle)direction=locales.find(item=>item.code===locale)?.direction??'ltr';
      listeners.forEach(fn=>fn());
      await cacheSet('game-platform.i18n-locales.v1',data);
    } catch { /* retain the local list */ }
  }
  await Promise.all([setLocale(value,onCached,stored!==JSON.stringify(value),background),updateLocales()]);
}
export async function setLocale(value: string, onCached?:()=>void, persist=true, background?:Promise<void>): Promise<boolean> {
  const request = ++localeRequest, base = baseUrl, localOnly = offlineOnly;
  const current = () => request === localeRequest;
  locale = value; direction = locales.find(item => item.code === value)?.direction ?? 'ltr';
  if(persist)await storage.setItem(LOCALE_CHOICE_KEY, JSON.stringify(value)).catch(error => reportCacheFailure('locale',error));
  if (!current()) return false;
  const key = `game-platform.i18n-bundle.v1:${value}`;
  const saved = await cacheGet(key); if (!current()) return false;
  if (saved?.data) adopt(saved.data); else { messages = {}; interfaceCopy={}; bundle = null; listeners.forEach(fn => fn()); }
  onCached?.();
  if(background)await background;
  if (!current()) return false;
  if (!localOnly) try {
    const etag=saved?.data && typeof saved.etag==='string' ? saved.etag : undefined;
    // A normal browser cache hit can expose a validated 304 as a 200 with
    // the cached body. Use our validator to skip parsing and applying it twice.
    const response=await fetch(`${base}/i18n/bundle/${encodeURIComponent(value)}`,etag
      ? {cache:'no-store',headers:{'If-None-Match':etag}}
      : undefined);
    if(response.ok && current()) {
      const data=await response.json();
      if(!current())return false;
      adopt(data);
      await cacheSet(key,{data,etag:response.headers.get('etag')??undefined});
    }
  } catch { /* cached catalogs and supplied English fallbacks remain usable */ }
  return current();
}
// Refresh just the interface when the app resumes. Keep downloaded game text.
export async function refreshInterface(): Promise<void> {
  if (offlineOnly) return;
  const request=localeRequest, code=locale, base=baseUrl;
  try {
    const response=await fetch(`${base}/i18n/${encodeURIComponent(code)}`);
    if(!response.ok)return;
    const catalog=await response.json();
    if(request!==localeRequest||base!==baseUrl||catalog?.locale!==code||!catalog.messages||
       !catalog.interface_copy||catalog.version===bundle?.catalog?.version)return;
    const data={...bundle,catalog};
    adopt(data);
    await cacheSet(`game-platform.i18n-bundle.v1:${code}`,{data});
  } catch { /* Keep the last good locale and any offline games. */ }
}
export const I18n = { t, plural, code: getLocale, direction: getDirection, locales: getLocales, gameTexts, setLocale };
