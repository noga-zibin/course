import {Showcase} from './Badges';
import React, {useEffect, useState} from 'react';
import {AppState, Platform, View} from 'react-native';
import {visibleErrorMessage} from '../core/account-scope';
import {copyText} from '../platform/i18n';
import {Button, Copy, Dialog, Notice, Row, usePendingAction} from './components';
import {useApp} from './context';
import {usePresenceRefresh} from './Presence';
import type {PublicAppearance} from '../core/types';
import {PlayerIdentity} from './PlayerIdentity';
import {PlayerInteractionContext, type PlayerSummary} from './player-interaction-context';
export {usePlayerInteractions} from './player-interaction-context';

type Activity = PublicAppearance & {
  display_name?: string;
  online?: boolean | null;
  blocked_by_you?: boolean | null;
  current_match?: {id: string; game_name: string} | null;
};

export function PlayerInteractions({children}: {children: React.ReactNode}) {
  const {p, run} = useApp();
  const refreshPresence = usePresenceRefresh();
  const [player, setPlayer] = useState<PlayerSummary | null>(null);
  const [offer, setOffer] = useState(false);
  const setting = usePendingAction();
  const block = async (id: string, blocked = true) => {
    const path = '/messenger/blocks/' + encodeURIComponent(id) + (blocked ? '' : '?blocked=false');
    const result = await p.actions.messengerRequest('PUT', path);
    refreshPresence?.();
    if (result.offer_guest_block) setOffer(true);
  };
  const close = () => setPlayer(null);
  return <PlayerInteractionContext.Provider value={{open: setPlayer, block}}>
    {children}
    {player && <Dialog instant visible title={copyText('Profile')} onClose={close}>
      <PlayerMatchActivity key={player.id} id={player.id} player={player} onOpen={close}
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
  </PlayerInteractionContext.Provider>;
}

export function PlayerMatchActivity({id, onOpen, player, onBlock}: {
  id: string; onOpen: () => void; player?: PlayerSummary; onBlock?: (blocked: boolean) => Promise<void>;
}) {
  const {p, run, openMatch} = useApp();
  const [activity, setActivity] = useState<Activity>();
  const [profile, setProfile] = useState<PublicAppearance & {display_name:string}>();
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
        if (active) {
          setActivity(result);
          if (player && result.display_name) setProfile(result);
          setError('');
        }
      } catch (error) {
        if (active) {setActivity(undefined); setError(visibleErrorMessage(error) ?? '');}
      } finally {busy = false;}
    }
    void refresh();
    const timer = setInterval(refresh, 15000);
    const resume = AppState.addEventListener('change', state => {if (state === 'active') void refresh();});
    return () => {active = false; clearInterval(timer); resume.remove();};
  }, [api, id, player, p.network, p.messengerAvailable]);
  const match = activity?.current_match;
  // Keep the tapped row's look while loading or offline. A refreshed
  // public profile replaces it entirely, including unequipped items.
  const appearance = profile ?? player?.appearance;
  const name = profile?.display_name || player?.name || '';
  return <>
    {player && <View accessible accessibilityRole="header" accessibilityLabel={name}>
      <PlayerIdentity stacked profile={appearance} label={name} index={player.index}
        size={72} nameStyle={{fontSize:21}} profilePress={false}/>
    </View>}
    <Showcase ids={activity?.showcased_badges ?? appearance?.showcased_badges}/>
    {error && player && <Notice error>{error}</Notice>}
    {player && activity?.online != null && <Copy muted>{copyText(activity.online ? 'Online' : 'Offline')}</Copy>}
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
