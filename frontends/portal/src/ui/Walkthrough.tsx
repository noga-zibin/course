import {HistoryGlyph} from './HistoryGlyph';
import {progressKey, loadPosition, savePosition, scriptRevision} from '../game/learningProgress';
import {gameCopy} from '../core/game-copy';
import React, {useEffect, useRef, useState} from 'react';
import {ScrollView, View, useWindowDimensions} from 'react-native';
import {usesPublicRulesState} from '../core/public-game-state';
import type {Game} from '../core/types';
import {reportGameFailure} from '../core/reporting';
import {WalkthroughRemote, type WalkthroughPaint} from './WalkthroughRemote';
import {executeGame} from '../game/runtime';
import {GameRenderer} from '../game/GameRenderer';
import {
  WalkthroughMachine, walkthroughMessage, walkthroughPlayers,
  type WalkthroughCall, type WalkthroughCurrent, type WalkthroughData,
} from '../game/walkthrough';
import {copyText, gameTexts, getDirection, getLocale} from '../platform/i18n';
import {Button, Card, Copy, LoadingSpinner, Notice, Row, Title, colors} from './components';
import {text, useApp} from './context';

/* A guided walkthrough plays the game's declared script on its real board:
 * the same seeds and frozen clock the publication gate replayed with,
 * so every device steps through the exact line that was validated. The
 * board is watched, never played — the machine's message keeps the acting
 * seat null. */
const WALKTHROUGH_SEED = 0;
const WALKTHROUGH_NOW = 0;

export function walkthroughCall(game: Game, players: ReturnType<typeof walkthroughPlayers>): WalkthroughCall {
  const seed = game.walkthrough?.seed ?? WALKTHROUGH_SEED;
  return async (name, args, moveCount) => {
    if (name === 'viewFor' && usesPublicRulesState(game)) return args[0];
    const moveSeed = name === 'applyMove' && game.walkthrough?.vary_seed
      ? (seed + moveCount + 1) >>> 0 : seed;
    return executeGame({server_code: game.server_code!, game_schemas: game.game_schemas}, name, args, {
      players: players.map((player) => ({
        id: player.id, kind: player.kind, active: true,
        display_name: player.name, picture_url: '', max_loss: 0,
      })),
      pot: 0, move_count: moveCount,
    }, moveSeed, WALKTHROUGH_NOW);
  };
}

export function Walkthrough({game, data, viewportHeight, onExit, onBeginPlay}: {
  game: Game; data: WalkthroughData; viewportHeight: number; onExit: () => void;
  onBeginPlay?: () => void;
}) {
  const {width,height} = useWindowDimensions();
  // Keep the caption and controls in view on large landscape displays.
  // Short landscape screens still need the full scrollable board.
  const dockNavigation = viewportHeight > 0 && (width < height || viewportHeight >= 600);
  const [bodyHeight, setBodyHeight] = useState(0);
  const [captionHeight, setCaptionHeight] = useState(16);
  const {p} = useApp();
  const t = (key: string, fallback: string, params: Record<string, unknown> = {}) => text(p, key, fallback, params);
  const sessionRef = useRef<{machine: WalkthroughMachine; players: ReturnType<typeof walkthroughPlayers>} | null>(null);
  if (!sessionRef.current) {
    const players = walkthroughPlayers(game.walkthrough?.player_count ?? Math.min(...game.allowed_player_counts));
    sessionRef.current = {
      players,
      machine: new WalkthroughMachine(
        data.steps, players, walkthroughCall(game, players),
        (source) => gameCopy(game)(game.translations?.[getLocale()]?.tutorial_strings?.[source] ?? source)),
    };
  }
  const session = sessionRef.current;
  const key = progressKey(p.baseUrl, p.account?.id, game, 'walkthrough');
  const [revision] = useState(() => scriptRevision(game.version, game.walkthrough ?? data));
  const [current, setCurrent] = useState<WalkthroughCurrent | null>(null);
  const [busy, setBusy] = useState(true);
  const [skipping, setSkipping] = useState(false);
  const [animating, setAnimating] = useState(false);
  const [paintedMove, setPaintedMove] = useState<number | null>(null);
  const [speed, setSpeed] = useState(1);
  const [error, setError] = useState('');
  const paint = useRef<WalkthroughPaint>({move: null, animating: false, notify: null});
  const autoplay = useRef(true);
  const navigation = useRef(0);
  const pending = useRef(Promise.resolve());
  useEffect(() => {
    let alive = true;
    setSkipping(false);
    loadPosition(key, revision, session.machine.total)
      .then(position => {
        autoplay.current = position.index === 0;
        return alive ? session.machine.seek(position.index, () => alive) : null;
      })
      .then((step) => { if (alive) { setCurrent(step); setBusy(false); } })
      .catch((reason) => {
        if (alive) { setError(reason instanceof Error ? reason.message : String(reason)); setBusy(false); }
      });
    return () => { alive = false; navigation.current++; };
  }, [session, key, revision]);
  const machine = session.machine;
  const players = session.players;
  const seek = async (index: number, skip = false) => {
    const ticket = ++navigation.current;
    setBusy(true);
    setSkipping(skip);
    setError('');
    const run = pending.current.then(async () => {
      if (ticket !== navigation.current) return;
      // Retain completed snapshots, but stop building the rest of a long
      // chapter after Exit or a newer navigation request.
      const frame = await machine.seek(index, () => ticket === navigation.current);
      if (ticket === navigation.current) setCurrent(frame);
    });
    pending.current = run.catch(() => {});
    try { await run; }
    catch (reason) {
      if (ticket !== navigation.current) return;
      setError(reason instanceof Error ? reason.message : String(reason));
      throw reason;
    } finally { if (ticket === navigation.current) setBusy(false); }
  };
  const stepBy = (direction: number) => {
    autoplay.current = direction > 0;
    if (current) void seek(current.index + direction).catch(() => {});
  };
  const skipTo = (index: number) => {
    autoplay.current = false;
    void seek(index, index > 0).catch(() => {});
  };
  const range = current && machine.silentRange(current.index);
  const finished = current?.isLast && current.status === 'over';
  // Seeking updates the script index before the renderer reaches that
  // position. In particular, Skip still lets a move already in motion finish.
  const positionReady = current !== null && paintedMove === current.moveCount && !animating;
  useEffect(() => {
    if (skipping && !busy && (positionReady || error)) setSkipping(false);
  }, [skipping, busy, positionReady, error]);
  // A chapter jump computes every uncached position before updating current.
  // Use the counter slot through the final paint so the button stays put.
  const skipProgress = skipping && !error && (busy || !positionReady)
    ? <View testID="walkthrough-skip-progress" role="status" accessibilityLiveRegion="polite"
        style={{flexDirection: 'row', alignItems: 'center', gap: 4}}>
        <LoadingSpinner decorative color={colors.accent}/>
        <Copy small>{t('ui.state.loading', 'Loading…')}</Copy>
      </View>
    : null;
  useEffect(() => {
    if (current && current.moveCount === paintedMove)
      void savePosition(key, revision, {index: current.index, solved: false});
  }, [key, revision, current, paintedMove]);
  const starting = !error && (!current || (current.isFirst && !positionReady));
  const showReplay = current && !current.isFirst && !current.isLast;
  // In the daily dialog a second header row pushes Next below the fold
  // when the replay button appears. Keep wrapping available for long labels.
  const compactHeader = showReplay && viewportHeight === 0 && width < 430;
  const openingCaption = positionReady && current?.isFirst && !current.isLast && !range;
  const nextLabel = current?.nextPlaysMove ? copyText('Show move') : t('ui.walkthrough.next', 'Next →');
  const showBodyCaption = starting || !range;
  const message = current
    ? walkthroughMessage(players, current,
        gameTexts(game)?.strings || game.declarative_ui?.strings || {}, getLocale(), getDirection())
    : null;
  const board = message
    ? <View testID="walkthrough-stage" style={{backgroundColor: colors.surface, width: '100%', minWidth: 0}}>
        <GameRenderer identity={game} spec={game.declarative_ui} movePulse={game.match_display?.move_pulse} message={message} showToolbar={false} suppressAutoAdvance
          frameHeight={dockNavigation && bodyHeight > 0
            ? Math.max(96, bodyHeight - (showBodyCaption ? captionHeight : 0)) : undefined}
          contextKey={`walkthrough:${game.id}:${game.version}`}
          onScene={(_scene, applied) => {
            paint.current.move = applied.move_count ?? null;
            setPaintedMove(paint.current.move);
            paint.current.notify?.();
          }}
          onAnimationStateChange={(busy) => {paint.current.animating = busy; setAnimating(busy); paint.current.notify?.();}}
          onMove={() => { /* a walkthrough is watched, not played */ }}
          onError={(failure, stage) => { setError(failure.message); reportGameFailure(failure, stage); }}/>
      </View>
    : null;
  const caption = starting
    ? <Copy muted accessibilityLiveRegion="polite" testID="walkthrough-loading">{t('ui.state.loading', 'Loading…')}</Copy>
    : !range && current && positionReady && <View style={{gap: 6}}>
        {openingCaption && <Copy testID="walkthrough-guidance" style={{color: colors.accent}}>
          {copyText('This demo plays the moves for you. Select “{action}” to continue.', {action: nextLabel})}
        </Copy>}
        <Copy accessibilityLiveRegion="polite" testID="walkthrough-text">
          {finished ? t('ui.match.finished', 'Match finished') : current.text}
        </Copy>
      </View>;
  // Keep even a long opening rule in the scrollable body so it cannot
  // squeeze the board out of the viewport. Paint the gap as the board shrinks.
  // React Native Web registers onLayout observation when the view mounts.
  const bodyCaption = dockNavigation && showBodyCaption && <View testID="walkthrough-caption-panel"
    key={caption ? 'caption' : 'caption-space'}
    style={{backgroundColor: colors.background, ...(openingCaption ? {paddingBottom: 16} : {paddingTop: 16}),
      ...(caption ? {} : {height: captionHeight})}}
    onLayout={caption ? event => setCaptionHeight(Math.ceil(event.nativeEvent.layout.height)) : undefined}>
    {caption}
  </View>;
  const position = skipProgress ?? <Copy small muted testID="walkthrough-position">
    {current?.progress && positionReady ? t('ui.walkthrough.step', 'Step {n} of {total}', current.progress) : ''}
  </Copy>;
  const skipAheadIndex = current?.skipAheadIndex;
  const navigationControls = range && current
    ? <WalkthroughRemote key={range.start} {...range} index={current.index}
        moveCount={current.moveCount} paintedMove={paintedMove} totalMoves={current.totalMoves}
        autoplay={autoplay.current} speed={speed} onSpeedChange={setSpeed}
        skipIndex={machine.nextCaptionIndex(current.index)} skipProgress={skipProgress}
        onSkip={() => skipTo(machine.nextCaptionIndex(current.index))}
        nextLabel={t('ui.walkthrough.next', 'Next →')}
        paint={paint.current} seek={seek}
        onError={reason => setError(reason.message)}/>
    : <Row>
        <Button compact secondary testID="walkthrough-back" disabled={busy || !current || current.isFirst}
          onPress={() => stepBy(-1)}>
          {t('ui.walkthrough.back', '← Back')}
        </Button>
        {skipAheadIndex == null && position}
        <View style={{flex: 1}}/>
        {current?.isLast ? <>
          <Button compact secondary testID="walkthrough-replay" disabled={busy || !positionReady}
            onPress={() => { autoplay.current = false; void seek(0).catch(() => {}); }}>
            {copyText('Replay walkthrough')}
          </Button>
          <Button compact secondary testID="walkthrough-exit-end" onPress={onExit}>
            {t('ui.walkthrough.exit', 'Exit walkthrough')}
          </Button>
          <Button compact testID="walkthrough-begin-play" disabled={busy || !positionReady} onPress={onBeginPlay ?? onExit}>
            {copyText('Begin play')}
          </Button>
        </> : <Button compact testID="walkthrough-next" disabled={busy || !positionReady}
          onPress={() => stepBy(1)}>
          {nextLabel}
        </Button>}
      </Row>;

  return <View testID="walkthrough" style={[{gap: 16, minWidth: 0}, dockNavigation && {height:viewportHeight}]}>
    <Row style={compactHeader ? {gap: 4} : undefined}>
      <Title small>{t('ui.portal.walkthrough', 'Walkthrough')}</Title>
      <View style={{flex: 1}}/>
      {showReplay &&
        <Button compact secondary icon={<HistoryGlyph kind="start"/>} label={copyText('Replay walkthrough')}
          testID="walkthrough-start" disabled={busy} onPress={() => skipTo(0)}>{null}</Button>}
      <Button compact={compactHeader ? 'narrow' : true} secondary testID="walkthrough-exit" onPress={onExit}>{t('ui.walkthrough.exit', 'Exit walkthrough')}</Button>
    </Row>
    {error ? <Notice error>{error}</Notice> : null}
    {!dockNavigation && openingCaption && caption}
    {dockNavigation
      ? <ScrollView testID="walkthrough-body-scroll" nestedScrollEnabled
          onLayout={event => setBodyHeight(Math.floor(event.nativeEvent.layout.height))}
          style={{flex: 1,minHeight: 0}}>
          {openingCaption && bodyCaption}
          {board}
          {!openingCaption && bodyCaption}
        </ScrollView>
      : board}
    <Card testID="walkthrough-navigation" style={skipAheadIndex == null ? undefined : {gap: 8}}>
      {!dockNavigation && !openingCaption && caption}
      {skipAheadIndex != null && <Row style={{justifyContent: 'space-between'}}>
        {position}
        <Button compact secondary testID="walkthrough-skip-ahead" disabled={busy || !positionReady}
          onPress={() => skipTo(skipAheadIndex)}>
          {copyText('Skip to next explanation')}
        </Button>
      </Row>}
      {navigationControls}
    </Card>
  </View>;
}
