import React, {useEffect, useRef, useState} from 'react';
import {AccessibilityInfo, View} from 'react-native';
import {Button, Copy, Row} from './components';
import {historyButtons, HistoryGlyph} from './HistoryGlyph';
import {createMatchHistoryController, historyControls} from './matchHistory';
import {copyText} from '../platform/i18n';

export type WalkthroughPaint = {
  move: number | null;
  animating: boolean;
  notify: (() => void) | null;
};

export const WALKTHROUGH_HOLD_MS = 1000;
export const WALKTHROUGH_SPEEDS = [0.5, 1, 2] as const;

type Props = {
  start: number; end: number; index: number;
  moveCount: number; paintedMove: number | null; totalMoves: number;
  autoplay: boolean; speed: number; onSpeedChange: (speed: number) => void;
  skipIndex: number; skipProgress: React.ReactElement | null; onSkip: () => void; nextLabel: string;
  paint: WalkthroughPaint;
  seek: (index: number) => Promise<void>;
  onError: (error: Error) => void;
};

export function WalkthroughRemote(props: Props) {
  const latest = useRef(props);
  latest.current = props;
  const userDrove = useRef(false);
  const [, render] = useState(0);
  const [history] = useState(() => createMatchHistoryController({
    snapshot: () => {
      const {start, end, index, seek} = latest.current;
      return {
        scope: 'walkthrough', total: end - start, replayIndex: index - start, ready: true,
        replay: async (relative) => {
          const target = relative === null ? end : start + relative;
          if (target !== latest.current.index) await seek(target);
          return target - start;
        },
      };
    },
    onChange: () => render(value => value + 1),
    onError: reason => latest.current.onError(reason),
    holdMs: WALKTHROUGH_HOLD_MS,
    speed: () => latest.current.speed,
  }));
  useEffect(() => {
    const {paint, autoplay} = latest.current;
    history.mount();
    const notify = () => {
      const {moveCount, index, start} = latest.current;
      if (paint.move !== null) history.onScene('walkthrough', null, {replay: {index: paint.move - moveCount + index - start}});
      history.onAnimationStateChange('walkthrough', paint.animating);
    };
    paint.notify = notify;
    notify();
    let alive = true;
    // Reduced motion means the reader drives: no silent autoplay starts,
    // but play, stepping, speed, skip, and exit all remain available.
    // A lone captioned move is already at the range end when Next plays
    // it; dwell on its consequence instead of restarting from the caption.
    const shouldAutoplay = autoplay && latest.current.index < latest.current.end;
    AccessibilityInfo.isReduceMotionEnabled()
      .then(reduced => { if (alive && shouldAutoplay && !reduced && !userDrove.current) void history.playPause(); })
      .catch(() => { if (alive && shouldAutoplay && !userDrove.current) void history.playPause(); });
    const subscription = AccessibilityInfo.addEventListener('reduceMotionChanged', reduced => {
      if (reduced) history.stopPlayback();
    });
    return () => { alive = false; subscription.remove(); paint.notify = null; history.dispose(); };
  }, [history]);
  const controls = historyControls(history);
  const canSkip = props.skipIndex > props.index;
  const skip = () => {
    userDrove.current = true;
    history.stopPlayback();
    props.onSkip();
  };
  return <View style={{gap: 8}}>
    <Row>
      {historyButtons(controls).map(control =>
        <Button key={control.id} compact secondary testID={control.id} label={control.label}
          icon={<HistoryGlyph kind={control.kind}/>} disabled={control.disabled}
          onPress={() => { userDrove.current = true; control.onPress(); }}>{null}</Button>
      )}
      {/* Rapid seeks can advance the script while the board is still animating
          an earlier move. Follow the scene the renderer actually applied. */}
      {props.skipProgress ?? <Copy small muted testID="walkthrough-move-progress">
        {props.paintedMove != null && props.paintedMove > 0
          ? copyText('Move {v0} of {v1}', {v0: props.paintedMove, v1: props.totalMoves}) : ''}
      </Copy>}
      {/* Wrap the speed choices together when the history row is full. */}
      <Row style={{marginStart: 'auto'}}>
        {WALKTHROUGH_SPEEDS.map(speed =>
          <Button key={speed} compact secondary selected={props.speed === speed}
            testID={`walkthrough-speed-${speed}`}
            label={copyText('Playback speed: {speed}×', {speed})}
            onPress={() => props.onSpeedChange(speed)}>{`${speed}×`}</Button>
        )}
      </Row>
    </Row>
    {canSkip && <Row>
      <Button compact secondary testID="walkthrough-skip-explanation" disabled={!!props.skipProgress} onPress={skip}>
        {copyText('Skip to next explanation')}
      </Button>
      {props.index >= props.end && <View style={{flex: 1}}/>}
      {props.index >= props.end && <Button compact testID="walkthrough-next" disabled={!!props.skipProgress} onPress={skip}>
        {props.nextLabel}
      </Button>}
    </Row>}
  </View>;
}
