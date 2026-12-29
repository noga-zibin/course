import React, {useState} from 'react';
import {copyText} from '../platform/i18n';
import {safariHref} from '../platform/google-browser';
import {Button, Copy, colors} from './components';
import type {SafariLoginProps} from './SafariLogin';

export default function SafariLogin({url, embedded}: SafariLoginProps) {
  const [attempted, setAttempted] = useState(false);
  const [copy, setCopy] = useState<'ready' | 'copied' | 'manual'>('ready');
  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopy('copied');
    } catch {
      setCopy('manual');
    }
  };
  // A host may silently block the Safari launch. Keep copying available
  // from the start, even when the host never reports the failure.
  return <div style={{display:'flex', flexDirection:'column', gap:8}}>
    {embedded && <Copy small>{copyText('To sign in with Google, open this page in Safari and continue there.')}</Copy>}
    <div style={{display:'flex', gap:8, flexWrap:'wrap', alignItems:'stretch'}}>
      <a href={safariHref(url)} rel="noreferrer" onClick={() => setAttempted(true)}
        style={{display:'flex', flex:'1 1 auto', alignItems:'center', justifyContent:'center', minHeight:44,
          borderRadius:8, border:'1px solid ' + (embedded ? colors.accent : colors.border),
          backgroundColor:embedded ? colors.accent : colors.surface, color:embedded ? colors.ink : colors.text,
          fontFamily:'system-ui, sans-serif', fontSize:14, fontWeight:700, textDecoration:'none', paddingInline:10}}>
        {copyText('Open in Safari')}
      </a>
      <Button secondary compact onPress={copyLink}>{copyText('Copy link')}</Button>
    </div>
    {(attempted || copy !== 'ready') && <Copy muted small accessibilityLiveRegion="polite">{copy === 'manual'
      ? copyText('Touch and hold the link below to copy it, then paste it into Safari.')
      : copy === 'copied' ? copyText('Link copied. Paste it into Safari.')
      : copyText('If Safari doesn’t open, copy the link and paste it into Safari.')}</Copy>}
    {copy === 'manual' && <input readOnly dir="ltr" aria-label={copyText('Page link')} value={url}
      onFocus={event => event.currentTarget.select()} style={{minWidth:0, fontSize:16, padding:10, userSelect:'text'}}/>}
  </div>;
}
