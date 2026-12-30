import React, {useState} from 'react';
import {copyText} from '../platform/i18n';
import {Button, colors, Row} from './components';

export default function SafariLogin({destination}: {destination: string}) {
  const [copyState, setCopyState] = useState<'copied' | 'manual'>();
  const href = destination.startsWith('https:') ? 'x-safari-' + destination : destination;
  async function copyLink() {
    try {
      await navigator.clipboard.writeText(destination);
      setCopyState('copied');
    } catch {
      setCopyState('manual');
    }
  }

  return <div style={{display:'grid', gap:8, minWidth:0}}>
    <Row>
      <a href={href} rel="noreferrer" style={{display:'inline-flex', alignItems:'center',
        minHeight:44, color:colors.accent, fontSize:14, fontWeight:600}}>
        {copyText('Open in Safari')}
      </a>
      <Button compact secondary onPress={copyLink}>{copyText('Copy link')}</Button>
    </Row>
    {copyState && <div role="status" style={{color:colors.text, fontSize:14}}>
      {copyState === 'copied' ? copyText('Link copied. Paste it into Safari.')
        : copyText('Touch and hold the link below to copy it, then paste it into Safari.')}
    </div>}
    {copyState === 'manual' && <input readOnly dir="ltr" aria-label={copyText('Page link')}
      value={destination} onFocus={event=>event.currentTarget.select()}
      style={{minWidth:0, fontSize:16, padding:10, userSelect:'text'}}/>}
  </div>;
}
