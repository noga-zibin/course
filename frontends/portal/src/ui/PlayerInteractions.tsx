import {Showcase} from './Badges';
import React, {createContext, useContext, useEffect, useState} from 'react';
import {AppState, Platform} from 'react-native';
import {visibleErrorMessage} from '../core/account-scope';
import {copyText} from '../platform/i18n';
import {Button, Copy, Dialog, Notice, Row, usePendingAction} from './components';
import {useApp} from './context';
import {usePresenceRefresh} from './Presence';

type Activity = {
  showcased_badges?: string[];
  online?: boolean | null;
  blocked_by_you?: boolean | null;
  current_match?: {id: string; game_name: string} | null;
};

type Interactions = {
  open: (id: string, name: string) => void;
  block: (id: string) => Promise<void>;
};
const Context = createContext<Interactions | null>(null);

export function usePlayerInteractions() {
  return useContext(Context);
}

export function PlayerInteractions({children}: {children: React.ReactNode}) {
  const {p, run} = useApp();
  const refreshPresence = usePresenceRefresh();
  const [player, setPlayer] = useState<{id: string; name: string} | null>(null);
  const [offer, setOffer] = useState(false);
  const setting = usePendingAction();
  const block = async (id: string, blocked = true) => {
    const path = '/messenger/blocks/' + encodeURIComponent(id) + (blocked ? '' : '?blocked=false');
    const result = await p.actions.messengerRequest('PUT', path);
    refreshPresence?.();
    if (result.offer_guest_block) setOffer(true);
  };
  const close = () => setPlayer(null);
  return <Context.Provider value={{open: (id, name) => setPlayer({id, name}), block}}>
    {children}
    {player && <Dialog instant visible title={player.name} onClose={close}>
      <PlayerMatchActivity key={player.id} id={player.id} showOnline onOpen={close}
        onBlock={async blocked => {close(); await block(player.id, blocked);}}/>
    </Dialog>}
    {offer && <Dialog instant visible title={copyText('Block all guests?')} onClose={setting.pending ? undefined : () => setOffer(false)}>
      <Copy>{copyText('You’ve blocked two guest accounts. You can block all guest accounts and change this anytime in Account.')}</Copy>
      <Row>
        <Button compact disabled={setting.pending || !p.network} onPress={() => setting.perform(() => run(async () => {
          await p.actions.messengerRequest('PUT', '/messenger/guest-block', {enabled: true});
          refreshPresence?.();
          setOffer(false);
        }))}>{copyText('Block all guests')}</Button>
        <Button compact secondary disabled={setting.pending} onPress={() => setOffer(false)}>{copyText('Keep allowing guests')}</Button>
      </Row>
    </Dialog>}
  </Context.Provider>;
}

export function PlayerMatchActivity({id, onOpen, showOnline = false, onBlock}: {
  id: string; onOpen: () => void; showOnline?: boolean; onBlock?: (blocked: boolean) => Promise<void>;
}) {
  const {p, run, openMatch} = useApp();
  const [activity, setActivity] = useState<Activity>();
  const [error, setError] = useState('');
  const api = p.actions.messengerRequest;
  useEffect(() => {
    setActivity(undefined);
    setError('');
    if (!p.network || !p.messengerAvailable) return;
    let active = true, busy = false;
    async function refresh() {
      if (busy || AppState.currentState === 'background' || (Platform.OS === 'web' && document.hidden)) return;
      busy = true;
      try {
        const result = await api('GET', '/users/' + encodeURIComponent(id) + '?activity=true');
        if (active) {setActivity(result); setError('');}
      } catch (error) {
        if (active) {setActivity(undefined); setError(visibleErrorMessage(error) ?? '');}
      } finally {busy = false;}
    }
    void refresh();
    const timer = setInterval(refresh, 15000);
    const resume = AppState.addEventListener('change', state => {if (state === 'active') void refresh();});
    return () => {active = false; clearInterval(timer); resume.remove();};
  }, [api, id, p.network, p.messengerAvailable]);
  const match = activity?.current_match;
  return <>
    <Showcase ids={activity?.showcased_badges}/>
    {error && showOnline && <Notice error>{error}</Notice>}
    {showOnline && activity?.online != null && <Copy muted>{copyText(activity.online ? 'Online' : 'Offline')}</Copy>}
    {match && <Button compact secondary disabled={!p.network} onPress={() => run(async () => {
      onOpen();
      await openMatch(match.id);
    })}>{copyText('Watch {game}', {game: match.game_name})}</Button>}
    {onBlock && activity?.blocked_by_you != null && <Button compact secondary disabled={!p.network}
      onPress={() => run(() => onBlock(!activity.blocked_by_you))}>{copyText(activity.blocked_by_you ? 'Unblock' : 'Block')}</Button>}
  </>;
}

export function GuestBlockSetting() {
  const {p, run} = useApp();
  const refreshPresence = usePresenceRefresh();
  const [enabled, setEnabled] = useState<boolean>();
  const {pending, perform} = usePendingAction();
  const api = p.actions.messengerRequest;
  useEffect(() => {
    if (!p.network) return;
    let active = true;
    api('GET', '/messenger/guest-block').then(result => {
      if (active && (result.enabled || result.offered)) setEnabled(Boolean(result.enabled));
    }).catch(() => {});
    return () => {active = false;};
  }, [api, p.network]);
  if (enabled === undefined) return null;
  return <Row>
    <Button compact secondary selected={enabled} disabled={pending || !p.network} onPress={() => perform(() => run(async () => {
      const result = await api('PUT', '/messenger/guest-block', {enabled: !enabled});
      setEnabled(result.enabled);
      refreshPresence?.();
    }))}>{copyText(enabled ? 'Allow guest accounts' : 'Block all guests')}</Button>
    {enabled && <Copy muted>{copyText('Guest accounts are blocked')}</Copy>}
  </Row>;
}
