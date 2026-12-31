import React, {useEffect, useRef, useState} from 'react';
import {ScrollView, View} from 'react-native';
import type {Game} from '../core/types';
import {gameCopy} from '../core/game-copy';
import {reportGameFailure} from '../core/reporting';
import {GameRenderer} from '../game/GameRenderer';
import {hintLabel} from '../game/runtime';
import {beginning, loadPosition, progressKey, savePosition, scriptRevision, type Position} from '../game/learningProgress';
import {matchesAnswer, tutorialSession, type TutorialFrame} from '../game/tutorial';
import {walkthroughPlayers, type WalkthroughData} from '../game/walkthrough';
import {copyText, gameTexts, getDirection, getLocale} from '../platform/i18n';
import {Button, Card, colors, Copy, Notice, Row} from './components';
import {text, useApp} from './context';
import {HistoryGlyph} from './HistoryGlyph';
import {walkthroughCall} from './Walkthrough';

export function Tutorial({game, data, viewportHeight, onExit, onBeginPlay}: {
  game: Game; data: WalkthroughData; viewportHeight: number; onExit: () => void; onBeginPlay: () => void;
}) {
  const {p} = useApp();
  const key = progressKey(p.baseUrl, p.account?.id, game, 'tutorial');
  const [session] = useState(() => {
    const count = game.walkthrough?.player_count ?? Math.min(...game.allowed_player_counts);
    const lesson = game.interactive_tutorial;
    const locale = getLocale();
    const copy = gameCopy(game);
    const translate = (source: string) => copy(lesson?.translations?.[locale]?.[source]
      ?? game.translations?.[locale]?.tutorial_strings?.[source] ?? source);
    // Older clients inserted a goal page for later narration. Their saved
    // indices and solved flags refer to different pages in these lessons.
    const removedGoal = !lesson?.steps?.length && data.steps[0]?.move != null &&
      data.steps.some(step => step.move == null && step.text);
    return {...tutorialSession(lesson, data, count, game.declarative_ui,
      walkthroughCall(game, walkthroughPlayers(count)), locale, getDirection(),
      gameTexts(game)?.strings || game.declarative_ui.strings || {}, translate),
      revision: scriptRevision(game.version, [lesson, game.walkthrough]) + (removedGoal ? '.no-goal' : '')};
  });
  const [position, setPosition] = useState<Position | null>(null);
  const [frame, setFrame] = useState<TutorialFrame | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [hint, setHint] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [height, setHeight] = useState(0);
  const [captionHeight, setCaptionHeight] = useState(0);
  const body = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const index = position?.index ?? 0;
  const solved = !!position?.solved;
  const last = index === session.total - 1;
  const exercise = !!frame?.answer && !solved;
  const dock = viewportHeight >= 420;

  useEffect(() => {
    let alive = true;
    void loadPosition(key, session.revision, session.total).then(saved => { if (alive) setPosition(saved); });
    return () => { alive = false; };
  }, [key, session]);
  useEffect(() => {
    if (!position) return;
    let alive = true;
    void session.frame(position.index, position.solved, () => alive).then(next => {
      if (!alive) return;
      setFrame(next);
      void savePosition(key, session.revision, position);
      if (next.kind === 'practice' && next.answer && !position.solved) {
        void hintLabel(next.spec.ui_code, next.message, next.answer).then(label => {
          if (alive) setHint(label ?? '');
        }).catch(() => { if (alive) setHint(''); });
      }
    }).catch(reason => { if (alive) setError(String(reason)); });
    return () => { alive = false; };
  }, [position, session, key]);

  const go = (target: number, correct = false) => {
    setError(''); setHint(null); setAttempt(0); setFrame(null);
    body.current?.scrollTo({y: 0, animated: false});
    setPosition({index: target, solved: correct});
  };
  const content = frame && <View style={{gap: 12}}>
    <View onLayout={event => setCaptionHeight(event.nativeEvent.layout.height)} style={{gap: 6}}>
      <Copy testID="tutorial-text" accessibilityLiveRegion="polite">{frame.text}</Copy>
      {exercise && <Copy testID="tutorial-feedback" accessibilityLiveRegion="polite"
        style={{color: attempt ? colors.error : colors.accent, fontWeight: '700'}}>
        {attempt ? copyText('Try again') : copyText('Your turn')}
        {attempt && frame.hint ? ' · ' + frame.hint : hint ? ' · ' + hint : ''}
      </Copy>}
      {solved && <Copy testID="tutorial-success" accessibilityLiveRegion="polite"
        style={{color: colors.accent, fontWeight: '700'}}>✓ {frame.success || copyText('Done')}</Copy>}
    </View>
    <View testID="tutorial-stage" style={{backgroundColor: colors.surface}}>
      <GameRenderer identity={game} spec={frame.spec} message={frame.message}
        contextKey={JSON.stringify([key, index, solved, attempt])} suppressAutoAdvance showToolbar={false}
        frameHeight={dock && height ? Math.max(160, height - captionHeight - 16) : undefined}
        onMove={move => {
          if (!frame.answer || solved) return;
          if (matchesAnswer(move, frame.answer)) go(index, true);
          else setAttempt(n => n + 1);
        }}
        onError={(failure, stage) => {setError(failure.message); reportGameFailure(failure, stage);}}/>
    </View>
  </View>;
  return <View testID="tutorial" style={[{gap: 12, minWidth: 0}, dock && {height: viewportHeight}]}>
    <Row>
      <Copy small muted testID="tutorial-position">
        {text(p, 'ui.walkthrough.step', 'Step {n} of {total}', {n: index + 1, total: session.total})}
      </Copy>
      <View style={{flex: 1, height: 5, borderRadius: 3, backgroundColor: colors.border}}>
        <View style={{width: `${100 * (index + 1) / session.total}%`, height: 5, borderRadius: 3, backgroundColor: colors.accent}}/>
      </View>
      <Button secondary compact testID="tutorial-exit" onPress={onExit}>{copyText('Close')}</Button>
    </Row>
    {error ? <Notice error>{error}</Notice> : !frame && <Copy muted>{text(p, 'ui.state.loading', 'Loading…')}</Copy>}
    {dock ? <ScrollView ref={body} nestedScrollEnabled style={{flex: 1, minHeight: 0}}
      onLayout={e => setHeight(e.nativeEvent.layout.height)}>{content}</ScrollView> : content}
    <Card><Row>
      <Button compact secondary label={copyText('Go to start')} testID="tutorial-start"
        disabled={!index && !solved && !attempt} icon={<HistoryGlyph kind="start"/>}
        onPress={() => go(beginning.index)}>{null}</Button>
      <Button compact secondary testID="tutorial-back" disabled={!index}
        onPress={() => go(index - 1)}>{text(p, 'ui.walkthrough.back', '← Back')}</Button>
      <View style={{flex: 1}}/>
      {frame?.kind === 'practice' && exercise && (attempt > 0 || hint === '') &&
        <Button secondary compact testID="tutorial-skip" onPress={() => last ? onExit() : go(index + 1)}>
          {copyText('Skip')}</Button>}
      {last && !exercise && frame
        ? <Button compact testID="tutorial-finish" onPress={onBeginPlay}>{copyText('Begin play')}</Button>
        : <Button compact testID="tutorial-next" disabled={!frame || exercise}
            onPress={() => go(index + 1)}>{text(p, 'ui.walkthrough.next', 'Next →')}</Button>}
    </Row></Card>
  </View>;
}
