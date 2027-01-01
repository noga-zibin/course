import {PageBoundary,Progressive} from './PagedScrollView';
import {pageLabels} from './pageLabels';
import {visibleErrorMessage} from '../core/account-scope';
import {chatReceipt,notificationTarget} from '../core/notifications';
import {PresenceDot} from './Presence';
import React, {useEffect, useState} from 'react';
import {Platform, Pressable, Switch, View} from 'react-native';
import {copyText,getDirection,getLocale,playerText,t} from '../platform/i18n';
import type {PlayerLink} from '../core/links';
import type {InAppNotification} from '../core/types';
import {Button, Card, Copy, Dialog, Empty, LoadingSpinner, Notice, Row, Title, colors, usePendingAction} from './components';
import {useApp} from './context';
import {useNotificationTitles} from './useNotificationTitles';
import {formatActivityTimestamp} from './activity-timestamp';
import {startTime, useTournamentCountdown} from './TournamentStart';
import type {PersonalTournaments} from './PersonalTournaments';

export function NotificationPreferences() {
  const {p, run, notificationDelivery} = useApp();
  const {status, busy, setEnabled, enableDevice} = notificationDelivery;
  const toggle = usePendingAction();
  // React Native Web offsets a checked thumb with both marginStart and
  // insetInlineStart. Give them the same origin and mirror the whole control.
  const switchLayout = Platform.OS==='web' && getDirection()==='rtl'
    ? {dir:'ltr' as const,style:{transform:[{scaleX:-1}]}} : {};
  const updating = busy || toggle.pending;
  const previews = (p.profile?.message_previews_enabled ?? p.account?.message_previews_enabled) !== false;
  const enabled = (p.profile?.notifications_enabled ?? p.account?.notifications_enabled) !== false;
  const blockedInBrowser = Platform.OS === 'web' && status?.permission === 'denied';
  const accountPushLabel = copyText('Account push notifications');
  return <Card style={{padding:16}}>
    <Row>
      <View style={{flex:1,minWidth:0}}><Title small>{accountPushLabel}</Title></View>
      {updating&&<LoadingSpinner color={colors.accent}/>}
      <Switch {...switchLayout} accessibilityLabel={accountPushLabel} accessibilityState={{busy:updating}} value={enabled}
        disabled={updating || !p.network} trackColor={{true:colors.accent,false:colors.border}}
        onValueChange={value => {if (!updating) void toggle.perform(() => run(() => setEnabled(value)));}}/>
    </Row>
    <Copy small>{!enabled ? copyText('Push notifications are off for your account.')
      : blockedInBrowser ? copyText('Push notifications are blocked in this browser. Allow them in site settings.')
      : status?.subscribed && status.permission === 'granted' ? copyText('Enabled on this device')
      : status?.permission === 'denied' ? copyText('Notifications are blocked. Allow them in your browser or device settings.')
      : status?.reason ? copyText(status.reason)
      : status?.permission === 'unavailable' ? copyText('Push notifications are unavailable on this device.')
      : copyText('Not enabled on this device')}</Copy>
    <Copy small muted>{copyText('Get chat messages, incoming calls, invitations, and match updates.')}</Copy>
    <Row>
      <Copy style={{flex:1}}>{copyText('Show message previews')}</Copy>
      <Switch {...switchLayout} accessibilityLabel={copyText('Show message previews')} value={previews}
        disabled={updating || !p.network} trackColor={{true:colors.accent,false:colors.border}}
        onValueChange={value => {if (!updating) void toggle.perform(() => run(() => p.actions.updateProfile({message_previews_enabled:value})));}}/>
    </Row>
    <Copy small muted>{copyText('Turn off to hide sender names, group names and message content in chat notifications on all your devices.')}</Copy>
    {enabled && !blockedInBrowser && (!status?.subscribed || status.permission !== 'granted') && <Button secondary disabled={busy || !p.network || !status || status.permission === 'unavailable'} onPress={() => run(enableDevice)}>{copyText('Enable on this device')}</Button>}
  </Card>;
}

function MoreNotifications() {
  const {p,run} = useApp();
  const {pending,perform} = usePendingAction();
  const load = () => perform(() => run(() => p.actions.refreshNotifications(true)));
  return <PageBoundary load={load}>
    <Button secondary busy={pending} onPress={load}>{copyText('Load more notifications')}</Button>
  </PageBoundary>;
}

export function NotificationInbox({visible, onClose, onDismiss, onOpen, tournaments}: {
  visible:boolean; onClose:()=>void; onDismiss:()=>void; onOpen:(notification:InAppNotification)=>Promise<void>;
  tournaments:PersonalTournaments['active'];
}) {
  const {p} = useApp();
  const [clearThrough,setClearThrough]=useState<string|null>(null);
  const [clearError,setClearError]=useState('');
  const {pending:clearing,perform}=usePendingAction();
  const closeConfirmation=()=>{setClearThrough(null);setClearError('');};
  useEffect(closeConfirmation,[visible,p.account?.id,p.baseUrl]);
  const titleFor=useNotificationTitles(visible?p.notifications:[]);
  const newest=p.notifications[0];
  const clearLabel=copyText('Clear all notifications');
  const confirmation=clearThrough&&<>
      <Copy>{copyText('This removes entries from your notification inbox. You can still open your conversations and matches.')}</Copy>
      {clearError&&<Notice error>{clearError}</Notice>}
      <Row>
        <Button secondary disabled={clearing} onPress={closeConfirmation}>{copyText('Cancel')}</Button>
        <Button danger busy={clearing} disabled={!p.network} onPress={()=>perform(async()=>{
          setClearError('');
          try {
            await p.actions.clearNotifications(clearThrough);
            closeConfirmation();
          } catch (error) {
            setClearError(visibleErrorMessage(error)??'');
          }
        })}>{clearLabel}</Button>
      </Row>
  </>;
  const inbox=<>
      <Copy small muted>{copyText('Your messages, calls, match updates and feedback replies appear here.')}</Copy>
      {newest && <Button secondary disabled={!p.network||clearing}
        onPress={()=>setClearThrough(newest.id)}>{clearLabel}</Button>}
      {/* Dismissing the last visible row can leave another page to check. */}
      {!newest && !p.notificationCursor && <Empty>{copyText('No notifications yet.')}</Empty>}
      <Progressive items={p.notifications} size={8} render={item => <NotificationCard key={item.id} title={titleFor(item)} item={item} onOpen={onOpen} tournaments={tournaments}/>}/>
      {visible && p.notificationCursor && <MoreNotifications key={p.notificationCursor}/>}
  </>;
  const closeClear=clearing?undefined:closeConfirmation;
  if(Platform.OS==='web')return <>
    <Dialog visible={visible} title={pageLabels.notifications()} onClose={onClose} onDismiss={onDismiss}>{inbox}</Dialog>
    {visible&&confirmation&&<Dialog visible title={clearLabel} onClose={closeClear}>{confirmation}</Dialog>}
  </>;
  // A sibling modal cannot present over the visible inbox on iOS.
  return <Dialog visible={visible} title={confirmation?clearLabel:pageLabels.notifications()}
    onClose={confirmation?closeClear:onClose} onDismiss={onDismiss}>
    {confirmation||inbox}
  </Dialog>;
}

// A tournament prize can open a chat, and a match check-in can open the bracket.
function notificationAction(target:PlayerLink|null) {
  if(!target)return '';
  switch(target.kind){
    case 'chat':
    case 'friend': return copyText('Open conversation');
    case 'feedback': return copyText('View conversation');
    case 'tournament': return copyText('Go to tournament',{},getLocale()==='en'?undefined:
      `${copyText('Open')} · ${t('notify.tournament_title',{},'Tournament')}`);
    case 'match':
    case 'rematch':
    case 'invite': return copyText('Open match');
    default: return copyText('Open');
  }
}

type NotificationProps = {
  item:InAppNotification;onOpen:(notification:InAppNotification)=>Promise<void>;tournaments:PersonalTournaments['active'];
};

export function NotificationBannerItem(props:NotificationProps) {
  const titleFor=useNotificationTitles([props.item]);
  return <NotificationCard {...props} title={titleFor(props.item)}/>;
}

function NotificationCard({item,title,onOpen,tournaments}:NotificationProps & {title:string}) {
  const {p}=useApp();
  const target=notificationTarget(item.url,p.baseUrl);
  const sender=target?.kind==='chat'?chatReceipt(item.url,p.baseUrl)?.sender:undefined;
  const {pending:opening,perform}=usePendingAction();
  const [error,setError]=useState('');
  const actionLabel=notificationAction(target);
  const tournament=item.event==='tournament'&&target?.kind==='tournament'&&target.edition?
    tournaments.find(row=>row.id===target.edition):undefined;
  // Older notices use the edition's opening time. A player with a confirmed
  // bye has no match at that time.
  const startsAt=item.tournament_starts_at??(tournament?.status==='scheduled'?tournament.start:undefined);
  const openingBye=tournament?.first_round_bye&&startsAt&&tournament.start&&
    Date.parse(startsAt)===Date.parse(tournament.start);
  const countdown=useTournamentCountdown(openingBye?undefined:startsAt,p.locale);
  const start=countdown&&startsAt?startTime(startsAt,p.locale):'';
  const timestamp=formatActivityTimestamp(item.created_at,p.locale);
  const accessibilityLabel=[title+'.',item.body,start,countdown,timestamp,actionLabel].filter(Boolean).join(' ');
  return <Pressable accessibilityRole="button" accessibilityLabel={playerText(accessibilityLabel)} accessibilityState={{disabled:opening,busy:opening}} disabled={opening} testID={`notification-${item.id}`}
    onPress={()=>perform(async()=>{setError('');try{await onOpen(item);}catch(reason){setError(visibleErrorMessage(reason)??'');}})}
    style={({pressed,focused}:any)=>[opening&&{opacity:.5},pressed&&{opacity:.8},focused&&{outlineColor:colors.blue,outlineStyle:'solid',outlineWidth:2,borderRadius:14}]}>
    <Card style={{padding:16,borderColor:colors.accent}}>
      <Row><PresenceDot id={sender}/><Copy style={{fontWeight:'700',flex:1}}>{title}</Copy>{opening&&<LoadingSpinner decorative color={colors.accent}/>}</Row><Copy>{item.body}</Copy>{error&&<Notice error>{error}</Notice>}
      {start&&<Copy>{start}</Copy>}
      {countdown&&<Copy testID="tournament-countdown" style={{fontWeight:'700',fontVariant:['tabular-nums']}}>{countdown}</Copy>}
      <Row style={{justifyContent:'space-between'}}>
        <Copy small muted>{timestamp}</Copy>
        {actionLabel&&<Copy small style={{color:colors.accent,fontWeight:'700'}}>{actionLabel}</Copy>}
      </Row>
    </Card>
  </Pressable>;
}

export function NotificationPrompt() {
  const {p, run, notificationDelivery} = useApp();
  const visible=p.notificationPrompt&&p.notificationPromptReady,title=p.creationReminder?copyText('Match updates'):copyText('Know when it’s your turn');
  const defer = () => run(p.actions.snoozeNotificationReminder);
  const content=<>
    <Copy>{!p.creationReminder && p.notificationTurnUnchanged
      ? copyText('Your opponent has the turn. Enable notifications for your next turn, invitations, rematch requests, and match results.')
      : copyText('Want to enable push notifications? You’ll know when an opponent joins, takes a turn, or the match ends.')}</Copy>
    <Copy small muted>{copyText('You can change this anytime in your profile.')}</Copy>
    <Button disabled={notificationDelivery.busy || !notificationDelivery.status} onPress={() => run(async () => {p.actions.dismissNotificationPrompt(); await notificationDelivery.enableDevice(true);})}>{copyText('Enable notifications')}</Button>
    <Button secondary onPress={defer}>{copyText('Not now')}</Button>
  </>;
  return <Dialog visible={visible} title={title} onClose={defer}>{content}</Dialog>;
}
