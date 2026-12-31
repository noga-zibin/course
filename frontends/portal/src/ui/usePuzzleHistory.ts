import {useCallback, useEffect, useMemo, useReducer, useRef, useState} from 'react';
import {decisionFrame, opening, recordFrame, type Attempt, type Puzzle, type PuzzleHistory} from '../game/puzzle';
import type {StateMessage} from '../game/types';
import {createMatchHistoryController, historyControls, type MatchHistoryControls} from './matchHistory';

export type PuzzleDock = {
  path: string;
  history: MatchHistoryControls;
  status: string;
  focused: boolean;
  toggleFocus: () => void;
  details: () => void;
};

export function usePuzzleHistory(puzzle: Puzzle, blocked: boolean) {
  const [line, setLine] = useState<PuzzleHistory>(() => ({frames:[opening(puzzle)], cursor:0}));
  const latest = useRef({line, blocked});
  latest.current = {line, blocked};
  const [revision, changed] = useReducer(n => n + 1, 0);
  const [player] = useState(() => createMatchHistoryController({
    snapshot: () => {
      const {line:{frames, cursor}, blocked} = latest.current;
      const total = frames.length - 1;
      return {
        scope: puzzle.path, total, replayIndex: cursor, ready: !blocked,
        replay: async index => {
          const target = index ?? total;
          setLine(previous => previous.frames === frames ? {frames, cursor:target} : previous);
          return target;
        },
      };
    },
    onChange: changed,
  }));
  useEffect(() => {
    player.mount();
    return () => player.dispose();
  }, [player]);
  useEffect(() => { if (blocked) player.stopPlayback(); }, [player, blocked]);

  const controls = useMemo(() => {
    const step = (direction: -1 | 1) => {
      player.stopPlayback();
      setLine(previous => ({...previous, cursor:decisionFrame(puzzle, previous, direction)}));
    };
    return {...historyControls(player), puzzle:true,
      onPrevious:()=>step(-1), onNext:()=>step(1)};
  }, [puzzle, player, revision, line, blocked]);

  const record = useCallback((next: Attempt) => {
    // An old timer or verification response cannot overwrite a seek or a branch.
    setLine(previous => previous === line ? recordFrame(puzzle, previous, next) : previous);
  }, [line, puzzle]);
  const onScene = useCallback((_scene:unknown, applied:StateMessage) => {
    if (applied.replay) player.onScene(puzzle.path, null, applied);
  }, [player,puzzle.path]);
  const onAnimationStateChange = useCallback((busy:boolean) => {
    player.onAnimationStateChange(puzzle.path, busy);
  }, [player,puzzle.path]);
  return {controls, record, onScene, onAnimationStateChange, current:line.frames[line.cursor],
    stopPlayback:player.stopPlayback, playbackError:player.error()};
}
