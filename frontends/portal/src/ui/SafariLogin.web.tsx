import React, {useEffect, useRef, useState} from 'react';
import {Image} from 'react-native';
import {copyText} from '../platform/i18n';
import {safariHref} from '../platform/google-browser';
import {Button, Copy} from './components';

// Use one action at a time. Some iOS hosts silently ignore external
// schemes, so offer manual recovery only if the user is still here.
export default function SafariLogin({url}: {url: string}) {
  const [step, setStep] = useState<'ready' | 'blocked' | 'copied' | 'manual'>('ready');
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => {
    const cancel = () => clearTimeout(timer.current);
    const onVisibility = () => { if (document.hidden) cancel(); };
    window.addEventListener('pagehide', cancel);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      cancel();
      window.removeEventListener('pagehide', cancel);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, []);
  const launch = () => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => { if (!document.hidden) setStep('blocked'); }, 2000);
  };
  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setStep('copied');
    } catch {
      setStep('manual');
    }
  };
  if (step === 'ready') return <a href={safariHref(url)} rel="noreferrer" onClick={launch}
    title={copyText('Open in Safari')} aria-description={copyText('To sign in with Google, open this page in Safari and continue there.')}
    style={{display:'flex', alignItems:'center', minHeight:44, borderRadius:4,
      border:'1px solid #8e918f', backgroundColor:'#131314', color:'#e3e3e3',
      fontFamily:'Roboto, system-ui, sans-serif', fontSize:14, fontWeight:500, textDecoration:'none'}}>
    {/* Dark web icon from Google's Sign in with Google branding kit. */}
    <Image accessible={false} source={require('../../assets/google-sign-in-icon.png')} style={{width:40,height:40}}/>
    <span style={{flex:1,textAlign:'center',paddingInline:8}}>{copyText('Continue with {v0}', {v0:'Google'})}</span>
  </a>;
  return <div style={{display:'flex', flexDirection:'column', gap:8}}>
    <Copy small accessibilityLiveRegion="polite">{step === 'manual'
      ? copyText('Touch and hold the link below to copy it, then paste it into Safari.')
      : step === 'copied' ? copyText('Link copied. Paste it into Safari.')
      : copyText('If Safari doesn’t open, copy the link and paste it into Safari.')}</Copy>
    {step === 'blocked' && <Button secondary onPress={copyLink}>{copyText('Copy link')}</Button>}
    {step === 'manual' && <input readOnly dir="ltr" aria-label={copyText('Page link')} value={url}
      onFocus={event => event.currentTarget.select()} style={{minWidth:0, fontSize:16, padding:10, userSelect:'text'}}/>}
  </div>;
}
