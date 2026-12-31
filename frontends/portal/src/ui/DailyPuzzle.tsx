import React, {useEffect, useState} from 'react';
import {AppState, Image, Pressable, View, useWindowDimensions} from 'react-native';
import {copyText, gameTexts, getDirection, getLocale, moveCountLabel} from '../platform/i18n';
import {shareInvite} from '../platform/share';
import type {PuzzleCard, Puzzle, Attempt} from '../game/puzzle';
import {matchBoardPresentation} from '../game/matchBoardLayout';
import {advance, opening, puzzleMessage} from '../game/puzzle';
import type {Game} from '../core/types';
import {Button, Card, Copy, Notice, Row, Title, colors} from './components';
import {useApp} from './context';

function goal(card: PuzzleCard) {
  return copyText('Win in {count} moves', {count: card.limit});
}

function SharePuzzle({card, solved}: {card: PuzzleCard; solved?: number}) {
  const {p, run} = useApp();
  const [copied, setCopied] = useState(false);
  return <Button secondary compact testID="share-puzzle" onPress={() => run(async () => {
    const summary = solved ? copyText('Solved in {count} moves', {count: solved}) : goal(card);
    const message = [copyText('Daily Puzzle'), card.game_name + ' · ' + card.date, summary].join('\n');
    setCopied(await shareInvite(new URL(card.path, p.baseUrl).href, message) === 'copied');
  })}>{copyText(copied ? 'Link copied' : 'Share')}</Button>;
}

function Preview({path, compact}: {path:string; compact?:boolean}) {
  const {p} = useApp();
  const [retry, setRetry] = useState(0);
  const [failed, fail] = useState(false);
  useEffect(() => {
    if (!failed || retry >= 3) return;
    const timer = setTimeout(() => {fail(false); setRetry(n => n+1);}, 2000 * (retry+1));
    return () => clearTimeout(timer);
  }, [failed, retry]);
  if (failed && retry >= 3) return compact
    ? <Copy style={{color:colors.accent, fontWeight:'800'}}>{copyText('Play puzzle')}</Copy> : null;
  return <Image key={retry} source={{uri:new URL(path + '/preview.jpg?try=' + retry, p.baseUrl).href}}
    accessibilityLabel={copyText('Puzzle starting board')} resizeMode="contain" onError={() => fail(true)}
    style={compact ? {flex:1,width:'100%', minHeight:0} : {width:'37%', maxWidth:224, aspectRatio:1200/630, borderRadius:8, backgroundColor:colors.background}}/>;
}

export function DailyPuzzleCard({gameId, height}: {gameId?:string; height?:number}) {
  const {p, openPuzzle} = useApp();
  const [card, setCard] = useState<PuzzleCard | null>(null);
  const [revision, refresh] = React.useReducer((n: number) => n+1, 0);
  useEffect(() => {
    const sub = AppState.addEventListener('change', state => {if (state === 'active') refresh();});
    return () => sub.remove();
  }, []);
  useEffect(() => {
    if (!card) return;
    const delay = Date.parse(card.reset_at) - Date.now();
    if (!(delay > 0)) return;
    const timer = setTimeout(() => {setCard(null); refresh();}, delay + 1000);
    return () => clearTimeout(timer);
  }, [card]);
  useEffect(() => {
    let live = true, timer: ReturnType<typeof setTimeout>;
    const path = '/daily-puzzles/today' + (gameId ? '?game_id=' + encodeURIComponent(gameId) : '');
    const read = async (tries: number) => {
      try {
        const result: PuzzleCard | null = await p.actions.request('GET', path, undefined, 'inline');
        if (live) setCard(result);
      } catch {
        if (live && tries < 2) timer = setTimeout(() => void read(tries+1), 1500 * (tries+1));
      }
    };
    if (p.network && (p.account || gameId)) void read(0);
    return () => {live = false; clearTimeout(timer);};
  }, [gameId, p.accountGeneration, p.baseUrl, p.network, revision]);
  if (!card || (gameId && card.game_id !== gameId)) return null;
  if (gameId && height) return <Pressable testID="daily-puzzle-card" accessibilityRole="button"
    accessibilityLabel={[copyText('Daily Puzzle'), goal(card), copyText('Play puzzle')].join(', ')}
    onPress={() => openPuzzle?.(card.path)}
    style={({pressed}) => ({flex:1, minWidth:0, minHeight:height, gap:3, alignItems:'center', padding:6,
      backgroundColor:colors.raised, borderRadius:8, opacity:pressed?0.75:1})}>
    <Copy small style={{fontWeight:'800',color:colors.accent}}>{copyText('Daily Puzzle')}</Copy>
    <Preview compact key={card.path} path={card.path}/>
    <Copy small style={{color:colors.blue}}>{goal(card)} {getDirection() === 'rtl' ? '←' : '→'}</Copy>
  </Pressable>;
  return <Card testID="daily-puzzle-card" style={{padding:14, gap:10}}>
    <Row style={{flexWrap:'nowrap', alignItems:'center'}}>
      <Preview key={card.path} path={card.path}/>
      <View style={{flex:1, minWidth:0, gap:4}}>
        <Copy small style={{fontWeight:'800',color:colors.accent}}>{copyText('Daily Puzzle')}</Copy>
        <Copy style={{fontWeight:'800'}}>{card.game_name}</Copy>
        <Copy muted small>{goal(card)}</Copy>
      </View>
    </Row>
    <Row>
      <Button compact testID="play-puzzle" onPress={() => openPuzzle?.(card.path)}>{copyText('Play puzzle')}</Button>
      <SharePuzzle key={card.path} card={card}/>
    </Row>
  </Card>;
}

function PuzzleGamesButton() {
  const {navigate} = useApp();
  return <Button compact secondary testID="puzzle-games" onPress={() => navigate('games')}>{copyText('Games')}</Button>;
}

export function PuzzlePage({path}: {path: string}) {
  const {p} = useApp();
  const [attempt, restart] = React.useReducer((n: number) => n+1, 0);
  const [data, setData] = useState<{puzzle: Puzzle; game: Game}>();
  const [error, setError] = useState('');
  const [revision, refresh] = React.useReducer((n: number) => n+1, 0);
  useEffect(() => {
    let live = true;
    setError('');
    (async () => {
      const puzzle: Puzzle = await p.actions.request('GET', path.replace('/puzzle/', '/daily-puzzles/'), undefined, 'inline');
      if (!live) return;
      const game: Game = await p.actions.request('GET',
        '/games/' + encodeURIComponent(puzzle.game_id) + '/versions/' + puzzle.version, undefined, 'inline');
      if (live) setData({puzzle, game});
    })().catch(reason => {if (live) setError(reason.message || String(reason));});
    return () => {live = false;};
  }, [p.baseUrl, p.accountGeneration, path, revision]);
  if (data) return <PuzzleBoard key={attempt} {...data} restart={restart}/>;
  return <>
    {error
      ? <Card><Notice error>{error}</Notice><Button onPress={refresh}>{copyText('Retry')}</Button></Card>
      : <Copy muted>{copyText('Loading puzzle…')}</Copy>}
    <Row><PuzzleGamesButton/></Row>
  </>;
}

function PuzzleBoard({puzzle, game, restart}: {puzzle:Puzzle; game:Game; restart:()=>void}) {
  const {GameRenderer} = require('../game/GameRenderer') as typeof import('../game/GameRenderer');
  const {executeGame} = require('../game/runtime') as typeof import('../game/runtime');
  const [current, setCurrent] = useState<Attempt>(() => opening(puzzle));
  const [error, setError] = useState('');
  const {height} = useWindowDimensions();
  const call = React.useCallback((name:string, args:unknown[], ctx:unknown, seed:number) =>
    executeGame({server_code:game.server_code!, game_schemas:game.game_schemas}, name, args, ctx, seed, 0), [game]);
  const presentation = React.useMemo(() => matchBoardPresentation(game.match_display, false), [game]);
  const message = puzzleMessage(puzzle, current);
  const waiting = !current.result && message.acting_for_player_index == null;
  useEffect(() => {
    if (!waiting) return;
    let live = true;
    const timer = setTimeout(() => {
      advance(puzzle, current, call).then(next => {if (live) setCurrent(next);})
        .catch(reason => {if (live) setError(reason.message || String(reason));});
    }, 550);
    return () => {live = false; clearTimeout(timer);};
  }, [puzzle, current, waiting, call]);
  const solved = current.result === 'won';
  const status = solved ? copyText('Solved in {count} moves', {count:current.moves})
    : current.result ? copyText('Try a different finish.')
    : waiting ? copyText('Opponent’s turn') : copyText('You are Player {seat}', {seat:puzzle.seat+1});
  return <>
    <Card style={{gap:8, padding:14}}>
      <Copy small style={{color:colors.accent, fontWeight:'800'}}>{copyText('Daily Puzzle')} · {puzzle.date}</Copy>
      <Title small>{game.name}</Title>
      <Row style={{justifyContent:'space-between'}}>
        <Copy>{goal(puzzle)}</Copy>
        <Copy small muted>{moveCountLabel(current.moves)}</Copy>
      </Row>
      <Copy accessibilityLiveRegion="polite" style={{fontWeight:'800',color:solved?colors.accent:colors.text}}>{status}</Copy>
      <Row>
        <Button compact secondary={!current.result} onPress={restart}>{copyText('Try again')}</Button>
        <SharePuzzle card={puzzle} solved={solved ? current.moves : undefined}/>
        <PuzzleGamesButton/>
      </Row>
    </Card>
    {error ? <Notice error>{error}</Notice> : null}
    <GameRenderer identity={game} spec={game.declarative_ui} movePulse={game.match_display?.move_pulse}
      boardPresentation={presentation} publicView={game.all_state_public === true}
      showDestinationsAfterSelection={!!game.match_display?.show_destinations &&
        game.version >= (game.match_display.destinations_from_version ?? 1)}
      contextKey={puzzle.path} showToolbar={false} frameHeight={Math.max(320, height-320)}
      message={{...message, locale:getLocale(), direction:getDirection(),
        strings:gameTexts(game)?.strings || game.declarative_ui?.strings || {}}}
      onMove={async move => setCurrent(await advance(puzzle, current, call, move))}
      onError={failure => setError(failure.message)}/>
  </>;
}
