import {ClubView} from './ui/ClubView';
import {TokenRewardProvider} from './ui/TokenReward';
import {useGameProgressSync} from './ui/GameServices';
import {TournamentPage} from './ui/Tournament';
import {TournamentReminder,usePersonalTournaments} from './ui/PersonalTournaments';
import {useDestinations,EmbeddedPreview} from './ui/destinations';
import {live} from './core/live';
import {foreground, useLiveUpdates} from './ui/useLiveUpdates';
import {PageLayout} from './ui/PageLayout';
import {randomUUID} from 'expo-crypto';
import {matchPlayerLabel,matchSeatLabel,onlinePlayerIndex,qualifiedPlayerName} from './core/player-label';
import {AccountScopeChangedError,hasVerifiedPlayerLogin,visibleErrorMessage} from './core/account-scope';
import {InviteAcceptConflict,UnrecognizedInviteAcceptConflict} from './core/api';
import {prepareAlertSounds,playAlertSound} from './platform/alert-sound';
import {copyText, puzzleGoalLabel, getLocale} from './platform/i18n';
import React, {useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState} from 'react';
import {ActivityIndicator, AppState, BackHandler, Linking, Platform, ScrollView, StyleSheet, View, useWindowDimensions} from 'react-native';
import {SafeAreaProvider, useSafeAreaInsets} from 'react-native-safe-area-context';
import {MatchNoLongerExistsError,portal,usePortal} from './core';
import {menuBadgeCount} from './core/presentation';
import {readIncomingShare} from './platform/chat-share';
import type {IncomingShare} from './platform/chat-share-types';
import {nativeLaunch} from './nativeLaunch';
import {Button, Card, Copy, Dialog, Notice, Row, Title, applyTheme, colors, pagePadding} from './ui/components';
import {Context, type AppContext, Screen, text} from './ui/context';
import {BlockedSavesDialog} from './ui/BlockedSavesDialog';
import {CHAT_BAR_HEIGHT,CHAT_DAY_HEIGHT,CHAT_SPLIT_WIDTH} from './ui/ChatViewport';
import {changeChatDraft} from './ui/chat-drafts';
import {PresenceProvider} from './ui/Presence';
import {PlayerInteractions} from './ui/PlayerInteractions';
import type {Call} from './ui/CallOverlay';
import {CatalogViewport} from './ui/catalog-viewport';
import {AccountDeletionBanner} from './ui/AccountDeletion';
import {BugReporter} from './ui/BugReporter';
import {TurnClock} from './ui/TurnClock';
import {BugButton} from './ui/BugButton';
import {useDialogCount} from './ui/bugModal';
import {openBugReport} from './ui/bugControl';
import {NativeGestureRoot} from './ui/NativeGestureRoot';
import {matchDockSize} from './ui/bugPosition';
import type {PuzzleDock} from './ui/usePuzzleHistory';
import {recordDiagnosticPage,recordDiagnosticEvent,rememberDiagnosticSecrets} from './core/diagnostics';
import {useMatchDiagnostics} from './platform/match-diagnostics';
import {getDirection} from './platform/i18n';
import {configureReporter,createReporter,reportBrowserError,reportClientIssue,reportHttpError} from './core/reporting';
import {useAutomaticPrompt} from './ui/AutomaticReports';
import {portalBugReports,reportScope} from './core/bug-report-outbox';
import {ErrorBoundary} from './ui/ErrorBoundary';
import {readLocalUiTest} from './platform/legacy';
import {chatReceipt,NotificationHistory,notificationIsForChat,notificationIsForMatch,notificationTarget} from './core/notifications';
import {latestGroupMatchId,ongoingGroupMatch} from './core/group-match';
import {useReadNotifications} from './ui/useReadNotifications';
import {playerLink,gamePath,matchInvitePath,communityMatchPath,tournamentPath,inAppDestination,type CommunityLink,type PublicPage,type TournamentLink} from './core/links';
import {callbackCode} from './platform/browser-login-protocol';
import {subscribeAuthHandoff, takeStoredAuthResponse, takeOAuthLinkResult, takeMuseReviewResult, takeTournamentLoginReturn} from './platform/auth-handoff';
import {takeGoogleRedirect} from './platform/google-redirect';
import type {InAppNotification,Match} from './core/types';
import {displayedTurnSeats,isSinglePlayerMatch,waitingForRandomOpponents} from './ui/match-kind';
import {useNotificationDelivery} from './ui/useNotificationDelivery';
import {NotificationInbox, NotificationBannerItem, NotificationPrompt} from './ui/Notifications';
import {PortalDrawerItems,ToolbarLinks,TrustedDrawerItems} from './ui/PortalHeader';
import {useMatchHistory,type MatchHistoryController} from './ui/matchHistory';
import {matchPath,portalPath,usePageHistory,type PageNavigation} from './ui/pageHistory';

function AppLoginHandoff({session, accountName, onLogin, complete}: {
  session: string;
  accountName?: string;
  onLogin: () => void;
  complete: () => Promise<{callback_url: string}>;
}) {
  const [callback, setCallback] = useState('');
  const [error, setError] = useState('');
  return <Card>
    <Title small>{copyText('Continue to the BuildPlay app')}</Title>
    {error && <Notice error>{error}</Notice>}
    {callback ? React.createElement('a', {
      href: callback,
      style: {alignSelf: 'flex-start', color: colors.ink, backgroundColor: colors.accent,
        padding: '12px 16px', borderRadius: 8, fontWeight: 700},
    }, copyText('Open BuildPlay')) : <>
      <Copy muted>{copyText('Confirm the account you want to use in the app. Your password stays out of the browser callback link.')}</Copy>
      <Button onPress={async () => {
        if (!accountName) { onLogin(); return; }
        setError('');
        try {
          const {callback_url: url} = await complete();
          callbackCode(session, url);
          setCallback(url);
        } catch (error) {
          setError(visibleErrorMessage(error) ?? '');
        }
      }}>{accountName ? copyText('Continue as {v0}', {v0: accountName}) : copyText('Log in to continue')}</Button>
    </>}
  </Card>;
}

type HeaderNavigation={agent:()=>void;feedback:(id:string)=>void;games:()=>void;account:()=>void;notifications:()=>void;store:()=>void};
function PortalApp({toolbar,sessionRequired,localOnly,openMatchChat,matchChatOpen,matchChatFullscreen,toggleMatchChatFullscreen,matchChatRoom,openGroupMatchChat,closeMatchChat,headerNavigation,p,boardVisible,boardPendingCueVisible,matchFocused,matchMenuOpen,onOpenMatchMenu,onCloseMatchMenu,matchDetailsOpen,onCloseMatchDetails,threadHeader,onThreadHeader,history}: {toolbar:(navigation:PageNavigation,puzzle?:PuzzleDock)=>React.ReactNode;sessionRequired:boolean;localOnly:boolean;openMatchChat:()=>void;matchChatOpen:boolean;matchChatFullscreen:boolean;toggleMatchChatFullscreen:()=>void;matchChatRoom?:string;openGroupMatchChat:(matchId:string,room:string)=>void;closeMatchChat:()=>void;headerNavigation:React.RefObject<HeaderNavigation|null>;p:ReturnType<typeof usePortal>;boardVisible:boolean;boardPendingCueVisible:boolean;matchFocused:boolean;matchMenuOpen:boolean;onOpenMatchMenu:()=>void;onCloseMatchMenu:()=>void;matchDetailsOpen:boolean;onCloseMatchDetails:()=>void;threadHeader:boolean;onThreadHeader:(active:boolean)=>void;history:MatchHistoryController}) {
  // The signed-in user's theme choice (account setting) restyles the
  // portal: applyTheme swaps the shared palette and rebuilds the shared
  // styles, and the version bump re-renders the tree with them.
  const themeKey = p.account?.theme || '';
  const [, setThemeVersion] = useState(0);
  useEffect(() => { applyTheme(themeKey); setThemeVersion(version => version + 1); }, [themeKey]);
  const {width,height} = useWindowDimensions();
  const [detailViewportHeight,setDetailViewportHeight] = useState(0);
  const detailPadding = pagePadding(width);
  const insets=useSafeAreaInsets();
  const fittedBoard=boardVisible&&!p.selectedMatch?.awaitingHandoff;
  const [feedbackId,setFeedbackId]=useState('');
  const [puzzle,setPuzzle]=useState('');
  const [puzzleDock,setPuzzleDock]=useState<PuzzleDock>();
  const dock=puzzleDock?.path===puzzle&&!p.selectedMatch?puzzleDock:undefined;
  const [tournament,setTournament]=useState<TournamentLink|null>(null);
  const [loadedTournament,setLoadedTournament]=useState<{target:TournamentLink;id?:string}>();
  const tournamentId=tournament?.edition??(loadedTournament?.target===tournament?loadedTournament?.id:undefined);
  const browserTarget=Platform.OS==='web'&&typeof window!=='undefined'
    ?playerLink(window.location.href,window.location.origin):null;
  const promotion=Boolean(tournament?.facebookGroup||browserTarget?.kind==='tournament'&&browserTarget.facebookGroup);
  const loginRequired=promotion&&!hasVerifiedPlayerLogin(p.account)||sessionRequired&&!puzzle&&!tournament&&!p.selectedMatch?.tournament_id;
  // A board link can briefly render the cached Matches list during loading.
  // Only a visit to the list itself should acknowledge those turn labels.
  const [requestedScreen, setScreen] = useState<Screen|'match'>('games');
  const screen=requestedScreen==='match'?'matches':requestedScreen;
  const [shared,setShared]=useState<IncomingShare|null>(null);
  const [shareSession,setShareSession]=useState(0);
  const removeShared=async(id?:string)=>{
    if(!shared)return;
    const remaining=id?shared.items.filter(item=>item.id!==id):[];
    if(!remaining.length)await shared.clear();
    setShared(current=>current!==shared?current:remaining.length?{...shared,items:remaining}:null);
  };
  const [pickGame,setPickGame]=useState(0);
  const [chat,setChat]=useState(''),[friend,setFriend]=useState(''),[friendCode,setFriendCode]=useState('');
  const [incomingCall,setIncomingCall]=useState<(Call & {owner:string; caller:string; url:string; notificationId?:string})|null>(null);
  const [call,setCall]=useState<(Call & {owner:string;participants:number})|null>(null);
  const [callControlsHeight,setCallControlsHeight]=useState(0);
  const [endedCalls,setEndedCalls]=useState<{scope:string;ids:ReadonlySet<string>}|null>(null);
  const [agent,setAgent]=useState<{scope:string;discovery:boolean;room?:string}|null>(null);
  const [activeRoom,setActiveRoom]=useState('');
  const [readableChatRoom,setReadableChatRoom]=useState('');
  const chatScope=JSON.stringify([p.baseUrl,p.account?.id]);
  const [chatDrafts,setChatDrafts]=useState<{scope:string;rooms:Record<string,string>}>();
  useEffect(()=>{
    setAgent(null);setActiveRoom('');setCall(null);setIncomingCall(null);
    setChatDrafts(previous=>previous?.scope===chatScope?previous:undefined);
  },[chatScope]);
  // OAuth callbacks and magic links hand the session back on the web: a
  // buildplay-auth postMessage to this window, or the stored response the
  // handoff page leaves in shared device storage before returning to the portal.
  useEffect(()=>{
    if(Platform.OS!=='web'||!p.ready||!p.baseUrl)return;
    const museLogin = takeMuseReviewResult();
    if (museLogin) {
      void p.actions.importLogin(museLogin, 'muse-review').catch(()=>{});
      return subscribeAuthHandoff(p.baseUrl, auth=>{void p.actions.importLogin(auth).catch(()=>{});});
    }
    const google = takeGoogleRedirect();
    if (google) {
      if (google.ticket) {
        void p.actions.completeGoogleRedirect(google.ticket, google.nonce, google.accountId).catch(() => {});
      } else {
        setNotice(copyText('Google sign-in could not be completed. Try again.'));
        if(google.accountId)setAccount(true);
      }
      return;
    }
    const returningLink=/^#link-(email|oauth)=/.test(window.location.hash);
    const link=takeOAuthLinkResult();
    if(link){
      setAccount(true);
      void p.actions.completeOAuthLink(link.provider,link.ticket).catch(()=>{}).finally(()=>{
        const path=takeTournamentLoginReturn(p.baseUrl);
        if(path)void receiveLatestLink.current(path).catch(()=>{});
      });
    }
    let active=true;
    void takeStoredAuthResponse().then(stored=>{if(active&&!link&&!returningLink&&stored)void p.actions.importLogin(stored).catch(()=>{});}).catch(()=>{});
    const unsubscribe=subscribeAuthHandoff(p.baseUrl,auth=>{void p.actions.importLogin(auth).catch(()=>{});});
    return ()=>{active=false;unsubscribe();};
  },[p.ready,p.baseUrl]);
  const [publicPage,setPublicPage]=useState<PublicPage|null>(null);
  const [account, setAccount] = useState<boolean|null>(null);
  const [saveReviewScope,setSaveReviewScope]=useState<string|null>(null);
  const saveReviewAccount=JSON.stringify([chatScope,p.accountGeneration]);
  const [menuDestination,setMenuDestination]=useState<'account'|'inbox'|'report'|null>(null);
  const content = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const revealSharedDraft=useCallback(()=>content.current?.scrollToEnd({animated:false}),[]);
  const [notice, setNotice] = useState('');
  const [tournamentBannerHeight,setTournamentBannerHeight]=useState(0);
  const {statusMessage, actions: {notifyStatus}} = p;
  useEffect(()=>{
    if (!statusMessage) return;
    const timer=setTimeout(()=>notifyStatus(''),5000);
    return ()=>clearTimeout(timer);
  },[statusMessage,notifyStatus]);
  const [inbox,setInbox] = useState<boolean|null>(null), [notificationBanner,setNotificationBanner] = useState<InAppNotification|null>(null);
  const [inboxPresented,setInboxPresented]=useState(false);
  const observedNotifications = useRef(new NotificationHistory());
  const [appSession,setAppSession] = useState('');
  const [pendingInvite,setPendingInvite]=useState(''),[invitePreview,setInvitePreview]=useState<any>(null);
  // The first ready render precedes receiveLink. Don't mount the catalog
  // or start an account-only socket just to replace both with the match.
  const [initialInvite,setInitialInvite]=useState(()=>browserTarget?.kind==='invite');
  const openingInitialInvite=initialInvite&&browserTarget?.kind==='invite'&&p.ready&&!p.selectedMatch&&!p.error;
  const [pendingCommunity,setPendingCommunity]=useState<CommunityLink|null>(null);
  const navigation = useRef(0), acceptingInvite = useRef('');
  const knownPasswords=useRef(new Set<string>());

  const reportingContext=useRef<Record<string,unknown>>({});
  reportingContext.current={platform:Platform.OS,locale:p.locale,screen:loginRequired?'login':screen,gameId:p.selectedGameId,
    gameVersion:p.game?.version,matchId:p.selectedMatch?.id,network:p.network};
  const notificationScope = useRef(''); notificationScope.current = JSON.stringify([p.baseUrl,p.account?.id]);
  for(const saved of p.accounts)knownPasswords.current.add(saved.password);
  rememberDiagnosticSecrets(knownPasswords.current);
  useEffect(()=>recordDiagnosticPage({screen,gameId:p.selectedGameId,matchId:p.selectedMatch?.id,matchMenuOpen}),[screen,p.selectedGameId,p.selectedMatch?.id,matchMenuOpen]);
  useEffect(()=>{const frame=requestAnimationFrame(()=>content.current?.scrollTo({x:0,y:0,animated:false}));return()=>cancelAnimationFrame(frame);},[fittedBoard]);
  const t = (key: string, fallback: string) => text(p,key,fallback);
  const run = useCallback(async (task: () => Promise<unknown>) => {
    try {
      await task();
    } catch (error) {
      if(error instanceof MatchNoLongerExistsError)return;
      const message=visibleErrorMessage(error);
      // A retry clears the Portal action error before attempting admission again.
      if((error instanceof InviteAcceptConflict||error instanceof UnrecognizedInviteAcceptConflict)
        && portal.getSnapshot().error===message)return;
      if(message!==null)setNotice(message);
    }
  }, []);
  const routeBase = Platform.OS === 'web' ? window.location.origin : process.env.EXPO_PUBLIC_API_URL || 'https://buildplay.fun';
  const errorScope=reportScope(p.baseUrl||routeBase,p.account?.id);
  const {askForReports,reportPrompt}=useAutomaticPrompt(errorScope,!!p.account);
  const pageHistory=usePageHistory();
  const replaceMatchRoute = (match: Match) => {
    const path=Platform.OS==='web'?matchInvitePath(match.invite_code||''):matchPath(match.id);
    if(path)pageHistory.write(path,true,match.id);
  };
  const clearInvite = () => {
    navigation.current++;
    acceptingInvite.current='';
    setPendingInvite('');
    setInvitePreview(null);
    setPendingCommunity(null);
    setTournament(null);
    setPuzzle('');
  };
  const showScreen = (next: Screen) => {
    onCloseMatchMenu();closeMatchChat();history.stopPlayback();clearInvite();
    // A failed direct load can put the same error in the store and the
    // action notice. Leave unrelated notices alone when returning to Games.
    if(next==='games'&&screen==='games'&&p.selectedGameId&&!p.selectedGame&&!p.selectedGameLoading&&p.error){
      if(notice===p.error)setNotice('');
      p.actions.clearError();
    }
    p.actions.clearGame();setFeedbackId('');setScreen(next);
    setFriendCode('');setFriend('');setChat('');
  };
  const navigate = (next: Screen) => {showScreen(next);pageHistory.write(portalPath(next));};
  const openGame = async (id: string, code?: string, mode?: 'push'|'initial'|'restore') => {
    clearInvite();closeMatchChat();onCloseMatchMenu();
    const epoch=navigation.current;
    setScreen('games');
    if(code)pageHistory.write(gamePath(code));
    // The server already resolved this page's code. Use the same ID as the
    // catalog so its play options can render while the package downloads.
    const preview=Platform.OS==='web'&&mode==='initial'&&p.account
      ? document.getElementById('buildplay-home') : null;
    const pageGameId=preview && preview.dataset.gamePath===gamePath(id) ? preview.dataset.gameId : undefined;
    const game=await p.actions.selectGame(pageGameId||id,mode!==undefined&&!pageGameId);
    if(epoch!==navigation.current||!game)return;
    const canonical=game.game_code||code||game.id;
    if(canonical!==code)pageHistory.write(gamePath(canonical),!!code||mode==='initial'||mode==='restore');
  };
  const writeMatchRoute=(id:string,code?:string|null,replace=false)=>{
    const path=Platform.OS==='web'&&code?matchInvitePath(code):null;
    pageHistory.write(path||matchPath(id),replace,id);
  };
  const showSelectedMatch = (id:string,code?:string|null) => {
    clearInvite();setScreen('match');
    writeMatchRoute(id,code);
  };
  const openMatch = async (id: string, initialMatch?: Match, record=true) => {
    if(p.actions.isDeletedMatch(id))return;
    closeMatchChat();onCloseMatchMenu();history.stopPlayback();
    if(record){
      const match=initialMatch??(p.selectedMatch?.id===id?p.selectedMatch:p.myMatches.find(item=>item.id===id));
      const communityRoute=Platform.OS==='web'&&match?.community_match&&
        playerLink(window.location.href,routeBase)?.kind==='community';
      if(!communityRoute)showSelectedMatch(id,match?.invite_code);
      else {clearInvite();setScreen('match');}
    }else{clearInvite();setScreen('match');}
    const epoch=navigation.current;
    await p.actions.selectMatch(id,initialMatch);
    if(epoch===navigation.current && p.actions.isDeletedMatch(id)){
      const selected=portal.getSnapshot().selectedMatch;
      if(selected)replaceMatchRoute(selected);
      else {setScreen('matches');pageHistory.write(portalPath('matches'),true);}
    }
  };
  const openInvite = async (token: string, fromMatches=false,record=true) => {
    setPendingCommunity(null);
    // Keep the public bracket visible while the selected match is loading.
    if(p.account)setTournament(null);
    const path=matchInvitePath(token)||`/invite/${encodeURIComponent(token)}`;
    if(record&&!fromMatches)pageHistory.write(path);
    closeMatchChat();
    const epoch=++navigation.current;
    acceptingInvite.current='';
    setInvitePreview(null);
    if(fromMatches)setNotice('');
    // Keep the field mounted while looking up a typed code so mistakes are easy to correct.
    if(!fromMatches){setPendingInvite(token);setScreen('match');}
    try {
      const preview=await p.actions.openInvite(token,{joinSignedIn:!fromMatches});
      if(epoch!==navigation.current)return;
      if(preview)setTournament(null);
      if(fromMatches){
        await p.actions.rememberAttribution(path);
        if(epoch!==navigation.current)return;
        pageHistory.write(path);
        setScreen('match');
        setPendingInvite(token);
      }
      if(!preview?.usable||preview.joined){
        setPendingInvite('');
        if(preview)replaceMatchRoute(preview.match);
        return;
      }
      setInvitePreview(preview);
    } catch(error) {
      if(epoch!==navigation.current)return;
      setPendingInvite('');
      throw error;
    }
  };
  const [callInvite,setCallInvite]=useState<{url:string;scope:string;notificationId?:string}|null>(null);
  useEffect(prepareAlertSounds,[]);
  useEffect(()=>{
    if(!callInvite || callInvite.scope!==chatScope || call)return;
    const {url,notificationId}=callInvite;
    const message=chatReceipt(url,p.baseUrl);
    if(!message)return;
    const video=new URLSearchParams(new URL(url,p.baseUrl).hash.slice(1)).get('call')==='video';
    let stopped=false;
    const clear=()=>{setIncomingCall(null);setCallInvite(null);};
    const expires=setTimeout(clear,180_000);
    const stop=live.poll(['calls'],async()=>{
      const status=await p.actions.messengerRequest('GET',`/messenger/rooms/${message.room}/calls/${message.id}/invitation`);
      if(stopped)return;
      if(!status.ringing){clear();return;}
      setIncomingCall({room:message.room,id:message.id,video,members:status.members,caller:status.members[message.sender],owner:chatScope,url,notificationId});
    },3000);
    return ()=>{stopped=true;stop();clearTimeout(expires);};
  },[callInvite,chatScope,call]);
  useEffect(()=>{
    if(incomingCall?.owner===chatScope&&!call)return playAlertSound('ring');
  },[incomingCall?.id,chatScope,call]);
  const openChatMessage=async(raw:string)=>{
    const message=chatReceipt(raw,routeBase);
    if(!message||!p.account)return;
    const mode=new URLSearchParams(new URL(raw,routeBase).hash.slice(1)).get('call');
    if(mode==='audio'||mode==='video'){
      setCallInvite({url:raw,scope:chatScope});
    }
    await p.actions.messengerRequest('POST','/messenger/acknowledge',{state:'read',messages:[message]});
  };
  const openChatNotification=async(room:string,raw:string,mode:'push'|'initial'='push')=>{
    let epoch=++navigation.current;
    const scope=notificationScope.current;
    const current=()=>epoch===navigation.current&&scope===notificationScope.current;
    const callType=new URLSearchParams(new URL(raw,routeBase).hash.slice(1)).get('call');
    let match:Match|undefined;
    if(p.account&&callType!=='audio'&&callType!=='video'){
      try {
        const request=p.actions.messengerRequest;
        const id=await latestGroupMatchId(request,room,current);
        if(id){
          const candidate:Match=await request('GET','/matches/'+encodeURIComponent(id));
          if(ongoingGroupMatch(candidate))match=candidate;
        }
      } catch {
        // Match context is optional, including when the server predates the lookup.
      }
    }
    if(!current())return;
    if(match){
      const opening=openMatch(match.id,match,false);
      epoch=navigation.current;
      openGroupMatchChat(match.id,room);
      try {await opening;} catch { /* The chat is still available if the board fails to load. */ }
      if(!current())return;
      const {selectedMatch:selected,game}=portal.getSnapshot();
      if(selected?.id===match.id&&selected.status==='ongoing'&&game?.id===selected.game_id&&game.version===selected.game_version){
        writeMatchRoute(selected.id,selected.invite_code,mode==='initial');
      } else {
        p.actions.clearError();
        openConversation(room,mode==='initial');
      }
    } else openConversation(room,mode==='initial');
    await openChatMessage(raw);
  };
  const completingLink=useRef<string|null>(null);
  const receiveLink = async (raw: string | null, attributed=false, mode:'push'|'initial'|'restore'='push'):Promise<void> => {
    if(!raw)return;
    onCloseMatchMenu();
    const target=playerLink(raw,routeBase);
    if(target?.kind==='public'){
      if(Platform.OS!=='web'){
        setInbox(current=>current===null?null:false);
        setPublicPage(target);
      }
      return;
    }
    if((Platform.OS!=='web'||mode==='restore')&&target&&target.kind!=='app-login'){
      setPublicPage(null);
      setAccount(current=>current===null?null:false);
      setInbox(current=>current===null?null:false);
      closeMatchChat();
    }
    const homeUrl=new URL(raw,routeBase);
    const fragment=new URLSearchParams(homeUrl.hash.slice(1));
    const emailToken=fragment.get('link-email'),provider=fragment.get('link-oauth');
    const ticket=provider ? fragment.get('ticket') : null;
    const proof=ticket||emailToken;
    if(homeUrl.pathname==='/portal'&&proof&&homeUrl.origin===new URL(routeBase).origin){
      if(completingLink.current===proof)return;
      completingLink.current=proof;
      try {
        setAccount(true);
        if(Platform.OS==='web'&&window.location.href===homeUrl.href)pageHistory.write('/portal',true);
        if(provider&&ticket)await p.actions.completeOAuthLink(provider,ticket);
        else if(emailToken)await p.actions.completeEmailLink(emailToken);
      } finally {
        if(completingLink.current===proof)completingLink.current=null;
        const path=takeTournamentLoginReturn(routeBase);
        if(path)await receiveLink(path);
      }
      return;
    }
    if(homeUrl.hostname==='expo-sharing'||(Platform.OS==='web'&&homeUrl.pathname==='/portal'&&homeUrl.searchParams.has('incoming'))){
      const draft=await readIncomingShare();
      if(draft?.items.length){
        setShared(draft);setShareSession(n=>n+1);setChat('');setFriend('');setFriendCode('');
        navigate('chats');setAccount(null);setInbox(null);
      }
      return;
    }
    if (Platform.OS === 'web' && target?.kind === 'app-login') { setAppSession(target.id); return; }
    const epoch=++navigation.current;
    if(!attributed&&mode!=='restore'){
      const attribution=p.actions.rememberAttribution(raw);
      const plainNativeScreen=Platform.OS!=='web'&&target?.kind==='screen'&&
        !homeUrl.searchParams.has('campaign')&&!fragment.has('campaign')&&!homeUrl.searchParams.has('next');
      // A plain screen link has no attribution to save. Let legacy cleanup
      // finish independently so a foreground resume can show the destination.
      if(plainNativeScreen)void attribution.catch(()=>{});
      else await attribution;
    }
    if(epoch!==navigation.current||!target)return;

    const {kind,id}=target;
    if(kind==='app-login')return;
    if(kind==='tournament'&&Platform.OS!=='web'&&target.tier!=='regular'&&!target.edition)return;
    if((kind==='match'||kind==='rematch')&&p.actions.isDeletedMatch(id)){
      if(mode==='restore'){
        const selected=portal.getSnapshot().selectedMatch;
        if(selected)replaceMatchRoute(selected);
        else pageHistory.write(portalPath('matches'),true);
      }
      return;
    }
    if(kind==='chat'&&mode!=='restore'&&chatReceipt(raw,routeBase)){
      setPublicPage(null);
      setAccount(current=>current===null?null:false);
      setInbox(current=>current===null?null:false);
      await openChatNotification(id,raw,mode);
      return;
    }
    const encoded=encodeURIComponent(id);
    const path=kind==='puzzle'?id:kind==='community'?communityMatchPath(id,target.playerCount)
      :kind==='tournament'?tournamentPath(id,target.edition,target.tier,target.facebookGroup)
      :kind==='invite'?matchInvitePath(id)||'/invite/'+encoded
      :kind==='user'?'/user/'+encoded
      :kind==='screen'?portalPath(id)
      :kind==='rematch'?matchPath(id):portalPath(kind+'='+encoded);
    if(kind!=='game'&&(mode==='push'||mode==='initial'&&Platform.OS!=='web'))pageHistory.write(path,mode==='initial');

    if(kind==='puzzle'){
      showScreen('games');
      setPuzzle(id);
    }else if(kind==='community'){
      clearInvite();
      p.actions.clearGame();
      setScreen('match');
      setPendingCommunity(target);
    }else if(kind==='tournament'){
      showScreen('games');
      setTournament(target);
      if(Platform.OS==='web'&&mode==='initial'&&homeUrl.hash==='#signin=google'){
        // Consume the browser handoff before Google records its return URL.
        pageHistory.write(path,true);
        // Promotions already require verified login. Don't leave a separate
        // account dialog open when that requirement clears.
        if(!p.account&&!target.facebookGroup)setAccount(true);
      }
    }else if(kind==='invite')await openInvite(id,false,false);
    else if(kind==='match'||kind==='rematch')await openMatch(id,undefined,false);
    else if(kind==='game')await openGame(id,undefined,mode);
    else {
      showScreen(kind==='screen'?id:kind==='feedback'||kind==='approvals'?kind:'chats');
      if(kind==='feedback'||kind==='approvals')setFeedbackId(id);
      if(kind==='user')setFriendCode(id);
      if(kind==='friend')setFriend(id);
      if(kind==='screen'&&id==='chats')setShareSession(n=>n+1);
      if(kind==='chat'){
        setChat(id);setShareSession(n=>n+1);
      }
    }
  };
  const receiveLatestLink=useRef(receiveLink);
  receiveLatestLink.current=receiveLink;

  const openPlayerUrl=async(url:string)=>{
    if(inAppDestination(url,routeBase))await receiveLink(url);
    else if(!playerLink(url,routeBase))await Linking.openURL(url);
  };

  const openFeedback=(id:string)=>{
    showScreen(id?'feedback':'build');setFeedbackId(id);
    pageHistory.write(portalPath(id?'feedback='+encodeURIComponent(id):'build'));
  };
  const openApproval=(id:string)=>{
    showScreen('approvals');setFeedbackId(id);
    pageHistory.write(portalPath(id?'approvals='+encodeURIComponent(id):'approvals'));
  };
  const openConversation=(id:string,replace=false)=>{
    showScreen('chats');setChat(id);setShareSession(n=>n+1);
    pageHistory.write(portalPath('chat='+encodeURIComponent(id)),replace);
  };
  const openNotificationUrl = async (raw: string) => {
    const scope = notificationScope.current, guard = () => {if (scope !== notificationScope.current) throw new AccountScopeChangedError();};
    const target = notificationTarget(raw, p.baseUrl); if (!target) throw new Error(copyText('This notification link is unavailable.'));
    if(target.kind==='feedback')openFeedback(target.id);
    else if (target.kind === 'invite') {await openInvite(target.id); guard();}
    else if(target.kind==='friend'){showScreen('chats');setFriend(target.id);pageHistory.write(portalPath('friend='+encodeURIComponent(target.id)));}
    else if(target.kind==='chat'){await openChatNotification(target.id,raw);guard();}
    else if (target.kind==='match'||target.kind==='rematch') await openMatch(target.id);
    else {
      const url = new URL(raw, p.baseUrl);
      await receiveLink(url.pathname + url.search + url.hash, true);
      guard();
    }
  };
  const notificationDelivery = useNotificationDelivery(p, async (raw,id)=>{
    const scope=notificationScope.current;
    await openNotificationUrl(raw);
    if(scope!==notificationScope.current)return;
    setInbox(false);
    setNotificationBanner(current=>id&&current?.id===id?null:current);
  }, setNotice, localOnly);
  const destinationVisible=!publicPage&&!account&&!inbox&&!matchMenuOpen&&!call&&!incomingCall&&!p.notificationPromptReady;
  const visibleMatch=p.selectedMatch;
  const matchDestinationId=destinationVisible&&!matchChatFullscreen&&p.replayIndex===null&&visibleMatch&&
    !visibleMatch.localMode&&(visibleMatch.tournament_id||visibleMatch.status==='waiting_for_players'||p.game?.id===visibleMatch.game_id&&p.game.version===visibleMatch.game_version)
    ?visibleMatch.id:null;
  const matchInviteCode=visibleMatch?.invite_code;
  const visitedMatchNotification=useCallback((item:InAppNotification)=>
    Boolean(matchDestinationId&&notificationIsForMatch(item,matchDestinationId,matchInviteCode,p.baseUrl)),
  [matchDestinationId,matchInviteCode,p.baseUrl]);
  const bracketDestinationId=destinationVisible&&!visibleMatch?tournamentId:undefined;
  const notificationAtDestination=useCallback((item:InAppNotification)=>{
    if(visitedMatchNotification(item))return true;
    if(readableChatRoom&&notificationIsForChat(item,readableChatRoom,p.baseUrl))return true;
    if(!bracketDestinationId||!(item.tournament_starts_at||item.match_id)||item.event==='announcement')return false;
    const target=notificationTarget(item.url,p.baseUrl);
    return target?.kind==='tournament'&&target.edition===bracketDestinationId;
  },[visitedMatchNotification,readableChatRoom,bracketDestinationId,p.baseUrl]);
  useReadNotifications(p,matchDestinationId?visitedMatchNotification:null);
  const openNotification = async (item: InAppNotification) => {
    const scope=notificationScope.current;
    await openNotificationUrl(item.url);
    if(scope!==notificationScope.current)return;
    setNotificationBanner(current=>current?.id===item.id?null:current);
    await p.actions.readNotification(item.id,inbox?'inline':'global');
    if(scope===notificationScope.current)setInbox(false);
  };
  useEffect(() => {
    setInbox(false); setNotificationBanner(null);setCallInvite(null);
    observedNotifications.current = new NotificationHistory();
  }, [p.baseUrl,p.account?.id]);
  useLiveUpdates(p, localOnly||openingInitialInvite);
  const personalTournaments=usePersonalTournaments(p,requestedScreen==='matches'&&!tournament&&!p.selectedMatch,localOnly);
  useEffect(() => {
    if (!p.ready || !p.account || localOnly) return;
    return live.poll(['notifications'], async () => {
      if (foreground()) await p.actions.refreshNotifications();
    }, inbox ? 2000 : 8000, 0, 250);
  }, [p.ready,p.baseUrl,p.account?.id,p.accountGeneration,inbox,localOnly,p.actions]);
  useEffect(() => {
    if (!p.ready || !p.account || !p.network || localOnly) return;
    return live.poll(['notifications','matches','chat','calls','build','approvals'], async () => {
      if (foreground()) await p.actions.refreshAttentionCounts();
    }, 15000, 0, 400);
  }, [matchMenuOpen,p.ready,p.network,p.baseUrl,p.account?.id,p.accountGeneration,localOnly,p.actions]);
  useEffect(() => {
    // The offline downloader still handles ordinary background sync. While
    // looking at Matches also follow the account's incremental change feed.
    if (screen !== 'matches' || p.selectedMatch || !p.account || !p.matchIndexReady || !p.liveUpdates || localOnly) return;
    return live.poll(['matches'], async () => {
      if (foreground()) await p.actions.refreshMatchList();
    }, Infinity, 500);
  }, [screen,p.selectedMatch?.id,p.matchIndexReady,p.account?.id,p.accountGeneration,p.liveUpdates,p.actions,localOnly]);
  useEffect(() => {
    const {initial,fresh} = observedNotifications.current.observe(p.notifications,p.notificationsReady);
    const isCall=(item:InAppNotification)=>item.event==='audio'||item.event==='video';
    const ringing=fresh.find(item=>isCall(item)&&Date.now()-Date.parse(item.created_at)<180_000);
    if(ringing&&!call&&!incomingCall)setCallInvite({url:ringing.url,scope:chatScope,notificationId:ringing.id});
    const update=fresh.find(item=>!isCall(item) && item.event !== 'feedback' && !notificationAtDestination(item));
    if (!initial && update) setNotificationBanner(update);
    else setNotificationBanner(current=>current&&!notificationAtDestination(current)&&p.notifications.some(item=>item.id===current.id)?current:null);
  }, [p.notifications,p.notificationsReady,notificationAtDestination]);
  useEffect(() => {
    if (p.selectedMatch || publicPage || matchMenuOpen || account || inbox || !p.notificationPrompt || p.notificationPromptReady || !notificationDelivery.status) return;
    let active = true;
    void (async () => {
      const status = await notificationDelivery.checkStatus();
      if (!active || !status) return;
      if (status.permission === 'unavailable' || (!p.creationReminder && status.permission === 'denied')) {
        p.actions.dismissNotificationPrompt();
      } else await p.actions.claimNotificationPrompt(status.subscribed);
    })().catch(() => {if (active) p.actions.dismissNotificationPrompt();});
    return () => {active = false;};
  }, [p.selectedMatch?.id,publicPage,matchMenuOpen,account,inbox,p.account?.id,p.baseUrl,p.notificationPrompt,p.creationReminder,p.notificationPromptReady,p.profile?.notifications_enabled,notificationDelivery.status,notificationDelivery.checkStatus]);

  const [openingLink,setOpeningLink]=useState(false);
  const [launchLink,setLaunchLink]=useState<{url:string;attributed:boolean;initial?:boolean}|null>(null);
  useEffect(() => {void run(async () => {
    if(Platform.OS!=='web'){
      const {url,matchId,bootstrap}=await nativeLaunch();
      if(matchId){pageHistory.write(matchPath(matchId),true);setScreen('match');setOpeningLink(true);}
      else if(url)setLaunchLink(current=>current??{url,attributed:true,initial:true});
      try {
        await bootstrap;
        const restored=portal.getSnapshot().selectedMatch;
        if(matchId&&p.actions.isDeletedMatch(matchId)){
          setScreen('matches');pageHistory.write(portalPath('matches'),true);
        }
        // A resumed board has no prior in-memory history after process
        // death. Back should return to its saved match card, and Forward
        // should reopen it. Explicit launch links keep their own entry.
        if(!url&&restored){
          pageHistory.write(portalPath('matches'),true);
          pageHistory.write(matchPath(restored.id));
        }
      } finally {if(matchId)setOpeningLink(false);}
    }else{
      const url=window.location.href;
      setLaunchLink({url,attributed:!p.ready,initial:true});
      await p.actions.bootstrap(undefined,localOnly,url);
    }
  });}, []);
  useEffect(()=>{
    if(!launchLink)return;
    if(!p.ready&&playerLink(launchLink.url,routeBase)?.kind!=='public')return;
    setLaunchLink(null);
    void run(()=>receiveLink(launchLink.url,launchLink.attributed,launchLink.initial?'initial':'push'))
      .finally(()=>setInitialInvite(false));
  },[p.ready,launchLink]);
  useEffect(() => {
    const subscription = Linking.addEventListener('url', ({url}) => {
      if (Platform.OS === 'web') void run(()=>receiveLatestLink.current(url));
      else setLaunchLink({url,attributed:false});
    });
    const resume = AppState.addEventListener('change', state => {
      if(state==='active'){
        if(Platform.OS==='web')void p.actions.refreshLocalMatchFromStorage().catch(()=>{});
        void p.actions.refreshAttentionCounts().catch(()=>{});
        void run(()=>p.actions.refresh());
      }
      if(state==='background')void p.actions.flushDeviceTurns().catch(()=>{});
    });
    const pop = () => {
      const location=pageHistory.readBrowserLocation();
      if(location)void run(()=>receiveLatestLink.current(location.url,false,location.managed?'restore':'initial'));
    };
    const savedInAnotherTab=(event:StorageEvent)=>{void p.actions.refreshLocalMatchFromStorage(event.key).catch(()=>{});};
    if (Platform.OS === 'web') {
      window.addEventListener('popstate',pop);
      window.addEventListener('hashchange',pop);
      window.addEventListener('storage',savedInAnotherTab);
    }
    return () => {
      subscription.remove(); resume.remove();
      if (Platform.OS === 'web') {
        window.removeEventListener('popstate',pop);
        window.removeEventListener('hashchange',pop);
        window.removeEventListener('storage',savedInAnotherTab);
      }
    };
  }, []);
  useEffect(()=>{
    if(!p.ready||!p.account||!pendingInvite||!invitePreview)return;
    const key=JSON.stringify([p.baseUrl,p.account.id,pendingInvite]);
    if(acceptingInvite.current===key)return;
    acceptingInvite.current=key;
    const epoch=navigation.current;
    void run(async()=>{
      try {
        const match=await p.actions.acceptInvite(pendingInvite);
        if(epoch!==navigation.current||acceptingInvite.current!==key||!match)return;
        setScreen('match');replaceMatchRoute(match);
      } finally {
        if(epoch===navigation.current&&acceptingInvite.current===key){
          acceptingInvite.current='';setPendingInvite('');setInvitePreview(null);
        }
      }
    });
  },[p.ready,p.baseUrl,p.account?.id,pendingInvite,invitePreview]);
  useEffect(()=>{
    if(!p.ready||!p.account||!pendingCommunity)return;
    const epoch=navigation.current;
    const accountId=p.account.id;
    void run(async()=>{
      try {
        const match=await p.actions.joinCommunityLink(pendingCommunity.id,pendingCommunity.playerCount);
        if(epoch===navigation.current&&portal.getSnapshot().account?.id===accountId){
          await openMatch(match.id,match,false);
        }
      }finally{
        if(epoch===navigation.current&&portal.getSnapshot().account?.id===accountId){
          setPendingCommunity(null);
        }
      }
    });
  },[p.ready,p.baseUrl,p.account?.id,pendingCommunity]);
  const previousInviteRoute=useRef<{id:string;code?:string|null}|null>(null);
  useEffect(()=>{
    const match=p.selectedMatch;
    if(Platform.OS!=='web'||!p.ready||!match||matchChatRoom)return;
    const link=playerLink(window.location.href,routeBase);
    const previous=previousInviteRoute.current;
    previousInviteRoute.current={id:match.id,code:match.invite_code};
    if(link?.kind==='match'&&link.id===match.id
      || link?.kind==='invite'&&previous?.id===match.id&&link.id===previous.code
      || !link&&['/','/portal','/static/portal.html'].includes(window.location.pathname)&&!window.location.search)
      replaceMatchRoute(match);
  },[p.ready,p.selectedMatch?.id,p.selectedMatch?.match_kind,p.selectedMatch?.cloud_pending,p.selectedMatch?.invite_code,p.selectedMatch?.random_opponent,matchChatRoom]);
  useEffect(()=>{
    if(!p.ready)return;
    const match = p.selectedMatch;
    const interval = !match || match.localMode ? 5000 : match.status === 'ongoing' ? 400 : 2000;
    return live.poll(match && !match.localMode ? ['board'] : [], async () => {
      if (!foreground()) return;
      if (match) await p.actions.refreshMatch();
      else await p.actions.refresh();
    }, interval, match?.localMode ? interval : 1000);
  },[p.ready,p.selectedMatch?.id,p.selectedMatch?.status,p.selectedMatch?.localMode,p.account?.id,p.accountGeneration,p.actions]);
  const hasRetryableSaves = p.pending > p.blockedSaves;
  useEffect(() => {
    if (!p.ready || localOnly || !p.account || !hasRetryableSaves) return;
    // Board and live-update polling can refresh remote data without ever
    // touching the outbox. Keep retrying while the app is in the foreground.
    const timer = setInterval(() => {
      if (foreground()) void p.actions.syncPendingSaves();
    }, 10_000);
    return () => clearInterval(timer);
  }, [p.ready, localOnly, p.account?.id, p.accountGeneration, hasRetryableSaves, p.actions]);
  const restorePage=(path:string)=>void run(()=>receiveLink(path,false,'restore'));
  const goBack=()=>pageHistory.step(-1,restorePage);
  const goForward=pageHistory.canGoForward?()=>pageHistory.step(1,restorePage):undefined;
  const pageNavigation={onBack:goBack,canGoBack:pageHistory.canGoBack,onForward:goForward};
  useEffect(()=>{
    if(Platform.OS!=='android')return;
    const listener=BackHandler.addEventListener('hardwareBackPress',()=>{
      if(account){setAccount(false);return true;}
      if(matchMenuOpen){onCloseMatchMenu();return true;}
      if(matchChatFullscreen){toggleMatchChatFullscreen();return true;}
      if(matchChatOpen){closeMatchChat();return true;}
      return goBack();
    });return()=>listener.remove();
  });
  useEffect(()=>{
    if(localOnly){
      configureReporter(()=>{});
      if(Platform.OS==='web')(window as any).SiteBugReporter?.claimPortal?.();
      return;
    }
    const base=p.baseUrl||routeBase;
    let active=true;
    const reports=portalBugReports(base,p.account,p.locale);
    configureReporter(createReporter(base,()=>knownPasswords.current,fetch,{
      submit:(body,telemetry)=>reports.submit(body,{ask:askForReports,current:()=>active,telemetry}),
      context:()=>reportingContext.current,
    }));
    if(Platform.OS==='web'){
      (window as any).SiteBugReporter?.claimPortal?.(reportHttpError);
      document.documentElement.lang=p.locale;document.documentElement.dir=getDirection();
      const rejection=(event:PromiseRejectionEvent)=>reportClientIssue('unhandled_rejection',event.reason);
      window.addEventListener('error',reportBrowserError);window.addEventListener('unhandledrejection',rejection);
      return()=>{active=false;window.removeEventListener('error',reportBrowserError);window.removeEventListener('unhandledrejection',rejection);};
    }
    const errors=(globalThis as any).ErrorUtils,previous=errors?.getGlobalHandler?.();
    if(previous)errors.setGlobalHandler((error:Error,fatal:boolean)=>{reportClientIssue('script_error',error);previous(error,fatal);});
    return()=>{active=false;if(previous)errors.setGlobalHandler(previous);};
  },[p.baseUrl,p.locale,p.account?.id,p.account?.password,askForReports]);
  useEffect(()=>{if(p.storageError)reportClientIssue('storage_error',p.storageError);},[p.storageError]);

  // A saved account can be known before its games and locale are restored.
  // Avoid mounting a toolbar and empty page just to tear them down again.
  const restoring=Platform.OS!=='web'&&!p.ready;
  const destinations=useDestinations(!restoring&&!loginRequired);
  const gameVisible = p.selectedMatch !== null;
  const fullChats=p.ready&&screen==='chats'&&!gameVisible;
  const headerHeight=threadHeader?CHAT_BAR_HEIGHT:matchDockSize(width,insets,boardVisible||!!dock).height+4;
  const MatchStage=gameVisible?destinations?.MatchStage:null;
  const showDetails = !boardVisible;
  const gameDetails = !gameVisible && screen === 'games' && Boolean(p.selectedGameId);
  // New destinations start at the top; updates within a match keep its position.
  const pageName=account?'account':inbox?'notifications':matchChatFullscreen?'chats':gameVisible?'match':gameDetails?'game':screen;
  const pageId=pageName==='match'?p.selectedMatch?.id:pageName==='game'?p.selectedGameId:undefined;
  useEffect(()=>{
    if(!p.ready||!p.analyticsAvailable||!p.account||localOnly||loginRequired||openingInitialInvite)return;
    // Send only the page type. Ignore transient screens during navigation.
    const timer=setTimeout(()=>{
      if(AppState.currentState==='active'&&(Platform.OS!=='web'||!document.hidden))
        void p.actions.analyticsRequest('POST','/page/'+pageName).catch(()=>{});
    },250);
    return ()=>clearTimeout(timer);
  },[p.ready,p.analyticsAvailable,chatScope,localOnly,loginRequired,pageName,pageId,openingInitialInvite]);
  const contentKey = gameVisible ? `match:${p.selectedMatch!.id}` : puzzle ? puzzle : tournament
    ? tournamentPath(tournament.id,tournament.edition,tournament.tier)
    : screen === 'games' && p.selectedGameId ? `game:${p.selectedGameId}` : screen;
  // Signing out replaces the scroll surface even if both accounts land
  // on Games. An observer rooted in the old surface never reveals new rows.
  const catalogViewport = useMemo(() => new CatalogViewport(
    () => (content.current?.getScrollableNode() ?? null) as unknown as Element | null,
  ), [contentKey,loginRequired,p.account?.id]);
  const showHeaderDialog=(destination:typeof menuDestination)=>{
    if(destination==='account')setAccount(true);
    else if(destination==='inbox'){
      if(Platform.OS==='ios')setInboxPresented(true);
      setInbox(true);
    }
    else if(destination==='report')openBugReport();
  };
  useEffect(()=>{
    if(Platform.OS!=='ios'&&!matchMenuOpen&&menuDestination==='report'){
      setMenuDestination(null);
      openBugReport();
    }
  },[matchMenuOpen,menuDestination]);
  const openHeaderDialog=(destination:NonNullable<typeof menuDestination>)=>{
    // iOS presents sibling modals after the current modal finishes dismissing.
    // A report captures the chat once the drawer has closed.
    if(matchMenuOpen&&(Platform.OS==='ios'||destination==='report')){setMenuDestination(destination);onCloseMatchMenu();return;}
    onCloseMatchMenu();showHeaderDialog(destination);
  };
  const menuDismissed=()=>{const destination=menuDestination;setMenuDestination(null);showHeaderDialog(destination);};
  React.useImperativeHandle(headerNavigation,()=>({agent:()=>setAgent({scope:chatScope,discovery:false}),feedback:id=>{setAgent(null);openFeedback(id);},games:()=>navigate('games'),account:()=>openHeaderDialog('account'),notifications:()=>openHeaderDialog('inbox'),store:()=>navigate('store')}));
  const chatBanner=notificationBanner&&chatReceipt(notificationBanner.url,p.baseUrl);
  useEffect(()=>{
    if(chatBanner&&!incomingCall&&!call)return playAlertSound('message');
  },[notificationBanner?.id]);
  const recordChatRoom=useCallback((id:string)=>{
    navigation.current++;
    setActiveRoom(id);
    pageHistory.write(portalPath(id?'chat='+encodeURIComponent(id):'chats'));
  },[pageHistory.write]);
  const PublicPageDialog=publicPage?(require('./ui/PublicPageDialog') as typeof import('./ui/PublicPageDialog')).PublicPageDialog:null;
  const reader=publicPage&&PublicPageDialog?<PublicPageDialog page={publicPage} key={publicPage.id+publicPage.lang}
    onClose={()=>setPublicPage(null)} onNavigate={url=>void run(()=>openPlayerUrl(url))}
    onAccount={()=>{setPublicPage(null);setAccount(true);}}/>:null;
  const accountVisible=loginRequired?p.ready:!!account||!!p.pendingLink;
  const AccountDialog=(accountVisible||account!==null)?(require('./ui/AccountDialog') as typeof import('./ui/AccountDialog')).AccountDialog:null;
  const context:AppContext={p,setReadableChatRoom,openPuzzle:path=>void receiveLink(new URL(path,routeBase).href),
    openTournament:(code,tier,edition)=>void receiveLink(new URL(tournamentPath(code,edition,tier),routeBase).href),
    openAgent:p.personalAgent&&p.account&&!p.selectedMatch?.tournament_id?room=>setAgent({scope:chatScope,discovery:false,room}):undefined,openPlayerUrl,notificationDelivery,notify:setNotice,notifyStatus,run,openAccount:()=>openHeaderDialog('account'),navigate,openGame,openMatch,showSelectedMatch,scrollContentTo:y=>content.current?.scrollTo({x:0,y:Math.max(0,y),animated:false})};
  const loginDialogs=<>
      {AccountDialog&&<AccountDialog visible={accountVisible} required={loginRequired} verifiedOnly={promotion&&loginRequired}
        onClose={()=>setAccount(false)} loginError={loginRequired?notice||p.storageError||p.error:undefined}>{accountVisible&&reader}</AccountDialog>}
      {!accountVisible&&reader}
      {p.ready&&reportPrompt}
  </>;
  // Keep the same link, session and error handlers throughout launch.
  // Once the player has entered the app, retain the normal modal hierarchy
  // across logout so iOS doesn't have to present a second account dialog.
  const entered=useRef(false);
  useEffect(()=>{if(p.ready&&!loginRequired)entered.current=true;},[p.ready,loginRequired]);
  if(Platform.OS!=='web'&&(restoring||loginRequired)&&!entered.current){
    return <Context.Provider value={context}>
      <View style={{flex:1,backgroundColor:colors.background,direction:getDirection()}}>
        {!p.ready&&<View style={s.loading}><ActivityIndicator size="large" color={colors.accent}/><Copy muted>{copyText("Loading BuildPlay…")}</Copy></View>}
        {loginDialogs}
      </View>
    </Context.Provider>;
  }
  const navigationProps={
    onCalls:()=>navigate('calls'),onGames:()=>navigate('games'),onMatches:()=>navigate('matches'),onDailySeed:()=>navigate('daily-seed'),onStreak:()=>navigate('streak'),onLeaderboard:()=>navigate('leaderboard'),onRecord:()=>navigate('record'),onBuild:()=>navigate('build'),onChats:()=>{if(fullChats)setShareSession(n=>n+1);navigate('chats');},
  };
  const drawerSelection=gameVisible||screen==='local'?'matches':screen;
  const drawerItems=<PortalDrawerItems client={p.actions} menu={p.presentation?.menu} baseUrl={p.baseUrl} account={p.account} unread={p.unreadNotifications} ready={p.ready}
        {...navigationProps} attention={p.attentionCounts} selected={drawerSelection}
        onAccount={()=>openHeaderDialog('account')} onNotifications={()=>openHeaderDialog('inbox')} onStore={()=>navigate('store')}/>;
  // Only trusted accounts receive the approvals count, including when it is zero.
  const trustedItems=p.account&&p.attentionCounts?.approvals!==undefined
    ? <TrustedDrawerItems selected={drawerSelection} approvals={p.attentionCounts.approvals}
        onApprovals={()=>openApproval('')} onAnalytics={()=>navigate('analytics')}/> : null;
  // Keep the dismissible in-app alert alongside the red unread-count icon.
  // Do not remove this alert without explicit approval from Yoav Zibin, including in response to pending bug reports.
  const bannerBelowBoard=boardVisible&&!!notificationBanner;
  const banner=notificationBanner&&!notificationAtDestination(notificationBanner)&&!inbox&&!account&&!matchMenuOpen&&!incomingCall&&!call&&
    <View pointerEvents="box-none" style={bannerBelowBoard
      ? {marginHorizontal:12,marginVertical:4,alignItems:'center'}
      : {position:'absolute',top:headerHeight+insets.top+tournamentBannerHeight+8,left:12,right:12,zIndex:10,alignItems:'flex-end'}}>
      <View testID="foreground-notification" accessibilityLiveRegion="polite" style={{width:'100%',maxWidth:380,backgroundColor:colors.raised,borderRadius:18,padding:10,gap:6,
        borderWidth:1,borderColor:colors.accent,boxShadow:'0 8px 24px rgba(0,0,0,0.45)',elevation:10}}>
        <Row><Copy small style={{flex:1,fontWeight:'700'}}>{copyText(chatBanner?'New chat message':'Notifications')}</Copy>
          <Button compact secondary label={copyText('Dismiss')} onPress={()=>setNotificationBanner(null)}>×</Button></Row>
        <NotificationBannerItem item={notificationBanner} onOpen={openNotification} tournaments={personalTournaments.active}/>
      </View>
    </View>;
  const canRetrySaves = p.network && !!p.account && hasRetryableSaves;
  const saveStatus = p.localMatches.some(match => match.saving_on_device) ? copyText('Saving on this device…') :
    p.pending > 0 && p.pending === p.blockedSaves ? copyText('Saved on this device. Review the saves that could not sync.') :
    p.syncingSaves && canRetrySaves ? copyText('Syncing saved items…') :
    p.saveSyncIssue === 'storage' ? copyText('Device storage is blocking sync. Your saved items are still on this device.') :
    p.saveSyncIssue === 'retry' ? copyText('Saved on this device. BuildPlay will retry syncing automatically.') :
    p.network ? copyText('Saved locally · waiting to sync') :
    p.pending ? copyText('Your progress is saved locally and will sync to the cloud when connected.') :
    copyText('Downloaded single-player games keep working offline; progress syncs when you reconnect.');
  const extras=<>
    <AccountDeletionBanner/>
    {(!p.network || p.pending > 0) && <>
      <Notice role="status">{p.network ? t('ui.offline.online','Online') : t('ui.offline.offline','Offline')} · {copyText('pending saves')}: {p.pending}. {saveStatus}
        {p.blockedSaves > 0 && p.blockedSaves < p.pending && (' ' + copyText('Some saves need review.'))}
      </Notice>
      {(p.blockedSaves > 0 || canRetrySaves) && <Row>
        {canRetrySaves && <Button secondary compact busy={p.syncingSaves} onPress={() => p.actions.syncPendingSaves(true)}>{copyText('Retry sync')}</Button>}
        {p.blockedSaves > 0 && <Button secondary compact onPress={() => {
          onCloseMatchMenu();
          setSaveReviewScope(saveReviewAccount);
        }}>{copyText('Review saves')}</Button>}
      </Row>}
    </>}
  </>;
  const Chats=(matchChatOpen||screen==='chats')?destinations?.Chats:null;
  const enterCall=(next:Call)=>{
    closeMatchChat();
    recordDiagnosticEvent('call_open',{video:next.video});
    setIncomingCall(null);setCallInvite(null);
    setCallControlsHeight(0);
    setCall({...next,owner:chatScope,participants:0});
  };
  const finishCall=(invitationEnded?:boolean)=>{
    if(invitationEnded&&call?.owner===chatScope){
      const key=call.room+'/'+call.id;
      setEndedCalls(previous=>{
        const ids=previous?.scope===chatScope?Array.from(previous.ids):[];
        return {scope:chatScope,ids:new Set([...ids,key].slice(-64))};
      });
    }
    setCall(null);
  };
  const respondToCall=async(accept:boolean)=>{
    if(!incomingCall)return;
    const next=incomingCall;
    setIncomingCall(null);setCallInvite(null);
    if(accept){setAccount(false);setInbox(false);onCloseMatchMenu();enterCall(next);}
    await run(async()=>{
      if(!accept)await p.actions.messengerRequest('POST',`/messenger/rooms/${next.room}/calls/${next.id}/decline`);
      if(notificationScope.current!==next.owner)return;
      const receipt=chatReceipt(next.url,p.baseUrl);
      if(receipt)await p.actions.messengerRequest('POST','/messenger/acknowledge',{state:'read',messages:[receipt]});
      if(next.notificationId&&notificationScope.current===next.owner)await p.actions.readNotification(next.notificationId);
    });
  };
  const updateChatDraft=(roomId:string,change:React.SetStateAction<string>)=>{
    setChatDrafts(previous=>{
      if(notificationScope.current!==chatScope)return previous;
      const rooms=previous?.scope===chatScope?previous.rooms:{};
      const next=changeChatDraft(rooms,roomId,change);
      if(next===rooms)return previous;
      return {scope:chatScope,rooms:next};
    });
  };
  const drafts=chatDrafts?.scope===chatScope?chatDrafts.rooms:undefined;
  const chatView=screen==='chats'&&Chats&&<Chats key={shareSession} roomDrafts={drafts} updateDraft={updateChatDraft} fill={fullChats} onRoomChange={recordChatRoom} onPageBack={goBack} menu={fullChats&&width<CHAT_SPLIT_WIDTH?{onVisibilityChange:onThreadHeader,open:onOpenMatchMenu,onForward:goForward,expanded:matchMenuOpen,count:menuBadgeCount(p)}:undefined} shared={shared?.items} removeShared={removeShared} revealSharedDraft={revealSharedDraft} readable={destinationVisible} pickGame={pickGame} initialRoom={chat} friend={friend} friendCode={friendCode} openInvite={openInvite} onCall={enterCall} endedCalls={endedCalls?.scope===chatScope?endedCalls.ids:undefined}/>;
  const boardMatch=p.selectedMatch;
  const activePlayers=boardMatch?.players.filter(player=>player.kind==='human'&&player.active!==false&&player.user_id)??[];
  const ownsSeat=activePlayers.some(player=>player.user_id===p.account?.id||player.user_id===p.account?.canonical_user_id);
  const matchMembers=p.account&&(ownsSeat||boardMatch?.tournament_id)&&boardMatch&&!isSinglePlayerMatch(boardMatch)
    ? [...new Set(activePlayers.map(player=>player.user_id!))].sort() : [];
  // iOS can present the match chat once the notification inbox has dismissed.
  const matchChat=matchChatOpen&&Chats&&(!matchChatRoom||!inbox&&!inboxPresented) ? (actions:React.ReactNode,compact:boolean)=><Chats key={JSON.stringify(matchChatRoom??matchMembers)} fill roomDrafts={drafts} updateDraft={updateChatDraft}
    matchNavigation={{close:closeMatchChat,actions,room:matchChatRoom,compact,fullscreen:matchChatFullscreen,toggleFullscreen:toggleMatchChatFullscreen}} readable={destinationVisible} initialRoom={matchChatRoom??''} friend="" friendCode=""
    matchReactionId={!matchChatRoom&&boardMatch?.status==='ongoing'?boardMatch.id:undefined}
    initialMembers={!matchChatRoom&&matchMembers.length>=2&&matchMembers.length<=8?JSON.stringify(matchMembers):undefined}
    openInvite={async code=>{closeMatchChat();await openInvite(code);}} onCall={enterCall}
    endedCalls={endedCalls?.scope===chatScope?endedCalls.ids:undefined}/> : undefined;
  const Calls=screen==='calls'?destinations?.Calls:null;
  const Store=screen==='store'?destinations?.Store:null;
  const Build=screen==='build'||screen==='feedback'?destinations?.Build:null;
  const Analytics=screen==='analytics'&&p.account?destinations?.Analytics:null;
  const Approvals=screen==='approvals'?destinations?.Approvals:null;
  const Leaderboard=screen==='leaderboard'?destinations?.Leaderboard:null;
  const Record=screen==='record'?destinations?.Record:null;
  const CallOverlay=call?destinations?.CallOverlay:null;
  const matchWarning=requestedScreen==='match'?p.missingMatchWarning?.message:undefined;
  const loadingInvite=openingInitialInvite||!!pendingInvite&&requestedScreen==='match'&&!p.selectedMatch&&!p.error&&!matchWarning;
  const loadingMatchLink=(openingLink||p.matchLinkLoading||!!pendingCommunity)&&requestedScreen==='match'&&!p.selectedMatch&&!p.error&&!matchWarning;
  const conversation=!!((Build||Approvals)&&feedbackId&&p.account&&!gameVisible);
  const page=loginRequired||puzzle||!p.ready||loadingInvite||loadingMatchLink||gameVisible||gameDetails||conversation||screen==='local'
    ? null : screen==='feedback'?'build':screen;
  const PersonalAgent=agent?destinations?.PersonalAgent:null;
  const contentBody=<>
    {(notice || p.error || matchWarning) && <Notice error={notice!=='Call ended'} onDismiss={()=>{setNotice('');p.actions.clearError();}}>{notice || p.error || matchWarning}</Notice>}
    {statusMessage && <Notice role="status" onDismiss={()=>notifyStatus('')}>{statusMessage}</Notice>}
    {p.storageError && <Notice error>{p.storageError}</Notice>}
    {appSession && p.ready && <AppLoginHandoff
      key={JSON.stringify([appSession, p.account?.id])}
      session={appSession}
      accountName={p.account?.display_name}
      onLogin={() => setAccount(true)}
      complete={() => p.actions.request('POST', `/auth/app-sessions/${encodeURIComponent(appSession)}/complete`)}
    />}
    {showDetails&&extras}
    {pendingInvite&&!p.account&&invitePreview?.usable&&<Card><Title small>{copyText('You’re invited to play')}</Title><Copy muted>{copyText('Log in or continue as a guest to join this match.')}</Copy><Row><Button onPress={()=>setAccount(true)}>{copyText('Log in to join')}</Button><Button secondary onPress={()=>{p.actions.watchInvite();clearInvite();replaceMatchRoute(invitePreview.match);}}>{copyText('Watch match')}</Button></Row></Card>}
    {!destinations || !p.ready || loadingInvite || loadingMatchLink ? <View style={s.loading}><ActivityIndicator size="large" color={colors.accent}/><Copy muted>{loadingInvite?copyText('Loading match invitation…'):copyText("Loading BuildPlay…")}</Copy></View>
      : MatchStage ? <MatchStage boardPendingCueVisible={boardPendingCueVisible&&!loginRequired} focused={Platform.OS==='web'&&matchFocused} openChat={openMatchChat} chat={matchChat} chatFullscreen={Boolean(matchChat)&&matchChatFullscreen} closeChat={closeMatchChat} invitePrompt={Boolean(pendingInvite&&invitePreview?.usable)} menuOpen={boardVisible&&matchMenuOpen} onCloseMenu={onCloseMatchMenu} detailsOpen={matchDetailsOpen} onCloseDetails={onCloseMatchDetails} menuHeader={drawerItems} menuExtras={extras} menuFooter={trustedItems} history={history} onMenuDismissed={menuDismissed}/>
      : puzzle ? <destinations.PuzzlePage key={puzzle} path={puzzle} setDock={setPuzzleDock} menuOpen={matchMenuOpen}/>
      : tournament ? <TournamentPage key={JSON.stringify([tournamentPath(tournament.id,tournament.edition,tournament.tier,tournament.facebookGroup),
          tournament.facebookGroup?p.accountGeneration:undefined])} target={tournament}
          watch={code=>void run(()=>openInvite(code))} onChange={personalTournaments.refresh} onEdition={setLoadedTournament}/>
      : screen==='games' ? p.selectedGameId ? <destinations.GameDetail viewportHeight={Math.max(0,detailViewportHeight-2*detailPadding)} /> : <destinations.Catalog viewport={catalogViewport} onAgent={p.personalAgent&&p.account?()=>setAgent({scope:chatScope,discovery:true}):undefined} />
      : Calls ? <Calls key={chatScope} readable={destinationVisible} onCall={enterCall} onMessage={openConversation}/>
      : Store ? <Store key={chatScope}/>
      : screen==='daily-seed' ? <destinations.DailySeedPage/>
      : screen==='streak' ? <destinations.DailyPanel/>
      : Build ? <Build onGame={(id,code)=>void run(()=>openGame(id,code))} selected={screen==='feedback'?feedbackId:''} onSelect={openFeedback} readable={destinationVisible} key={JSON.stringify([p.baseUrl,p.account?.id])}/>
      : Analytics ? <Analytics key={chatScope}/>
      : Approvals ? <Approvals onGame={(id,code)=>void run(()=>openGame(id,code))} selected={feedbackId} onSelect={openApproval} key={JSON.stringify([p.baseUrl,p.account?.id])}/>
      : Leaderboard ? <Leaderboard/>
      : Record ? <Record/>
      : screen==='chats' ? chatView
      : screen==='matches' ? <destinations.Matches tournaments={personalTournaments} readable={destinationVisible&&requestedScreen==='matches'} onOpenCode={code=>openInvite(code,true)}/>
      : <destinations.LocalMatches />}
  </>;
  const readyToPlay=Boolean(call&&call.participants>=2);
  const callGame = call?.owner===chatScope && call ? {room:call.room, ready:readyToPlay, start:async(gameId:string,target?:number)=>{
    const match=await p.actions.messengerRequest('POST',`/messenger/rooms/${call.room}/calls/${call.id}/matches`,
      {game_id:gameId,target_player_count:target,nonce:randomUUID()});
    await openMatch(match.id,match);
  }} : undefined;
  // Minimized web tiles float above the transcript. Keep its pinned date readable.
  const callHeaderClearance=headerHeight+insets.top+(fullChats?CHAT_DAY_HEIGHT:0);
  const overlays=<>
      {!loginRequired&&<>
        {!boardVisible&&<Dialog drawer instant drawerFooter={trustedItems} visible={matchMenuOpen} title={copyText('Menu')} onClose={onCloseMatchMenu} onDismiss={menuDismissed}>
          {drawerItems}
          {threadHeader&&<Button secondary onPress={()=>openHeaderDialog('report')}>{copyText('Report a bug')}</Button>}
        </Dialog>}
        {banner}
        {p.account && saveReviewScope === saveReviewAccount &&
          <BlockedSavesDialog onClose={() => setSaveReviewScope(null)}/>}
        {incomingCall?.owner===chatScope&&!call&&<Dialog instant visible title={copyText(incomingCall.video?'Incoming video call':'Incoming audio call')} onClose={()=>void respondToCall(false)}>
          <Title>{incomingCall.caller}</Title>
          <Row><Button onPress={()=>respondToCall(true)}>{copyText('Accept call')}</Button>
            <Button danger onPress={()=>respondToCall(false)}>{copyText('Decline call')}</Button></Row>
        </Dialog>}
        {CallOverlay&&call?.owner===chatScope&&<CallOverlay key={call.id} call={call} hangup={finishCall}
          splitChat={fullChats&&width>=CHAT_SPLIT_WIDTH} readyToPlay={readyToPlay} headerClearance={callHeaderClearance} onControlsHeight={setCallControlsHeight}
          onParticipants={count=>setCall(current=>current?.id===call.id&&current.owner===call.owner&&current.participants!==count
            ? {...current,participants:count}:current)}
          play={()=>{setPickGame(v=>v+1);openConversation(call.room);}}/>}
        {PersonalAgent&&agent?.scope===chatScope&&p.personalAgent&&p.account&&<PersonalAgent key={chatScope} screen={gameVisible?'match':screen} room={agent.room||(screen==='chats'?activeRoom||chat:'')}
          discovery={agent.discovery} close={()=>setAgent(null)} openChat={openConversation}/>}
        {!p.selectedMatch&&!agent&&!publicPage&&!matchMenuOpen&&!account&&!inbox&&!incomingCall&&!call&&<NotificationPrompt/>}
        {inbox!==null&&<NotificationInbox visible={inbox} onClose={()=>setInbox(false)} onDismiss={()=>setInboxPresented(false)}
          onOpen={openNotification} tournaments={personalTournaments.active}/>}
      </>}
    {loginDialogs}
  </>;
  return <Context.Provider value={{...context,callGame}}>
    <PlayerInteractions key={JSON.stringify([p.baseUrl,p.account?.id])}>
    <PageLayout toolbar={loginRequired?null:toolbar(pageNavigation,dock)} page={page} hidePageTitle={Boolean(tournament)} scrollRef={content} catalog={catalogViewport} overlays={overlays}
      headerHeight={loginRequired||matchFocused||dock?.focused||matchChatFullscreen||threadHeader?0:headerHeight}
      topBanner={!loginRequired&&<TournamentReminder data={personalTournaments}
        matchId={p.selectedMatch?.id} tournamentId={p.selectedMatch?undefined:tournamentId}
        onHeight={setTournamentBannerHeight} openTournament={(code,tier,id)=>context.openTournament?.(code,tier,id)}
        openMatch={code=>void run(()=>openInvite(code))} openMatches={()=>navigate('matches')}/>}
      matchBoard={boardVisible} matchChat={Boolean(matchChat)}
      callHeight={call?.owner===chatScope?callControlsHeight:0}>
      {loginRequired ? (!p.ready&&<View style={s.loading}><ActivityIndicator size="large" color={colors.accent}/><Copy muted>{copyText("Loading BuildPlay…")}</Copy></View>)
        : page ? contentBody
        : conversation ? <View style={{flex:1,minHeight:0,padding:detailPadding}}>{contentBody}</View>
        : fittedBoard||matchChat||puzzle ? <View style={s.boardFrame}>{contentBody}</View>
        : <ScrollView ref={content} key={contentKey} testID={gameDetails?'game-detail-scroll':undefined} style={{flex:1,minWidth:0}}
            contentContainerStyle={gameDetails?s.detailScrollContent:[s.content,gameVisible&&{maxWidth:920},{padding:detailPadding}]}
            keyboardShouldPersistTaps="handled"
            onLayout={gameDetails ? ({nativeEvent:{layout}})=>{
                setDetailViewportHeight(layout.height);
                if(Platform.OS!=='web')recordDiagnosticEvent('game_detail_viewport',{
                  height:Math.round(layout.height),width:Math.round(layout.width),
                });
              } : undefined}
            onContentSizeChange={gameDetails&&Platform.OS!=='web' ? (_,height)=>recordDiagnosticEvent('game_detail_content_size',{height:Math.round(height)}) : undefined}
            onScrollEndDrag={gameDetails&&Platform.OS!=='web' ? ({nativeEvent:{contentOffset,contentSize,layoutMeasurement}})=>recordDiagnosticEvent('game_detail_scroll',{
              offset:Math.round(contentOffset.y),contentHeight:Math.round(contentSize.height),viewportHeight:Math.round(layoutMeasurement.height),
            }) : undefined}
            scrollEventThrottle={32}>
            {gameDetails?<View style={[s.content,s.detailContent,{padding:detailPadding}]}>{contentBody}</View>:contentBody}
          </ScrollView>}
    </PageLayout>
    </PlayerInteractions>
  </Context.Provider>;
}
// The public homepage and game pages are server HTML alongside #root.
// Keep them readable until a saved session is restored or the visitor chooses Play.
export function usePublicHome(browser:Window|null,sessionRequired:boolean,p:ReturnType<typeof usePortal>){
  const home=browser?.document.getElementById('buildplay-home');
  const [,refreshLocation]=useState(0);
  const gamePath=home?.dataset?.gamePath;
  const linkLocale=getLocale();
  // The player replaces #play with the canonical game URL as it loads. Keep
  // the login dialog mounted through that change and until login completes.
  const [started,setStarted]=useState(()=>!!gamePath&&!!browser?.location.hash);
  const showHome=!!home&&!!browser&&sessionRequired&&!browser.location.hash&&(
    gamePath ? !started&&browser.location.pathname===gamePath :
    browser.location.pathname==='/'&&playerLink(browser.location.href,browser.location.origin)?.kind==='screen'
  );
  useLayoutEffect(()=>{
    if(!home||!browser)return;
    home.hidden=!showHome;
    if(showHome||gamePath)return;
    const title=browser.document.title;
    browser.document.title='BuildPlay';
    return ()=>{browser.document.title=title;};
  },[browser,home,showHome,gamePath]);
  useEffect(()=>{
    if(!showHome || !gamePath || !p.ready || !p.network)return;
    const link=home.querySelector<HTMLAnchorElement>('[data-daily-puzzle]');
    if(!link?.dataset.dailyPuzzle)return;
    let active=true, timer:ReturnType<typeof setTimeout>;
    const path='/daily-puzzles/today?game_id='+encodeURIComponent(link.dataset.dailyPuzzle);
    const refresh=()=>{
      link.hidden=true;
      void p.actions.request('GET',path,undefined,'inline').then(card=>{
        if(!active || !card || playerLink(card.path,p.baseUrl)?.kind!=='puzzle')return;
        link.href=card.path;
        link.textContent=copyText('Daily Puzzle')+' · '+puzzleGoalLabel(card);
        link.hidden=false;
        const delay=Date.parse(card.reset_at)-Date.now();
        if(delay>0)timer=setTimeout(refresh,delay+1000);
      }).catch(()=>{});
    };
    refresh();
    return ()=>{active=false;clearTimeout(timer);link.hidden=true;};
  },[showHome,gamePath,home,p.ready,p.network,p.baseUrl,p.actions,linkLocale]);
  useEffect(()=>{
    if(!browser||!home||!sessionRequired)return;
    const play=!gamePath ? home.querySelector<HTMLAnchorElement>('a[href="/portal"]') : null;
    // Keep listening for Back to the homepage while the login dialog is open.
    if(!showHome&&!play)return;
    // The store shares this bootstrap with PortalApp when a saved login is found.
    if(showHome&&!p.ready)void p.actions.bootstrap(undefined,false,browser.location.href).catch(()=>{});
    const navigate=()=>{
      if(gamePath&&browser.location.hash)setStarted(true);
      refreshLocation(value=>value+1);
    };
    // Reuse the running app and its provider request. Leave modified clicks
    // and the server-rendered link before startup to the browser.
    const openPortal=(event:MouseEvent)=>{
      if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
      browser.history.pushState(null,'','/portal');
      event.preventDefault();
      navigate();
    };
    if(showHome)play?.addEventListener('click',openPortal);
    browser.addEventListener('hashchange',navigate);
    browser.addEventListener('popstate',navigate);
    return()=>{
      play?.removeEventListener('click',openPortal);
      browser.removeEventListener('hashchange',navigate);
      browser.removeEventListener('popstate',navigate);
    };
  },[browser,home,gamePath,showHome,sessionRequired,p.ready,p.actions]);
  return showHome;
}

export default function App() {
  const p=usePortal();
  const headerNavigation=useRef<HeaderNavigation|null>(null);
  const {width}=useWindowDimensions();
  const [localOnly]=useState(readLocalUiTest);
  const [club]=useState(()=>Platform.OS==='web'&&location.pathname==='/portal'
    ?new URLSearchParams(location.search).get('club'):null);
  useGameProgressSync(p, localOnly||club!==null);
  useEffect(()=>{
    if(localOnly||!p.ready||!p.network||!p.baseUrl)return;
    let active=true;
    const reports=portalBugReports(p.baseUrl,p.account,p.locale);
    const flush=(immediate=false)=>{void reports.flush(p.accounts,immediate,()=>active).catch(()=>{});};
    flush(true);
    const resume=AppState.addEventListener('change',state=>{if(state==='active')flush(true);});
    const timer=setInterval(()=>{if(AppState.currentState==='active')flush();},30_000);
    return()=>{active=false;resume.remove();clearInterval(timer);};
  },[localOnly,p.ready,p.network,p.baseUrl,p.account?.id,p.account?.password,p.accounts,p.locale]);
  const history=useMatchHistory(p);
  const [matchMenuOpen,setMatchMenuOpen]=useState(false);
  const [threadHeader,setThreadHeader]=useState(false);
  const [focusedMatch,setFocusedMatch]=useState<string|null>(null);
  const match=p.selectedMatch;
  const boardVisible=Boolean(p.ready&&match&&match.status!=='waiting_for_players'&&match.end_reason!=='rematch_declined');
  const matchKey=JSON.stringify([p.baseUrl,p.account?.id,match?.id]);
  const [detailsMatch,setDetailsMatch]=useState<string|null>(null);
  const matchDetailsOpen=boardVisible&&detailsMatch===matchKey;
  const [chatMatch,setChatMatch]=useState<{key:string;room?:string;fullscreen?:boolean}|null>(null);
  const matchChatOpen=boardVisible&&chatMatch?.key===matchKey;
  const matchChatFullscreen=Boolean(matchChatOpen&&chatMatch?.fullscreen);
  const toggleMatchChatFullscreen=()=>setChatMatch(current=>current?.key===matchKey?{...current,fullscreen:!current.fullscreen}:current);
  const recordChatRequest=useMatchDiagnostics(p.ready&&!localOnly,p.baseUrl,p.account?.id,boardVisible,matchChatOpen);
  const myIds=[p.account?.id,p.account?.canonical_user_id,p.profile?.id];
  const playingMatch=boardVisible&&match?.status==='ongoing'&&p.replayIndex===null&&
    match.players.some(player=>player.user_id&&player.active!==false&&myIds.includes(player.user_id))
    ? match.id : undefined;
  useEffect(()=>{setChatMatch(current=>current?.key===matchKey?current:null);setDetailsMatch(null);},[matchKey]);
  const [paintedTurn,setPaintedTurn]=useState<{key:string; seats:number[]|null; move:number}|null>(null);
  const onScene=useCallback<MatchHistoryController['onScene']>((scene,applied)=>{
    history.onScene(scene,applied);
    if(applied.replay||history.hint.state?.suggestion)return;
    const seats=applied.turn_of_player_indices??null;
    const move=applied.move_count;
    setPaintedTurn(previous=>previous?.key===matchKey&&previous.move===move&&String(previous.seats)===String(seats)
      ?previous:{key:matchKey,seats,move});
  },[history.onScene,matchKey,history.hint.state]);
  const matchFocused=boardVisible&&focusedMatch===matchKey;
  useEffect(()=>setFocusedMatch(null),[matchKey]);
  const openMatchChat=()=>{recordChatRequest('chat_open_requested');history.stopPlayback();setMatchMenuOpen(false);setFocusedMatch(null);setChatMatch(current=>current?.key===matchKey?current:{key:matchKey});};
  const openGroupMatchChat=(id:string,room:string)=>{recordChatRequest('chat_open_requested');setFocusedMatch(null);setChatMatch({key:JSON.stringify([p.baseUrl,p.account?.id,id]),room});};
  const closeMatchChat=()=>{if(matchChatOpen)recordChatRequest('chat_close_requested');setChatMatch(null);};
  const toggleMatchMenu=()=>{if(!matchMenuOpen)history.stopPlayback();setMatchMenuOpen(!matchMenuOpen);recordDiagnosticEvent('match_menu',{expanded:!matchMenuOpen});};
  const toggleMatchFocus=useCallback(()=>{
    if(!matchFocused){history.stopPlayback();setMatchMenuOpen(false);}
    setFocusedMatch(matchFocused?null:matchKey);
    recordDiagnosticEvent('match_focus',{expanded:!matchFocused});
  },[history.stopPlayback,matchFocused,matchKey]);
  const turnSeats=displayedTurnSeats(match,p.game,paintedTurn?.key===matchKey?paintedTurn:null);
  // The store can already hold the next human turn while the board is
  // still playing the computer's moves. Hints use the stored position.
  const hintReady=paintedTurn?.key===matchKey&&paintedTurn.move===match?.move_count;
  const turnNames=turnSeats?.map(index=>{
    const player=match?.players.find(seat=>seat.player_index===index);
    if(!player||!match)return copyText('Player {v0}',{v0:index+1});
    return qualifiedPlayerName(matchPlayerLabel(player,p),index,{players:match.players,portal:p});
  })?.join(', ');
  const turnPlayer=turnSeats?.length===1?match?.players.find(player=>player.player_index===turnSeats[0]):undefined;
  const turnUserId=turnPlayer?.user_id;
  const waitingForPlayer=match?.status==='ongoing'&&!isSinglePlayerMatch(match)&&turnUserId&&
    (turnPlayer.name||p.profiles[turnUserId]?.display_name||!p.network)&&
    ![p.account?.id,p.account?.canonical_user_id,p.profile?.id].includes(turnUserId);
  const showTurn=p.replayIndex===null&&match?.status!=='over'&&
    !(match?.pending&&!isSinglePlayerMatch(match)&&!match.conflict);
  const boardInputPending=showTurn&&history.inputPending&&match?.status==='ongoing'&&!match.awaitingHandoff;
  const fullscreenInputPending=Boolean(match&&boardInputPending&&!history.hint.state&&
    (isSinglePlayerMatch(match)||!p.sendingMoveIds.includes(match.id)));
  const waitingForOpponents=Boolean(match&&waitingForRandomOpponents(match,turnSeats));
  // At a larger table the active player's name doesn't identify the viewer.
  // Use the board's own seat lookup, independent of rotation or display names.
  const waitingSeat=waitingForPlayer&&match&&match.players.length>2&&!match.community_match&&!match.turn_deadline
    ?onlinePlayerIndex(match,p.account):null;
  // A display name like "Player 3" can belong to someone in a different seat.
  const seatLabel=waitingSeat===null?undefined:matchSeatLabel(waitingSeat);
  // Older offline dictionaries only translate the current-turn heading.
  const waitingLabel=waitingForPlayer&&turnNames?copyText('Waiting for {v0}',{v0:turnNames},
    p.locale==='en'?undefined:`${copyText('Current turn')} · {v0}`):undefined;
  const matchStatus=p.replayIndex!==null?copyText('Move {v0} of {v1}',{v0:history.controls.position,v1:history.controls.total}):
    match?.status==='over'?(match.end_reason==='timed_out'?copyText('Time expired'):undefined):
    !showTurn?copyText('Saved locally · waiting to sync'):
    waitingForOpponents?copyText('Waiting for opponents'):
    waitingLabel&&seatLabel?`${waitingLabel} · ${copyText('You')} (${seatLabel})`:
    waitingLabel??(turnNames?`${copyText('Current turn')} · ${turnNames}`:copyText('Waiting for a move'));
  const centerToolbar=boardVisible&&width>=1160&&!matchMenuOpen;
  const turnClock=p.replayIndex===null&&match?.status==='ongoing'&&match.turn_deadline?
          <TurnClock deadline={match.turn_deadline} serverTime={match.server_time} compact/>:undefined;
  const dialogCount=useDialogCount();
  useEffect(()=>{
    if(Platform.OS!=='web'||!matchChatOpen||dialogCount)return;
    const escape=(event:KeyboardEvent)=>{
      if(event.key!=='Escape'||event.defaultPrevented)return;
      event.preventDefault();
      if(matchChatFullscreen)toggleMatchChatFullscreen();
      else closeMatchChat();
    };
    window.addEventListener('keydown',escape);
    return()=>window.removeEventListener('keydown',escape);
  });
  const embedded=Platform.OS==='web'?document.getElementById('declarative-spec'):null;
  // Embedded previews and the offline native UI fixtures run without a player session.
  const sessionRequired=!embedded&&!localOnly&&!p.account;
  const showHome=usePublicHome(Platform.OS==='web'?window:null,sessionRequired,p);
  if(showHome)return null;
  const toolbarVisible=!embedded&&!threadHeader&&!matchChatFullscreen&&!dialogCount;
  const boardPendingCueVisible=Boolean(toolbarVisible&&boardVisible&&
    (matchFocused?Platform.OS==='web'&&fullscreenInputPending:boardInputPending));
  const toolbar=(navigation:PageNavigation,puzzle?:PuzzleDock)=>toolbarVisible&&<BugButton toolbarLinks={(reportControls,safeWidth)=><ToolbarLinks safeWidth={safeWidth} inMatch={boardVisible||!!puzzle} account={p.account} baseUrl={p.baseUrl} ready={p.ready} unread={p.unreadNotifications}
        centered={centerToolbar} turnStatus={centerToolbar?matchStatus:undefined} turnPending={centerToolbar&&boardInputPending} clock={centerToolbar?turnClock:undefined}
        reportControls={reportControls}
        onAgent={p.personalAgent&&p.account?()=>headerNavigation.current?.agent():undefined}
        detailsLabel={puzzle?copyText('Puzzle details'):undefined}
        onMatchDetails={puzzle?.details??(boardVisible?()=>{history.stopPlayback();setDetailsMatch(matchKey);}:undefined)}
        onMatchChat={club===null&&boardVisible&&match&&!isSinglePlayerMatch(match)?matchChatOpen?closeMatchChat:openMatchChat:undefined} matchChatOpen={matchChatOpen}
        navigation={navigation} onGames={()=>club!==null?window.location.assign('/clubs/'+encodeURIComponent(club)):headerNavigation.current?.games()}
        onAccount={()=>headerNavigation.current?.account()} onNotifications={()=>headerNavigation.current?.notifications()} onStore={()=>headerNavigation.current?.store()}/>} menuLabel={copyText(boardVisible?'Match menu':'Menu')} onMenuPress={p.ready?toggleMatchMenu:undefined} menuExpanded={matchMenuOpen} menuCount={menuBadgeCount(p)}
        focused={puzzle?.focused??matchFocused} matchStatus={puzzle?.status??(boardVisible&&!centerToolbar?matchStatus:undefined)}
        compactTurnNames={showTurn&&!waitingForOpponents?turnNames:undefined}
        matchPending={boardVisible&&(Platform.OS==='web'&&matchFocused
          ?fullscreenInputPending:!centerToolbar&&boardInputPending)}
        matchClock={centerToolbar?undefined:turnClock}
        onToggleFocus={puzzle?.toggleFocus??(boardVisible?()=>{if(matchChatOpen)closeMatchChat();toggleMatchFocus();}:undefined)}
        history={puzzle?.history??(boardVisible?{...history.controls,onHint:hintReady&&!matchMenuOpen?history.controls.onHint:undefined,disabled:history.controls.disabled||matchMenuOpen}:undefined)}/>;
  return <NativeGestureRoot>
    <SafeAreaProvider><PresenceProvider p={p} enabled={!!p.messengerAvailable&&!localOnly} matchId={playingMatch}>
      <ErrorBoundary>
        <TokenRewardProvider reward={p.ready ? p.tokenRewards?.[0] : undefined} finish={p.actions.finishTokenReward}>
        {club!==null?<ClubView p={p} slug={club} history={{...history,onScene}} toolbar={toolbar} focused={matchFocused}
          menuOpen={matchMenuOpen} closeMenu={()=>setMatchMenuOpen(false)} detailsOpen={matchDetailsOpen}
          closeDetails={()=>setDetailsMatch(null)}/>:embedded?<EmbeddedPreview element={embedded}/>:
          <PortalApp toolbar={toolbar} sessionRequired={sessionRequired} localOnly={localOnly} openMatchChat={openMatchChat} matchChatOpen={matchChatOpen} matchChatFullscreen={matchChatFullscreen} toggleMatchChatFullscreen={toggleMatchChatFullscreen} matchChatRoom={matchChatOpen?chatMatch?.room:undefined} openGroupMatchChat={openGroupMatchChat} closeMatchChat={closeMatchChat} headerNavigation={headerNavigation} p={p} boardVisible={boardVisible} boardPendingCueVisible={boardPendingCueVisible} matchFocused={matchFocused} matchMenuOpen={matchMenuOpen} onOpenMatchMenu={toggleMatchMenu} onCloseMatchMenu={()=>setMatchMenuOpen(false)} matchDetailsOpen={matchDetailsOpen} onCloseMatchDetails={()=>setDetailsMatch(null)} threadHeader={threadHeader} onThreadHeader={setThreadHeader} history={{...history,onScene}}/>}
        </TokenRewardProvider>
      </ErrorBoundary>
      <BugReporter onFeedback={id=>{
        if(club!==null)window.location.assign('/portal?club='+encodeURIComponent(club)+'#feedback='+encodeURIComponent(id));
        else if(headerNavigation.current)headerNavigation.current.feedback(id);
        else if(Platform.OS==='web')window.location.assign(id ? '/portal#feedback='+encodeURIComponent(id) : '/portal#feedback');
      }} key={JSON.stringify([p.baseUrl,p.account?.id??'visitor'])} p={p} screen={p.selectedMatch?'match':sessionRequired?'login':p.selectedGameId?'game':'portal'}/>
    </PresenceProvider></SafeAreaProvider>
  </NativeGestureRoot>;
}
const s = StyleSheet.create({
  boardFrame:{flex:1,minWidth:0,minHeight:0},
  detailScrollContent:{alignItems:'center'},
  detailContent:{flexGrow:0,flexShrink:0},
  content:{width:'100%',maxWidth:1240,alignSelf:'center',gap:22,flexGrow:1},loading:{width:'100%',minHeight:300,alignItems:'center',justifyContent:'center',gap:20},
});
