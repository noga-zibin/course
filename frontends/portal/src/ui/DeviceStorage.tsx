import React, {useEffect, useState} from 'react';
import {copyText} from '../platform/i18n';
import {Button, Card, Copy, Title} from './components';
import {useApp} from './context';

function formatBytes(bytes: number, locale: string) {
  const scale = bytes >= 1e6 ? 2 : bytes >= 1000 ? 1 : 0;
  const amount = bytes / 1000 ** scale;
  try {
    return new Intl.NumberFormat(locale, {
      style: 'unit', unit: ['byte','kilobyte','megabyte'][scale], maximumFractionDigits: 1,
    }).format(amount);
  } catch {
    return Math.round(amount * 10) / 10 + ' ' + ['B','KB','MB'][scale];
  }
}

export function DeviceStorage() {
  const {p} = useApp();
  const [bytes, setBytes] = useState<number>();
  const [freed, setFreed] = useState<number>();
  const [error, setError] = useState(false);
  const measure = p.actions.deviceStorageBytes;
  async function update(clear: boolean) {
    setError(false);
    setFreed(undefined);
    try {
      const before = await measure();
      const after = clear ? await p.actions.clearDownloads() : before;
      setBytes(after);
      if (clear) setFreed(Math.max(0, before - after));
    } catch { setError(true); }
  }
  useEffect(() => { if (measure) void update(false); }, [measure]);
  if (!measure) return null;
  return <Card>
    <Title small>{copyText('Local storage')}</Title>
    <Copy accessibilityLiveRegion="polite" testID="local-storage-usage">
      {error ? copyText('Storage unavailable') : bytes === undefined ? copyText('Loading…') :
        copyText('Using {v0} on this device', {v0:formatBytes(bytes,p.locale)})}
    </Copy>
    <Copy small muted>{copyText('Clear downloaded copies for all accounts. Your logins, profiles and unsynced changes stay on this device.')}</Copy>
    <Button secondary onPress={() => update(!error)} disabled={!error && bytes === undefined}>
      {error ? copyText('Retry') : copyText('Clear downloads')}
    </Button>
    {freed !== undefined && <Copy small accessibilityLiveRegion="polite">{copyText('Freed {v0}',{v0:formatBytes(freed,p.locale)})}</Copy>}
  </Card>;
}
