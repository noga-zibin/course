import {useEffect, useRef, useState} from 'react';
import {AppState, Platform} from 'react-native';
import {portal, type usePortal} from '../core';
import {gameServices, type GameServicesView} from '../platform/game-services';
import {copyText} from '../platform/i18n';
import {Button, Copy, Row} from './components';
import {useApp} from './context';

type Portal = ReturnType<typeof usePortal>;

function gameProgressAccount(p: Portal, isCurrent: () => boolean) {
  return {
    baseUrl: p.baseUrl,
    accountId: p.account?.id,
    load: () => p.actions.request('GET', '/me/record', undefined, 'inline'),
    isCurrent: () => isCurrent() && portal.getSnapshot().accountGeneration === p.accountGeneration,
  };
}

export function useGameProgressSync(p: Portal, localOnly: boolean) {
  useEffect(() => {
    const service = gameServices;
    if (!service || localOnly || !p.ready || !p.network || !p.account) return;
    let current = true;
    const account = gameProgressAccount(p, () => current);
    const sync = () => { void service.sync(account).catch(() => {}); };
    if (AppState.currentState === 'active') sync();
    const foreground = AppState.addEventListener('change', state => { if (state === 'active') sync(); });
    const timer = setInterval(() => { if (AppState.currentState === 'active') sync(); }, 120_000);
    return () => {
      current = false;
      foreground.remove();
      clearInterval(timer);
    };
  }, [localOnly, p.ready, p.network, p.baseUrl, p.accountGeneration, p.account?.id]);
}

export function GameServices({view}: {view: GameServicesView}) {
  if (Platform.OS !== 'android' || !gameServices || (view === 'tokens' && !gameServices.tokensEnabled)) return null;
  return <PlayGamesControls key={view} view={view}/>;
}

function PlayGamesControls({view}: {view: GameServicesView}) {
  const {p} = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [linked, setLinked] = useState(false);
  const accountId = p.account?.id;
  const current = useRef('');
  const key = JSON.stringify([p.baseUrl, accountId, p.accountGeneration]);
  current.current = key;

  useEffect(() => {
    let active = true;
    current.current = key;
    setLinked(false);
    setError(false);
    setBusy(false);
    if (accountId) void gameServices?.linked(accountId).then(
      value => { if (active) setLinked(value); }, () => {},
    );
    return () => { active = false; current.current = ''; };
  }, [accountId, key]);

  if (!gameServices || !accountId || p.baseUrl.replace(/\/$/, '') !== 'https://buildplay.fun') return null;
  const service = gameServices;
  const change = async (stop = false) => {
    setBusy(true);
    setError(false);
    const isCurrent = () => current.current === key;
    try {
      if (stop) await service.stop(accountId);
      else await service.sync(gameProgressAccount(p, isCurrent), view);
      const next = await service.linked(accountId);
      if (isCurrent()) setLinked(next);
    } catch {
      if (isCurrent()) setError(true);
    } finally {
      if (isCurrent()) setBusy(false);
    }
  };

  return <>
    <Row>
      <Button compact secondary busy={busy} disabled={busy || !p.network} onPress={() => void change()}>
        {copyText('Sync and open {v0}', {v0: service.label})}
      </Button>
      {linked && <Button compact secondary disabled={busy} onPress={() => void change(true)}>
        {copyText('Stop syncing on this device')}
      </Button>}
    </Row>
    {(!linked || service.tokensEnabled) && <Copy small muted>{service.tokensEnabled
      ? copyText('Share your all-time wins, tokens earned and badge progress with {v0}.', {v0: service.label})
      : copyText('Share your all-time wins and badge progress with {v0}.', {v0: service.label})}</Copy>}
    {error && <Copy small>{copyText('Could not sync with {v0}. Check your game profile and try again.', {v0: service.label})}</Copy>}
  </>;
}
