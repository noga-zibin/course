import type {ComputerDifficulty} from '../core/computer-difficulty';
import {ComputerDifficultyChoices, ComputerDifficultyDialog} from './ComputerDifficulty';
import {visibleErrorMessage} from '../core/account-scope';
import {shareInvite} from '../platform/share';
import {DailyPuzzleCard} from './DailyPuzzle';
import {Countdown} from './Countdown';
import {PlayerIdentity} from './PlayerIdentity';
import React, {useEffect, useMemo, useState} from 'react';
import {AppState, View} from 'react-native';
import {Button, Card, Choices, Copy, Dialog, Row, Title, colors} from './components';
import {CatalogCovers, CoversContext, GameCover} from './GameCover';
import {text, useApp} from './context';
import {GameInstructions} from './GameInstructions';
import {walkthroughOf} from '../game/walkthrough';
import type {Game} from '../core/types';
import {copyText} from '../platform/i18n';
import type {LocalMatch, Match, PublicAppearance} from '../core/types';

// Daily Challenge: one game and one seed for everyone each day (midnight ET).
// Only the explicit ranked start, resume and post-result replay use
// actions.startDailySeedChallenge, which reserves the ranked attempt on
// the server and starts the local computer match under the reserved id
// and the day's seed. Results are recorded by the server only after the
// finished match syncs back and its play is replayed and verified.

export interface DailySeedResult {
  kind: string; margin: number | null; moves: number;
  rank: number | null; prize_tokens: number;
}

export interface DailySeedToday {
  date: string; game_id: string; game_version: number; game_name: string;
  has_cover?: boolean; participants?: number; reset_at?: string; seed: number; prize_pool_tokens: number; prizes: number[];
  status: 'not_played' | 'started' | 'ranked' | 'rejected';
  attempt_match_id: string | null;
  result: DailySeedResult | null;
  streak: {current: number; best: number};
}

export interface DailySeedBoard {
  date: string; game_id: string | null; game_name: string | null;
  finalized: boolean;
  entries: (PublicAppearance & {
    rank: number; user_id: string; display_name: string; kind: string;
    margin: number | null; moves: number; prize_tokens: number;
    is_friend?: boolean; is_caller: boolean;
  })[];
}

function resultLabel(kind: string): string {
  if (kind === 'win') return copyText('Win');
  if (kind === 'draw') return copyText('Draw');
  return copyText('Loss');
}

type ChallengeShortcut = {playRef?: React.Ref<(() => void | Promise<void>) | null>};

export function DailySeedPage({playRef}: ChallengeShortcut) {
  const {p} = useApp();
  const covers = useMemo(() => new CatalogCovers(), [p.baseUrl, p.account?.id, p.network, p.locale]);
  useEffect(() => () => covers.close(), [covers]);
  return <CoversContext.Provider value={covers}>
    <DailyPuzzleCard key={`puzzle-${p.account?.id}`}/>
    <DailySeedCard key={`challenge-${p.account?.id}`} covers={covers} playRef={playRef}/>
  </CoversContext.Provider>;
}

export function DailySeedCard({covers, playRef}: {covers: CatalogCovers} & ChallengeShortcut) {
  const {p, run, openAccount, showSelectedMatch} = useApp();
  const [today, setToday] = useState<DailySeedToday | null>();
  const [error, setError] = useState('');
  const [preparing, prepare] = useState('');
  const [boardOpen, setBoardOpen] = useState(false);
  const accountId = p.account?.id;
  const [copied, setCopied] = useState(false);
  const [revision, refresh] = React.useReducer((n:number) => n+1, 0);
  useEffect(() => {
    const sub = AppState.addEventListener('change', state => { if (state==='active') refresh(); });
    return () => sub.remove();
  }, []);
  useEffect(() => {
    if (!today?.reset_at) return;
    const delay = Date.parse(today.reset_at) - Date.now();
    if (delay < 0 || !Number.isFinite(delay)) return;
    const timer = setTimeout(() => {setToday(undefined); refresh();}, delay + 1000);
    return () => clearTimeout(timer);
  }, [today?.reset_at]);

  // Linking a login invalidates pending reads even when the ID stays the same.
  useEffect(() => {
    let current = true;
    setCopied(false);
    setError('');
    if (!accountId) return () => { current = false; };
    (async () => {
      try {
        const result: DailySeedToday | null = await p.actions.dailySeedToday();
        if (current) setToday(result);
      } catch (failure) {
        const message = visibleErrorMessage(failure);
        if (current && message !== null) setError(message);
      }
    })();
    return () => { current = false; };
  }, [accountId, p.accountGeneration, p.baseUrl, p.network, revision]);

  const coverPath = today && today.has_cover !== false && `/games/${encodeURIComponent(today.game_id)}/versions/${today.game_version}/cover`;
  const coverUri = coverPath ? new URL(coverPath, p.baseUrl).href : undefined;
  useEffect(() => {
    if (!coverUri) return undefined;
    const uri = coverUri;
    return covers.row('daily-seed', () => [{key: uri, visible: true,
      load: (signal: AbortSignal) => covers.load(uri, signal, true)}]);
  }, [covers, coverUri]);

  const start = (computerDifficulty?: ComputerDifficulty) => {
    if (!today) return;
    prepare('');
    return run(async () => {
      const match = await p.actions.startDailySeedChallenge(today.date,computerDifficulty);
      if (match) showSelectedMatch(match.id);
    });
  };
  const practiceOnly = today?.status === 'ranked' || today?.status === 'rejected';
  const play = () => {
    if (!today) return;
    return today.status === 'started' ? start() : prepare(today.date);
  };
  // The mission shortcut and the card share one attempt and the same preparation dialog.
  React.useImperativeHandle(playRef, () => today ? play : null);

  if (!p.account) {
    return <Card testID="daily-seed-card" style={{padding: 14, gap: 8}}>
      <Row style={{justifyContent: 'space-between', flexWrap: 'nowrap'}}>
        <View style={{flex: 1, gap: 2}}>
          <Copy small style={{fontWeight: '800', color: colors.accent}}>{copyText('Daily Challenge')}</Copy>
          <Title small>{copyText("Everyone plays the same game")}</Title>
        </View>
        <Button compact secondary onPress={openAccount}>{copyText('Log in to play')}</Button>
      </Row>
    </Card>;
  }
  if (error && !today) {
    return <Card testID="daily-seed-card"><Copy muted>{error}</Copy>
      <Button compact secondary onPress={()=>refresh()}>{copyText('Try again')}</Button></Card>;
  }
  if (today === null) return null;
  if (!today) {
    return <Card testID="daily-seed-card">
      <Copy small style={{fontWeight: '800', color: colors.accent}}>{copyText('Daily Challenge')}</Copy>
      <Copy muted>{copyText('Loading today’s challenge…')}</Copy>
    </Card>;
  }
  const count = today.participants;
  const rank = today.result?.rank;
  const standing = rank && count ? copyText('#{rank} of {count}', {rank,count})
    : rank ? '#'+rank : copyText('{count} ranked today',{count:count ?? 0});
  const share = () => run(async () => {
    const message = [copyText('🏆 BuildPlay Daily Challenge'), today.game_name+' · '+today.date,
      standing, copyText('🔥 {count}-day challenge streak',{count:today.streak.current}),
      copyText('Can you beat me?')].join('\n');
    const result = await shareInvite(new URL('/portal#daily-challenge',p.baseUrl).href, message);
    setCopied(result==='copied');
  });
  return <Card testID="daily-seed-card" style={{padding:14,gap:10}}>
    <Row style={{justifyContent:'space-between'}}>
      <Copy style={{fontWeight:'800', color:colors.accent}}>🏆 {copyText('Daily Challenge')}</Copy>
      <Countdown reset={today.reset_at} fallback={copyText('Resets at midnight ET')}/>
    </Row>
    <Row style={{flexWrap:'nowrap',gap:12}}>
      <View style={{width:88}}>
        <GameCover uri={coverUri} label={today.game_name} height={52}/>
      </View>
      <View style={{flex:1,gap:3}}>
        <Title small>{today.game_name}</Title>
        <Copy small>{today.result ? '✓ '+resultLabel(today.result.kind)+' · '+standing+
          (rank && count && count>=10 ? ' · '+copyText('Top {percent}%',{percent:Math.ceil(rank*100/count)}) : '')
          : today.status==='rejected' ? copyText('Your ranked result could not be verified.')
          : today.status==='started' ? copyText('Ranked attempt in progress')
          : copyText('Same start for everyone. One ranked try against the computer.')}</Copy>
        <Copy small muted>{!today.result && count != null ? standing+' · ' : ''}
          {copyText('🔥 {count}-day challenge streak',{count:today.streak.current})}</Copy>
      </View>
    </Row>
    <Copy small muted>{copyText('Prizes in tokens')}  🥇 {today.prizes?.[0] ?? 30}   🥈 {today.prizes?.[1] ?? 20}   🥉 {today.prizes?.[2] ?? 10}</Copy>
    <Row>
      {rank != null && <Button compact onPress={share}>{copied ? copyText('Copied') : copyText('Share result')}</Button>}
      <Button compact secondary={practiceOnly} testID="daily-seed-play" onPress={play}>
        {practiceOnly ? copyText('Play again (practice)')
          : today.status === 'started' ? copyText('Resume ranked attempt') : copyText('Play today’s challenge')}
      </Button>
      <Button compact secondary onPress={() => setBoardOpen(true)}>{copyText('Leaderboard')}</Button>
    </Row>
    {preparing === today.date && today.status === 'not_played' &&
      <ChallengePrep key={[p.accountGeneration,today.game_id,today.game_version,p.locale].join(':')}
        today={today} close={()=>prepare('')} start={start}/>}
    {preparing === today.date && practiceOnly &&
      <ComputerDifficultyDialog onClose={()=>prepare('')} onChoose={difficulty=>void start(difficulty)}/>}
    <DailySeedLeaderboardDialog visible={boardOpen} onClose={() => {setBoardOpen(false); refresh();}}/>
  </Card>;
}

function ChallengePrep({today, close, start}: {today: DailySeedToday; close: () => void; start: () => void}) {
  const {p, run, showSelectedMatch} = useApp();
  const [page, setPage] = useState<'choose'|'rules'|'walkthrough'|'difficulty'>('choose');
  const [game, setGame] = useState<Game>();
  const [error, setError] = useState('');
  const [retry, reload] = React.useReducer(n => n+1, 0);
  useEffect(() => {
    let current = true;
    setError('');
    p.actions.dailyChallengeGame(today.game_id, today.game_version).then(
      result => {if (current) setGame(result);},
      failure => {if (current) setError(visibleErrorMessage(failure) ?? '');},
    );
    return () => {current = false;};
  }, [today.game_id, today.game_version, retry]);
  const back = () => setPage('choose');
  const practice = (game: Game, computerDifficulty: ComputerDifficulty) => {
    close();
    // Normal computer setup generates a fresh seed and a separate match ID.
    void run(async () => {
      const match = await p.actions.startPractice(game.id, {
        humans: 1, computerDifficulty,
        dailySeed: {date: today.date, ranked: false},
      });
      if (match) showSelectedMatch(match.id);
    });
  };
  const walkthrough = game?.server_code && game.declarative_ui ? walkthroughOf(game) : null;
  const rules = game && [game.game_logic_rules,game.game_ui_rules,game.tutorial_text].some(v=>typeof v==='string' && v.trim());
  return <Dialog visible instant={page==='difficulty'} title={page==='difficulty'?copyText('Computer difficulty'):today.game_name} onClose={page==='choose' ? close : back} wide={page==='walkthrough'}>
    {!game ? error ? <>
      <Copy style={{color:colors.error}}>{error}</Copy>
      <Button onPress={reload}>{copyText('Try again')}</Button>
    </> : <Copy muted>{copyText('Loading…')}</Copy> :
    page==='difficulty' ? <ComputerDifficultyChoices onChoose={difficulty=>practice(game,difficulty)}/> :
    page==='rules' ? <>
      <Button compact secondary onPress={back}>{text(p,'ui.walkthrough.back','← Back')}</Button>
      <GameInstructions game={game} summaryFirst/>
    </> : page==='walkthrough' && walkthrough ? React.createElement(
      (require('./Walkthrough') as typeof import('./Walkthrough')).Walkthrough,
      {game, data:walkthrough, viewportHeight:0, onExit:back}
    ) : <>
      <Copy>{copyText('Want to learn first? Practice won’t use your one ranked attempt.')}</Copy>
      {rules && <Button secondary onPress={()=>setPage('rules')}>{copyText('How to play')}</Button>}
      {walkthrough && <Button secondary onPress={()=>setPage('walkthrough')}>{text(p,'ui.portal.walkthrough','Walkthrough')}</Button>}
      <Button secondary onPress={()=>setPage('difficulty')}>{copyText('Practice with a computer')}</Button>
      <Button testID="daily-ranked-start" onPress={start}>{copyText('Start ranked match')}</Button>
    </>}
  </Dialog>;
}

export function DailySeedLeaderboardDialog({visible, onClose}: {visible: boolean; onClose: () => void}) {
  const {p} = useApp();
  const [friends, setFriends] = useState(false);
  const [day, setDay] = useState<'today' | 'yesterday'>('today');
  const [board, setBoard] = useState<DailySeedBoard | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!visible) return;
    let current = true;
    setBoard(null);
    setError('');
    (async () => {
      try {
        const result: DailySeedBoard = await p.actions.dailySeedLeaderboard(day);
        if (current) setBoard(result);
      } catch (failure) {
        const message = visibleErrorMessage(failure);
        if (current && message !== null) setError(message);
      }
    })();
    return () => { current = false; };
  }, [visible, day, p.account?.id, p.accountGeneration, p.baseUrl]);

  const entries = board?.entries.filter(row => !friends || row.is_friend || row.is_caller) ?? [];
  return <Dialog visible={visible} title={copyText('Daily Challenge leaderboard')} onClose={onClose}>
    <Choices label={copyText('Players')} value={friends?'friends':'all'} options={[
      {value:'all', label:copyText('Everyone')}, {value:'friends', label:copyText('Friends')},
    ]} onChange={value=>setFriends(value==='friends')}/>
    {friends && <Copy small muted>{copyText('You and your friends, with global ranks.')}</Copy>}
    <Choices label={copyText('Day')} value={day} options={[
      {value: 'today' as const, label: copyText('Today')},
      {value: 'yesterday' as const, label: copyText('Yesterday')},
    ]} onChange={value => setDay(value)}/>
    {error && <Copy style={{color: colors.error}}>{error}</Copy>}
    {!board && !error && <Copy muted>{copyText('Loading…')}</Copy>}
    {board && <>
      <Copy muted>{board.game_name
        ? copyText('{v0} · {v1}', {v0: board.game_name, v1: board.date})
        : board.date}
        {board.finalized ? copyText(' · Final — prizes paid') : ''}</Copy>
      <Copy small muted>{copyText('Wins rank above draws and losses. Higher scores, then fewer moves, break ties. The top three split 60 tokens (30, 20, 10). Tied players share the prizes.')}</Copy>
      {entries.length === 0 && <Copy muted>{copyText('No ranked players yet.')}</Copy>}
      {entries.map(entry => (
        <View key={entry.user_id} style={{flexDirection: 'row', alignItems: 'center', gap: 10}}>
          <Copy style={{fontWeight: '800', minWidth: 34}}>#{entry.rank}</Copy>
          <PlayerIdentity profile={entry} label={entry.display_name+(entry.is_caller?copyText(' (you)'):'')}
            size={28} style={{flex:1}} nameStyle={{fontWeight:entry.is_caller?'800':'400'}}/>
          <Copy muted>{resultLabel(entry.kind)}</Copy>
          <Copy muted>{entry.margin === null ? '—' : entry.margin}</Copy>
          <Copy muted>{copyText('{v0} moves', {v0: entry.moves})}</Copy>
          {entry.prize_tokens > 0 && <Copy style={{color: colors.accent}}>+{entry.prize_tokens}</Copy>}
        </View>
      ))}
    </>}
  </Dialog>;
}

// The end-of-match line for a Daily Challenge match: shown under the usual
// outcome on the match screen. A ranked result appears here once the
// finished match has synced and the server has verified the play.
export function DailySeedBanner({match, showReturn}: {match: Match; showReturn?: boolean}) {
  const {p,navigate} = useApp();
  const marker = (match as LocalMatch).dailySeed;
  const [today, setToday] = useState<DailySeedToday | null>(null);

  useEffect(() => {
    if (!marker?.ranked || !p.account || match.status !== 'over' || match.cloud_pending || !p.network) return;
    let current = true;
    p.actions.dailySeedToday()
      .then((value: DailySeedToday) => { if (current) setToday(value); })
      .catch(() => {});
    return () => { current = false; };
  }, [marker?.date, marker?.ranked, match.id, match.status, match.cloud_pending, p.account?.id, p.accountGeneration, p.baseUrl, p.network]);

  if (!marker || match.status !== 'over') return null;
  if (!marker.ranked) {
    // Saved matches share the outcome label, but only the board needs an exit.
    const label = <Copy testID="daily-seed-banner" small muted>{copyText('Daily Challenge · practice attempt')}</Copy>;
    if (!showReturn) return label;
    return <Row>
      {label}
      <Button compact secondary onPress={()=>navigate('games')}>{copyText('Back to games')}</Button>
    </Row>;
  }
  if (today && today.date !== marker.date) {
    return <Copy testID="daily-seed-banner" small muted>{copyText('This Daily Challenge has ended.')}</Copy>;
  }
  const result = today?.result;
  if (today?.status === 'rejected') {
    return <Copy testID="daily-seed-banner" small muted>{copyText('Your ranked result could not be verified.')}</Copy>;
  }
  if (result) {
    return <Copy testID="daily-seed-banner" accessibilityLiveRegion="polite" small style={{fontWeight: '700', color: colors.accent}}>
      {copyText('Daily Challenge · {v0} · Rank #{v1}', {v0: resultLabel(result.kind), v1: result.rank ?? '—'})}
      {result.prize_tokens > 0 ? copyText(' · +{v0} tokens', {v0: result.prize_tokens}) : ''}
    </Copy>;
  }
  return <Copy testID="daily-seed-banner" small muted>{copyText('Daily Challenge · your result counts once this match syncs and is verified.')}</Copy>;
}
