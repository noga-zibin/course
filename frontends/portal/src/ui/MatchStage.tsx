import type {ComputerDifficulty} from '../core/computer-difficulty';
import {ComputerDifficultyDialog} from './ComputerDifficulty';
import {removalExplanation} from './match-removal';
import {usePlayerProfiles} from './usePlayerProfiles';
import {PlayerIdentity} from './PlayerIdentity';
import {NavigationGlyph} from './NavigationGlyph';
import {CosmeticName} from './CosmeticName';
import {matchPlayerLabel, onlinePlayerIndex, qualifiedPlayerName, seatForName} from '../core/player-label';
import type {LocalMatch} from '../core/types';
import {matchOutcome} from '../core/results';
import {copyText,getDirection,moveCountLabel,playerCountLabel,rematchCostLabel,tokenCountLabel} from '../platform/i18n';
import React,{useCallback,useEffect,useMemo,useRef,useState,type ReactNode} from 'react';
import {ActivityIndicator,Platform,StyleSheet,View,useWindowDimensions} from 'react-native';
import {shareInvite} from '../platform/share';
import {requiresPassAndPlayHandoff} from '../core/public-game-state';
import {playTurnSound} from '../platform/alert-sound';
import {communityMatchPath, matchInviteUrl, tournamentPath} from '../core/links';
import {performInviteShare,type InviteShareChannel} from '../core/invite-sharing';
import {GameRenderer,type MatchMenuAction} from '../game/GameRenderer';
import {GAME_SOUND_PREFERENCE_KEY,unlockGameSounds} from '../game/gameSound';
import * as storage from '../platform/storage';
import {preparePresentationRuntime} from '../game/preparePresentationResponse';
import {fillsMatchLandscape,matchBoardFrame,matchBoardPresentation,pendingTurnLabel} from '../game/matchBoardLayout';
import {Button,Card,Copy,Dialog,Empty,Notice,Row,Title,colors} from './components';
import {text,useApp} from './context';
import {reportGameFailure} from '../core/reporting';
import {MatchOutcome} from './MatchOutcome';
import {DailySeedBanner} from './DailySeed';
import {MatchReactions} from './MatchReactions';
import {TurnClock} from './TurnClock';
import {GameInstructions} from './GameInstructions';
import {hasPlatformResignation, isSinglePlayerMatch, isUnmatchedRandomOpening, matchKind, supportsRematch, waitingForRandomOpponents} from './match-kind';
import {RemoveSavedMatch} from './RemoveSavedMatch';
import type {MatchHistoryController} from './matchHistory';
import {handoffRoster,matchGameName,matchHandoffNotice} from './match-game';
import {PreviousOpponents} from './PreviousOpponents';
import {GameVoteCard} from './GameVote';
import {MatchCode} from './MatchCode';
import {foreground} from './useLiveUpdates';

export function MatchStage({boardPendingCueVisible=false,focused=false,openChat,chat,chatFullscreen=false,closeChat,invitePrompt=false,menuOpen=false,onCloseMenu,detailsOpen=false,onCloseDetails,menuHeader,menuExtras,menuFooter,history,onMenuDismissed}:{boardPendingCueVisible?:boolean;focused?:boolean;openChat:()=>void;chat?:(actions:ReactNode,compact:boolean)=>ReactNode;chatFullscreen?:boolean;closeChat:()=>void;invitePrompt?:boolean;menuOpen?:boolean;onCloseMenu:()=>void;detailsOpen?:boolean;onCloseDetails:()=>void;menuHeader?:ReactNode;menuExtras?:ReactNode;menuFooter?:ReactNode;history:MatchHistoryController;onMenuDismissed?:()=>void}) {
  const {p,run,navigate,notifyStatus,openAccount,openMatch,showSelectedMatch,openPlayerUrl}=useApp(),t=(key:string,fallback:string)=>text(p,key,fallback);
  const match=p.selectedMatch!, game=p.game;
  const gameTitle=game?.name||matchGameName(match,p,copyText('Tic-tac-toe'))||copyText('Match');
  const display=game?.match_display;
  const {width,height}=useWindowDimensions();
  const sideChat=Boolean(chat&&!chatFullscreen&&(width>=768||(width>=540&&width>height&&height<500)));
  const chatWidth=Math.max(272,Math.round(width*0.20));
  const fillBoard=fillsMatchLandscape(display,width,height);
  const boardPresentation=useMemo(()=>matchBoardPresentation(display,fillBoard),[display,fillBoard]);
  const showDestinations=Boolean(display?.show_destinations &&
    match.game_version >= (display.destinations_from_version ?? 1));
  const hasInstructions=Boolean(game&&(game.tutorial_text||game.game_logic_rules||game.game_ui_rules));
  const sharingScope=JSON.stringify([p.baseUrl,p.account?.id,match.id]),currentSharingScope=useRef(sharingScope);currentSharingScope.current=sharingScope;
  type ComputerSetup = {kind:'practice'|'rematch'; scope:string};
  const [computerSetup,setComputerSetup]=useState<ComputerSetup|null>(null);
  const afterDismiss=useRef<{dialog:'menu'|'details'; setup:ComputerSetup}|null>(null);
  const chooseComputerDifficulty=(kind:ComputerSetup['kind'])=>{
    const setup={kind,scope:sharingScope};
    const dialog=menuOpen?'menu':detailsOpen?'details':null;
    // iOS presents a new native modal only after the previous one is dismissed.
    if(Platform.OS==='ios'&&dialog)afterDismiss.current={dialog,setup};
    else setComputerSetup(setup);
    if(dialog==='menu')onCloseMenu();
    if(dialog==='details')onCloseDetails();
  };
  const finishComputerSetupTransition=(dialog:'menu'|'details')=>{
    const queued=afterDismiss.current;
    if(queued?.dialog!==dialog)return;
    afterDismiss.current=null;
    if(queued.setup.scope===currentSharingScope.current)setComputerSetup(queued.setup);
  };
  const [confirm,setConfirm]=useState(''),[rendererError,setRendererError]=useState('');
  const [help,setHelp]=useState(false);
  const [menuAction,setMenuAction]=useState<MatchMenuAction>();
  // A fixed board keeps the menu action out of its fitted canvas in focus.
  // Leaving focus restores the existing Match menu for the same live turn.
  const menuActionId=!focused||display?.fixed_frame?display?.menu_action:undefined;
  const [soundEnabled,setSoundEnabled]=useState(false),[soundPreferenceLoaded,setSoundPreferenceLoaded]=useState(false);
  const [rematching,setRematching]=useState(false);
  const rematchInFlight=useRef(false);
  const [frame,setFrame]=useState<{width:number;height:number}>();
  const boardFrame=matchBoardFrame(display,fillBoard,frame);
  const declined=match.end_reason==='rematch_declined';
  const tournamentCheckIn=Boolean(match.tournament_id&&match.status==='waiting_for_players');
  const friendCheckIn=Boolean(match.ready_by&&match.status==='waiting_for_players');
  const checkingIn=tournamentCheckIn||friendCheckIn;
  const missedCheckIn=Boolean((match.tournament_id||match.timing)&&match.end_reason==='timed_out'&&match.state==null&&match.move_count===0);
  const fittedBoard=!missedCheckIn&&match.status!=='waiting_for_players'&&!match.awaitingHandoff;
  useEffect(()=>{
    if(Platform.OS!=='ios'||game||!fittedBoard)return;
    // The match identifies a board while its versioned package is in flight.
    const idle=requestIdleCallback(()=>{void Promise.resolve().then(preparePresentationRuntime).catch(()=>{});});
    return ()=>cancelIdleCallback(idle);
  },[game,fittedBoard]);
  const singlePlayer=isSinglePlayerMatch(match),randomOpponent=Boolean(match.random_opponent),community=Boolean(match.community_match);
  const sendingMove=!singlePlayer&&p.sendingMoveIds.includes(match.id);
  const retrying=p.retryingMatchIds.includes(encodeURIComponent(match.id));
  const creatingMatch=p.creatingMatchIds.includes(match.id);
  const {state:hint,cancel,proceed}=history.hint;
  const preview=hint?.suggestion?.message;
  const privatePass=match.localMode==='pass'&&match.players.filter(player=>player.kind==='human').length>1
    &&requiresPassAndPlayHandoff(game??undefined);
  const savingPrivateHint=privatePass&&hint?.phase==='saving';
  const locked=sendingMove||!!hint;
  const pendingTurnLabelId=boardPendingCueVisible&&!locked&&!rendererError&&!menuOpen&&!detailsOpen
    ?pendingTurnLabel(game,match):undefined;
  const boardInput=useCallback((view:React.ComponentRef<typeof View>|null)=>{
    if(Platform.OS==='web'&&view) (view as unknown as HTMLElement).inert=locked;
  },[locked]);
  const onlineSeat=onlinePlayerIndex(match,p.account);
  const owner=Boolean(p.account&&[p.account.id,p.account.canonical_user_id,p.profile?.id].includes(match.owner_user_id)),local=Boolean(match.localMode),seat=match.players.find(player=>player.active!==false&&(match.localMode==='computer'?player.kind==='human':player.player_index===onlineSeat)),participant=local||Boolean(seat),waiting=match.status==='waiting_for_players',over=match.status==='over';
  const voteMatchScope=JSON.stringify([p.baseUrl,p.account?.id,match.id]);
  const [paintedLive,setPaintedLive]=useState<{scope:string;count:number;final:boolean}|null>(null);
  const onBoardScene=useCallback<MatchHistoryController['onScene']>((scene,applied)=>{
    history.onScene(scene,applied);
    if(preview||applied.replay)return;
    const final=applied.status==='over';
    const count=applied.move_count;
    setPaintedLive(current=>Platform.OS!=='web'&&!final?null:
      current?.scope===voteMatchScope&&current.count===count&&current.final===final?current:{scope:voteMatchScope,count,final});
  },[history.onScene,voteMatchScope,preview]);
  const paintedCount=paintedLive?.scope===voteMatchScope?paintedLive.count:null;
  const playedWhileOpen=useRef('');
  useEffect(()=>{
    if(match.status==='ongoing')playedWhileOpen.current=voteMatchScope;
    else if(playedWhileOpen.current!==voteMatchScope)playedWhileOpen.current='';
  },[voteMatchScope,match.status]);
  const hasVacantSeats=match.players.some(player=>player.vacant);
  // A resigned player still belongs to the original roster.
  const originalPlayer=Boolean(p.account&&match.players.some(player=>player.kind==='human'&&player.user_id&&
    [p.account?.id,p.account?.canonical_user_id,p.profile?.id].includes(player.user_id)));
  const watchRematchId:string|null=!singlePlayer&&!community&&!originalPlayer?match.rematch_match_id:null;
  const canPlayAgain=supportsRematch(match)&&over&&!hasVacantSeats&&
    (singlePlayer?(owner||local):community||originalPlayer||Boolean(watchRematchId));
  const canResignPractice=local&&matchKind(match)==='computer'&&match.status==='ongoing';
  const canDeletePrivate=singlePlayer&&(owner||local)&&!canResignPractice;
  const deleteDisabled=p.deletingMatchIds?.includes(match.id)||p.loading||!p.network||Boolean(match.cloud_pending||match.pending||match.conflict);
  const activePlayers=match.players.filter(player=>player.active!==false&&!player.vacant).length;
  const privateReady=activePlayers===1?t('ui.match.ready_one','Ready to start with 1 player.'):text(p,'ui.match.ready_many','Ready to start with {count} players.',{count:activePlayers});
  const awaitingRematch=Boolean(match.awaiting_rematch_confirmation);
  const targetPlayers=match.target_player_count??(game?Math.max(...game.allowed_player_counts):null);
  const computerPractice=game?.supported_match_kinds?.includes('computer')??true;
  const practiceWhileWaiting=(computerDifficulty:ComputerDifficulty)=>run(async()=>{
    if(!computerPractice||!targetPlayers||targetPlayers<2||!game?.server_code)return;
    const practice=await p.actions.startPractice(match.game_id,{humans:1,computers:targetPlayers-1,
      computerDifficulty,humanSeat:Math.floor(Math.random()*targetPlayers)});
    onCloseMenu();
    showSelectedMatch(practice.id,practice.invite_code);
  });
  const waitingActions=<Row>{computerPractice&&<Button disabled={p.loading||!game?.server_code||!targetPlayers} onPress={()=>chooseComputerDifficulty('practice')}>{copyText('Play against the computer')}</Button>}
    <Button secondary onPress={()=>{onCloseMenu();navigate('games');}}>{copyText('Play another game')}</Button></Row>;
  const availableSeat=!match.tournament_id&&!singlePlayer&&!randomOpponent&&waiting&&(awaitingRematch?Boolean(match.can_respond_to_rematch):targetPlayers!==null&&activePlayers<targetPlayers);
  const unmatchedOpening=isUnmatchedRandomOpening(match);
  const multiplayerResign=!singlePlayer&&match.status==='ongoing'&&!unmatchedOpening;
  const canLeave=over?originalPlayer
    :participant&&!checkingIn&&(waiting||unmatchedOpening||Boolean(game?.allows_leave_mid_match)||
      (hasPlatformResignation(match)&&multiplayerResign));
  const turns=match.turn_of_player_indices||[];
  const waitingForOpponents=waitingForRandomOpponents(match);
  const yourTurn=participant&&!match.matchmaking_paused&&Boolean(seat&&turns.includes(seat.player_index));
  const hasMultiplayerTurn=!singlePlayer&&match.status==='ongoing'&&yourTurn;
  const communityTurnLabel=yourTurn?copyText('Your turn'):seat?copyText('Waiting for another player'):copyText('Log in to play');
  const previousTurn=useRef<{scope:string;active:boolean}|null>(null);
  useEffect(()=>{
    const previous=previousTurn.current;
    previousTurn.current={scope:sharingScope,active:hasMultiplayerTurn};
    if(previous?.scope===sharingScope&&!previous.active&&hasMultiplayerTurn&&p.replayIndex===null&&foreground()){
      return playTurnSound();
    }
  },[sharingScope,hasMultiplayerTurn,p.replayIndex]);
  const conflict=p.conflicts[match.id],pending=match.pending||0;
  const leaveDisabled=sendingMove||!canLeave||!p.network||Boolean(match.cloud_pending||pending||match.conflict||conflict);
  const message=preview??p.actions.presentationMessage();
  const feedbackText = p.actions.localTurnFeedback();
  const handoffPlayers=match.awaitingHandoff?handoffRoster(
    // The handoff roster already prefixes repeated names with the seat.
    match.players.map(player=>({player_index:player.player_index,
      name:qualifiedPlayerName(matchPlayerLabel(player,p),player.player_index)})),
    index=>copyText('Player {v0}',{v0:index+1}),
  ):[];
  const handoffPlayer=handoffPlayers.find(player=>player.player_index===turns[0]);
  const handoffNotice=match.awaitingHandoff&&p.replayIndex===null&&message
    ?matchHandoffNotice(message.view?.handoff_notice,{...game?.declarative_ui?.strings,...message.strings},handoffPlayers)
    :undefined;
  useEffect(()=>{setHelp(false);setConfirm('');setRendererError('');},[match.id,p.account?.id,p.baseUrl]);
  useEffect(()=>{
    let current=true;
    void storage.getItem(GAME_SOUND_PREFERENCE_KEY).then(value=>{
      if(current)setSoundEnabled(value==='on');
    }).catch(()=>{}).finally(()=>{if(current)setSoundPreferenceLoaded(true);});
    return()=>{current=false;};
  },[]);
  const code=match.invite_code;
  const inviteUrl=code?matchInviteUrl(code,p.baseUrl):null;
  const communityCount=match.target_player_count ?? match.players.length;
  const communityUrl=community&&game?.game_code
    ?new URL(communityMatchPath(game.game_code,communityCount),p.baseUrl).href
    :null;
  const shareUrl=communityUrl??inviteUrl;
  const recordShare=(channel:InviteShareChannel)=>p.account&&currentSharingScope.current===sharingScope?p.actions.recordInviteShare(match.id,channel):Promise.resolve();
  const shareMatch=()=>run(async()=>{
    if(!shareUrl)return;
    const result=community?await shareInvite(shareUrl):await performInviteShare('share_link',()=>shareInvite(shareUrl),recordShare);
    if(result==='copied')notifyStatus(copyText(community?'Community match link copied.':'Invite link copied.'));
  });
  const shareLabel=copyText(community?'Share community match':'Share match');
  const shareButton=(iconOnly=false)=>match.club_match?null:<Button icon={<NavigationGlyph kind="share"/>} label={shareLabel} compact secondary disabled={!shareUrl} onPress={shareMatch}>{iconOnly?null:shareLabel}</Button>;
  const toggleGameSounds=()=>{
    if(!soundPreferenceLoaded)return;
    const enabled=!soundEnabled;
    setSoundEnabled(enabled);
    if(enabled)unlockGameSounds();
    void storage.setItem(GAME_SOUND_PREFERENCE_KEY,enabled?'on':'off').catch(()=>{});
  };
  const submit: import('../game/GameRenderer').GameRendererProps['onMove'] = async (move,beforeHandoff) => {
    if(local) await p.actions.practiceMove(move,{waitForSave:false,beforeHandoff});
    else await p.actions.submitMove(move);
  };
  const {dailySeed, practiceSeed} = match as LocalMatch;
  const playAgain=(computerDifficulty?:ComputerDifficulty)=>run(async()=>{
    if(rematchInFlight.current)return;
    rematchInFlight.current=true;
    setRematching(true);
    try {
      if(watchRematchId){
        onCloseDetails();
        await openMatch(watchRematchId);return;
      }
      if(!singlePlayer){
        const next=await p.actions.requestRematch(match);
        onCloseDetails();
        await openMatch(next.id,next);return;
      }
      const computers=match.players.filter(player=>player.kind==='computer').length;
      const previousHuman=match.players.find(player=>player.kind==='human');
      const humanSeat = dailySeed ? (previousHuman?.player_index ?? 0)
        : computers ? Math.floor(Math.random() * (computers + 1)) : 0;
      const next=await p.actions.startPractice(match.game_id,{humans:match.players.length-computers,humanSeat,
        computerDifficulty,presentOpening:true,
        ...(dailySeed ? {practiceSeed, dailySeed: {date: dailySeed.date, ranked: false}} : {computers}),
        ...(computers?{}:{names:match.players.map(player=>player.name||copyText('Player'))})});
      onCloseDetails();
      showSelectedMatch(next.id,next.invite_code);
      const opener=next.players.find(player=>player.player_index===next.initialTurn?.[0]);
      if(computers&&previousHuman?.player_index!==humanSeat&&opener?.name)
        notifyStatus(copyText('{name} opens the rematch.',{name:opener.name}));
    } finally {
      rematchInFlight.current=false;
      setRematching(false);
    }
  });
  const playAgainLabel=singlePlayer?copyText(dailySeed ? 'Play again (practice)' : 'Play again')
    :watchRematchId?copyText('Open rematch')
    :match.bet_per_player?rematchCostLabel(match.bet_per_player):copyText('Rematch');
  const playAgainButton=canPlayAgain?<Button icon={<NavigationGlyph kind="earlier" color={colors.ink}/>} compact disabled={sendingMove||rematching||p.loading||(!singlePlayer&&(Boolean(match.cloud_pending)||!p.network))} onPress={()=>{
    if(community&&!p.account){
      openAccount();
    }else if(singlePlayer&&matchKind(match)==='computer'){
      chooseComputerDifficulty('rematch');
    }else void playAgain();
  }}>
    {playAgainLabel}</Button>:null;
  const deletePrivateMatch=()=>{
    if(!canDeletePrivate||deleteDisabled)return;
    const id=match.id;
    navigate('matches');
    void run(()=>p.actions.deleteLocal(id));
  };
  const profileFor=usePlayerProfiles(waiting||detailsOpen?match.players.flatMap(player=>player.user_id?[player.user_id]:[]):[]);
  const seatCount=targetPlayers!==null&&<Copy muted>{match.timing?.ready_seconds
    ? copyText('{joined} of {total} seats filled. Check-in opens when everyone joins.',{joined:activePlayers,total:targetPlayers})
    : copyText("{joined} of {total} seats filled. The match starts automatically when all seats are filled.",{joined:activePlayers,total:targetPlayers})}</Copy>;
  const earlyStart=owner&&game?.allowed_player_counts.some(count=>count>=2&&targetPlayers!==null&&count<targetPlayers);
  // Hosts need the link immediately. Visitors should see the terms and Join first.
  const invitation=!checkingIn&&!singlePlayer&&!randomOpponent&&waiting&&!awaitingRematch&&<Card>
      {owner&&inviteUrl&&<Title small>{copyText("Your lobby is ready")}</Title>}
      {seatCount}
      {code&&inviteUrl&&<>
        <Row><Button icon={<NavigationGlyph kind="share" color={colors.ink}/>} onPress={shareMatch}>{copyText('Share link')}</Button></Row>
        <Copy selectable style={{direction:'ltr'}}>{inviteUrl}</Copy>
        <MatchCode code={code}/>
        <Copy small muted>{copyText('Friends who open this link join an available seat or watch the match.')}</Copy>
      </>}
      {earlyStart&&<Copy small muted>{copyText("You can start early when enough players have joined.")}</Copy>}
      {earlyStart&&!game?.allowed_player_counts.includes(activePlayers)&&<Copy small muted>{copyText("This game needs")} {game?.allowed_player_counts.filter(count=>count>=2&&(targetPlayers===null||count<=targetPlayers)).sort((a,b)=>a-b).join(', ')} {copyText("players.")}</Copy>}
    </Card>;
  const canJoin=availableSeat&&!seat&&(Boolean(p.account)||!invitePrompt);
  const showJoinAboveRoster=canJoin&&Boolean(p.account&&code)&&!participant&&!checkingIn&&!awaitingRematch&&
    !match.can_accept_opponent_invite&&!community;
  const termsAndActions=!singlePlayer&&<Card style={{padding:16}}>
      <Row>
        <Copy style={{fontWeight:'700'}}>{match.tournament_id?copyText("Tournament"):!match.bet_per_player?copyText("Free match"):
          match.bet_per_player===1?copyText('1 token per person'):copyText("{v0} tokens per person",{v0:match.bet_per_player})}</Copy>
        <View style={{flex:1}}/>
        {(!!match.bet_per_player||!!match.token_pot)&&<Copy muted>{match.token_pot===1?copyText('1 token in the pot'):`${match.token_pot||0} ${copyText("tokens in the pot")}`}</Copy>}
      </Row>
      {over&&match.token_payouts&&seat&&<Copy style={{color:colors.accent}}>{copyText("Your payout:")} {tokenCountLabel(match.token_payouts[String(seat.player_index)]||0)}</Copy>}
      {waiting&&match.turn_seconds>0&&<Copy small muted>{copyText('{v0} seconds per turn',{v0:match.turn_seconds})}</Copy>}
      <Row>{canJoin&&<Button icon={<NavigationGlyph kind="check" color={colors.ink}/>} disabled={p.loading||Boolean(match.cloud_pending)||!p.network} onPress={()=>p.account?run(()=>p.actions.matchAction('join')):openAccount()}>
        {awaitingRematch?copyText('Accept rematch'):match.can_accept_opponent_invite?copyText('Accept invitation'):p.account?t('ui.match.join','Join match'):copyText('Log in to join')}</Button>}
        {awaitingRematch&&match.can_respond_to_rematch&&<Button icon={<NavigationGlyph kind="close"/>} secondary disabled={p.loading||!p.network} onPress={()=>run(async()=>{await p.actions.matchAction('decline-rematch');navigate('matches');})}>{copyText('Decline rematch')}</Button>}
        {tournamentCheckIn&&participant&&game?.game_code&&match.tournament_id&&openPlayerUrl&&
          <Button onPress={()=>void openPlayerUrl(new URL(tournamentPath(game.game_code!,match.tournament_id!),p.baseUrl).href)}>
            {copyText('Go to tournament check-in')}
          </Button>}
        {waiting&&owner&&!checkingIn&&!awaitingRematch&&!randomOpponent&&activePlayers>=2&&game?.allowed_player_counts.includes(activePlayers)&&<Button icon={<NavigationGlyph kind="play" color={colors.ink}/>} disabled={Boolean(match.cloud_pending)||!p.network} onPress={()=>run(()=>p.actions.matchAction('start'))}>{match.timing?.ready_seconds?copyText('Open check-in'):t('ui.match.start_match','Start match')}</Button>}
        {!checkingIn&&!community&&(participant||canLeave)&&<Button icon={<NavigationGlyph kind={multiplayerResign?'flag':'leave'}/>} danger disabled={leaveDisabled} onPress={()=>setConfirm('leave')}>{multiplayerResign?copyText('Resign'):t('ui.match.leave','Leave match')}</Button>}
        {playAgainButton}
      </Row>
    </Card>;
  const details=<View testID="match-details" style={{gap:22}}>
    <View style={{gap:8}}><Row><Title>{gameTitle}</Title><View style={{flex:1}}/>{over?<MatchOutcome match={match}/>:<Copy style={{color:yourTurn?colors.accent:colors.blue,fontWeight:'700'}}>{waiting?singlePlayer?privateReady:copyText("Waiting for players"):waitingForOpponents?copyText("Waiting for opponents"):community?communityTurnLabel:yourTurn?copyText("Your turn"):copyText("Game in progress")}</Copy>}</Row><Copy small muted>{moveCountLabel(match.move_count)}{' · '}{playerCountLabel(waiting?activePlayers:match.players.filter(player=>!player.vacant).length)}{' · '}{matchKind(match)==='computer'?copyText('Against computers'):matchKind(match)==='pass_and_play'?copyText('Pass and play'):community?copyText('Community match'):randomOpponent?copyText('Random opponent'):copyText('Multiplayer')}<TurnClock deadline={match.turn_deadline} serverTime={match.server_time}/></Copy></View>
    {friendCheckIn&&<Card>
      <Row><Title small>{copyText('Match check-in')}</Title><Copy muted><TurnClock deadline={match.ready_by} serverTime={match.server_time}/></Copy></Row>
      {seat&&<Button compact disabled={!p.network||match.ready_player_indices?.includes(seat.player_index)}
        onPress={()=>run(()=>p.actions.matchAction('ready'))}>
        {match.ready_player_indices?.includes(seat.player_index)?copyText('Waiting for the other players'):copyText('I’m ready')}
      </Button>}
    </Card>}
    {participant&&invitation}
    {!singlePlayer&&match.cloud_pending&&<Notice busy={creatingMatch}>
      {creatingMatch
        ?copyText('Saving match…')
        :p.network?copyText('Saved locally · waiting to sync')
        :copyText('Match saved locally. Connect to save it in the cloud and get an invite link.')}
    </Notice>}
    {singlePlayer&&<Copy small muted>{match.saving_on_device?copyText('Saving on this device…'):match.cloud_pending?copyText('Saved locally · waiting to sync'):copyText('Saved in the cloud')}</Copy>}
    {showJoinAboveRoster&&termsAndActions}
    <Row>{match.players.map(player=>{
      const profile=profileFor(player.user_id??undefined);
      const label=player.vacant?copyText('Waiting for players'):matchPlayerLabel(player,p);
      const seatLabel=!player.vacant&&seatForName(label,player.player_index,{players:match.players,portal:p});
      return <Card key={player.player_index} style={{padding:12,flexGrow:1,flexBasis:150,borderColor:turns.includes(player.player_index)?colors.accent:colors.border}}>
      {player.user_id?<PlayerIdentity profile={profile} presence={player.user_id} label={label} size={32} stacked={detailsOpen&&width<400&&label.length>40}/>
        :<CosmeticName>{player.kind==='computer'?'◈ ':''}{label}</CosmeticName>}
      {seatLabel&&<Copy small muted>{seatLabel}</Copy>}
      {player.rating!=null&&<Copy small muted>{copyText('{v0} Elo',{v0:player.rating})}</Copy>}
      {!waiting&&!over&&match.time_banks_ms?.[player.player_index]!==undefined&&
        <Copy small muted><TurnClock deadline={match.bank_deadlines?.[player.player_index]} serverTime={match.server_time}
          bankMs={match.time_banks_ms[player.player_index]}/></Copy>}
      {friendCheckIn&&match.ready_player_indices?.includes(player.player_index)&&<Copy small muted>{copyText('Ready')}</Copy>}
      {player.active===false&&<Copy small muted>{copyText("Left")}</Copy>}
      {turns.includes(player.player_index)&&!waiting&&!over&&!waitingForOpponents&&<Copy small style={{color:colors.accent,fontWeight:'700'}}>{copyText('Current turn')}</Copy>}
      {!singlePlayer&&player.user_id&&player.user_id!==p.account?.id&&player.active!==false&&<Row>{owner&&waiting&&!checkingIn&&!awaitingRematch&&!randomOpponent&&<Button icon={<NavigationGlyph kind="trash"/>} danger compact onPress={()=>run(()=>p.actions.removePlayer(player.user_id!))}>{copyText("Remove")}</Button>}</Row>}
    </Card>;})}</Row>
    {conflict&&<Notice error>{conflict.message}</Notice>}
    {conflict&&<Button icon={<NavigationGlyph kind="earlier"/>} danger disabled={sendingMove} onPress={()=>setConfirm('resolve')}>{copyText("Use server version…")}</Button>}
    {singlePlayer&&!waiting&&(canResignPractice||canDeletePrivate||canPlayAgain)&&<Row>
      {canResignPractice&&<Button icon={<NavigationGlyph kind="flag"/>} danger onPress={()=>setConfirm('resign')}>{copyText('Resign')}</Button>}
      {canDeletePrivate&&<Button icon={<NavigationGlyph kind="trash"/>} danger disabled={deleteDisabled} onPress={()=>setConfirm('delete')}>{t('ui.action.delete','Delete')}</Button>}
      {playAgainButton}
    </Row>}
    {singlePlayer&&<RemoveSavedMatch match={match} onRemoved={()=>navigate('matches')}/>}
    {!singlePlayer&&pending>0&&<Notice>{copyText("Your move is saved and waiting for server confirmation. The board stays paused so another action cannot conflict with it.")}</Notice>}
    {!showJoinAboveRoster&&termsAndActions}
    {!participant&&invitation}
    {waiting&&!checkingIn&&!singlePlayer&&!randomOpponent&&!awaitingRematch&&owner&&code&&inviteUrl&&
      <PreviousOpponents key={sharingScope} match={match}/>}
    {hasInstructions&&<Row><View style={{flex:1}}/><Button icon={<NavigationGlyph kind="help"/>} compact secondary onPress={()=>setHelp(true)}>{t('ui.game.rules','How to play')}</Button></Row>}
    </View>;
  if(declined)return <Card><Title>{gameTitle}</Title><Notice>{copyText('Rematch declined. Any stakes were returned.')}</Notice>
    <Button icon={<NavigationGlyph kind="back"/>} secondary onPress={()=>navigate('matches')}>{copyText('Matches')}</Button>{shareButton()}</Card>;
  // A single submission can finish several computer turns. The stored match
  // ends before the board finishes presenting those turns in sequence.
  const showingFinalBoard=over&&(playedWhileOpen.current!==voteMatchScope||p.replayIndex!==null||
    !game?.declarative_ui||!message||rendererError||match.awaitingHandoff||(paintedLive?.final&&paintedCount===match.move_count));
  const showBoardOutcome=match.end_reason!=='timed_out'||Boolean(match.outcome);
  const localOutcome=over&&singlePlayer&&!dailySeed&&match.players.length>1?matchOutcome(match,null)?.kind:undefined;
  const localCompetition=localOutcome==='winner'||localOutcome==='draw'||localOutcome==='defeat';
  const iconOnlyShare=localCompetition&&(frame?.width??width)<520;
  const board=(reactions:ReactNode)=><View testID={over?'finished-match':undefined} style={[fittedBoard?styles.fill:styles.unfitted,chat&&!fittedBoard&&styles.fill,chatFullscreen&&styles.hidden]}>
    {retrying&&<Notice busy role="status">{copyText('The server is busy. Retrying automatically…')}</Notice>}
    {(waiting||missedCheckIn)&&details}
    {community&&!waiting&&!over&&<Row testID="community-turn" style={{paddingHorizontal:14,paddingVertical:6,backgroundColor:colors.surface}}>
      <Copy small muted>{seat?copyText('Community match · You play as Player {v0}',{v0:seat.player_index+1}):copyText('Community match')}</Copy>
      {seat?<Copy accessibilityLiveRegion="polite" style={{color:yourTurn?colors.accent:colors.blue,fontWeight:'700'}}>{communityTurnLabel}</Copy>
        :<Button compact secondary onPress={openAccount}>{communityTurnLabel}</Button>}
    </Row>}
    {hint&&<Row style={{paddingHorizontal:12,paddingVertical:6,backgroundColor:colors.surface}}>
      <View style={{flex:1,minWidth:100}} accessibilityLiveRegion="polite">
        {!savingPrivateHint&&hint.suggestion?.label&&<Copy style={{fontWeight:'700'}}>{hint.suggestion.label}</Copy>}
        <Copy>{hint.phase==='ask'?copyText('See what the computer would play?'):
          hint.phase==='confirm'?copyText('Play this move?'):hint.phase==='animating'?copyText('Preview'):copyText('Loading…')}</Copy>
      </View>
      {hint.phase!=='saving'&&<Button compact secondary onPress={cancel}>{copyText('Cancel')}</Button>}
      {(hint.phase==='ask'||hint.phase==='confirm')&&<Button compact testID="hint-proceed" onPress={proceed}>
        {hint.phase==='ask'?copyText('Preview'):copyText('Play')}
      </Button>}
    </Row>}
    {showingFinalBoard&&
      <Row testID="finished-board-actions" style={{paddingHorizontal:14,paddingVertical:6,justifyContent:'space-between',backgroundColor:colors.surface,flexWrap:localCompetition?'nowrap':'wrap'}}>
        {showBoardOutcome&&(!singlePlayer||localCompetition)&&<MatchOutcome match={match} testID="finished-board-outcome" compact={localCompetition}/>}
        {singlePlayer&&match.dailySeed&&!menuOpen&&<DailySeedBanner match={match} showReturn/>}
        {playAgainButton}{shareButton(iconOnlyShare)}
      </Row>}
    {showingFinalBoard&&!match.club_match&&!community&&p.account&&playedWhileOpen.current===voteMatchScope&&<GameVoteCard key={voteMatchScope} match={match} gameTitle={gameTitle}/>}
    {singlePlayer&&waiting?owner&&<Card testID="private-start-card"><Button icon={<NavigationGlyph kind="play" color={colors.ink}/>} disabled={p.loading||Boolean(match.cloud_pending)||!p.network||!game?.allowed_player_counts.includes(activePlayers)} onPress={()=>run(()=>p.actions.matchAction('start'))}>{t('ui.match.start_match','Start match')}</Button></Card>
      :awaitingRematch?<Card><Title small>{copyText('Waiting for rematch confirmation')}</Title><Copy muted>{copyText('The match starts once every original player accepts the stake.')}</Copy></Card>
      :randomOpponent&&waiting?<Card style={{padding:24,borderColor:colors.accent}}>
        <Title>{copyText("Waiting for opponents")}</Title>
        {seatCount}
        {participant&&<>
          {computerPractice&&<Copy>{copyText('You’ll get a notification when the match starts. You can practice or play another game while you wait.')}</Copy>}
          {waitingActions}
        </>}
      </Card>
      // The invite lobby is already in details. Its board has no state until play starts.
      :waiting||missedCheckIn?null
      :match.awaitingHandoff&&feedbackText?<Card style={{alignItems:'center',padding:40}}>
        <Title small>{feedbackText}</Title>
        <Button onPress={p.actions.dismissLocalTurnFeedback}>{copyText("Pass the device")}</Button>
      </Card>
      :match.awaitingHandoff?<Card style={{alignItems:'center',padding:40}}>
        <Title small>{handoffPlayer?copyText('{v0} should hold the device',{v0:handoffPlayer.name}):copyText('Pass the device')}</Title>
        {handoffNotice&&<Copy>{handoffNotice}</Copy>}
        <Copy muted>{handoffPlayer?copyText('Everyone else should look away.'):copyText('The next player’s board stays hidden until they are ready.')}</Copy>
        <Button onPress={()=>run(()=>p.actions.revealLocal())}>{copyText('I’m ready')}</Button>
      </Card>
      :(game?.declarative_ui&&message||sendingMove)?<View testID={game?.declarative_ui&&message?'game-stage':undefined} {...(Platform.OS==='web'&&paintedCount!==null&&!preview&&p.replayIndex===null?{dataSet:{paintedMoveCount:String(paintedCount)}}:{})} style={[{backgroundColor:colors.surface,width:'100%',minWidth:0},fittedBoard&&{flex:1,minHeight:0}]} onLayout={event=>{if(fittedBoard){const {width,height}=event.nativeEvent.layout;if(width>0&&height>0)setFrame({width,height});}}}>
        <View ref={boardInput} pointerEvents={locked?'none':'auto'} accessibilityElementsHidden={locked}
          importantForAccessibility={locked?'no-hide-descendants':'auto'} style={!game?.declarative_ui||!message?undefined:boardFrame?{...boardFrame,alignSelf:'center',marginVertical:'auto'}:fittedBoard?{flex:1,minHeight:0}:undefined}>
          {game?.declarative_ui&&message?<GameRenderer
            privateHandoff={savingPrivateHint?'savingHint':privatePass?'enabled':undefined}
            pendingTurnLabelId={pendingTurnLabelId} movePreview={!!preview} suppressAutoAdvance={!!hint} identity={game} spec={game.declarative_ui} movePulse={game.match_display?.move_pulse} message={message} showToolbar={false} menuActionId={menuActionId} onMenuActionChange={menuActionId?setMenuAction:undefined} showDestinationsAfterSelection={showDestinations} publicView={game.all_state_public===true} omitPieceId={hasInstructions?display?.instructions_piece:undefined} boardPresentation={boardPresentation} frameHeight={fittedBoard?(boardFrame?.height??frame?.height):undefined} fillFrame={Boolean(boardFrame)} fullscreen={focused} soundEnabled={Platform.OS==='web'&&soundEnabled} presentationHistory={p.actions.presentationHistory()} contextKey={`${p.account?.id||'visitor'}:${match.id}:${game.version}`} onMove={submit} onAnimationStateChange={history.onAnimationStateChange} onInputPendingChange={history.onInputPendingChange} onScene={onBoardScene} onError={(error,stage)=>{if(hint)cancel();history.stopPlayback();setRendererError(error.message);reportGameFailure(error,stage);}}/>
            :<Empty>{copyText("Loading the match’s saved game version…")}</Empty>}
        </View>
        {sendingMove&&<View testID="sending-move" style={[styles.moveOverlay,Boolean(game?.declarative_ui&&message)&&StyleSheet.absoluteFill]} accessible accessibilityRole="progressbar"
          accessibilityLabel={copyText('Sending move…')} accessibilityLiveRegion="polite">
          <View style={styles.moveSpinner}><ActivityIndicator color={colors.accent} size="large"/></View>
        </View>}
      </View>:<Empty>{copyText("Loading the match’s saved game version…")}</Empty>}
    {!community&&reactions}
    {rendererError&&<Notice error>{rendererError}</Notice>}
    {computerSetup?.scope===sharingScope&&<ComputerDifficultyDialog onClose={()=>setComputerSetup(null)}
      onChoose={difficulty=>{
        setComputerSetup(null);
        if(computerSetup.kind==='practice')void practiceWhileWaiting(difficulty);
        else void playAgain(difficulty);
      }}/>}

    {history.error&&history.error!==p.error&&<Notice error>{history.error}</Notice>}
    <Dialog drawer instant drawerFooter={menuFooter} visible={menuOpen} title={copyText('Match menu')} onClose={onCloseMenu} onDismiss={()=>{onMenuDismissed?.();finishComputerSetupTransition('menu');}} wide>
      {menuActionId&&menuAction&&!locked&&p.replayIndex===null&&match.status==='ongoing'&&!match.awaitingHandoff&&
        <Button secondary testID="match-game-action" onPress={()=>{onCloseMenu?.();menuAction.press();}}>{menuAction.label}</Button>}
      {menuHeader}{menuExtras}
      {!over&&hasVacantSeats&&participant&&waitingActions}
    </Dialog>
    <Dialog instant compact={width<400||height<500} visible={detailsOpen||help||Boolean(confirm)} title={confirm
      ?confirm==='resolve'?copyText("Use server version?"):confirm==='delete'?copyText('Delete this match?')
        :confirm==='resign'||multiplayerResign?copyText('Resign this match?'):copyText('Leave this match?')
      :help?t('ui.game.rules','How to play'):copyText('Match details')}
      onDismiss={()=>finishComputerSetupTransition('details')}
      onClose={()=>{if(confirm)setConfirm('');else if(help)setHelp(false);else onCloseDetails();}}>
      {confirm==='resign'?<>
      <Copy>{copyText('This ends the match and records a loss.')}</Copy>
      <Button icon={<NavigationGlyph kind="flag"/>} danger onPress={()=>run(async()=>{await p.actions.resignPractice(match.id);setConfirm('');})}>{copyText('Resign')}</Button>
      </>:confirm==='delete'?<>
      <Copy>{copyText('This deletes your match from your account and this device.')}</Copy>
      <Button icon={<NavigationGlyph kind="trash"/>} danger disabled={deleteDisabled} onPress={deletePrivateMatch}>{t('ui.action.delete','Delete')}</Button>
      </>:confirm?<>
      <Copy>{confirm==='resolve'?copyText("Your pending branch will be kept in an archive before loading the server board."):removalExplanation(match,false,owner)}</Copy>
      {confirm==='leave'&&!waiting&&!over&&match.pending_leave_payout!==null&&match.pending_leave_payout!==undefined&&<Copy>{copyText("Your payout:")} {tokenCountLabel(match.pending_leave_payout)}</Copy>}
      <Button icon={<NavigationGlyph kind={confirm==='resolve'?'earlier':'leave'}/>} danger disabled={confirm==='resolve'?sendingMove:leaveDisabled} onPress={()=>run(async()=>{if(confirm==='resolve')await p.actions.resolveConflict(match.id);else if(waiting||over){await p.actions.leaveMatch();navigate('matches');}else if(match.pending_leave_player_id)await p.actions.leaveMatch();else{await p.actions.matchAction('maybeLeave');return;}setConfirm('');})}>{confirm==='resolve'?copyText("Use server version"):!waiting&&!over&&!match.pending_leave_player_id?copyText("Preview leaving"):copyText("Confirm leaving")}</Button>
      </>:help&&game?<GameInstructions game={game} summaryFirst/>:<>
        {details}
        <Row>{shareButton()}</Row>
        {Platform.OS==='web'&&<View style={{gap:6}}><Button icon={<NavigationGlyph kind={soundEnabled?'sound':'muted'}/>} testID="match-sound-toggle" compact secondary selected={soundEnabled} disabled={!soundPreferenceLoaded} onPress={toggleGameSounds}>{soundEnabled?copyText('Sound on'):copyText('Sound off')}</Button><Copy small muted>{copyText('Sound effects are quiet and only play for new moves.')}</Copy></View>}
      </>}
    </Dialog>
  </View>;
  return <MatchReactions key={sharingScope} match={match} openChat={openChat} closeChat={closeChat}>
    {(reactions,picker)=><View style={[(fittedBoard||chat)&&styles.fill,sideChat&&{flexDirection:getDirection()==='rtl'?'row-reverse':'row'}]}>
      {board(reactions)}
      {chat&&<View testID="match-chat" style={[styles.chat,{backgroundColor:colors.background,borderColor:colors.border},chatFullscreen?styles.fill:sideChat?
        {width:chatWidth,borderLeftWidth:StyleSheet.hairlineWidth}:styles.bottomChat]}>
        {chat(picker,(sideChat?chatWidth:width)<360)}
      </View>}
    </View>}
  </MatchReactions>;
}
const styles=StyleSheet.create({
  fill: {flex:1, minWidth:0, minHeight:0},
  hidden: {display:'none'},
  unfitted: {gap:22, minWidth:0},
  chat: {minWidth:0, minHeight:0, overflow:'hidden', flexShrink:0},
  bottomChat: {flexBasis:'40%', minHeight:204, borderTopWidth:StyleSheet.hairlineWidth},
  moveOverlay: {alignItems:'center', justifyContent:'center', zIndex:1},
  moveSpinner: {padding:12, borderRadius:30, backgroundColor:colors.surface},
});

export {preparePresentationRuntime};
