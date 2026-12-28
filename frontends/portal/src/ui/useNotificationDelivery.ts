import {visibleErrorMessage} from '../core/account-scope';
import {useCallback, useEffect, useRef, useState} from 'react';
import {AppState, Linking, Platform} from 'react-native';
import {PortalApi} from '../core/api';
import {copyText} from '../platform/i18n';
import {createNotifications} from '../platform/notifications';
import type {Portal} from './context';

type Manager = ReturnType<typeof createNotifications>;
export type DeliveryStatus = Awaited<ReturnType<Manager['status']>>;
export interface NotificationDelivery {
  status: DeliveryStatus | null;
  busy: boolean;
  setEnabled(enabled: boolean): Promise<void>;
  enableDevice(fromReminder?: boolean): Promise<void>;
  checkStatus(): Promise<DeliveryStatus | undefined>;
}

/** Each registration owns the credentials and API origin it was created with. */
export function useNotificationDelivery(p: Portal, onOpen: (url: string, id?: string) => Promise<void>, onError: (message: string) => void, disabled = false): NotificationDelivery {
  const [status, setStatus] = useState<DeliveryStatus | null>(null), [busy, setBusy] = useState(false);
  const current = useRef<Manager | null>(null), latest = useRef(p), open = useRef(onOpen), error = useRef(onError), permission = useRef(status);
  useEffect(() => {permission.current = status;}, [status]);
  latest.current = p; open.current = onOpen; error.current = onError;
  const enabled = p.profile?.notifications_enabled ?? p.account?.notifications_enabled ?? true;
  useEffect(() => {
    setStatus(null); setBusy(false);
    if (disabled || !p.ready || !p.account || !p.baseUrl) return;
    const account = {...p.account}, base = p.baseUrl;
    const api = new PortalApi(base, () => latest.current.locale);
    let active = true;
    const stillCurrent = () => active && latest.current.account?.id === account.id && latest.current.baseUrl === base;
    const manager = createNotifications({
      baseUrl: base, accountId: account.id,
      request: (method, path, body) => api.request(method, path, body, account),
      onForeground: () => {if (stillCurrent()) void latest.current.actions.refreshNotifications().catch(() => {});},
      onOpen: payload => {if (stillCurrent() && payload.url) void (async () => {
        await open.current(payload.url!,payload.notification_id);
        if (!stillCurrent()) return;
        if (payload.notification_id) await latest.current.actions.readNotification(payload.notification_id);
        if (stillCurrent()) await latest.current.actions.refreshNotifications();
      })().catch(reason => {const message=visibleErrorMessage(reason);if (stillCurrent()&&message!==null) error.current(message);});},
    });
    current.current = manager;
    const updateStatus = async () => {
      const result = await manager.status();
      if (stillCurrent()) setStatus(result);
    };
    const refresh = async () => {
      try {
        if ((latest.current.profile?.notifications_enabled ?? latest.current.account?.notifications_enabled) !== false) await manager.reconcile();
        else await manager.disable();
        await updateStatus();
      } catch {if (stillCurrent()) setStatus({permission: 'unavailable', subscribed: false});}
    };
    void refresh();
    const resume = AppState.addEventListener('change', value => {if (value === 'active') void refresh();});
    let browserPermission: PermissionStatus | undefined;
    const permissionChanged = () => {void updateStatus().catch(() => {});};
    if (Platform.OS === 'web') {
      void navigator.permissions?.query({name:'notifications'}).then(result => {
        if (!stillCurrent()) return;
        browserPermission = result;
        result.addEventListener('change', permissionChanged);
      }).catch(() => { /* AppState still refreshes on resume. */ });
    }
    return () => {
      active = false; resume.remove();
      browserPermission?.removeEventListener('change', permissionChanged);
      if (current.current === manager) current.current = null;
      // Device enrollment outlives the screen/JS instance. Only moving away from
      // this account or server revokes it; disposal/password refresh keeps it.
      if (latest.current.account?.id !== account.id || latest.current.baseUrl !== base) void manager.deactivate().catch(() => {});
      manager.dispose();
    };
  }, [disabled, p.ready, p.baseUrl, p.account?.id, p.account?.password]);
  useEffect(() => {
    const manager = current.current; if (!manager) return;
    let active = true;
    void (async () => {
      try {
        if (enabled) await manager.reconcile(); else await manager.disable();
        const result = await manager.status(); if (active && current.current === manager) setStatus(result);
      } catch { /* The profile and permission status remain available offline. */ }
    })();
    return () => {active = false;};
  }, [enabled]);
  const setEnabled = useCallback(async (value: boolean) => {
    const manager = current.current, account = latest.current.account, base = latest.current.baseUrl;
    if (!manager || !account) throw new Error('Log in first');
    const stillCurrent = () => current.current === manager && latest.current.account?.id === account.id && latest.current.baseUrl === base;
    setBusy(true);
    try {
      if (value) {
        // A device that cannot enroll can still restore alerts on other devices.
        const supported = permission.current && ['undetermined','granted'].includes(permission.current.permission);
        let result: DeliveryStatus | null = null, enrollmentError: unknown;
        if (supported) try {result = await manager.enable();} catch (error) {enrollmentError = error;}
        if (!stillCurrent()) return;
        if (result) setStatus(result);
        await latest.current.actions.updateProfile({notifications_enabled: true, ...(result && ['granted','denied'].includes(result.permission) ? {notification_prompt_seen:true} : {})});
        if (enrollmentError) throw enrollmentError;
      } else {
        await latest.current.actions.updateProfile({notifications_enabled: false});
        if (!stillCurrent()) return;
        await manager.disable();
      }
      if (stillCurrent()) {const result = await manager.status(); if (stillCurrent()) setStatus(result);}
    } catch (reason) {
      // Enrollment/removal uses the captured account's API directly. Keep its
      // late failures out of the next account's notices and report screenshots.
      if (stillCurrent()) throw reason;
    } finally {if (stillCurrent()) setBusy(false);}
  }, []);
  const enableDevice = useCallback(async (fromReminder = false) => {
    const manager = current.current, account = latest.current.account, base = latest.current.baseUrl;
    if (!manager || !account) throw new Error('Log in first');
    const stillCurrent = () => current.current === manager && latest.current.account?.id === account.id && latest.current.baseUrl === base;
    setBusy(true);
    try {
      const devicePermission = permission.current;
      if (devicePermission?.permission === 'denied') {
        if (fromReminder) {
          await latest.current.actions.updateProfile({notifications_enabled:true});
          if (!stillCurrent()) return;
          if (Platform.OS === 'web') throw new Error(copyText('Notifications are blocked. Allow them in your browser or device settings.'));
        }
        if (Platform.OS !== 'web' && (fromReminder || devicePermission.canAskAgain === false)) {
          await Linking.openSettings();
          return;
        }
      }
      const result = await manager.enable(); if (!stillCurrent()) return;
      setStatus(result);
      if (fromReminder && result.permission === 'denied') {
        await latest.current.actions.snoozeNotificationReminder();
      } else if (['granted','denied'].includes(result.permission)) await latest.current.actions.updateProfile({notification_prompt_seen:true,...(result.subscribed ? {notifications_enabled:true} : {})});
      if (result.permission !== 'granted' || !result.subscribed) throw new Error(copyText(result.reason || (result.permission === 'denied' ? 'Notifications are blocked. Allow them in your browser or device settings.' : 'Push notifications are unavailable on this device.')));
    } catch (reason) {
      if (stillCurrent()) throw reason;
    } finally {if (stillCurrent()) setBusy(false);}
  }, []);
  const checkStatus = useCallback(async () => {
    const manager = current.current, result = await manager?.status();
    if (manager !== current.current || !result) return;
    permission.current = result;
    return result;
  }, []);
  return {status, busy, setEnabled, enableDevice, checkStatus};
}
