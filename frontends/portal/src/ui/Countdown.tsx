import React, {useEffect, useState} from 'react';
import {copyText} from '../platform/i18n';
import {Copy} from './components';

export function Countdown({reset, fallback}: {reset?: string; fallback: string}) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  const minutes = Math.ceil((Date.parse(reset || '') - now) / 60000);
  return <Copy small muted>{minutes > 0
    ? copyText('{h}h {m}m left', {h:Math.floor(minutes/60), m:minutes%60})
    : fallback}</Copy>;
}
