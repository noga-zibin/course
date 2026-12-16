import React,{useState} from 'react';
import {ActivityIndicator,Linking} from 'react-native';
import {WebView} from 'react-native-webview';
import {inAppDestination} from '../core/links';
import {copyText,t} from '../platform/i18n';
import {Button,Dialog,Notice,colors} from './components';
import {useApp} from './context';
import {PrivacyDialog} from './PrivacyDialog';
import type {PublicPageProps} from './PublicPageDialog';

const site='https://buildplay.fun';

export function PublicPageDialog({page,onClose,onNavigate,onAccount}:PublicPageProps){
  const {p,run}=useApp();
  const [failed,setFailed]=useState(false);
  const [attempt,setAttempt]=useState(0);
  // Use the bundled policy even when the phone has no connection.
  if(page.id==='/privacy')return <PrivacyDialog visible onClose={onClose} onHome={()=>onNavigate(site+'/')}/>;
  const uri=site+page.id+'?lang='+encodeURIComponent(page.lang||p.locale||'en');
  const title={
    '/support':t('ui.public.support',{},'Support'),
    '/terms':t('ui.public.terms',{},'Community rules'),
    '/child-safety':t('ui.public.safety',{},'Child safety'),
    '/game-index':t('ui.public.index',{},'Game directory'),
    '/delete-account':t('ui.public.delete',{},'Delete account'),
  }[page.id];
  const allow=(url:string)=>{
    if(url===uri)return true;
    if(url==='mailto:admin@buildplay.fun'){
      void run(()=>Linking.openURL(url));
      return false;
    }
    const target=inAppDestination(url,site);
    if(target?.kind==='public'||target?.kind==='game'||target?.kind==='screen'){
      if(page.id==='/delete-account'&&url===site+'/portal')onAccount();
      else onNavigate(url);
    }
    return false;
  };
  return <Dialog visible fullScreen instant title={title} onClose={onClose}>
    {failed?<><Notice error>{copyText('Check your internet connection and try again.')}</Notice>
      <Button onPress={()=>{setAttempt(n=>n+1);setFailed(false);}}>{copyText('Try again')}</Button></>:
      <WebView<object> key={attempt} source={{uri}} incognito javaScriptEnabled={false} domStorageEnabled={false}
        allowFileAccess={false} setSupportMultipleWindows={false} style={{flex:1,backgroundColor:colors.background}}
        startInLoadingState renderLoading={()=><ActivityIndicator color={colors.accent}/>}
        originWhitelist={['*']} onShouldStartLoadWithRequest={request=>allow(request.url)}
        onError={()=>setFailed(true)} onHttpError={event=>{if(event.nativeEvent.url===uri)setFailed(true);}}/>}
    {page.id==='/delete-account'&&<Button onPress={onAccount}>{copyText(p.account?'Your account':'Log in')}</Button>}
  </Dialog>;
}
