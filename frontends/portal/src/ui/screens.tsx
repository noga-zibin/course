import {afterPaint,markWebStartupPaint} from '../platform/startup-paint';
import {SpeedMatchOptions,defaultSpeedOptions,speedTiming} from './SpeedMatchOptions';
import {TournamentMode} from './Tournament';
import {ActiveTournaments,PastTournaments,type PersonalTournaments} from './PersonalTournaments';
import {playModeVisible} from '../core/presentation';
import type {ComputerDifficulty} from '../core/computer-difficulty';
import {ComputerDifficultyDialog} from './ComputerDifficulty';
import {PassAndPlayDialog} from './PassAndPlay';
import {PageBoundary} from './PagedScrollView';
import {carouselCard,carouselProps,useCarouselViewport} from './match-carousel';
import {removalExplanation} from './match-removal';
import {DailyPuzzleCard} from './DailyPuzzle';
import {DailySeedCard} from './DailySeed';
import {useReadVisibleTurns,type TurnLabels} from './useReadNotifications';
import {PresenceDot} from './Presence';
import {GameCardRating, GameRating} from './GameVote';
import {GameLeaderboard} from './Daily';
import {visibleErrorMessage} from '../core/account-scope';
import {ApiError, OfflineReadError} from '../core/api';
import {copyText,getDirection,getLocale,moveCountLabel,playerCountLabel,playerText,tokenCountLabel} from '../platform/i18n';
import React, {createContext, useCallback, useContext, useEffect, useMemo, useRef, useState} from 'react';
import {FlatList, Platform, Pressable, StyleSheet, View, useWindowDimensions} from 'react-native';
import {categoryKey, CAROUSEL_PAGE_SIZE, portal} from '../core';
import type {Game, GameCarousel, Match, MatchRow} from '../core/types';
import {Button, Card, Choices, Copy, Dialog, Empty, LoadingSpinner, Notice, Row, Title, colors, usePendingAction} from './components';
import {text, useApp} from './context';
import {MatchCodeEntry} from './MatchCode';
import {MatchOutcome} from './MatchOutcome';
import {GameInstructions} from './GameInstructions';
import {walkthroughOf} from '../game/walkthrough';
import {tutorialScript} from '../game/tutorial';
import {matchGameName} from './match-game';
import {AgentTeaser} from './PersonalAgent';
import {GameSearch} from './GameSearch';
import {FunParty} from './FunParty';
import {CatalogCovers, CoversContext, GameCover, GameDetailCover} from './GameCover';
import {matchKind, matchRow, matchSection, multiplayerMatches, singlePlayerMatches, waitingForRandomOpponents, type MatchSection} from './match-kind';
import {breakdownByKind, bulkIdentity, eligibleBulkTargets, matchBulkEligible, type BulkTarget} from './match-bulk-delete';
import {readLocalUiTest} from '../platform/legacy';
import {RemoveSavedMatch} from './RemoveSavedMatch';
import {resizedCarouselOffset, type CatalogViewport} from './catalog-viewport';
import type {CoverTask} from './cover-queue';

function useText() {const {p} = useApp(); return (key: string, fallback: string) => text(p,key,fallback);}
const regularCard = {cover:132, padding:18, gap:12, actionGap:16, justifyContent:'flex-start'} as const;
const compactCard = {cover:108, padding:12, gap:6, actionGap:8, justifyContent:'space-between'} as const;
type CardLayout = typeof regularCard | typeof compactCard;

function GameCard({game, width, height, layout, wide}: {game: Game; width: number; height: number; layout: CardLayout; wide: boolean}) {
  const {p,openGame,run} = useApp();
  const details = copyText('Game details');
  const showDetails = () => run(() => openGame(game.id,game.game_code));
  const cover = <GameCover uri={game.cover_url?new URL(game.cover_url,p.baseUrl).href:undefined} label={playerText(game.name)} height={layout.cover}/>;
  const summary = <>
    <Copy accessibilityRole="header" numberOfLines={2} style={s.gameCardTitle}>{game.name}</Copy>
    <Copy small muted numberOfLines={3}>{game.description}</Copy>
    {Boolean(game.allowed_player_counts?.length)&&<Copy small numberOfLines={1} style={{color:colors.blue}}>{playerCountLabel(game.allowed_player_counts.length===1?game.allowed_player_counts[0]:[...game.allowed_player_counts].sort((a,b)=>a-b).join(', '))}</Copy>}
    <GameCardRating gameId={game.id} ratable={game.renderer_type!=='html'}/>
  </>;
  return <Card style={wide ? {width,flexDirection:'row',alignItems:'center',padding:layout.padding}
    : [s.gameCard,{width,height,paddingVertical:layout.padding,gap:layout.actionGap}]}>
    <Pressable android_ripple={{color:'#465572'}} accessibilityRole="link" accessibilityLabel={playerText(game.name)} onPress={showDetails}
      style={({pressed})=>[wide ? {flex:1,flexDirection:'row',alignItems:'center',gap:18}
        : {flex:1,gap:layout.gap,justifyContent:layout.justifyContent},{opacity:pressed?.75:1}]}>
      {wide ? <>
        <View style={{width:224}}>{cover}</View>
        <View style={{flex:1,minWidth:0,gap:6}}>{summary}</View>
      </> : <>{cover}{summary}</>}
    </Pressable>
    <Row><Button compact label={`${details}: ${game.name}`} onPress={showDetails}>{details}</Button></Row>
  </Card>;
}

const GAME_CARD_WIDTH = 265;
const MIN_GAME_CARD_WIDTH = 240;
const GAME_CARD_GAP = 14;
// Reserve the same height before mounting and while ratings load. The button
// uses 20 points of chrome plus one line, alongside two title and five metadata lines.
const gameCardHeight = (fontScale: number, layout: CardLayout) =>
  2 + 2 * layout.padding + layout.cover + 4 * layout.gap + layout.actionGap + 20
  + Math.ceil((20 + 2 * 26 + 5 * 20) * Math.max(1,fontScale));
const CATALOG_COVER_RETRY_DELAYS = [2500, 5000, 10000];

type GameRowKind = GameCarousel | 'savedGames';

function GameCarouselRow({kind, title, viewport, rowIndex, onlyPersonalRow}: {rowIndex: number; kind: GameRowKind; title: string; viewport: CatalogViewport; onlyPersonalRow?: boolean}) {
  const {p}=useApp();
  const savedGamesRow = kind === 'savedGames';
  const element = useRef<React.ComponentRef<typeof View>>(null);
  const list = useRef<FlatList<Game>>(null);
  const covers = useContext(CoversContext)!;
  const screen = useWindowDimensions();
  // The agent teaser above search takes up extra space on phones. Keep the
  // first personal row's actions in reach whether Favorites is present or not.
  const cardLayout = screen.width < 600 && p.personalAgent && (savedGamesRow || kind === 'recentGames')
    ? compactCard : regularCard;
  const cardHeight = gameCardHeight(screen.fontScale, cardLayout);
  const horizontalOffset = useRef(0);
  const layout = useRef<{y:number; height:number; width:number} | null>(null);
  const visible = useRef(false);
  const [near, setNear] = useState(false);
  // Keep the first two discovery rows and the legacy popular row mounted.
  // A tall challenge or large type can put them beyond the observer margin.
  // Cover downloads and deeper page requests still follow the viewport.
  const [revealedOnce, setRevealed] = useState(rowIndex < 2);
  const revealed = revealedOnce || rowIndex < 2 || kind === 'popularGames';
  const [rowWidth, setRowWidth] = useState(0);
  const [scrollOffset, setScrollOffset] = useState(0);
  const reportVisibility = useCallback((next: boolean) => {
    if (next === visible.current) return;
    visible.current = next;
    setNear(next);
    if (next) {
      setRevealed(true);
      if (Platform.OS === 'web' && layout.current) setRowWidth(layout.current.width);
    }
  }, []);
  const updateVisibility = useCallback(() => {
    const row = layout.current;
    reportVisibility(!!row && viewport.includes(row.y, row.height));
  }, [viewport, reportVisibility]);
  const observesElement = Platform.OS === 'web' && typeof IntersectionObserver === 'function';
  useEffect(() => {
    if (observesElement && element.current) {
      return viewport.observeElement(element.current as unknown as Element, reportVisibility);
    }
    updateVisibility();
    return viewport.subscribe(updateVisibility);
  }, [viewport, observesElement, reportVisibility, updateVisibility]);
  useEffect(() => {
    if (kind !== 'savedGames' && near && p.network) return p.actions.observeGamesCarousel(kind);
  }, [near, p.network, p.account?.id, p.actions, kind, savedGamesRow]);
  const games = kind === 'savedGames' ? p.savedGames
    : kind === 'recentGames' || kind === 'popularGames' ? p[kind] : p.categoryGames[kind] ?? [];
  // A lone personal game can share its row with its details, leaving the next
  // section in view. Keep stacked personal rows aligned as a grid.
  const cardsPerPage = Math.max(1, Math.floor((rowWidth + GAME_CARD_GAP) / (MIN_GAME_CARD_WIDTH + GAME_CARD_GAP)));
  const wide = !!onlyPersonalRow && games.length === 1 && !p.cursors[kind] && cardsPerPage >= 3;
  const cardWidth = wide ? rowWidth : cardsPerPage > 1 && games.length >= cardsPerPage
    ? (rowWidth + GAME_CARD_GAP) / cardsPerPage - GAME_CARD_GAP : GAME_CARD_WIDTH;
  const cardStep = cardWidth + GAME_CARD_GAP;
  const gameCardLayout = useCallback((_: ArrayLike<Game> | null | undefined, index: number) =>
    ({length: cardWidth, offset: index * cardStep, index}), [cardWidth, cardStep]);
  const uris = useMemo(() => games.map(game => game.cover_url ? new URL(game.cover_url,p.baseUrl).href : null),
    [games,p.baseUrl]);
  useEffect(() => covers.row(kind, () => {
    const measured = layout.current;
    const top = measured?.y ?? (p.account ? 210 : 390) + rowIndex * (cardHeight + 84);
    const width = measured?.width || Math.min(screen.width,1240) - (screen.width < 600 ? 28 : 56);
    // Each row starts with a heading, then the cover at the top of its card.
    const visible = viewport.intersectsCover(top + 56, screen.height);
    if (!savedGamesRow && !games.length && p.network && p.cursors[kind] === undefined) {
      return [{key:`summary:${kind}:${p.loading}`, visible,
        load: () => p.actions.prefetchGamesCarousel(kind as GameCarousel).catch(error => {
          if (error instanceof ApiError && error.status === 504) return 'retry' as const;
          if (error instanceof TypeError && !(error instanceof OfflineReadError)) return 'transport-error' as const;
          throw error;
        })}];
    }
    const left = horizontalOffset.current;
    // On the web, warm the next card in either direction and nearby rows.
    // Deep offscreen covers can wait for a scroll instead of competing with startup.
    const nearViewport = viewport.intersectsCover(top + 56, screen.height, true);
    const tasks = uris.flatMap<CoverTask>((uri,index) => {
      const x = index * cardStep;
      const inView = visible && x < left + width && x + cardWidth > left;
      const nearby = nearViewport && x < left + width + cardStep && x + cardWidth > left - cardStep;
      return uri && (Platform.OS !== 'web' || nearby) ? [{key:uri, visible:inView,
        visibleRetryDelays:CATALOG_COVER_RETRY_DELAYS,
        load:(signal:AbortSignal) => covers.load(uri,signal,inView)}] : [];
    });
    const cursor = p.cursors[kind];
    // Warm one continuation in the background. The list's viewability and
    // end-reached handlers request deeper pages as the player browses the row.
    if (cursor && p.network && !savedGamesRow) tasks.push({key:`page:${kind}`, visible:false,
      load:() => p.actions.loadMoreGames(kind as GameCarousel)});
    return tasks;
  }), [covers,kind,savedGamesRow,p.actions,p.network,p.cursors,p.loading,p.account,rowIndex,screen.width,screen.height,
    games.length,uris,viewport,cardHeight,cardWidth,cardStep]);
  const loadMore = () => {if (near && p.cursors[kind]) void (savedGamesRow ? p.actions.loadMore('savedGames') : p.actions.loadMoreGames(kind as GameCarousel)).catch(()=>{});};
  const prefetch = useRef({loadMore, index: 0});
  const pageSize = p.presentation?.carouselPageSize ?? CAROUSEL_PAGE_SIZE;
  prefetch.current = {loadMore, index: games.length >= pageSize ? games.length - pageSize / 2 - 1 : Infinity};
  const onViewableItemsChanged = useRef(({viewableItems}: {viewableItems: {index?: number | null}[]}) => {
    const {index, loadMore} = prefetch.current;
    if (viewableItems.some(item => typeof item.index === 'number' && item.index >= index)) loadMore();
  }).current;
  const viewabilityConfig = useRef({itemVisiblePercentThreshold: 50}).current;
  const hidden = !games.length && (p.cursors[kind] !== undefined || !p.network);
  const scrollLimit = games.length * cardStep - GAME_CARD_GAP - rowWidth;
  const showNavigation = Platform.OS === 'web' && revealed && rowWidth > 0 && scrollLimit > 2;
  const rtl = getDirection() === 'rtl';
  const previousStep = useRef(cardStep);
  React.useLayoutEffect(() => {
    const oldStep = previousStep.current;
    previousStep.current = cardStep;
    if (Platform.OS !== 'web' || oldStep === cardStep || !horizontalOffset.current) return;
    const scroller: HTMLElement | undefined = list.current?.getScrollableNode();
    if (!scroller) return;
    const offset = resizedCarouselOffset(horizontalOffset.current, oldStep, cardStep, scrollLimit);
    scroller.scrollLeft = rtl ? -offset : offset;
    horizontalOffset.current = offset;
    setScrollOffset(offset);
  }, [cardStep, scrollLimit, rtl]);
  const stepPage = (direction: -1 | 1) => {
    const scroller: HTMLElement | undefined = list.current?.getScrollableNode();
    scroller?.scrollBy({left: cardsPerPage * cardStep * direction * (rtl ? -1 : 1), behavior: 'smooth'});
  };
  return <View ref={element} {...(Platform.OS==='web'?{dataSet:{bugCaptureRow:'true'}}:{})}
    style={hidden ? {height:1,marginBottom:-23} : {gap:22}} onLayout={event=>{
    layout.current=event.nativeEvent.layout;
    if(Platform.OS==='web'&&visible.current)setRowWidth(event.nativeEvent.layout.width);
    covers.schedule();
    if (!observesElement) updateVisibility();
  }}>
    {!hidden && <><Row style={{justifyContent:'space-between',flexWrap:'nowrap',minHeight:Platform.OS==='web'?40:undefined}}>
      <Title small>{title}</Title>
      {Platform.OS==='web'&&<View style={{width:84,flexShrink:0,alignItems:'flex-end'}}>
      {showNavigation&&<Row style={{flexWrap:'nowrap'}}>
        <Button compact secondary label={copyText('Previous page')} testID={`catalog-previous-${kind}`} disabled={scrollOffset<=2} onPress={()=>stepPage(-1)}>
          {rtl?'›':'‹'}
        </Button>
        <Button compact secondary label={copyText('Next page')} testID={`catalog-next-${kind}`} disabled={scrollOffset>=scrollLimit-2} onPress={()=>stepPage(1)}>
          {rtl?'‹':'›'}
        </Button>
      </Row>}
      </View>}
    </Row>
    {revealed && games.length ? <FlatList ref={list} testID={kind} horizontal keyboardShouldPersistTaps="handled"
      scrollEventThrottle={32} onScroll={event=>{
        horizontalOffset.current=Math.abs(event.nativeEvent.contentOffset.x);
        if(Platform.OS==='web')setScrollOffset(horizontalOffset.current);
        covers.schedule();
      }}
      data={games} keyExtractor={game=>game.id}
      renderItem={({item})=><GameCard game={item} width={cardWidth} height={cardHeight} layout={cardLayout} wide={wide}/>}
      ItemSeparatorComponent={GameCardSeparator} getItemLayout={gameCardLayout}
      viewabilityConfig={viewabilityConfig} onViewableItemsChanged={onViewableItemsChanged}
      onEndReachedThreshold={0.35} onEndReached={loadMore}/>
      : <View style={{height:cardHeight}} accessibilityState={{busy:near}}>
          {revealed && !games.length && <Copy muted testID={`catalog-loading-${kind}`}>{text(p,'ui.action.loading','Loading games…')}</Copy>}
        </View>}</>}
  </View>;
}

function GameCardSeparator() {return <View style={{width:GAME_CARD_GAP}}/>;}

export function Catalog({viewport,onAgent}: {viewport: CatalogViewport;onAgent?:()=>void}) {
  const {p,navigate,openAccount} = useApp(), t=useText();
  useEffect(()=>{if(Platform.OS==='web')return afterPaint(()=>markWebStartupPaint('catalog'));},[]);
  const settings=p.presentation;
  const favoritesEnabled=!!p.account&&settings?.showFavorites!==false;
  const recentEnabled=!!p.account&&settings?.showRecent!==false;
  const favorites=favoritesEnabled&&p.savedGames.length>0;
  const recent=recentEnabled&&p.recentGames.length>0;
  const favoritesTitle=t('ui.games.favorites','Favorites');
  const recentTitle=t('ui.games.recent','Recently played');
  const publicRowsReady=p.catalogRowsReady||p.gameCategories.length>0||p.popularGames.length>0;
  const categories=p.gameCategories.filter(row=>row.has_games!==false && (p.network||p.categoryGames[categoryKey(row.id)]?.length));
  const personalRowCount=Number(favorites)+Number(recent);
  const covers=useMemo(()=>new CatalogCovers(),[p.baseUrl,p.account?.id,p.network]);
  useEffect(()=>()=>covers.close(),[covers]);
  useEffect(()=>viewport.subscribe(covers.schedule),[viewport,covers]);
  return <CoversContext.Provider value={covers}>
    {p.account?.theme==='fun'&&<FunParty/>}
    {onAgent&&<AgentTeaser open={onAgent}/>}
    <Copy muted>{copyText('Play against computers, pass the device, or invite friends.')}</Copy>
    {settings?.showSearch!==false&&<GameSearch/>}
    {!p.account && settings?.showWelcome!==false && <Card><Title small>{t('ui.auth.welcome','Make yourself at home')}</Title><Copy muted>{t('ui.portal.login_note','Log in or continue as a guest to create and join matches.')}</Copy><Row><Button onPress={openAccount}>{t('ui.auth.log_in','Log in / continue as guest')}</Button><Copy small muted>{copyText('Your account keeps every match saved in the cloud.')}</Copy></Row></Card>}
    {favorites&&<GameCarouselRow viewport={viewport} rowIndex={0} kind="savedGames" title={favoritesTitle} onlyPersonalRow={!recent}/>}
    {recent&&<GameCarouselRow viewport={viewport} rowIndex={favorites?1:0} kind="recentGames" title={recentTitle} onlyPersonalRow={!favorites}/>}
    {/* The challenge changes height as it loads. Keep the personal actions above it. */}
    {p.account && p.network && <DailyPuzzleCard key={`puzzle-${p.account.id}`}/>}
    {p.account && p.network && <DailySeedCard key={`challenge-${p.account.id}`} covers={covers}/>}
    {publicRowsReady ? <>
      {categories.map((row,index) =>
        <GameCarouselRow viewport={viewport} key={row.id} rowIndex={index+personalRowCount} kind={categoryKey(row.id)} title={row.titles?.[p.locale]??(row.custom?copyText(row.title):t(`ui.games.category.${row.id}`,row.title))}/>)}
      {!p.gameCategories.length && p.popularGames.length>0 &&
        <GameCarouselRow viewport={viewport} rowIndex={personalRowCount} kind="popularGames" title={t('ui.games.popular','Popular games')}/>}
      {settings?.showProposal!==false&&<Card>
        <Title small>{t('ui.proposal.title','Have a game idea?')}</Title>
        <Row><Button secondary onPress={()=>navigate('build')}>{t('ui.proposal.submit','Build a game')}</Button></Row>
      </Card>}
      {Platform.OS === 'web' && <a href="/privacy" style={{color:colors.blue,alignSelf:'flex-start'}}>{copyText('Privacy')}</a>}
    </> : <Copy muted accessibilityLiveRegion="polite" testID="catalog-loading">{t('ui.action.loading','Loading games…')}</Copy>}
  </CoversContext.Provider>;
}

type PlayMode = 'computer' | 'online' | 'pass' | 'random' | 'community';

export function GameDetail({viewportHeight}: {viewportHeight:number}) {
  const {p,run,openAccount,showSelectedMatch,callGame,navigate,scrollContentTo} = useApp(),t=useText();
  const {width}=useWindowDimensions();
  // Catalog cards already include the available player counts. A player can
  // set up a match while the full, version-checked package is downloading.
  const summary=!p.selectedGame && [p.games,p.popularGames,p.savedGames,p.recentGames,...Object.values(p.categoryGames)]
    .map(games=>games.find(item=>item.id===p.selectedGameId)).find(item=>item?.renderer_type==='declarative'&&item.allowed_player_counts?.length);
  const game=p.selectedGame||summary||null;
  const creating=useRef<{mode:PlayMode}|null>(null);
  const favoriteWorking=useRef(false);
  const [favoriteSaving,setFavoriteSaving]=useState(false);
  const [favoriteOverride,setFavoriteOverride]=useState<{scope:string;gameId:string;value:boolean}|null>(null);
  const [stake,setStake]=useState(0),[speed,setSpeed]=useState(0);
  const [clockOptions,setClockOptions]=useState(defaultSpeedOptions);
  const [clockHelp,setClockHelp]=useState(false);
  const timing=speedTiming(speed,clockOptions);
  const [selectedPlayers,setSelectedPlayers]=useState<number|null>(null);
  const [optionsOpen,setOptionsOpen]=useState(false);
  const [onlineSetup,setOnlineSetup]=useState(false);
  const [computerSetup,setComputerSetup]=useState<'choose'|ComputerDifficulty|null>(null);
  const [passSetup,setPassSetup]=useState(false);
  const [setupError,setSetupError]=useState('');
  const [starting,setStarting]=useState<PlayMode|null>(null);
  const [ratingBracket,setRatingBracket]=useState<{scope:string;lower:number;upper:number}>();
  const [rulesExpanded,setRulesExpanded]=useState(false);
  const [lessonOpen,setLessonOpen]=useState<'tutorial'|'walkthrough'|null>(null);
  const [beginPlayFocus,setBeginPlayFocus]=useState(false);
  const playModeY=useRef(0);
  const bracketScope=JSON.stringify([p.baseUrl,p.account?.id,game?.id]);
  const showRandom=playModeVisible(p.presentation,game?.game_code,'randomOpponent');
  const bracketGameId=showRandom&&game?.allowed_player_counts.some(count=>count>1)?game.id:null;
  useEffect(()=>{
    if(!p.account||!p.network||!bracketGameId)return;
    let current=true;
    void p.actions.matchmakingBracket(bracketGameId).then(bounds=>{
      if(current&&Number.isSafeInteger(bounds.lower)&&Number.isSafeInteger(bounds.upper)){
        setRatingBracket({scope:bracketScope,...bounds});
      }
    }).catch(()=>{});
    return ()=>{current=false;};
  },[p.account?.id,p.network,p.actions,bracketGameId,bracketScope]);
  useEffect(()=>{setRulesExpanded(false);setSelectedPlayers(null);setLessonOpen(null);setBeginPlayFocus(false);},[game?.id]);
  useEffect(()=>{
    if(!beginPlayFocus||lessonOpen)return;
    const frame=requestAnimationFrame(()=>scrollContentTo?.(playModeY.current));
    const timer=setTimeout(()=>setBeginPlayFocus(false),4000);
    return ()=>{cancelAnimationFrame(frame);clearTimeout(timer);};
  },[beginPlayFocus,lessonOpen]);
  useEffect(()=>{
    if(creating.current?.mode==='computer'){creating.current=null;setStarting(null);}
    setOnlineSetup(false);setPassSetup(false);setComputerSetup(null);setSetupError('');
  },[game?.id,p.account?.id,p.accountGeneration,p.baseUrl]);
  useEffect(()=>{
    if(Platform.OS==='web')return;
    // A nested dynamic import makes Metro put the board and animation
    // libraries into the shared login entry, even for this native-only task.
    const idle=requestIdleCallback(()=>{
      void Promise.resolve().then(()=>(require('./MatchStage') as typeof import('./MatchStage')).preparePresentationRuntime()).catch(()=>{});
    });
    return ()=>cancelIdleCallback(idle);
  },[]);
  if(!game){
    if(p.selectedGameLoading)return <Empty>{copyText("Loading game…")}</Empty>;
    return <Card>
      <Copy>{copyText('This game is unavailable. Open it again to retry, or choose another game.')}</Copy>
      <Button secondary onPress={()=>navigate('games')}>{copyText('Back to games')}</Button>
    </Card>;
  }
  const favoriteScope=JSON.stringify([p.baseUrl,p.account?.id]);
  const isFavorite=favoriteOverride?.scope===favoriteScope&&favoriteOverride.gameId===game.id
    ? favoriteOverride.value : p.savedGames.some(saved=>saved.id===game.id);
  const favoriteLabel=isFavorite?t('ui.games.remove_from_favorites','Remove from favorites'):t('ui.games.add_to_favorites','Add to favorites');
  const toggleFavorite=()=>{
    if(!p.account){openAccount();return;}
    if(favoriteWorking.current)return;
    const desired=!isFavorite,scope=favoriteScope,gameId=game.id;
    favoriteWorking.current=true;
    setFavoriteSaving(true);
    setFavoriteOverride({scope,gameId,value:desired});
    void run(async()=>{
      try {
        await p.actions.saveGame(gameId,desired,game);
        setFavoriteOverride(current=>current?.scope===scope&&current.gameId===gameId?null:current);
      } catch(error) {
        setFavoriteOverride(current=>current?.scope===scope&&current.gameId===gameId?null:current);
        throw error;
      }
      finally { favoriteWorking.current=false; setFavoriteSaving(false); }
    });
  };
  const counts=[...game.allowed_player_counts].sort((a,b)=>a-b);
  const multiplayerCounts=counts.filter(count=>count>1);
  const defaultPlayers=multiplayerCounts.length?Math.min(...multiplayerCounts):counts[0];
  const players=selectedPlayers!==null&&counts.includes(selectedPlayers)?selectedPlayers:defaultPlayers;
  const solo=players===1;
  const computerAllowed=game.supported_match_kinds?.includes('computer')??true;
  const passAllowed=game.supported_match_kinds?.includes('pass_and_play')??true;
  const onlineAllowed=game.supported_match_kinds?.includes('multiplayer')??true;
  const communityAllowed=game.renderer_type!=='html'&&(solo?passAllowed:onlineAllowed)&&
    playModeVisible(p.presentation,game.game_code,'communityMatch');
  const randomAllowed=onlineAllowed&&!solo&&showRandom;
  const tournamentEligible=game.renderer_type!=='html'&&onlineAllowed&&multiplayerCounts.length>0;
  const showGiftCardTournament=Platform.OS==='web'&&playModeVisible(p.presentation,game.game_code,'tournament');
  const canChoose=(mode:PlayMode)=>mode==='community'?communityAllowed:mode==='random'?randomAllowed:
    mode==='pass'?passAllowed:!solo&&(mode==='computer'?computerAllowed:onlineAllowed);
  const columns=width>=1160?4:width>=600?2:1;
  const modeCard=columns>1?s.modeCard:undefined;
  const computerTitle=copyText('Play against the computer');
  const computerHints=game.match_display?.computer_setup_hint;
  const computerHint=computerHints?.[getLocale()]??computerHints?.en;
  const multiplayerTitle=copyText('Multiplayer');
  const passTitle=t('ui.practice.pass','Pass and play');
  const inviteLabel=copyText('Invite your friends to play');
  const randomLabel=copyText('Random opponent');
  // Keep the catalog key so older clients can pick up the clearer wording.
  const randomHint=ratingBracket?.scope===bracketScope
    ? copyText(
      'Find players with skills close to yours. Your rating range for this game is {v0}–{v1}.',
      {v0:ratingBracket.lower,v1:ratingBracket.upper},
      'Find opponents rated {v0}–{v1} in this game.',
    )
    : copyText('Find players with a similar rating in this game.');
  const start=async(mode:PlayMode,computerDifficulty?:ComputerDifficulty,names?:string[])=>{
    if(!p.account){openAccount();return;}
    if(creating.current||!canChoose(mode))return;
    const online=mode==='online',computer=mode==='computer';
    const attempt={mode};
    creating.current=attempt;
    setStarting(mode);
    if(computer&&computerDifficulty)setComputerSetup(computerDifficulty);
    if(online||computer)setSetupError('');
    try {
      if(online&&timing===undefined){
        setSetupError(copyText('Set a valid move limit or time bank. Extra time requires a bank.'));
        return;
      }
      if(online&&callGame&&!stake&&!timing){
        await callGame.start(game.id,players);
        setOnlineSetup(false);
        return;
      }
      const match=mode==='random'
        ? await p.actions.matchRandomOpponent(game.id,players)
        : mode==='community'
        ? await p.actions.matchCommunity(game.id,players)
        : online
        ? await p.actions.createMatch({game_id:game.id,match_kind:'multiplayer',target_player_count:players,bet_per_player:stake,...(timing?{timing}:{turn_seconds:null})})
        : await p.actions.startPractice(game.id,{humans:computer?1:players,computers:computer?players-1:0,computerDifficulty,names,
            ...(computer?{fromGameDetail:true}:{}),humanSeat:computer?Math.floor(Math.random()*players):0});
      if(computer){
        if(creating.current!==attempt)return;
        setComputerSetup(null);
        if(portal.getSnapshot().selectedMatch?.id!==match.id)return;
      }
      setOnlineSetup(false);
      setPassSetup(false);
      showSelectedMatch(match.id,match.invite_code);
    } catch(error) {
      if(computer){
        if(creating.current!==attempt)return;
        const message=visibleErrorMessage(error);
        setSetupError(message??'');
        setComputerSetup(message===null?null:'choose');
        return;
      }
      if(!online)throw error;
      setSetupError(visibleErrorMessage(error)??'');
    } finally {
      if(creating.current===attempt){creating.current=null;setStarting(null);}
    }
  };
  const chooseMode=(mode:PlayMode)=>{
    if(!p.account){openAccount();return;}
    if(creating.current||!canChoose(mode))return;
    if(mode==='online'){
      setSetupError('');
      setOptionsOpen(false);setStake(0);setSpeed(0);setClockOptions(defaultSpeedOptions);setClockHelp(false);
      setOnlineSetup(true);
    }else if(mode==='computer'){
      setSetupError('');
      setComputerSetup('choose');
    }else if(mode==='pass'&&!solo)setPassSetup(true);
    else return run(()=>start(mode));
  };
  // Reserve space for the first play action even when a phone title wraps to four lines.
  const compactHeader=width<600&&Boolean(game.cover_url)&&counts.length===1&&!solo&&passAllowed;
  const lessonButton=width<430?'narrow':true;
  const coverHeight=compactHeader?120:width<600?144:200;
  const modeShortcut=(mode:'pass'|'computer',label:string)=>(
    <Pressable testID={mode==='pass'?'game-detail-pass':'game-detail-solo-computer'}
      accessibilityRole="button" accessibilityLabel={label}
      accessibilityState={{disabled:Boolean(starting)}} disabled={Boolean(starting)}
      onPress={()=>chooseMode(mode)} style={({pressed,focused}:any)=>[
        {minHeight:Platform.OS==='web'?36:44,justifyContent:'center'},
        pressed&&{opacity:0.7},focused&&{outlineColor:colors.blue,outlineStyle:'solid',outlineWidth:2},
      ]}>
      <Copy small style={{color:colors.blue}}>{label}</Copy>
    </Pressable>
  );
  // Some localized summaries repeat an entire rules paragraph. Keep that
  // paragraph in the expanded instructions, including its original order.
  const summaryInRules=rulesExpanded&&[game.game_logic_rules,game.game_ui_rules].some(
    value=>typeof value==='string'&&value.trim()===game.description.trim());
  const modes=[
    computerAllowed&&!solo&&<Card key="computer" testID="play-computer" style={modeCard}><Title small>{computerTitle}</Title>
        {computerHint ? <><Copy muted>{computerHint}</Copy><Copy muted>{copyText('A game saved to your account.')}</Copy></>
          : <Copy muted>{players===2
            ? copyText('Play against one computer opponent. Your match is saved to your account, and your seat is chosen randomly.')
            : copyText('A match against computers, saved to your account. Your seat is chosen randomly.')}</Copy>}
        {!p.network&&!game.server_code&&<Copy small muted>{copyText('Connect once to download this game before playing offline.')}</Copy>}
        <View style={s.modeAction}><Button disabled={Boolean(starting)} onPress={()=>chooseMode('computer')}>{computerTitle}</Button></View>
    </Card>,
    onlineAllowed&&<Card key="online" testID="play-online" style={modeCard}>
        <Title small>{copyText('Play with friends')}</Title>
        <Copy muted>{copyText('Share an invite so friends can join. Turn notifications keep everyone up to date.')}</Copy>
        <View style={s.modeAction}><Button disabled={solo||Boolean(starting)} onPress={()=>chooseMode('online')}>{inviteLabel}</Button></View>
    </Card>,
    passAllowed&&<Card key="pass" testID="play-pass" style={modeCard}><Title small>{solo?copyText('Single player'):passTitle}</Title><Copy muted>{solo?copyText('A game saved to your account.'):copyText('Take turns with friends on one device.')}</Copy>
        {!p.network&&!game.server_code&&<Copy small muted>{copyText("Connect once to download this game before playing offline.")}</Copy>}
        <View style={s.modeAction}><Button disabled={Boolean(starting)} onPress={()=>chooseMode('pass')}>{solo?copyText('Start game'):passTitle}</Button></View>
    </Card>,
    randomAllowed&&<Card key="random" testID="play-random" style={modeCard}><Title small>{randomLabel}</Title><Copy muted>{randomHint}</Copy>
        <View style={s.modeAction}><Button disabled={Boolean(starting)||!p.network} onPress={()=>chooseMode('random')}>{starting==='random'?copyText('Finding a match…'):randomLabel}</Button></View>
    </Card>,
    communityAllowed&&<Card key="community" testID="play-community" style={modeCard}>
        <Title small>{copyText('Community match')}</Title>
        <Copy muted>{copyText('Play one shared match with everyone. The first legal move from your seat’s players counts.')}</Copy>
        <View style={s.modeAction}><Button disabled={Boolean(starting)||!p.network} onPress={()=>chooseMode('community')}>{starting==='community'?copyText('Opening match…'):copyText('Community match')}</Button></View>
    </Card>,
    tournamentEligible&&game.game_code&&
      <TournamentMode key="regular-tournament" code={game.game_code} tier="regular" style={modeCard}/>,
    tournamentEligible&&showGiftCardTournament&&game.game_code&&
      <TournamentMode key="gift-card-tournament" code={game.game_code} tier="gift_card" style={modeCard}/>,
  ].filter(Boolean);
  if(lessonOpen){
    const tutorial=lessonOpen==='tutorial';
    const walkthrough=tutorial?tutorialScript(game):walkthroughOf(game);
    if(!game.server_code||!game.declarative_ui||!walkthrough){
      return <Card>
        <Title small>{tutorial?copyText('Start tutorial'):t('ui.portal.walkthrough','Walkthrough')}</Title>
        <Copy accessibilityLiveRegion="polite">{p.selectedGameLoading
          ? t('ui.state.loading','Loading…')
          : tutorial?copyText('Game instructions are unavailable.'):t('ui.walkthrough.download','Download the latest version of this game to open its walkthrough.')}</Copy>
        <Row><Button compact secondary onPress={()=>setLessonOpen(null)}>{tutorial?copyText('Close'):t('ui.walkthrough.exit','Exit walkthrough')}</Button>
          {!p.selectedGameLoading&&<Button compact onPress={()=>run(()=>p.actions.selectGame(game.id))}>{t('ui.action.retry','Retry')}</Button>}</Row>
      </Card>;
    }
    const Lesson=tutorial?(require('./Tutorial') as typeof import('./Tutorial')).Tutorial
      :(require('./Walkthrough') as typeof import('./Walkthrough')).Walkthrough;
    return <Lesson key={JSON.stringify([bracketScope,game.version,p.locale,lessonOpen])} game={game} data={walkthrough} viewportHeight={viewportHeight}
      onExit={()=>setLessonOpen(null)}
      onBeginPlay={()=>{setLessonOpen(null);setBeginPlayFocus(true);}}/>;
  }
  const inviteActions=<>
    {setupError&&<Notice error>{setupError}</Notice>}
    <Button disabled={Boolean(starting)} onPress={()=>start('online')}>{copyText('Create invite')}</Button>
  </>;
  return <>
    <Card style={{borderTopWidth:3,borderTopColor:colors.purple,
      ...(compactHeader?{paddingVertical:14,gap:10}:{})}}>
      {game.cover_url
        ? <Row style={{flexWrap:'nowrap',alignItems:'stretch'}}>
            <View style={{flex:1,minWidth:0}}>
              <GameDetailCover uri={new URL(game.cover_url,p.baseUrl).href}
                label={playerText(game.name)} height={coverHeight}/>
            </View>
            {p.network && <DailyPuzzleCard key={game.id} gameId={game.id} height={coverHeight}/>}
          </Row>
        : p.network && <DailyPuzzleCard key={game.id} gameId={game.id}/>}
      <Row style={{justifyContent:'space-between',alignItems:'flex-start',flexWrap:'nowrap'}}>
        <View style={{flex:1,minWidth:0,gap:8}}>
          <Title>{game.name}</Title>
          {!summaryInRules&&<Copy muted>{game.description}</Copy>}
          {game.renderer_type!=='html'&&<GameRating gameId={game.id}/>}
          {counts.length===1&&<View>
            {passAllowed&&!solo
              ? modeShortcut('pass',`${playerCountLabel(counts[0])} · ${passTitle}`)
              : <Copy small style={{color:colors.blue}}>{playerCountLabel(counts[0])}</Copy>}
            {computerAllowed&&!solo&&modeShortcut('computer',`${copyText('Single player')} · ${computerTitle}`)}
          </View>}
        </View>
        {game.renderer_type!=='html'&&<Pressable testID="game-favorite-toggle" accessibilityRole="button" accessibilityLabel={favoriteLabel} accessibilityState={{checked:isFavorite,busy:favoriteSaving,disabled:favoriteSaving}} disabled={favoriteSaving} onPress={toggleFavorite} style={({pressed})=>[s.favoriteButton,pressed&&{opacity:0.7}]}><Copy style={{fontSize:32,lineHeight:38,fontWeight:'700',color:isFavorite?'#ffd43b':'#fff',textShadowColor:'#000',textShadowOffset:{width:0,height:1},textShadowRadius:2}}>{isFavorite?'★':'☆'}</Copy></Pressable>}
      </Row>
      <Row style={width<430?{gap:6}:undefined}>
        <Button secondary compact={lessonButton} testID="game-detail-rules" expanded={rulesExpanded}
          onPress={()=>setRulesExpanded(value=>!value)}>{rulesExpanded?copyText('Hide rules'):copyText('Read rules')}</Button>
        <Button secondary compact={lessonButton} testID="game-detail-walkthrough"
          onPress={()=>setLessonOpen('walkthrough')}>{t('ui.portal.walkthrough','Walkthrough')}</Button>
        <Button compact={lessonButton} testID="game-detail-tutorial"
          onPress={()=>setLessonOpen('tutorial')}>{copyText('Start tutorial')}</Button>
      </Row>
      {rulesExpanded&&<GameInstructions game={game} descriptionShown
        emptyContent={<Copy muted accessibilityLiveRegion="polite">{p.selectedGameLoading
          ? t('ui.state.loading','Loading…')
          : copyText('Game instructions are unavailable.')}</Copy>}/>}
      {counts.length>1&&<Choices label={t('ui.match.players','Players')} value={players} options={counts.map(value=>({value,label:String(value)}))} onChange={setSelectedPlayers}/>}
    </Card>
    <View testID="play-mode-section" onLayout={event=>{playModeY.current=event.nativeEvent.layout.y;}}
      style={[{gap:18,borderRadius:14},beginPlayFocus&&{borderWidth:2,borderColor:colors.accent,padding:12}]}>
      <Title small>{t('ui.portal.choose_play_mode','How would you like to play?')}</Title>
      <View style={s.modeStack}>
        {Array.from({length:Math.ceil(modes.length/columns)},(_,row)=>
          <View key={row} style={columns>1?s.modeRow:undefined}>{modes.slice(row*columns,(row+1)*columns)}</View>)}
      </View>
    </View>
    {game.renderer_type!=='html'&&<GameLeaderboard gameId={game.id}/>}
    {computerSetup&&!solo&&<ComputerDifficultyDialog opening={computerSetup==='choose'?undefined:computerSetup} error={setupError}
      onClose={()=>{if(!creating.current)setComputerSetup(null);}}
      onChoose={difficulty=>void run(()=>start('computer',difficulty))}/>}
    {passSetup&&passAllowed&&!solo&&<PassAndPlayDialog key={players} players={players}
      displayName={p.profile?.display_name||p.account?.display_name} onClose={()=>setPassSetup(false)}
      onStart={names=>start('pass',undefined,names)}/>}
    {onlineSetup&&!solo&&<Dialog visible avoidKeyboard title={multiplayerTitle} onClose={()=>{if(!creating.current)setOnlineSetup(false);}}
      footer={optionsOpen?<View style={{gap:8,paddingEnd:Platform.OS==='web'?8:0}}>{inviteActions}</View>:undefined}>
      <Copy>{stake===0?t('ui.stakes.free','Free match'):stake===1?copyText('1 token per person'):copyText('{v0} tokens per person',{v0:stake})}
        {' · '}{timing?.turn_seconds?copyText('{v0} seconds per turn',{v0:timing.turn_seconds}):speed?copyText('Speed match'):copyText('No clock')}</Copy>
      <Row><Button secondary compact expanded={optionsOpen} label={copyText('Match options')}
        onPress={()=>setOptionsOpen(!optionsOpen)}>{copyText('Match options')} {optionsOpen?'▴':'▾'}</Button></Row>
      {optionsOpen&&<>
      <Choices label={t('ui.stakes.entry_per_player','Tokens per person')} value={stake} options={[0,1,5,10,50,100].map(value=>({value,label:value?`${value} ✦`:t('ui.stakes.free','Free')}))} onChange={setStake}/>
      <SpeedMatchOptions label={t('ui.speed.clock','Time per move')} speed={speed} onSpeed={setSpeed} options={clockOptions} onChange={setClockOptions}
        help={clockHelp} onHelp={()=>setClockHelp(value=>!value)}/>
      </>}
      {stake>0&&<Copy small muted>{copyText("Each player contributes tokens when they join.")}</Copy>}
      {!optionsOpen&&inviteActions}
    </Dialog>}
  </>;
}

type MatchSelection = {
  selecting: boolean;
  eligibleIds: ReadonlySet<string>;
  selected: ReadonlySet<string>;
  toggle: (id: string) => void;
  category: MatchRow | null;
  selectCategory: (category: MatchRow) => void;
};
// Provided only by the Matches screen. Cards rendered anywhere else (the
// single-player screen reuses the same carousels) get no context and render
// exactly as before.
const MatchSelectionContext = createContext<MatchSelection | null>(null);

function sectionTitle(section: MatchSection) {
  switch (section) {
    case 'your-turn': return copyText("Your turn");
    case 'opponent-turn': return copyText("Opponent’s turn");
    case 'finished': return copyText("Finished");
    case 'waiting': return copyText("Waiting for players");
  }
}

function MatchCard({match,local=false,turnLabels}: {match: Match;local?: boolean;turnLabels?:TurnLabels}) {
  const {p,run,openMatch}=useApp(),t=useText();
  const selection=useContext(MatchSelectionContext);
  const {pending:opening,perform:performOpen}=usePendingAction();
  const deleting=Boolean(p.deletingMatchIds?.includes(match.id));
  const open=()=>performOpen(()=>run(()=>openMatch(match.id)));
  const name=matchGameName(match,p,copyText('Tic-tac-toe'))||copyText('Match');
  const identity=bulkIdentity(local,{accountId:p.account?.id,profileId:p.profile?.id,canonicalUserId:p.account?.canonical_user_id});
  const seat=match.players.find(player=>player.user_id===identity);
  const section=matchSection(match,identity),turn=section==='your-turn';
  const status=section!=='finished'&&seat?.active===false?copyText('Left'):
    waitingForRandomOpponents(match)
    ?copyText('Waiting for opponents'):local&&section==='opponent-turn'?copyText("Ongoing"):sectionTitle(section);
  const opponents=match.players.filter(player=>!player.vacant&&player.user_id!==identity).map(player=>player.name||p.profiles[player.user_id||'']?.display_name||(player.kind==='computer'?copyText('Computer {v0}',{v0:player.player_index+1}):copyText('Player {v0}',{v0:player.player_index+1})));
  const title=opponents.length?copyText('{v0} against {v1}',{v0:name,v1:opponents.join(', ')}):name;
  const [confirmation,setConfirmation]=useState<Match|null>(null),[preview,setPreview]=useState<Match|null>(null),[error,setError]=useState('');
  const scope=JSON.stringify([p.baseUrl,p.account?.id]),currentScope=useRef(scope);currentScope.current=scope;
  const intent=useRef(0);
  useEffect(()=>{intent.current++;setConfirmation(null);setPreview(null);setError('');},[scope]);
  useEffect(()=>()=>{intent.current++;},[]);
  const begin=()=>run(async()=>{
    const epoch=++intent.current,owner=scope;setError('');setPreview(null);
    let latest: Match;
    try{ latest=local?match:await p.actions.request('GET',`/matches/${encodeURIComponent(match.id)}`); }
    catch(failure){
      // The server has already lost this match: purge the stale row like a
      // completed delete and say so once, instead of dead-ending the dialog
      // on the raw not-found error.
      if(!local&&owner===currentScope.current&&failure instanceof ApiError&&failure.status===404){
        await p.actions.purgeMissingMatch(match.id);
        throw new Error(copyText('This match no longer exists, so it was removed from your list.'));
      }
      throw failure;
    }
    if(epoch===intent.current&&owner===currentScope.current)setConfirmation(latest);
  });
  const confirmAction=()=>run(async()=>{
    const target=confirmation,epoch=intent.current,owner=scope;if(!p.network||!target||owner!==currentScope.current)return;
    try{
      if(!local&&target.status==='ongoing'&&!preview){const value=await p.actions.request('POST',`/matches/${encodeURIComponent(target.id)}/maybeLeave`);if(epoch===intent.current&&owner===currentScope.current)setPreview(value);return;}
      if(local)await p.actions.deleteLocal(target.id);else await p.actions.leaveMatch(target.id);
      if(epoch===intent.current&&owner===currentScope.current){intent.current++;setConfirmation(null);setPreview(null);await p.actions.refresh();}
    }catch(failure){if(epoch===intent.current&&owner===currentScope.current)setError(visibleErrorMessage(failure)??'');throw failure;}
  });
  const close=()=>{intent.current++;setConfirmation(null);setPreview(null);setError('');};
  const pending=Boolean(match.cloud_pending||match.pending||match.conflict),ended=match.status==='over';
  const canRemove=!match.tournament_id&&(ended||local||Boolean(seat&&seat.active!==false))&&(!local||!pending);
  const bulkEligible=!deleting&&matchBulkEligible(match,local,identity),bulkChecked=Boolean(selection?.selected.has(match.id));
  const label=<Copy small style={{color:turn?colors.accent:colors.blue}}>{status}</Copy>;
  return <Card testID={`match-card-${match.id}`} style={carouselCard}><Pressable accessibilityRole="link" accessibilityState={{busy:opening||deleting,disabled:opening||deleting}} disabled={opening||deleting} onPress={()=>{if(selection?.selecting){if(bulkEligible)selection.toggle(match.id);}else return open();}} style={{gap:7}}><Row>{match.players.filter(player=>player.user_id&&player.user_id!==identity).map(player=><PresenceDot key={player.player_index} id={player.user_id}/>)}<Title small>{title}</Title><View style={{flex:1}}/>{opening&&<LoadingSpinner decorative color={colors.accent}/>}{turnLabels?<View collapsable={false} ref={view=>{if(view)turnLabels.set(match.id,view);else turnLabels.delete(match.id);}}>{label}</View>:label}</Row><Copy small muted>{matchKind(match)==='computer'?copyText('Against computers'):matchKind(match)==='pass_and_play'?copyText('Pass and play'):copyText('Multiplayer')}{' · '}{playerCountLabel(match.players.filter(player=>!player.vacant&&(match.status!=='waiting_for_players'||player.active!==false)).length)}{' · '}{moveCountLabel(match.move_count)}{match.turn_seconds?copyText(" · {v0} min per move",{v0:match.turn_seconds/60}):''}</Copy>{local&&<Copy small muted>{match.saving_on_device?copyText('Saving on this device…'):match.cloud_pending?copyText('Saved locally · waiting to sync'):copyText('Saved in the cloud')}</Copy>}<MatchOutcome match={match}/></Pressable><Row>{selection&&<View style={{width:30,alignItems:'center'}}>{selection.selecting&&bulkEligible&&<Pressable accessibilityRole="checkbox" aria-checked={bulkChecked} accessibilityState={{checked:bulkChecked}} accessibilityLabel={copyText('Select match')} onPress={()=>selection.toggle(match.id)} style={{width:24,height:24,borderRadius:6,borderWidth:2,borderColor:bulkChecked?colors.accent:colors.border,backgroundColor:bulkChecked?colors.accent:'transparent',alignItems:'center',justifyContent:'center'}}>{bulkChecked&&<Copy small style={{color:colors.ink,fontWeight:'800',lineHeight:15}}>✓</Copy>}</Pressable>}</View>}<Button secondary compact busy={opening} disabled={deleting} onPress={open}>{t('ui.action.open','Open match')}</Button>{canRemove&&<Button secondary compact busy={deleting} disabled={pending||!p.network} onPress={begin}>{local||ended?t('ui.action.delete','Delete'):t('ui.action.leave','Leave')}</Button>}{local&&<RemoveSavedMatch match={match}/>}</Row>{pending&&!local&&<Copy small muted>{copyText('Sync or resolve pending actions before leaving or deleting this match.')}</Copy>}
    {confirmation&&<Dialog visible title={local||confirmation.status==='over'?copyText('Delete this match?'):copyText('Leave this match?')} onClose={close}>
      <Copy>{removalExplanation(confirmation,local,confirmation.owner_user_id===identity)}</Copy>
      {preview&&<Copy>{copyText('Your payout:')} {tokenCountLabel(preview.pending_leave_payout??0)}</Copy>}
      {error&&<Notice error>{error}</Notice>}
      {!p.network&&<Copy muted>{copyText('Offline')}</Copy>}
      <Button danger disabled={!p.network} onPress={confirmAction}>{local||confirmation.status==='over'?t('ui.action.delete','Delete'):!local&&confirmation.status==='ongoing'&&!preview?copyText('Preview leaving'):copyText('Confirm leaving')}</Button>
    </Dialog>}
  </Card>;
}

function MatchCarousel({section,matches,local=false,testID,turnLabels}: {
  section:MatchRow;matches: Match[];local?: boolean;testID: string;turnLabels?:TurnLabels;
}) {
  const {p}=useApp();
  const {anchor,visible,approachingEnd,first,end,scrollProps}=useCarouselViewport(matches.length);
  const [failure,setFailure]=useState('');
  const cursor=p.matchCursors?.[section];
  const load=()=>p.actions.loadMatchRow(section).catch(()=>setFailure(cursor||''));
  useEffect(()=>{
    if(approachingEnd&&p.network&&p.matchIndexReady&&cursor)void load();
  },[approachingEnd,p.network,p.matchIndexReady,cursor,matches.length]);
  const nearby=matches.slice(first,end+1);
  const versions=JSON.stringify(nearby.map(m=>[m.id,m.updated_at,m.move_count]));
  useEffect(()=>{
    if(visible&&p.network&&p.matchCursors&&p.matchIndexReady)p.actions.prepareMatches(nearby);
  },[visible,versions,p.network,p.matchIndexReady,p.account?.id,!!p.matchCursors]);
  return <View {...anchor}>
    <FlatList {...carouselProps} {...scrollProps} testID={testID} initialNumToRender={5}
      data={matches} keyExtractor={match=>match.id}
      renderItem={({item})=><MatchCard match={item} local={local} turnLabels={turnLabels}/>}/>
    {cursor&&failure===cursor&&<Button secondary onPress={load}>{copyText("Load more matches")}</Button>}
  </View>;
}

function categoryTitle(category: MatchRow) {
  if(category==='computer')return copyText('Play against the computer');
  if(category==='pass_and_play')return copyText('Pass and play');
  return sectionTitle(category);
}

function SelectSection({matches,section}:{matches:Match[];section:MatchRow}) {
  const {p}=useApp();
  const selection=useContext(MatchSelectionContext);
  if(!selection?.selecting)return null;
  if(!matches.some(match=>selection.eligibleIds.has(match.id)) && !p.matchCursors?.[section])return null;
  return <Button secondary compact selected={selection.category===section} onPress={()=>selection.selectCategory(section)}>
    {selection.category===section?copyText('Clear selection'):copyText('Select all')}
  </Button>;
}

function LocalMatchCarousels() {
  const {p}=useApp();
  const saved=singlePlayerMatches(p.myMatches,p.localMatches);
  const groups=[{id:'computer-local-matches',title:copyText('Play against the computer'),kind:'computer'},{id:'pass-local-matches',title:copyText('Pass and play'),kind:'pass_and_play'}] as const;
  return <>{groups.map(group=>{
    const matches=saved.filter(match=>matchKind(match)===group.kind);
    return matches.length?<View key={group.id} testID={group.id} style={{gap:12}}>
      <Row><Title small>{group.title}</Title><SelectSection matches={matches} section={group.kind}/></Row>
      <MatchCarousel section={group.kind} matches={matches} local testID={`${group.id}-carousel`}/>
    </View>:null;
  })}</>;
}

function deletionResult(deleted:number, failures:number) {
  if(failures===1)return deleted===1
    ?copyText('Deleted 1 match. 1 match could not be deleted and is still in your list.')
    :copyText('Deleted {v0} matches. 1 match could not be deleted and is still in your list.',{v0:deleted});
  if(failures)return deleted===1
    ?copyText('Deleted 1 match. {v1} could not be deleted and are still in your list.',{v1:failures})
    :copyText('Deleted {v0} matches. {v1} could not be deleted and are still in your list.',{v0:deleted,v1:failures});
  return deleted===1?copyText('Deleted 1 match.'):copyText('Deleted {v0} matches.',{v0:deleted});
}

export function Matches({readable=false,onOpenCode,tournaments}:{
  readable?:boolean;onOpenCode:(code:string)=>Promise<void>;tournaments:PersonalTournaments;
}) {
  const {p,run,openAccount,navigate}=useApp(),t=useText();
  const [selecting,setSelecting]=useState(false);
  const [selected,setSelected]=useState<ReadonlySet<string>>(new Set());
  const [category,setCategory]=useState<MatchRow|null>(null);
  const [confirmation,setBulkConfirm]=useState<BulkTarget[]|MatchRow|null>(null);
  const confirmedCategory=typeof confirmation==='string'?confirmation:null;
  const bulkConfirm=Array.isArray(confirmation)?confirmation:null;
  const deletion=p.matchDeletion;
  const identities={accountId:p.account?.id,profileId:p.profile?.id,canonicalUserId:p.account?.canonical_user_id};
  const eligible=eligibleBulkTargets(p.myMatches,p.localMatches,identities)
    .filter(({match})=>!p.deletingMatchIds?.includes(match.id));
  const moreMatches=Object.values(p.matchCursors??{}).some(Boolean);
  const cloudIdentity=bulkIdentity(false,identities);
  const selectedTargets=eligible.filter(target=>selected.has(target.match.id));
  const checked=category?new Set(eligible.filter(({match})=>matchRow(match,cloudIdentity)===category).map(({match})=>match.id)):selected;
  const clearSelection=()=>{setCategory(null);setSelected(new Set());};
  const toggle=(id:string)=>{
    setCategory(null);
    // Editing one checkbox limits the selection to the loaded matches.
    setSelected(previous=>{
      const next=new Set(category?checked:previous);
      if(next.has(id))next.delete(id);
      else next.add(id);
      return next;
    });
  };
  const selectCategory=(row:MatchRow)=>{
    setSelected(new Set());
    setCategory(previous=>previous===row?null:row);
  };
  const exitSelecting=()=>{setSelecting(false);clearSelection();};
  const selection:MatchSelection={selecting,selected:checked,toggle,category,selectCategory,eligibleIds:new Set(eligible.map(target=>target.match.id))};
  const single=bulkConfirm?.length===1?bulkConfirm[0]:null;
  const leaving=single&&!single.local&&single.match.status!=='over';
  const counts=bulkConfirm&&!single?breakdownByKind(bulkConfirm):null;
  const breakdown=counts?[counts.computer&&copyText('{v0} against computers',{v0:counts.computer}),counts.multiplayer&&copyText('{v0} multiplayer',{v0:counts.multiplayer}),counts.pass_and_play&&copyText('{v0} pass and play',{v0:counts.pass_and_play})].filter(Boolean).join(' · '):'';
  const executeBulk=()=>{
    if(!p.network||!confirmation||deletion?.running)return;
    setBulkConfirm(null);
    exitSelecting();
    void run(()=>typeof confirmation==='string'
      ?p.actions.deleteMatchCategory(confirmation)
      :p.actions.deleteSelectedMatches(confirmation));
  };
  const multiplayer=multiplayerMatches(p.myMatches).filter(match=>!tournaments.available||!match.tournament_id);
  const openTournamentMatch=(code:string)=>void run(()=>onOpenCode(code));
  const loadingMatches=!!p.account&&p.network&&!p.matchIndexReady;
  const groups:Record<MatchSection,Match[]>={'your-turn':[],'opponent-turn':[],finished:[],waiting:[]};
  for(const match of multiplayer)groups[matchSection(match,cloudIdentity)].push(match);
  const turnLabels=useReadVisibleTurns(p,readable&&groups['your-turn'].length>0);
  const sections:MatchSection[]=['your-turn','opponent-turn','waiting','finished'];
  return <MatchSelectionContext.Provider value={selection}>
    {!selecting&&<>
      <ActiveTournaments key={JSON.stringify([p.baseUrl,p.account?.id,p.accountGeneration])}
        data={tournaments} onOpenMatch={openTournamentMatch}/>
      <MatchCodeEntry onOpen={onOpenCode}/>
    </>}
    {p.account&&(selecting||eligible.length>0||moreMatches||deletion?.running)&&(selecting
      ?<Row><Button secondary compact disabled={!category&&!selected.size} onPress={clearSelection}>{copyText('Clear')}</Button><Button secondary compact danger disabled={(!category&&!selectedTargets.length)||!p.network} onPress={()=>setBulkConfirm(category??selectedTargets)}>{category?copyText('Delete all in category'):copyText('Delete selected ({v0})',{v0:selectedTargets.length})}</Button><Button secondary compact onPress={exitSelecting}>{copyText('Cancel')}</Button></Row>
      :<Row><Button secondary compact disabled={(!eligible.length&&!moreMatches)||deletion?.running} onPress={()=>{p.actions.dismissMatchDeletion();setSelecting(true);}}>{copyText('Select')}</Button></Row>)}
    {deletion?.running?<Notice>{deletion.total?copyText('Deleting… {v0} of {v1}',{v0:deletion.done,v1:deletion.total}):copyText('Deleting matches…')}</Notice>
      :deletion&&<Notice error={!!deletion.failures} onDismiss={p.actions.dismissMatchDeletion}>{deletionResult(deletion.deleted,deletion.failures)}</Notice>}
    {!p.account&&<Button onPress={openAccount}>{t('ui.auth.log_in','Log in to see your matches')}</Button>}

    {!loadingMatches&&multiplayer.length>0&&<Title small>{copyText('Multiplayer')}</Title>}
    {loadingMatches ? (
      <Copy muted accessibilityLiveRegion="polite">{t('ui.state.loading','Loading…')}</Copy>
    ) : <>
      {multiplayer.length>0?sections.filter(section=>groups[section].length).map(section=>{
        const matches=groups[section];
        const totals=p.network?p.matchRowCounts?.[section]:undefined;
        const total=totals?(tournaments.available?totals.nonTournamentTotal:totals.total)
          :p.matchCursors?.[section]||p.cursors.myMatches?undefined:matches.length;
        return <View key={section} style={{gap:12}}>
          <Row><Title small>{sectionTitle(section)}{total===undefined?'':` · ${total}`}</Title>
            <SelectSection matches={matches} section={section}/>
          </Row>
          <MatchCarousel section={section} matches={matches} turnLabels={section==='your-turn'?turnLabels:undefined} testID={`multiplayer-${section}-carousel`}/>
        </View>;
      }):p.account&&!tournaments.active.length&&!tournaments.past.length&&!p.cursors.myMatches&&!moreMatches&&!singlePlayerMatches(p.myMatches,p.localMatches).length?<Card>
        <Copy muted>{copyText('Choose a game to start your first match, or enter an invite code above.')}</Copy>
        <Row><Button compact onPress={()=>navigate('games')}>{t('ui.portal.nav_games','Games')}</Button></Row>
      </Card>:null}
    </>}
    <LocalMatchCarousels/>
    {!loadingMatches&&p.network&&(Object.keys(p.matchCursors??{}) as MatchRow[]).map(section=>{
      const empty=section==='computer'||section==='pass_and_play'
        ? !singlePlayerMatches(p.myMatches,p.localMatches).some(match=>matchKind(match)===section)
        : !groups[section].length;
      return empty&&p.matchCursors?.[section]&&<PageBoundary key={section+p.matchCursors[section]} load={()=>run(()=>p.actions.loadMatchRow(section))}/>;
    })}
    {!loadingMatches&&p.cursors.myMatches&&<Button secondary onPress={()=>run(()=>p.actions.loadMore('myMatches'))}>{copyText("Load more matches")}</Button>}
    {!selecting&&<PastTournaments data={tournaments} onOpenMatch={openTournamentMatch}/>}
    <Dialog visible={!!confirmation} onClose={()=>setBulkConfirm(null)}
      title={leaving?copyText('Leave this match?'):single?copyText('Delete this match?'):copyText('Delete matches?')}>
      {!p.network&&<Copy muted>{copyText('Offline')}</Copy>}
      {confirmedCategory?<>
        <Title small>{categoryTitle(confirmedCategory)}</Title>
        <Copy>{copyText('Delete all matches in this category, including matches you haven’t loaded? This cannot be undone.')}</Copy>
        {confirmedCategory==='finished'&&<Copy small muted>{copyText('Finished multiplayer matches are removed from your list. Other players can still see them.')}</Copy>}
        {confirmedCategory==='waiting'&&<>
          <Copy small muted>{copyText('Waiting lobbies you own close for everyone and refund any tokens.')}</Copy>
          <Copy small muted>{copyText('Your seats in other waiting lobbies will become available to other players.')}</Copy>
        </>}
        {(confirmedCategory==='your-turn'||confirmedCategory==='opponent-turn')&&<Copy small muted>{copyText('You’ll leave ongoing matches without a stake. Matches with a stake require individual confirmation.')}</Copy>}
        <Button danger disabled={!p.network} onPress={executeBulk}>{copyText('Delete all in category')}</Button>
      </>:single?<>
        <Copy>{removalExplanation(single.match,single.local,single.match.owner_user_id===cloudIdentity)}</Copy>
        <Copy small muted>{copyText('This cannot be undone.')}</Copy>
        <Button danger disabled={!p.network} onPress={executeBulk}>{leaving?copyText('Confirm leaving'):copyText('Delete 1 match')}</Button>
      </>:bulkConfirm&&<>
        <Copy>{copyText('Delete {v0} matches? This cannot be undone.',{v0:bulkConfirm.length})}</Copy>
        {!!breakdown&&<Copy small muted>{breakdown}</Copy>}
        <Copy small muted>{copyText('Only the matches loaded on this screen are included.')}</Copy>
        {bulkConfirm.some(target=>target.local)&&<Copy small muted>{copyText('Single-player matches are deleted from your account and this device.')}</Copy>}
        {bulkConfirm.some(target=>!target.local&&target.match.status==='over')&&<Copy small muted>{copyText('Finished multiplayer matches are removed from your list. Other players can still see them.')}</Copy>}
        {bulkConfirm.some(({local,match})=>!local&&match.status==='waiting_for_players'&&!match.random_opponent&&match.owner_user_id===cloudIdentity)&&<Copy small muted>{copyText('Waiting lobbies you own close for everyone and refund any tokens.')}</Copy>}
        {bulkConfirm.some(({local,match})=>!local&&match.status==='waiting_for_players'&&(match.random_opponent||match.owner_user_id!==cloudIdentity))&&<Copy small muted>{copyText('Your seats in other waiting lobbies will become available to other players.')}</Copy>}
        {bulkConfirm.some(target=>!target.local&&target.match.status==='ongoing')&&<Copy small muted>{copyText('You’ll give up your seat in each ongoing multiplayer match.')}</Copy>}
        <Button danger disabled={!p.network} onPress={executeBulk}>{copyText('Delete {v0} matches',{v0:bulkConfirm.length})}</Button>
      </>}
    </Dialog>
  </MatchSelectionContext.Provider>;
}

export function LocalMatches() {
  const {p,run,showSelectedMatch,openAccount}=useApp(),t=useText();
  const localOnly=useRef(readLocalUiTest()).current;
  const [computerSetup,setComputerSetup]=useState(false);
  const [passSetup,setPassSetup]=useState(false);
  useEffect(()=>setPassSetup(false),[p.baseUrl,p.account?.id]);
  const start=async(computers:number,computerDifficulty?:ComputerDifficulty,names?:string[])=>{
    if(!p.account&&!localOnly){openAccount();return;}
    const match=await p.actions.startBundledPractice({humans:2-computers,computers,computerDifficulty,names,
      humanSeat:computers?Math.floor(Math.random()*2):0});
    setPassSetup(false);
    showSelectedMatch(match.id,match.invite_code);
  };
  const chooseComputer=()=>{if(p.account||localOnly)setComputerSetup(true);else openAccount();};
  return <><Title>{copyText('Single-player matches')}</Title><Copy muted>{copyText('Your computer and pass-and-play matches save locally first and sync to the cloud. Download a game once, then keep playing offline.')}</Copy><LocalMatchCarousels/><Card><Title small>{copyText("Tic-tac-toe")}</Title><Copy muted>{copyText("A bundled game, ready to play offline on a fresh installation.")}</Copy><Row><Button testID="start-bundled-pass-and-play" onPress={()=>{if(p.account||localOnly)setPassSetup(true);else openAccount();}}>{copyText("Pass and play")}</Button><Button secondary onPress={chooseComputer}>{copyText("Practice with a computer")}</Button></Row></Card>{!singlePlayerMatches(p.myMatches,p.localMatches).length&&<Empty>{copyText('No single-player matches yet. Choose a game to get started.')}</Empty>}
    {passSetup&&<PassAndPlayDialog players={2} displayName={p.profile?.display_name||p.account?.display_name}
      onClose={()=>setPassSetup(false)} onStart={names=>start(0,undefined,names)}/>}
    {computerSetup&&<ComputerDifficultyDialog onClose={()=>setComputerSetup(false)}
      onChoose={difficulty=>{setComputerSetup(false);void run(()=>start(1,difficulty));}}/>}
  </>;
}

const s=StyleSheet.create({eyebrow:{fontSize:12,letterSpacing:2,fontWeight:'700',color:colors.accent},grid:{flexDirection:'row',flexWrap:'wrap',gap:16},gameCard:{flexGrow:1,maxWidth:380,paddingHorizontal:18},gameCardTitle:{fontSize:21,lineHeight:26,fontWeight:'800',letterSpacing:-0.5},favoriteButton:{width:48,height:48,flexShrink:0,borderRadius:24,alignItems:'center',justifyContent:'center'},modeStack:{gap:18},modeRow:{flexDirection:'row',gap:18},modeCard:{flexGrow:1,flexBasis:0,minWidth:0,padding:16,gap:10},modeAction:{marginTop:'auto'}});
