import {AdMeasurement} from './AdMeasurement';
import {usePhoneLogin,warmSiteAfterLogin} from './destinations';
import {pageLabels} from './pageLabels';
import {BuildSharingSettings} from './AIConsent';
import {AutomaticSettings} from './AutomaticReports';
import {ProfileBackdrop} from './ProfileBackdrop';
import {CosmeticFrame} from './CosmeticFrame';
import {CosmeticName} from './CosmeticName';
import {PresenceDot} from './Presence';
import {DeviceStorage} from './DeviceStorage';
import {GuestBlockSetting} from './PlayerInteractions';
import {hasVerifiedPlayerLogin,visibleErrorMessage} from '../core/account-scope';
import {rememberTournamentLoginReturn} from '../platform/auth-handoff';
import * as Crypto from 'expo-crypto';
import * as WebBrowser from 'expo-web-browser';
import {copyText,tokenCountLabel} from '../platform/i18n';
import React, {useEffect, useRef, useState} from 'react';
import {AccessibilityInfo, Animated, Image, Linking, Platform, Pressable, ScrollView, Text, View, useWindowDimensions} from 'react-native';
import {Button, Card, Choices, Copy, Dialog, Field, LoadingSpinner, Notice, Row, Title, colors, usePendingAction} from './components';
import {BugGlyph} from './BugGlyph';
import {NavigationGlyph} from './NavigationGlyph';
import {bugButtonLabel,openBugReport} from './bugControl';
import {FunParty} from './FunParty';
import Svg,{Path} from 'react-native-svg';
import {text,useApp} from './context';
import GoogleLogin from './GoogleLogin';
import {checkLoginBuild, safariLoginDestination} from '../platform/google-browser';
import SafariLogin from './SafariLogin';
import {isIOSBrowser, unsupportedGoogleBrowser} from '../platform/google-identity';
import {NotificationPreferences} from './Notifications';
import {PrivacyDialog} from './PrivacyDialog';
import {getLocales} from '../platform/i18n';
import {accountDeletion} from '../core/account-deletion';
import {AccountDeletionStatus} from './AccountDeletion';
import {InactiveSignInError} from '../core/api';
import {AvatarPicker} from './AvatarPicker';
import {validAuthConfig, configuredOAuthProviders, oauthStartUrl, OAUTH_PROVIDER_LABELS} from '../core/feature-bundle';
import type {CountryCode} from '../core/phone-login';

const languageNamesInLatinScript: Record<string, string> = {zh: 'Chinese', hi: 'Hindi', ar: 'Arabic'};

type LinkedLogin = {kind:string; identifier?:string; google_email?:string};

// Brand marks for the OAuth provider buttons (simple-icons paths, 24x24).
// Providers without a mark here render the plain button, as before.
const OAUTH_BRAND_ICONS: Record<string, {path: string; color: string}> = {
  github: {color: '#ffffff', path: 'M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12'},
  discord: {color: '#5865F2', path: 'M20.317 4.37a19.79 19.79 0 00-4.885-1.515.074.074 0 00-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 00-5.487 0 12.64 12.64 0 00-.617-1.25.077.077 0 00-.079-.037A19.736 19.736 0 003.677 4.37a.07.07 0 00-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 00.031.057 19.9 19.9 0 005.993 3.03.078.078 0 00.084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 00-.041-.106 13.107 13.107 0 01-1.872-.892.077.077 0 01-.008-.128c.126-.094.252-.192.372-.291a.074.074 0 01.077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 01.078.01c.12.098.246.198.373.292a.077.077 0 01-.006.127 12.3 12.3 0 01-1.873.892.077.077 0 00-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 00.084.028 19.84 19.84 0 006.002-3.03.077.077 0 00.032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 00-.031-.03zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z'},
};

function OAuthBrandIcon({provider}: {provider: string}) {
  const icon = OAUTH_BRAND_ICONS[provider];
  if (!icon) return null;
  return <Svg width={20} height={20} viewBox="0 0 24 24" fill={icon.color} aria-hidden><Path d={icon.path}/></Svg>;
}

function OAuthProviderButton({provider, label, onPress}: {provider: string; label: string; onPress: () => void}) {
  const apple = provider === 'apple';
  const web = Platform.OS === 'web';
  return <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress}
    style={({pressed, focused}: any) => [{
      backgroundColor: apple ? '#000' : colors.raised, borderColor: apple ? '#fff' : colors.border,
      borderWidth: 1, borderRadius: web ? 4 : 8, minHeight: web ? 40 : 44,
      flexDirection: 'row', alignItems: 'center',
    }, pressed && {opacity: 0.8}, focused && {outlineColor: colors.blue, outlineStyle: 'solid', outlineWidth: 2}]}>
    {/* Match the icon column and centered caption of Google's large filled button. */}
    {(apple || OAUTH_BRAND_ICONS[provider]) && <View style={{width: 38, alignItems: 'center'}}>
      {/* Crop the PNG's black padding and center the mark without painting over the border. */}
      {apple
        ? <Image accessible={false} source={require('../../assets/apple-sign-in-white.png')}
            resizeMode="cover" style={{width: 27, height: 31, marginTop: 3}}/>
        : <OAuthBrandIcon provider={provider}/>}
    </View>}
    <Text style={{flex: 1, paddingHorizontal: 8, paddingVertical: 6, textAlign: 'center',
      color: apple ? '#fff' : colors.text, fontSize: 14, fontWeight: '500'}}>{label}</Text>
  </Pressable>;
}

function AccountPortrait({picture,baseUrl}:{picture?:string;baseUrl:string}) {
  const [failed,setFailed]=useState(false);
  let uri='';
  try{if(picture)uri=new URL(picture,baseUrl).href;}catch{}
  if(uri&&!failed)return <Image source={{uri}} accessible={false} onError={()=>setFailed(true)} style={{width:'100%',height:'100%'}}/>;
  return <View testID="account-portrait-fallback" style={{flex:1,alignItems:'center',justifyContent:'center'}}>
    <NavigationGlyph kind="account" size={28} color="#192438"/>
  </View>;
}

export function AccountDialog({visible,onClose,required=false,verifiedOnly=false,loginError,children}: {children?:React.ReactNode;visible:boolean;onClose:()=>void;required?:boolean;verifiedOnly?:boolean;loginError?:string|null}) {
  const {width,height}=useWindowDimensions();
  const narrowProfile=width<360;
  const {p,openPlayerUrl}=useApp(), t=(key:string,fallback:string)=>text(p,key,fallback);
  const compactLanguages=width<600;
  const signingIn=required||!p.account;
  const [method,setMethod]=useState(''),[name,setName]=useState(''),[identifier,setIdentifier]=useState(''),[code,setCode]=useState(''),[verification,setVerification]=useState('');
  const [languagesOpen,setLanguagesOpen]=useState(false),[more,setMore]=useState(false);
  const languageChange=usePendingAction();
  const languages=getLocales().map(item=>{
    const nativeName=item.native_name||item.name||item.code;
    const latinName=languageNamesInLatinScript[item.code];
    const accessibilityLabel=latinName&&latinName!==nativeName ? `${latinName} · ${nativeName}` : nativeName;
    const shortLabel=compactLanguages&&signingIn&&latinName ? latinName : nativeName;
    return {value:item.code,label:compactLanguages ? shortLabel : accessibilityLabel,accessibilityLabel,shortLabel};
  });
  const currentLanguage=languages.find(item=>item.value===p.locale)?.shortLabel??p.locale;
  const languageLabel=t('ui.language.label','Language');
  const loginScroll=useRef<React.ComponentRef<typeof ScrollView>>(null);
  const revealMethod=useRef('');
  const [profileError,setProfileError]=useState('');
  const editorSession=useRef(0);
  const [codeRequestError,setCodeRequestError]=useState('');
  const [editing,setEditing]=useState(false),[error,setError]=useState(''),[confirmLink,setConfirmLink]=useState<number|null>(null),[approvedLink,setApprovedLink]=useState<number|null>(null);
  const [unlink,setUnlink]=useState<{epoch:number;kind:string;identifier:string;description:string}|null>(null);
  const [deciding,setDeciding]=useState(false);
  const [confirmDeletion,setConfirmDeletion]=useState(false),[privacy,setPrivacy]=useState(false),[magicSent,setMagicSent]=useState(false);
  const scope=JSON.stringify([p.baseUrl,p.account?.id]),current=useRef({scope,visible,epoch:0,dialog:0}),revision=useRef(0);
  if(current.current.scope!==scope||current.current.visible!==visible)current.current={scope,visible,epoch:current.current.epoch+1,dialog:current.current.dialog+(current.current.visible!==visible?1:0)};
  // Required login can unmount as soon as the account is selected, before
  // refresh finishes. Its completion must not close a newly opened profile.
  React.useLayoutEffect(()=>()=>{
    current.current={...current.current,dialog:current.current.dialog+1};
  },[]);
  const epoch=current.current.epoch;
  const [avatarPickerEpoch,setAvatarPickerEpoch]=useState<number|null>(null);
  const avatarPickerOpen=visible&&avatarPickerEpoch===epoch;
  const [loginsEpoch,setLoginsEpoch]=useState<number|null>(null);
  const loginsOpen=visible&&loginsEpoch===epoch;
  useEffect(()=>{++revision.current;setMethod('');setName(p.account?.display_name||'');setIdentifier('');setVerification('');setCode('');setError('');setCodeRequestError('');setConfirmDeletion(false);setConfirmLink(null);setApprovedLink(null);setPrivacy(false);setMagicSent(false);},[visible,scope]);
  const [success,setSuccess]=useState<{message:string;unlinked?:boolean}>();
  const savedLinks=p.account?.linked??p.account?.linked_accounts;
  const [fresh,setFresh]=useState<{epoch:number;source:unknown;links:LinkedLogin[]}|null>(null);
  useEffect(()=>{
    setSuccess(undefined);setProfileError('');setEditing(false);setLanguagesOpen(false);setMore(false);
  },[visible,scope]);
  useEffect(()=>{
    if(!visible||!p.account||!p.network)return;
    let active=true;
    p.actions.request('GET','/auth/me').then(result=>{
      if(active&&Array.isArray(result.linked_accounts))setFresh({epoch,source:savedLinks,links:result.linked_accounts});
    }).catch(()=>{});
    return ()=>{active=false;};
  },[epoch,p.network,savedLinks]);
  const linked:LinkedLogin[]=fresh?.epoch===epoch&&fresh.source===savedLinks?fresh.links:savedLinks??[];
  useEffect(()=>{
    if(!p.pendingLink)return;
    ++revision.current;
    setIdentifier('');setCode('');setVerification('');setApprovedLink(null);setConfirmLink(null);
    setMagicSent(false);setSuccess(undefined);setError('');setUnlink(null);
  },[p.pendingLink]);
  const deletion=accountDeletion(p.account,p.profile);
  const close=()=>{++revision.current;setConfirmDeletion(false);setConfirmLink(null);setApprovedLink(null);setPrivacy(false);onClose();};
  const openResource=(url:string)=>act(()=>Platform.OS!=='web'&&openPlayerUrl?openPlayerUrl(url):Linking.openURL(url));
  const [buildCheck,setBuildCheck]=useState<Awaited<ReturnType<typeof checkLoginBuild>>>();
  useEffect(()=>{
    if(Platform.OS!=='web'||!visible||!signingIn)return;
    const requested = new URLSearchParams(location.search).get('checkBuild')==='1';
    // Promoted visits open the required login directly, bypassing the
    // support link. Check the public asset there too, without credentials.
    if(!requested && !(verifiedOnly && !p.account))return;
    let active=true;
    void checkLoginBuild().then(result=>{
      if(active)setBuildCheck(requested || result?.current===false ? result : undefined);
    }).catch(()=>{});
    return ()=>{active=false;};
  },[visible,signingIn,verifiedOnly,p.account?.id]);
  // Exclude unsupported embedded browsers before computing available
  // methods, so a Google-only promotion still has a recovery action.
  const googleClientId=Platform.OS==='web' && unsupportedGoogleBrowser()
    ? undefined : p.authConfig?.google_client_id;
  const awaitingConfig=visible&&signingIn&&!p.authConfigReady&&!validAuthConfig(p.authConfig);
  const [slowConfig,setSlowConfig]=useState(false);
  useEffect(()=>{
    if(!awaitingConfig){setSlowConfig(false);return;}
    const timer=setTimeout(()=>setSlowConfig(true),4000);
    return ()=>clearTimeout(timer);
  },[awaitingConfig]);
  const [shown,setShown]=useState(false);
  useEffect(()=>{
    if(!visible)setShown(false);
    const presented=Platform.OS==='web'||shown;
    if(visible&&required&&p.authConfigReady&&presented){
      return warmSiteAfterLogin();
    }
  },[visible,required,p.authConfigReady,shown]);
  const emailEnabled=p.authConfig?.email_login_enabled;
  const phoneEnabled=p.authConfig?.phone_login_enabled;
  const guestEnabled=!p.account&&!verifiedOnly;
  const oauthProviders=configuredOAuthProviders(p.authConfig);
  const apple=oauthProviders.find(provider=>provider.name==='apple');
  const secondaryProviders=[
    ...oauthProviders.filter(provider=>provider.name==='github'||provider.name==='discord'),
    ...oauthProviders.filter(provider=>!['apple','github','discord'].includes(provider.name)),
  ];
  const sharedReview=linked.some(login=>login.kind==='review');
  const allowed=!p.account||(!sharedReview&&approvedLink===epoch);
  const methodEnabled=method==='email'?emailEnabled:method==='phone'?phoneEnabled:method==='guest'&&guestEnabled;
  const selected=allowed&&methodEnabled?method:'';
  const enteringLogin=!!selected;
  const [loginOpacity]=useState(()=>new Animated.Value(1));
  const reduceMotion=useRef(true);
  useEffect(()=>{
    if(!visible||!signingIn)return;
    let active=true;
    AccessibilityInfo.isReduceMotionEnabled().then(value=>{if(active)reduceMotion.current=value;}).catch(()=>{});
    const subscription=AccessibilityInfo.addEventListener('reduceMotionChanged',value=>{reduceMotion.current=value;});
    return ()=>{active=false;subscription.remove();};
  },[visible,signingIn]);
  const hasVerifiedLogin=Boolean(googleClientId||emailEnabled||phoneEnabled||oauthProviders.length);
  const [chosenPhoneRegion,setChosenPhoneRegion]=useState<{epoch:number;country:CountryCode}>();
  const phoneCountry=chosenPhoneRegion?.epoch===epoch?chosenPhoneRegion.country:undefined;
  const phone=usePhoneLogin(visible&&selected==='phone');
  const PhoneCountryPicker=phone?.PhoneCountryPicker;
  const callingCode=phoneCountry?phone?.phoneLoginCallingCode(phoneCountry):undefined;
  const reviewAddress=selected==='email'&&identifier.trim().toLowerCase().endsWith('@review.buildplay.fun');
  const act=async(task:()=>Promise<unknown>,showError=setError)=>{
    const own=current.current,rev=revision.current;
    showError('');
    try{await task();}catch(e){if(current.current===own&&current.current.visible&&revision.current===rev)showError(visibleErrorMessage(e)??'');}
  };
  const authGuard=()=>{const own=current.current,rev=revision.current;return()=>{if(current.current!==own||!own.visible||revision.current!==rev||p.account&&approvedLink!==own.epoch)throw new InactiveSignInError(copyText('This sign-in request is no longer active. Try again.'));};};
  const startOAuth=(provider:string)=>{
    if(!p.account){
      const url=oauthStartUrl(p.baseUrl,provider);
      if(Platform.OS==='web')window.open(url,'buildplay-auth','width=520,height=640');
      else void authenticate(async guard=>{
        const verifier=Array.from(await Crypto.getRandomBytesAsync(32)).map(b=>b.toString(16).padStart(2,'0')).join('');
        const challenge=await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256,verifier);
        const path='/auth/oauth/'+encodeURIComponent(provider)+'/native';
        guard();
        const start=await p.actions.request('POST',path,{challenge});
        guard();
        const state=new URL(start.url).searchParams.get('state');
        if(!state)throw new Error('Invalid provider authorization URL.');
        const result=await WebBrowser.openAuthSessionAsync(start.url,'buildplay://oauth-login');
        guard();
        if(result.type!=='success')return false;
        const callback=new URL(result.url),ticket=callback.searchParams.get('ticket');
        if(callback.protocol!=='buildplay:'||callback.hostname!=='oauth-login'||callback.searchParams.get('state')!==state||callback.searchParams.get('provider')!==provider||!ticket)throw new Error('Unexpected sign-in response.');
        const auth=await p.actions.request('POST',path+'/exchange',{ticket,verifier});
        guard();
        await p.actions.importLogin(auth);
      });
      return;
    }
    const guard=authGuard();
    void act(async()=>{
      guard();
      const path='/auth/oauth/'+encodeURIComponent(provider)+'/link';
      const {url}=await p.actions.request('POST',path+(Platform.OS==='web'?'':'?native=true'));
      guard();
      if(Platform.OS==='web'){
        if(verifiedOnly)rememberTournamentLoginReturn(p.baseUrl);
        window.location.assign(url);
        return;
      }
      const state=new URL(url).searchParams.get('state');
      if(!state)throw new Error('Invalid provider authorization URL.');
      const result=await WebBrowser.openAuthSessionAsync(url,'buildplay://oauth-link');
      guard();
      if(result.type!=='success')return;
      const callback=new URL(result.url),ticket=callback.searchParams.get('ticket');
      if(callback.protocol!=='buildplay:'||callback.hostname!=='oauth-link'||callback.searchParams.get('state')!==state||callback.searchParams.get('provider')!==provider||!ticket)throw new Error('Unexpected account link response.');
      if(await p.actions.completeOAuthLink(provider,ticket,guard)===false)return;
      setSuccess({message:copyText('Login verified and linked.')});
      setApprovedLink(null);
    });
  };
  const requestEmailLink=()=>{
    const guard=authGuard();
    return act(async()=>{
      guard();
      await p.actions.request('POST','/auth/email/magic/start',{email:identifier.trim()},'inline');
      guard();
      setMagicSent(true);
    },setCodeRequestError);
  };
  const requestVerification=(delivery: 'sms' | 'call' = 'sms')=>{
    if(selected!=='phone'&&selected!=='email')return;
    const dialog=current.current.dialog,guard=authGuard(),value=identifier.trim();
    return act(async()=>{
      guard();
      const result=await p.actions.requestCode(selected,value,delivery,phoneCountry);
      guard();
      if(selected==='email'&&result.user_id&&result.password){
        if(p.account)throw new Error(t('ui.auth.review_sign_out','Sign out before using a shared review account.'));
        setIdentifier('');
        await p.actions.importLogin(result);
        if(current.current.visible&&current.current.dialog===dialog)onClose();
        return;
      }
      if(selected==='phone')setIdentifier(result.phone_number);
      if(required)revealMethod.current=selected;
      setVerification(result.verification_id||result.id||value);
    },setCodeRequestError);
  };
  const authenticate=(task:(guard:()=>void)=>Promise<unknown>,confirmation?:string,showError=setError)=>{
    const dialog=current.current.dialog,guard=authGuard();
    return act(async()=>{
      guard();
      const result=await task(guard);
      if(result===false||!current.current.visible||current.current.dialog!==dialog)return;
      if(!p.account||!confirmation){onClose();return;}
      setVerification('');setIdentifier('');setCode('');setApprovedLink(null);
      setSuccess({message:confirmation});
    },showError);
  };
  const googleSuccess=copyText('Google login verified and linked.');
  const bonusMessage=t('ui.auth.verified_bonus','Get 10 tokens with your first verified login, then 10 on each later day you visit, up to 100 free tokens total. Days do not need to be consecutive. Guests receive no free tokens.');
  // Google Identity Services caps its web button at 400px.
  const providerGroup = {gap: 10, width: '100%', maxWidth: Platform.OS === 'web' && googleClientId ? 400 : undefined, alignSelf: 'center'} as const;
  const providerButton = (provider:typeof oauthProviders[number]) => <OAuthProviderButton key={provider.name}
    provider={provider.name} label={copyText('Continue with {v0}', {v0: provider.label})} onPress={() => startOAuth(provider.name)}/>;
  const chooseMethod=(value:string)=>{
    ++revision.current;
    revealMethod.current=required?value:'';
    setMethod(value);setIdentifier('');setVerification('');setCode('');
    setError('');setCodeRequestError('');setMagicSent(false);
    setLanguagesOpen(false);
    if(!value){setMore(true);if(!p.account)setName('');}
    if(signingIn&&!reduceMotion.current){
      loginOpacity.setValue(0);
      Animated.timing(loginOpacity,{toValue:1,duration:150,useNativeDriver:Platform.OS!=='web',isInteraction:false}).start();
    }
  };
  const loginAccounts=verifiedOnly?p.accounts.filter(hasVerifiedPlayerLogin):p.accounts;
  const savedAccounts=!p.account&&loginAccounts.length>0&&<View style={{gap:10}}><Copy small muted>{copyText('Saved accounts on this device')}</Copy>{loginAccounts.map(a=><Button key={a.id} secondary onPress={()=>authenticate(guard=>p.actions.switchAccount(a.id,guard))}>{copyText('Sign in as {v0}',{v0:a.display_name})}</Button>)}</View>;
  const guestForm=<>
    <Field label={t('ui.auth.display_name','Your name')} value={name} onChangeText={setName} maxLength={200} autoComplete="name"/>
    <Button disabled={!name.trim()||!p.network} onPress={()=>authenticate(guard=>p.actions.guest(name.trim(),guard))}>{t('ui.auth.continue_guest','Continue as guest')}</Button>
  </>;
  const decide=async(task:()=>Promise<unknown>)=>{
    if(deciding)return;
    setDeciding(true);
    try{await act(task);}finally{setDeciding(false);}
  };
  if(p.account&&p.pendingLink){
    const other=p.pendingLink;
    // Leave room for a failed switch without pushing the retry below the other choices.
    const compact=width<600;
    const choose=(action:'keep'|'switch'|'merge')=>decide(async()=>{
      await p.actions.resolveLink(action);
      onClose();
    });
    return <Dialog key="account" visible={visible} compact={compact} title={copyText('Merge these accounts?')} onClose={deciding?undefined:()=>void choose('keep')}>
      <Card style={compact?{padding:14,gap:8}:undefined}>
        <Copy muted small>{copyText('Current account')}</Copy>
        <Title small>{p.account.display_name}</Title>
        <Copy muted small>{copyText('Verified login')}</Copy>
        <Title small>{other.display_name}</Title>
        {other.token_balance>0&&<Copy>{tokenCountLabel(other.token_balance)}</Copy>}
      </Card>
      <Copy>{copyText('Merging adds both token balances and combines all matches and logins into one account. This cannot be undone, even if you unlink a login later.')}</Copy>
      {!linked.length&&<Notice>{copyText('If you switch, you may lose access to this guest account.')}</Notice>}
      {error&&<Notice error>{error}</Notice>}
      <Button danger disabled={deciding||!p.network} onPress={()=>choose('merge')}>{copyText('Merge accounts permanently')}</Button>
      <Button secondary disabled={deciding} onPress={()=>choose('keep')}>{copyText('Stay on current account')}</Button>
      <Button secondary disabled={deciding||!p.network} onPress={()=>choose('switch')}>{copyText('Sign out and switch accounts')}</Button>
    </Dialog>;
  }
  const toggleAvatarPicker=()=>setAvatarPickerEpoch(avatarPickerOpen?null:epoch);
  const avatarPicker=avatarPickerOpen&&<AvatarPicker key={epoch} showTitle={!editing}/>;
  const closeEditor=()=>{
    ++editorSession.current;
    setEditing(false);
    setAvatarPickerEpoch(null);
  };
  const saveProfile=()=>{
    // A slow save must not dismiss a picker opened after leaving this editor.
    const session=editorSession.current;
    const active=()=>current.current.epoch===epoch&&editorSession.current===session;
    return act(async()=>{
      await p.actions.updateProfile({display_name:name.trim()});
      if(active())closeEditor();
    },message=>{if(active())setProfileError(message);});
  };
  const toggleLogins=()=>{
    setLoginsEpoch(loginsOpen?null:epoch);
    if(loginsOpen){
      setConfirmLink(null);
      if(allowed){
        // A provider callback must not complete a form the player closed.
        chooseMethod('');
        setApprovedLink(null);
      }
    }
  };
  const linkLogin=<Button secondary icon={<NavigationGlyph kind="plus" size={18}/>} disabled={deciding} onPress={()=>{
    setUnlink(null);setError('');setSuccess(undefined);setConfirmLink(epoch);
  }}>{copyText('Link a verified login')}</Button>;
  if(p.account&&unlink?.epoch===epoch){
    const cancel=()=>{setUnlink(null);setError('');};
    return <Dialog key="account" visible={visible} title={copyText('Unlink this login?')} onClose={deciding?undefined:cancel}>
      <Title small>{unlink.description}</Title>
      <Copy>{copyText('Your matches and tokens stay here. Signing in with this login after unlinking will create a new account.')}</Copy>
      {linked.length===1&&<Notice>{copyText('This is your last login. Link another before signing out or you may lose access.')}</Notice>}
      {error&&<Notice error>{error}</Notice>}
      {hasVerifiedLogin&&!sharedReview&&linkLogin}
      <Button danger disabled={deciding||!p.network} onPress={()=>decide(async()=>{
        await p.actions.unlinkLogin(unlink.kind,unlink.identifier);
        if(current.current.epoch===epoch){setUnlink(null);setSuccess({message:copyText('Login unlinked.'),unlinked:true});}
      })}>{copyText('Unlink login')}</Button>
      <Button secondary disabled={deciding} onPress={cancel}>{copyText('Cancel')}</Button>
    </Dialog>;
  }
  const providerLabels:Record<string,string>={
    google:'Google',email:t('ui.auth.email','Email'),phone:t('ui.auth.phone','Phone number'),...OAUTH_PROVIDER_LABELS,
  };
  const loginPage = Platform.OS==='web' && visible && required && !p.account && !enteringLogin
    && (verifiedOnly || isIOSBrowser());
  const missingConfig = (p.authConfigReady || slowConfig) && !validAuthConfig(p.authConfig);
  const noVerifiedMethod = loginPage && verifiedOnly && p.authConfigReady && validAuthConfig(p.authConfig) && !hasVerifiedLogin;
  const recovery = !p.account && !enteringLogin && (noVerifiedMethod || missingConfig) && <>
    <Copy muted>{copyText('Verified login methods are unavailable right now.')}</Copy>
    <Button secondary onPress={p.actions.retryLoginMethods}>{copyText('Retry')}</Button>
  </>;
  const googleButton = googleClientId ? <GoogleLogin
    key={`${epoch}:${selected??''}`}
    clientId={googleClientId}
    locale={p.locale}
    redirectOrigins={p.authConfig?.google_redirect_origins}
    accountId={p.account?.id}
    onToken={token=>authenticate(guard=>p.actions.google(token,Boolean(p.account),guard),googleSuccess)}
    onBrowserLogin={()=>authenticate(guard=>p.actions.browserLogin(Boolean(p.account),guard,true),copyText('Login verified and linked.'))}
    onNativeLogin={getToken=>authenticate(async guard=>{
      const token=await getToken();
      if(token===null)return false;
      guard();
      return p.actions.google(token,Boolean(p.account),guard);
    },googleSuccess)}
  /> : null;
  const languageSelector = !enteringLogin&&<>
    <Row><Button secondary compact testID="login-language" busy={languageChange.pending} label={languageLabel+': '+currentLanguage}
      icon={<NavigationGlyph kind={languagesOpen?'chevronUp':'chevronDown'} size={16}/>} expanded={languagesOpen} onPress={()=>setLanguagesOpen(!languagesOpen)}>{languageLabel} · {currentLanguage}</Button></Row>
    {languagesOpen&&<Choices label={languageLabel} value={p.locale} options={languages} onChange={value=>{
      // A late profile save must not move the next control during a press.
      setLanguagesOpen(false);
      return languageChange.perform(()=>act(()=>p.actions.setLocale(value)));
    }}/>}
  </>;
  const methodLabel=t('ui.auth.login_method','Continue with');
  // Some embedded browsers identify as Safari. Keep the escape available
  // independently of the provider list and Google's browser detection.
  const safariDestination=Platform.OS==='web' && visible && !p.account && !enteringLogin && isIOSBrowser()
    ? safariLoginDestination(new URL(window.location.href)) : undefined;
  const loginMethods = !enteringLogin&&<View style={providerGroup}>
    {googleButton || recovery || (awaitingConfig&&<LoadingSpinner color={colors.accent}/>)}
    {apple&&providerButton(apple)}
    {(emailEnabled||guestEnabled)&&<Row style={{alignItems:'stretch'}}>
      {emailEnabled&&<View style={{flex:1}}>
        <Button label={methodLabel+': '+t('ui.auth.email','Email')}
          onPress={()=>chooseMethod('email')}>{t('ui.auth.email','Email')}</Button>
      </View>}
      {guestEnabled&&<View style={{flex:1}}><Button onPress={()=>chooseMethod('guest')}>{copyText('Play as guest')}</Button></View>}
    </Row>}
    {(phoneEnabled||secondaryProviders.length>0)&&
      <Button compact secondary icon={<NavigationGlyph kind={more?'chevronUp':'chevronDown'} size={16}/>} expanded={more} label={copyText('More options')} onPress={()=>setMore(!more)}>{copyText('More options')}</Button>}
    {more&&secondaryProviders.map(providerButton)}
    {more&&phoneEnabled&&<Choices label={methodLabel} value="" options={[{value:'phone',label:t('ui.auth.phone','Phone number')}]} onChange={chooseMethod}/>}
    {safariDestination&&<SafariLogin key={safariDestination} destination={safariDestination}/>}
  </View>;
  const loginsLabel=t('ui.auth.linked_logins','Linked logins');
  const accountStatus=linked.length?copyText('Verified account'):copyText('Guest account');
  const balance=tokenCountLabel(p.profile?.token_balance??0);
  const accountSummary=accountStatus+' · '+balance;
  const loginControls=<>
    {p.account&&!sharedReview&&<>
      {!hasVerifiedLogin&&<Copy muted>{copyText('Verified login methods are unavailable right now.')}</Copy>}
      {success&&<Notice>{success.message}</Notice>}
      {hasVerifiedLogin&&!allowed&&(confirmLink===epoch
        ? <View testID="confirm-login-link" style={{gap:14}}>
            <Title small>{copyText('Link this login to your current account?')}</Title>
            <Copy>{copyText('All linked login methods open the same BuildPlay account, with the same profile, matches and tokens.')}</Copy>
            <Copy small muted>{copyText('If the other account has matches or tokens, you’ll choose whether to merge after verification.')}</Copy>
            <Row>
              <Button onPress={()=>{
                if(current.current.epoch!==epoch||!current.current.visible)return;
                setMethod('');setMore(false);setApprovedLink(epoch);setConfirmLink(null);
              }}>{copyText('Confirm link')}</Button>
              <Button secondary onPress={()=>setConfirmLink(null)}>{copyText('Cancel')}</Button>
            </Row>
          </View>
        : <>
            {success?.unlinked&&<Copy>{copyText('To link it back, choose “Link a verified login” below and verify it again.')}</Copy>}
            {linkLogin}
          </>)}
    </>}
    {allowed&&(!loginPage||savedAccounts)&&<Animated.View testID="login-method-panel" style={{gap:18,opacity:loginOpacity}} onLayout={event=>{
      // Reveal the newly opened form once. Don't move it again as the player types.
      if(!required||!selected||revealMethod.current!==selected)return;
      // The deferred country picker changes the height of the phone form on web.
      if(Platform.OS==='web'&&selected==='phone'&&!verification&&!PhoneCountryPicker)return;
      revealMethod.current='';
      const {y,height}=event.nativeEvent.layout;
      const scroll=loginScroll.current,rev=revision.current;
      scroll?.getNativeScrollRef()?.measure((_x,_y,_width,viewport)=>{
        if(viewport&&revision.current===rev&&loginScroll.current===scroll){
          scroll.scrollTo({y:Math.max(0,y+height-viewport+8),animated:false});
        }
      });
    }}>
      {!loginPage && loginMethods}
      {!enteringLogin&&savedAccounts}
      {selected==='guest'&&(required?<Card testID="confirm-guest-login">
        <Copy small muted>{copyText('Guests get no free tokens and may lose access if they switch devices.')}</Copy>
        {guestForm}
      </Card>:guestForm)}
      {(selected==='phone'||selected==='email')&&<>
        {selected==='phone'&&!verification&&PhoneCountryPicker&&<PhoneCountryPicker key={epoch} country={phoneCountry} locale={p.locale}
          onSelect={country=>{++revision.current;setChosenPhoneRegion({epoch,country});setCodeRequestError('');}}/>}
        <Field label={selected==='phone'?t('ui.auth.phone','Phone number'):t('ui.auth.email','Email')} value={identifier} onChangeText={value=>{++revision.current;setIdentifier(value);setCodeRequestError('');setMagicSent(false);}} hint={selected==='phone'&&!verification?(callingCode
        ?copyText('Local numbers use {v0}. For another country, include + and the country code.',{v0:callingCode})
        :copyText('Choose a country or enter + and the country code.')):undefined} keyboardType={selected==='phone'?'phone-pad':'email-address'} autoComplete={selected==='phone'?'tel':'email'} autoCapitalize="none" editable={!verification}/>
        {codeRequestError&&<View testID="verification-request-error"><Notice error>{codeRequestError}</Notice></View>}
        {!verification?<Row><Button disabled={!identifier.trim()||!p.network} onPress={()=>requestVerification()}>{reviewAddress?t('ui.auth.log_in','Log in'):t('ui.auth.send_code','Send verification code')}</Button>{selected==='phone'&&p.authConfig.phone_call_enabled&&<Button secondary disabled={!identifier.trim()||!p.network} onPress={()=>requestVerification('call')}>{copyText('Call me')}</Button>}</Row>
          :<>
            {selected==='email'&&identifier.trim().toLowerCase().endsWith('@privaterelay.appleid.com')&&
              <Copy small muted>{copyText('Check the inbox and spam folder where Apple forwards your email. The code expires in 10 minutes.')}</Copy>}
            <Field label={t('ui.auth.code','Verification code')} value={code} onChangeText={value=>{setCode(value.replace(/[^0-9]/g,''));setCodeRequestError('');}} keyboardType="number-pad" autoComplete="one-time-code" maxLength={12}/>
            <Button disabled={!code||!p.network} onPress={()=>authenticate(guard=>p.actions.verifyCode(selected as 'email'|'phone',verification,code,name.trim()||'Player',Boolean(p.account),guard),copyText(selected==='phone'?'Phone number verified and linked: {v0}':'Email verified and linked: {v0}',{v0:identifier.trim()}),setCodeRequestError)}>{t('ui.auth.verify','Verify and continue')}</Button><Button secondary onPress={()=>{++revision.current;setVerification('');setCode('');setCodeRequestError('');}}>{selected==='phone'?`${t('ui.auth.phone','Phone number')} · ${copyText('Change')}`:copyText('Use another address or resend')}</Button></>}
      </>}
      {selected==='email'&&!reviewAddress&&!verifiedOnly&&<View style={{gap:10}}>
        <Copy small muted>{copyText('Prefer a link instead of a code?')}</Copy>
        {magicSent?<Copy small>{copyText('Check your email for your sign-in link. It works once and expires in 15 minutes.')}</Copy>
          :<Button secondary disabled={!identifier.trim()||!p.network} onPress={requestEmailLink}>{copyText('Email me a sign-in link')}</Button>}
      </View>}
      {enteringLogin&&<Button secondary icon={<NavigationGlyph kind="back" size={16}/>} onPress={()=>chooseMethod('')}>
        {copyText('Try a different login method')}
      </Button>}
    </Animated.View>}
  </>;
  // Keep the same native modal open when logout switches it to required login.
  return <Dialog key={Platform.OS==='web'&&required?'required-login':'account'} visible={visible} instant={required} onShow={()=>setShown(true)} scrollRef={loginScroll}
    webPage={loginPage} webScrollCue={!!p.account}
    compact={Platform.OS==='web'&&required&&width<600&&height<800}
    beforeBody={loginPage ? <div data-testid="login-actions" style={{width:'100%',maxWidth:400,margin:'0 auto',display:'grid',gap:10,gridTemplateColumns:'minmax(0,1fr)'}}>
      {languageSelector}
      {loginMethods}
      <AdMeasurement/>
    </div> : null}
    headerAction={required&&<Pressable accessibilityRole="button" accessibilityLabel={bugButtonLabel()}
      testID="bug-report-button" onPress={openBugReport}
      style={({pressed,focused}:any)=>({width:44,height:44,alignItems:'center',justifyContent:'center',borderRadius:8,
        outlineStyle:'solid',outlineWidth:0,backgroundColor:pressed?'#465572':focused?'#ffffff1a':'transparent'})}><BugGlyph/></Pressable>}
    title={pageLabels.account(!!p.account)} onClose={required?undefined:close}>
    {buildCheck&&<Copy small muted testID="login-build">{'BuildPlay · '+buildCheck.hash+(buildCheck.current?' ✓':' ↻')}</Copy>}
    {(signingIn||!loginsOpen||!allowed)&&(error||loginError)&&<Notice error>{error||loginError}</Notice>}
    {!loginPage&&languageSelector}
    {verifiedOnly&&<Copy>{copyText('Sign in to see if you qualify for a free tournament entry under the one-time Facebook promotion.')}</Copy>}
    {signingIn&&loginControls}
    {p.account&&<Choices label={t('ui.theme.label','Theme')} value={p.account.theme||''} options={[
      {value:'',label:t('ui.theme.default','Default')},
      {value:'gamenight',label:t('ui.theme.gamenight','Game Night')},
      {value:'fun',label:copyText('Fun')},
    ]} onChange={value=>act(()=>p.actions.setTheme(value))}/>}
    {p.account?.theme==='fun'&&<FunParty compact/>}
    {p.account&&<Card testID="account-profile-card" style={{padding:16}}>
      <ProfileBackdrop shade picture={p.profile?.background?new URL(p.profile.background,p.baseUrl).href:undefined} style={{padding:16}}>
        <Row style={narrowProfile?{flexDirection:'column',alignItems:'stretch',flexWrap:'nowrap'}:undefined}>
          <Row>
            <PresenceDot id={p.account.canonical_user_id||p.account.id}/>
            <Pressable testID="account-avatar-button" accessibilityRole="button"
              accessibilityLabel={editing?copyText('Profile picture'):copyText('Change profile picture')} accessibilityState={{expanded:avatarPickerOpen}}
              {...(Platform.OS==='web'?{'aria-expanded':avatarPickerOpen}:{})}
              onPress={toggleAvatarPicker}
              style={({pressed,focused}:any)=>({flexDirection:'row',alignItems:'center',gap:4,borderRadius:8,
                backgroundColor:pressed?colors.raised:undefined,outlineColor:colors.blue,
                outlineStyle:'solid',outlineWidth:focused?2:0})}>
              <CosmeticFrame id={p.profile?.frame} size={52}>
                <AccountPortrait key={JSON.stringify([p.baseUrl,p.account.id,p.account.picture_url])} picture={p.account.picture_url} baseUrl={p.baseUrl}/>
              </CosmeticFrame>
              <NavigationGlyph kind={avatarPickerOpen?'chevronUp':'chevronDown'} size={16}/>
            </Pressable>
          </Row>
          <View style={{flex:narrowProfile?undefined:1,gap:4,minWidth:0}}>
            <Title small><CosmeticName color={p.profile?.name_color} effect={p.profile?.name_effect}>{p.account.display_name}</CosmeticName></Title>
            {sharedReview||required?<Copy small muted>{accountSummary}</Copy>:
              <Pressable testID="account-logins-toggle" accessibilityRole="button"
                accessibilityLabel={accountSummary+' · '+loginsLabel} accessibilityState={{expanded:loginsOpen}}
                {...(Platform.OS==='web'?{'aria-expanded':loginsOpen}:{})}
                onPress={toggleLogins}
                style={({pressed,focused}:any)=>({minHeight:44,justifyContent:'center',borderRadius:8,
                  backgroundColor:pressed?colors.raised:undefined,outlineColor:colors.blue,
                  outlineStyle:'solid',outlineWidth:focused?2:0})}>
                <Row style={{gap:4,flexWrap:'nowrap'}}>
                  <Copy small style={{fontWeight:'600'}}>{accountStatus}</Copy>
                  <NavigationGlyph kind={loginsOpen?'chevronUp':'chevronDown'} size={16}/>
                </Row>
                <Copy small muted>{balance}</Copy>
              </Pressable>}
          </View>
        </Row>
      </ProfileBackdrop>
      {!editing&&avatarPicker}
      {loginsOpen&&!sharedReview&&!required&&<View testID="account-logins" style={{gap:14,paddingVertical:14,
        borderColor:colors.border,borderTopWidth:1,borderBottomWidth:1}}>
        {linked.length>0&&<Title small>{loginsLabel}</Title>}
        {[...new Set(linked.map(login=>login.kind))].map(kind=>{
          const entries=linked.filter(login=>login.kind===kind),label=providerLabels[kind]||kind;
          return <View key={kind} style={{gap:4}}>
            <Copy>{label} ({entries.length})</Copy>
            {entries.map(({identifier,google_email},index)=>{
              const description=label+' · '+(google_email||identifier);
              return <Row key={identifier??index} style={{flexWrap:'nowrap'}}>
                <Copy small muted style={{flex:1}}>{google_email||identifier}</Copy>
                {identifier&&<Pressable accessibilityRole="button" disabled={!p.network}
                  accessibilityLabel={copyText('Unlink {v0}',{v0:description})}
                  style={({pressed})=>({height:44,width:44,alignItems:'center',justifyContent:'center',
                    borderRadius:8,backgroundColor:pressed?colors.raised:colors.surface,opacity:p.network?1:0.5})}
                  onPress={()=>{
                    ++revision.current;
                    setApprovedLink(null);setConfirmLink(null);setVerification('');setCode('');setMagicSent(false);
                    setSuccess(undefined);setError('');setUnlink({epoch,kind,identifier,description});
                  }}>
                  <Text style={{fontSize:22,color:colors.muted}}>×</Text>
                </Pressable>}
              </Row>;
            })}
          </View>;
        })}
        {allowed&&error&&<Notice error>{error}</Notice>}
        {loginControls}
      </View>}
      <Row>
        <Button compact secondary expanded={editing} onPress={()=>{
          setProfileError('');
          if(editing)closeEditor();
          else setEditing(true);
        }}>{t('ui.auth.edit_name','Edit profile')}</Button>
        <Button compact secondary onPress={()=>act(async()=>{await p.actions.logout();onClose();})}>{t('ui.auth.log_out','Log out')}</Button>
      </Row>
      {editing&&<Button compact secondary expanded={avatarPickerOpen} onPress={toggleAvatarPicker}
        icon={<NavigationGlyph kind={avatarPickerOpen?'chevronUp':'chevronDown'} size={16}/>}>
        {copyText('Change profile picture')}
      </Button>}
      {editing&&avatarPicker}
      {editing&&<>
        {profileError&&<Notice error>{profileError}</Notice>}
        <Field label={t('ui.auth.display_name','Display name')} value={name} onChangeText={value=>{setName(value);setProfileError('');}} maxLength={200}/>
        <Button disabled={!name.trim()} onPress={saveProfile}>{t('ui.action.save','Save')}</Button>
      </>}
      {sharedReview?<Copy small>{copyText('Shared review account. Use test data only.')}</Copy>:deletion.pending?<AccountDeletionStatus onUndo={()=>act(()=>p.actions.cancelAccountDeletion())}/>:confirmDeletion?<View testID="account-deletion-confirmation" style={{gap:14}}>
        <Title small>{copyText('Delete this account?')}</Title>
        <Copy>{copyText('Deleting this account is permanent.')}</Copy>
        <Copy>{copyText('Your account, profile and every match you participated in will be removed, including shared and completed matches.')}</Copy>
        <Copy>{copyText('You can undo for 24 hours. Permanent deletion may take up to another hour.')}</Copy>
        {!p.network&&<Copy>{copyText('Connect to the internet to update account deletion.')}</Copy>}
        <Button danger disabled={!p.network||p.deletionUpdating} onPress={()=>act(async()=>{await p.actions.requestAccountDeletion();if(current.current.scope===scope)setConfirmDeletion(false);})}>{copyText('Confirm account deletion')}</Button>
        <Button secondary disabled={p.deletionUpdating} onPress={()=>setConfirmDeletion(false)}>{copyText('Keep my account')}</Button>
      </View>:<Button compact secondary danger disabled={!p.network||p.deletionUpdating} onPress={()=>setConfirmDeletion(true)}>{copyText('Request account deletion')}</Button>}
    </Card>}
    {visible&&(p.account?<BuildSharingSettings key={scope} base={p.baseUrl} account={p.account} collapsible/>
      :!enteringLogin&&<AutomaticSettings key={scope} base={p.baseUrl} account={null}/>)}
    {p.account&&<NotificationPreferences/>}
    {visible&&Platform.OS==='web'&&!loginPage&&<AdMeasurement/>}

    {!enteringLogin&&!required&&(!p.account||!linked.length)&&<Copy small muted testID="verified-login-bonus">{bonusMessage}</Copy>}
    <Row>
      <Button secondary compact onPress={()=>setPrivacy(true)}>{t('ui.privacy.title','Privacy')}</Button>
      <Button secondary compact onPress={()=>openResource('https://buildplay.fun/support')}>{copyText('Support')}</Button>
      <Button secondary compact onPress={()=>openResource('https://buildplay.fun/terms')}>{copyText('Community rules')}</Button>
    </Row>
    {visible&&p.account&&p.messengerAvailable&&<GuestBlockSetting/>}
    {visible&&p.account&&<DeviceStorage key={`storage:${scope}`}/>}
    <PrivacyDialog onHome={Platform.OS!=='web'&&openPlayerUrl?()=>{setPrivacy(false);void openResource('https://buildplay.fun/');}:undefined} visible={visible&&privacy} onClose={()=>setPrivacy(false)} />
    {children}
  </Dialog>;
}
