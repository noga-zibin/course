import {PageBoundary,Progressive} from './PagedScrollView';
import {pageLabels} from './pageLabels';
import {visibleErrorMessage} from '../core/account-scope';
import {chatReceipt} from '../core/notifications';
import {PresenceDot} from './Presence';
import React, {useState} from 'react';
import {Platform, Pressable, Switch, View} from 'react-native';
import {copyText,getDirection,playerText} from '../platform/i18n';
import type {InAppNotification} from '../core/types';
import {Button, Card, Copy, Dialog, Empty, LoadingSpinner, Notice, Row, Title, colors, usePendingAction} from './components';
import {useApp} from './context';
import {formatActivityTimestamp} from './activity-timestamp';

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
  return <Card style={{padding:16}}>
    <Row><Title small>{copyText('Push notifications')}</Title><View style={{flex:1}}/>{updating&&<LoadingSpinner color={colors.accent}/>}<Switch {...switchLayout} accessibilityLabel={copyText('Push notifications')} accessibilityState={{busy:updating}} value={enabled} disabled={updating || !p.network} trackColor={{true:colors.accent,false:colors.border}} onValueChange={value => {if (!updating) void toggle.perform(() => run(() => setEnabled(value)));}}/></Row>
    <Copy small>{!enabled ? copyText('Push notifications are off for your account.') : status?.subscribed && status.permission === 'granted' ? copyText('Enabled on this device') : status?.permission === 'denied' ? copyText('Notifications are blocked. Allow them in your browser or device settings.') : status?.reason ? copyText(status.reason) : status?.permission === 'unavailable' ? copyText('Push notifications are unavailable on this device.') : copyText('Not enabled on this device')}</Copy>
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

export function NotificationInbox({visible, onClose, onDismiss, onOpen}: {visible:boolean; onClose:()=>void; onDismiss:()=>void; onOpen:(notification:InAppNotification)=>Promise<void>}) {
  const {p,run} = useApp();
  return <Dialog visible={visible} title={pageLabels.notifications()} onClose={onClose} onDismiss={onDismiss}>
    <Copy small muted>{copyText('Your messages, calls, match updates and feedback replies appear here.')}</Copy>
    {p.notifications.length > 0 && <Button secondary disabled={!p.network}
      onPress={() => run(p.actions.clearNotifications)}>{copyText('Clear all')}</Button>}
    {!p.notifications.length && <Empty>{copyText('No notifications yet.')}</Empty>}
    <Progressive items={p.notifications} size={8} render={item => <NotificationItem key={item.id} item={item} onOpen={onOpen}/>}/>
    {visible && p.notificationCursor && <PageBoundary key={p.notificationCursor} load={()=>run(()=>p.actions.refreshNotifications(true))}><Button secondary onPress={() => run(() => p.actions.refreshNotifications(true))}>{copyText('Load more notifications')}</Button></PageBoundary>}
  </Dialog>;
}

export function NotificationItem({item,onOpen}: {item:InAppNotification;onOpen:(notification:InAppNotification)=>Promise<void>}) {
  const {p}=useApp();
  const sender=chatReceipt(item.url,p.baseUrl)?.sender;
  const {pending:opening,perform}=usePendingAction();
  const [error,setError]=useState('');
  const actionLabel=item.event==='match_over'?copyText('Open match'):'';
  const accessibilityLabel=`${item.title}. ${item.body}${actionLabel ? ` ${actionLabel}` : ''}`;
  return <Pressable accessibilityRole="button" accessibilityLabel={playerText(accessibilityLabel)} accessibilityState={{disabled:opening,busy:opening}} disabled={opening} testID={`notification-${item.id}`}
    onPress={()=>perform(async()=>{setError('');try{await onOpen(item);}catch(reason){setError(visibleErrorMessage(reason)??'');}})}
    style={({pressed,focused}:any)=>[opening&&{opacity:.5},pressed&&{opacity:.8},focused&&{outlineColor:colors.blue,outlineStyle:'solid',outlineWidth:2,borderRadius:14}]}>
    <Card style={{padding:16,borderColor:colors.accent}}>
      <Row><PresenceDot id={sender}/><Copy style={{fontWeight:'700',flex:1}}>{item.title}</Copy>{opening&&<LoadingSpinner decorative color={colors.accent}/>}</Row><Copy>{item.body}</Copy>{error&&<Notice error>{error}</Notice>}
      <Copy small muted>{formatActivityTimestamp(item.created_at,p.locale)}</Copy>
      {actionLabel&&<Copy small style={{color:colors.accent,fontWeight:'700'}}>{actionLabel}</Copy>}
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
