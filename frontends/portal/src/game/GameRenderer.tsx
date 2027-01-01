import {gameCopy, sceneCopy} from '../core/game-copy';
import {AccountScopeChangedError} from '../core/account-scope';
import {recordDiagnosticLog,recordDiagnosticEvent} from '../core/diagnostics';
import type {GameFailureStage} from '../core/reporting';
import {createDragFrames} from '../core/dragFrames';
import {copyText,getLocale,playerText,t} from '../platform/i18n';
import React, { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { AccessibilityInfo, ActivityIndicator, AppState, PanResponder, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View, useWindowDimensions, type GestureResponderEvent } from 'react-native';
import Svg, { Circle, Defs, Ellipse, Image as SvgImage, Line, Polygon, Polyline, Rect, SvgAst, parse, Text as SvgText, Use } from 'react-native-svg';
import {PracticeGuide} from './PracticeGuide';
import G from './SceneGroup';
import type { Board, Control, GameSpec, Json, Motion, Piece, PieceAction, PieceType, Point, PresentationResult, Scene, StateMessage, Target, UIEvent } from './types';
import { assetURI, boardCell, cameraLimits, contentBounds, pieceActions, position, validateSpec } from './validation';
import { animateUpdate, canMove, historyChanges, piecePickup, hitTarget, hitDragTarget, implicitPieceTap, pieceName, pieceSize, presentationSteps, targetBox, targetShape, validNumber, controlEnabled, eventAllowed, localOnlyControl, maySubmitMove } from './interactions';
import { AutoAdvanceController } from './autoAdvance';
import { sceneFontFamily } from './fonts';
import { runPreparedPresentation } from './runtime';
import { InvalidLocalMoveError } from './invalidLocalMove';
import { animateLastMove, moveTracks, trackPosition, type MoveTrack } from './moveAnimations';
import { animateSceneUpdate, sceneTracks, sceneTransform, type SceneTrack } from './sceneAnimations';
import {TabletopGraphic} from './TabletopGraphic';
import {compileTimeline,inferredGroupTracks, pathsTimeline} from './composition';
import {selectionDestinations,selectionEventAt,selectionPickup,selectionSources,type DragSelection,type SelectionSource} from './dragSelection';
import {dragPosition,pieceGrabOffset} from './dragPosition';
import {projectCanvas,scenePoint} from './boardInputGeometry';
import {useBoardInput,type BoardInputResult} from './BoardInput';
import {liveMoveDuration,pieceAnimation,STATIC_PIECE_Z_MAX} from './pieceAnimations';
import {animateMoveScene,moveSoundForScene} from './moveFeedback';
import {playGameMoveSound,unlockGameSounds} from './gameSound';
import type {MovePulse} from './matchBoardLayout';

export type MatchMenuAction = {label:string; press:()=>void};

export type GameRendererProps = {
  identity?: Parameters<typeof gameCopy>[0];
  spec: unknown;
  message: StateMessage;
  presentationHistory?: {view:Json;move_count:number;last_move_player_index?:number|null}[];
  onMove: (move: Json, beforeHandoff?: import('./types').HandoffPresentation) => unknown | Promise<unknown>;
  onError?: (error: Error, stage?: GameFailureStage) => void;
  contextKey?: string;
  deliveryKey?: number;
  onAnimationStateChange?: (busy:boolean)=>void;
  onInputPendingChange?: (pending:boolean)=>void;
  onScene?: (scene:Scene,message:StateMessage,localState?:Json,submitted?:boolean)=>void;
  practiceGesture?: UIEvent;
  movePreview?: boolean;
  showToolbar?: boolean;
  menuActionId?: string;
  onMenuActionChange?: (action?:MatchMenuAction)=>void;
  showDestinationsAfterSelection?: boolean;
  publicView?: boolean;
  /** Only the shared-device host can request a private turn curtain. */
  privateHandoff?: 'enabled' | 'savingHint';
  omitPieceId?: string;
  pendingTurnLabelId?: string;
  boardPresentation?: {
    dragSelection?: DragSelection;
    visibleBoard?: (board: Board) => boolean;
    presentScene: (scene: Scene, message: StateMessage, previousScene?: Scene, previousMessage?: StateMessage | null) => Scene;
    pieceTypeOverrides?: Record<string, Partial<PieceType>>;
    activeOutlineWidth?: number;
    controlsBelowBoard?: boolean;
    fitBoard?: boolean;
    cameraEnabled?: boolean;
    animateOwnPaths?: boolean;
    motion?: Partial<Motion>;
  };
  movePulse?: MovePulse;
  frameHeight?: number;
  fillFrame?: boolean;
  fullscreen?: boolean;
  soundEnabled?: boolean;
  /** A guided surface (a walkthrough) steps at the reader's pace:
   * local-only controls still work, but `auto_advance` never schedules. */
  suppressAutoAdvance?: boolean;
};

const copy = <T,>(value: T): T => JSON.parse(JSON.stringify(value));
const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));
/** The game's opt-in scene typeface, or undefined for the default. */
const fontOf = (spec: GameSpec) => sceneFontFamily(spec.font, Platform.OS);
const actionLabels: Record<PieceAction, {key: string; fallback: string}> = {
  tap: {key: 'ui.declarative.hints.tap', fallback: 'Select'},
  move: {key: 'ui.declarative.hints.move', fallback: 'Move'},
  rotate: {key: 'ui.declarative.hints.rotate', fallback: 'Rotate'},
  flip: {key: 'ui.declarative.hints.flip', fallback: 'Flip'},
  scale: {key: 'ui.declarative.hints.scale', fallback: 'Resize'},
};

function pieceActionLabel(action: PieceAction): string {
  const {key, fallback} = actionLabels[action];
  // Keep the English label for activation independent of input device.
  return action === 'tap' && getLocale() === 'en' ? copyText(fallback) : t(key, {}, fallback);
}

function errorOf(value: unknown) { return value instanceof Error ? value : new Error(String(value)); }

export function GameRenderer(props: GameRendererProps) {
  const serialized = useMemo(()=>JSON.stringify(props.spec),[props.spec]);
  const motion = props.boardPresentation?.motion;
  const pieceTypeOverrides = props.boardPresentation?.pieceTypeOverrides;
  const checked = useMemo(() => {
    try {
      const spec = validateSpec(JSON.parse(serialized));
      const pieceTypes = pieceTypeOverrides ? Object.fromEntries(Object.entries(spec.piece_types).map(([name,type]) =>
        [name,pieceTypeOverrides[name] ? {...type,...pieceTypeOverrides[name]} : type])) : spec.piece_types;
      return {spec: {...spec,piece_types:pieceTypes,...(motion ? {motion: {...spec.motion, ...motion}} : {})}};
    }
    catch (error) { return {error: errorOf(error)}; }
  }, [serialized, motion, pieceTypeOverrides]);
  useEffect(()=>{if(checked.error)recordDiagnosticLog('error','visible_game_error',checked.error);},[checked.error]);
  const viewer=props.publicView?'public':props.message.my_player_index??'spectator';
  const rendererKey=useMemo(()=>`${props.contextKey||''}:${serialized}:viewer:${viewer}`,[props.contextKey,serialized,viewer]);
  if (!checked.spec) return <Text accessibilityRole="alert" style={styles.error}>{playerText(checked.error?.message || copyText("Invalid game package"))}</Text>;
  return <Renderer {...props} key={rendererKey} spec={checked.spec} />;
}

type Camera = {zoom: number; x: number; y: number};
type Gesture = {
  selection?:SelectionSource;
  centered?:boolean;
  first: Point; last: Point; camera: Camera; piece?: string; target?: string; moved: boolean;
  kind: 'press' | 'pan' | 'pinch'; distance?: number; anchor?: Point; touch: boolean;
  grab:Point;toolbarPiece:string|null;toolbarPreview:string|null;
};
type Display = {scene: Scene; previous: Scene; animate: boolean; feedback?:boolean; serial: number; replay:boolean;ghosts:Piece[];inferGroups?:boolean;moves?:Map<string,MoveTrack>;tracks?:Map<string,SceneTrack>;started?:number};

function Renderer({spec, identity, message, presentationHistory, onMove, onError, deliveryKey,onAnimationStateChange,onInputPendingChange,onScene,practiceGesture,movePreview=false,showToolbar=true,menuActionId,onMenuActionChange,showDestinationsAfterSelection=false,publicView=false,privateHandoff,omitPieceId,pendingTurnLabelId,boardPresentation,movePulse,frameHeight,fillFrame=false,fullscreen=false,soundEnabled=false,suppressAutoAdvance=false}: GameRendererProps & {spec: GameSpec}) {
  const [display, setDisplay] = useState<Display>({scene: {}, previous: {}, animate: false, serial: 0,replay:false,ghosts:[]});
  const [error, setError] = useState('');
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState<false | 'move' | 'presentation'>(false);
  // Remove controls and private content together while the rules determine
  // the next seat. Keep the renderer alive for a rejected move or extra turn.
  const concealed = privateHandoff==='savingHint' || (privateHandoff==='enabled' && busy==='move');
  const [selected, setSelected] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [drag, setDragState] = useState<{id: string; at: Point; target?: string; selection?:SelectionSource} | null>(null);
  const dragFrames=useMemo(()=>createDragFrames<Point>('game_piece'),[]);
  const setDrag = (value: typeof drag) => setDragState(old=>
    old?.id===value?.id&&old?.target===value?.target&&old?.at.x===value?.at.x&&old?.at.y===value?.at.y ? old : value);
  const [camera, setCamera] = useState<Camera>({zoom: 1, x: 0, y: 0});
  const [width, setWidth] = useState(400);
  const [canvasHeight, setCanvasHeight] = useState(300);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [paintTick,setPaintTick]=useState(0);
  const [,setGestureTick]=useState(0);
  const dimensions = useWindowDimensions();
  const callbacks = useRef({onMove,onError,onAnimationStateChange,onInputPendingChange,onScene});
  callbacks.current = {onMove,onError,onAnimationStateChange,onInputPendingChange,onScene};
  const soundEnabledRef = useRef(soundEnabled); soundEnabledRef.current = soundEnabled;
  const alive = useRef(true), revision = useRef(0), renderedRevision = useRef(-1), sent = useRef(false);
  const local = useRef<Json>(null), latest = useRef<StateMessage | null>(null), lastPaint = useRef<StateMessage | null>(null);
  const sceneRef = useRef<Scene>({}), queue = useRef(Promise.resolve());
  const pendingSubmission = useRef<number | null>(null);
  const movePulses = useRef<{moveCount:number;pieces:Map<string,string>}|null>(null);
  const turnScene=useRef<Scene>({});
  const lastTap=useRef<string|undefined>(undefined);
  const lastResponse = useRef<PresentationResult | null>(null);
  const lastTimelineKey = useRef<string | undefined>(undefined);
  const animationKeys = useRef(new Map<string,string>());
  const paintOrder=useRef(new Map<string,number>());
  const selectedRef = useRef<string | null>(null), previewRef = useRef<string | null>(null);
  const gesture = useRef<Gesture | null>(null), motionUntil = useRef(0);
  const webPinching=useRef(false);
  const endGesture=(outcome:'released'|'cancelled'='cancelled')=>{
    dragFrames.finish(outcome);gesture.current=null;setGestureTick(value=>value+1);
  };
  const [motionBusy,setMotionBusy]=useState(false), motionTimer=useRef<ReturnType<typeof setTimeout> | null>(null);
  const canvas = useRef<React.ComponentRef<typeof View>>(null), surface=useRef<React.ComponentRef<typeof View>>(null), origin = useRef({x:0,y:0});
  const fittedGeometry=useRef('');
  const visibleBoards = useMemo(()=>boardPresentation?.visibleBoard ? spec.boards.filter(boardPresentation.visibleBoard) : undefined,[spec,boardPresentation]);
  const cameraEnabled=fullscreen||(boardPresentation?.cameraEnabled??(spec.viewport.camera_enabled!==false));
  const fitBoard=boardPresentation?.fitBoard||(fullscreen&&!fillFrame);
  const fitBoards=visibleBoards??(fitBoard?spec.boards:undefined);
  const bounds = useMemo(()=>contentBounds(spec,display.scene,fitBoards),[spec,display.scene,fitBoards]);
  const widthFittedHeight=width*bounds.height/bounds.width;
  // A measured frame fits the board below its controls in the actual safe-area
  // space. Do not enlarge a dense overview into a scrolling or clipped canvas;
  // the player can intentionally zoom in for larger pieces and destinations.
  const framed=frameHeight!==undefined&&frameHeight>0;
  const fill=framed&&fillFrame;
  const height=framed?canvasHeight:Math.max(1,Math.min(widthFittedHeight,dimensions.height));
  const limits = cameraLimits(bounds,camera.zoom);
  const view = {x: bounds.x + (bounds.width-limits.width)/2 + camera.x,
    y: bounds.y + (bounds.height-limits.height)/2 + camera.y, width:limits.width,height:limits.height};
  const current = useRef({camera,view,width,height,bounds,display,selected,preview,reducedMotion,framed,frameHeight,fill,windowHeight:dimensions.height});
  current.current={camera,view,width,height,bounds,display,selected,preview,reducedMotion,framed,frameHeight,fill,windowHeight:dimensions.height};
  const active = canMove(latest.current,sent.current) && renderedRevision.current === revision.current && !busy && !motionBusy;
  const dragSelection=boardPresentation?.dragSelection;
  const sources=useMemo(()=>selectionSources(spec,display.scene,dragSelection),[spec,display.scene,dragSelection]);
  // Preserve the painted turn while a batch presents computer moves.
  const inputPending = ready && !error && canMove(message) && canMove(lastPaint.current) && !active;
  useLayoutEffect(()=>{onInputPendingChange?.(inputPending);},[inputPending,onInputPendingChange]);
  // Presentation-only controls need a rendered, current, idle scene and
  // nothing else: turn, status, spectating and replay do not gate them.
  const localActive = ready && renderedRevision.current === revision.current && !busy && !motionBusy;
  const autoFire = useRef<(eventId: string, context: string) => void>(() => {});
  const autoAdvance = useMemo(() => new AutoAdvanceController({
    now: () => Date.now(),
    schedule: (run, delayMs) => setTimeout(run, delayMs),
    cancel: timer => clearTimeout(timer as ReturnType<typeof setTimeout>),
    fire: (eventId, context) => autoFire.current(eventId, context),
  }), []);
  // The host's own state identity, never anything the game returned: a
  // sequence's caps and a timer's right to fire are both keyed by it. An
  // identical redelivery keeps it; a move, a replay step or a new revision
  // changes it.
  const stateContext = useCallback(() => {
    const message = latest.current;
    return [revision.current, message?.move_count ?? '', message?.status ?? '',
      message?.replay ? 'replay' : '', message?.acting_for_player_index ?? ''].join('|');
  }, []);
  const select = (id: string | null) => {selectedRef.current=id;setSelected(id);};
  const showPreview = (id: string | null) => {previewRef.current=id;setPreview(id);};

  useLayoutEffect(()=>{fitGeometry();},[width,frameHeight,dimensions.width,dimensions.height,fill,fullscreen,fitBoard]);

  const report = useCallback((reason: unknown, stage?: GameFailureStage) => {
    if (!alive.current || reason instanceof AccountScopeChangedError) return;
    const failure = errorOf(reason); recordDiagnosticLog('error','visible_game_error',failure); setError(failure.message); callbacks.current.onError?.(failure,stage);
  }, []);

  useEffect(()=>{
    alive.current=true;
    AccessibilityInfo.isReduceMotionEnabled().then(value=>{if(alive.current)setReducedMotion(value);}).catch(()=>{});
    const subscription=AccessibilityInfo.addEventListener('reduceMotionChanged',setReducedMotion);
    return ()=>{alive.current=false;revision.current++;dragFrames.finish('cancelled');autoAdvance.dispose();subscription.remove();if(motionTimer.current)clearTimeout(motionTimer.current);callbacks.current.onAnimationStateChange?.(false);callbacks.current.onInputPendingChange?.(false);};
  },[dragFrames,autoAdvance]);

  useEffect(()=>{
    if(!reducedMotion)return;
    // Manual local controls remain; only the timer goes.
    autoAdvance.interrupt();
    motionUntil.current=0;
    if(motionTimer.current)clearTimeout(motionTimer.current);
    setMotionBusy(false);setDisplay(old=>({...old,animate:false,ghosts:[]}));
    callbacks.current.onAnimationStateChange?.(false);
  },[reducedMotion,autoAdvance]);

  useEffect(()=>{
    // Freeze auto-play while nobody is watching and resume with the time the
    // step had left, rather than firing late or in a burst on return.
    const update=()=>{
      const away=AppState.currentState==='background'||AppState.currentState==='inactive'
        ||(Platform.OS==='web'&&document.hidden);
      if(away)autoAdvance.pause();else autoAdvance.resume();
    };
    const subscription=AppState.addEventListener('change',update);
    if(Platform.OS==='web')document.addEventListener('visibilitychange',update);
    update();
    return ()=>{subscription.remove();if(Platform.OS==='web')document.removeEventListener('visibilitychange',update);};
  },[autoAdvance]);

  const replaying=Boolean(message.replay);
  useEffect(()=>{
    if(!display.animate||!replaying)return;
    let frame=0,previous:number|undefined,frames=0,slowFrames=0,maxGap=0;
    const measure=(time:number)=>{
      if(previous!==undefined){
        const gap=time-previous;
        frames++;
        if(gap>32)slowFrames++;
        maxGap=Math.max(maxGap,gap);
      }
      previous=time;
      frame=requestAnimationFrame(measure);
    };
    frame=requestAnimationFrame(measure);
    return ()=>{
      cancelAnimationFrame(frame);
      if(frames)recordDiagnosticEvent('history_animation_frames',{frames,slow_frames:slowFrames,max_gap_ms:Math.round(maxGap)});
    };
  },[display.animate,display.serial,replaying]);

  useEffect(()=>{
    if(Platform.OS!=='web')return;
    // Piece controls and account dialogs live outside the SVG canvas. Escape
    // must cancel a held piece there too, without taking over the dialog key.
    const cancel=(event:KeyboardEvent)=>{if(event.key==='Escape'){endGesture();setDrag(null);select(null);showPreview(null);}};
    window.addEventListener('keydown',cancel,true);
    return()=>window.removeEventListener('keydown',cancel,true);
  },[]);

  const apply = useCallback(async (input: StateMessage | {type:'ui_event';event:UIEvent;state_changed:StateMessage|null}, atRevision: number, stateChange: boolean, queuedAt?:number, localOnly = false, initialLocal:Json=local.current) => {
    const started=performance.now();
    const prepared = await runPreparedPresentation(spec,input,initialLocal,()=>
      alive.current && atRevision === revision.current,report);
    if (!prepared || !alive.current || atRevision !== revision.current) return;
    const {result,resolved} = prepared;
    const raw = result.scene;
    let next = boardPresentation ? boardPresentation.presentScene(resolved,latest.current!,sceneRef.current,lastPaint.current) : resolved;
    if(identity?.hidden_alternative_names?.length)next=sceneCopy(next,gameCopy(identity));
    const message=latest.current!;
    const moveCount=message.move_count;
    const previousMoveCount=lastPaint.current?.move_count;
    const newMove=stateChange&&!message.replay&&typeof moveCount==='number'&&Number.isInteger(moveCount)&&
      typeof previousMoveCount==='number'&&Number.isInteger(previousMoveCount)&&moveCount>previousMoveCount;
    let pulseDuration=0;
    if(movePulse&&newMove){
      const before=new Map((sceneRef.current.pieces||[]).map(piece=>[piece.id,piece.type]));
      const marks=new Map<string,string>();
      for(const piece of next.pieces||[]){
        if(movePulse.boards.includes(piece.board)&&movePulse.piece_types.includes(piece.type)&&
           before.get(piece.id)!==piece.type)marks.set(piece.id,piece.type);
      }
      movePulses.current=marks.size?{moveCount:moveCount!,pieces:marks}:null;
      if(marks.size)pulseDuration=movePulse.duration_ms;
    }else if(stateChange&&movePulses.current?.moveCount!==moveCount){
      movePulses.current=null;
    }
    const pulse=movePulses.current;
    if(movePulse&&pulse&&pulse.moveCount===moveCount&&next.pieces){
      next={...next,pieces:next.pieces.map(piece=>pulse.pieces.get(piece.id)===piece.type
        ? {...piece,animation:{kind:'pulse',key:`move-pulse-${moveCount}-${piece.id}`,duration_ms:movePulse.duration_ms}}
        : piece)};
    }
    if(newMove&&typeof moveCount==='number'){
      const before=sceneRef.current;
      const decorated=animateMoveScene(spec,before,next,moveCount,result.last_move_animations);
      next.pieces=decorated.pieces;
      if(soundEnabledRef.current)playGameMoveSound(moveSoundForScene(spec,before,next));
    }
    // A host may provide an equivalent control outside the board. Omit its
    // board counterpart from both rendering and hit testing.
    if (omitPieceId && next.pieces) next.pieces = next.pieces.filter(piece => piece.id !== omitPieceId);
    const incomingMoves = result.last_move_animations ?? null;
    const requested = result.animations ?? [];
    // A local-only control, tapped by the player or by the auto-advance
    // timer, can never submit a move or cause any other server effect: the
    // whole response is refused before the scene or local state changes.
    if (result.make_move !== undefined && !maySubmitMove(stateChange, localOnly, latest.current, sent.current)) {
      report(new Error(copyText("Only a current player interaction may submit a move")),'move_handling');
      return;
    }
    const previous=lastResponse.current;
    const historyStep=stateChange && !!message.replay && !!lastPaint.current?.replay &&
      Math.abs((message.move_count??NaN)-(lastPaint.current.move_count??NaN))===1;
    const reverse=historyStep && message.move_count!<lastPaint.current!.move_count!;
    const authored=reverse && previous ? previous : result;
    const groupScene=authored.scene.pieces?.some(p=>p.parent || p.pivot);
    const changed = JSON.stringify(next)!==JSON.stringify(sceneRef.current);
    const animations=reverse ? authored.last_move_animations??null : incomingMoves;
    const incomingTracks=result.animations===undefined ? undefined : sceneTracks(spec,next,requested,animationKeys.current);
    let explicit=authored.animations!==undefined;
    let tracks=reverse ? undefined : incomingTracks;
    let timeline=authored.timeline;
    const animateOwnPaths=movePreview||boardPresentation?.animateOwnPaths;
    if (!timeline && authored.animations && (groupScene || historyStep)) {
      timeline={key:'transforms',steps:[historyStep ? authored.animations : authored.animations.filter(a=>tracks?.has(a.piece_id))]};
    } else if (!timeline && !authored.animations && authored.last_move_animations && (groupScene || historyStep)) {
      timeline=pathsTimeline(authored.last_move_animations,spec.motion?.move_ms??1440);
    }
    let timelineGhosts:Piece[]=[];
    let timelineDuration:number|undefined;
    let animate = explicit
      ? !!tracks?.size && (stateChange?animateSceneUpdate(lastPaint.current,message,publicView):!!lastPaint.current&&canMove(message,sent.current))
      : stateChange && (animations===null
        ? animateUpdate(lastPaint.current,message) || (!!animateOwnPaths && animateLastMove(lastPaint.current,message,true,publicView))
        : animateLastMove(lastPaint.current,message,animateOwnPaths,publicView));
    if (timeline) {
      const plan=compileTimeline(spec,reverse?raw:previous?.scene??{},reverse?previous!.scene:raw,timeline,reverse);
      const fresh=authored.timeline ? lastTimelineKey.current!==authored.timeline.key :
        authored.animations ? !!tracks?.size : true;
      const eligible=authored.last_move_animations && !authored.timeline && !authored.animations
        ? animateLastMove(lastPaint.current,message,animateOwnPaths,publicView)
        : stateChange ? animateSceneUpdate(lastPaint.current,message,publicView) : !!lastPaint.current && canMove(message,sent.current);
      animate=!!plan.tracks.size && (historyStep || (fresh && eligible));
      tracks=plan.tracks;
      explicit=true;
      timelineGhosts=plan.ghosts;
      timelineDuration=plan.duration;
    }
    animate=animate||pulseDuration>0;
    if (result.timeline) lastTimelineKey.current=result.timeline.key;
    animate=animate && !current.current.reducedMotion;
    local.current = result.local_state === undefined ? null : copy(result.local_state);
    const revisionChanged=renderedRevision.current!==atRevision;
    renderedRevision.current=atRevision;
    if(stateChange&&boardPresentation?.dragSelection)turnScene.current=next;
    lastTap.current=input.type==='ui_event'&&input.event.type==='tap'?input.event.id:undefined;
    lastResponse.current=result;
    const inferGroups=Boolean(animate && !explicit && animations===null && groupScene && previous);
    if (inferGroups) tracks=inferredGroupTracks(spec,previous!.scene,raw);
    if (changed || animate && (tracks?.size || animations?.length)) {
      const before=sceneRef.current;
      sceneRef.current=next;
      const selectedId=selectedRef.current;
      if(input.type==='ui_event' && input.event.type==='tap' && input.event.id===selectedId &&
        before.pieces?.some(piece=>piece.id===selectedId && piece.selected) &&
        !next.pieces?.some(piece=>piece.id===selectedId && piece.selected)) {
        select(null);
      }
      const replay=animate&&!explicit&&animations===null&&(Boolean(latest.current?.replay)||spec.motion?.scene_transitions===true);
      const moves=explicit||animations===null?undefined:moveTracks(spec,animations);
      const started=Date.now();
      const ghosts=animate?(timeline?timelineGhosts:newMove||replay?historyChanges(before,next).removed:[]):[];
      setDisplay(old=>({scene:next,previous:before,animate,feedback:newMove&&!current.current.reducedMotion,serial:old.serial+1,replay,
        ghosts,moves,tracks,inferGroups,started}));
      if(animate){
        let movement=0;
        if (!explicit) {
          if (moves) movement=Math.max(0,...[...moves.values()].map(track=>track.duration));
          else if (pulseDuration) movement=pulseDuration;
          else if (newMove && !replay && !groupScene && spec.motion?.move_ms===undefined)
            movement=liveMoveDuration(spec,before,next,ghosts);
          else movement=spec.motion?.move_ms??1440;
        }
        const regularDuration=explicit?Math.max(0,...[...tracks!.values()].map(track=>track.duration+track.delay)):
          Math.max(movement,...(next.pieces||[]).filter(p=>animations===null||p.animation?.kind!=='move').map(p=>(p.animation?.duration_ms??(p.animation?.kind==='roll'?spec.motion?.roll_ms??650:0))+(p.animation?.delay_ms||0)))+(spec.motion?.roll_settle_ms??0)+(spec.motion?.turn_pause_ms??0);
        const duration=timelineDuration??Math.max(pulseDuration,regularDuration);
        motionUntil.current=Date.now()+duration;setMotionBusy(true);callbacks.current.onAnimationStateChange?.(true);
        if(motionTimer.current)clearTimeout(motionTimer.current);
        motionTimer.current=setTimeout(()=>{if(alive.current){setMotionBusy(false);setDisplay(old=>({...old,animate:false,ghosts:[],tracks:undefined,moves:undefined}));callbacks.current.onAnimationStateChange?.(false);}},duration);
      }else{motionUntil.current=0;setMotionBusy(false);if(motionTimer.current)clearTimeout(motionTimer.current);callbacks.current.onAnimationStateChange?.(false);}
    } else if(revisionChanged)setGestureTick(value=>value+1);
    // Incoming messages and reducer results are isolated snapshots. Neither
    // the history observer nor the embedded host's postMessage mutates them.
    if(stateChange)lastPaint.current=latest.current!;
    setReady(true);setBusy(false);setError('');
    callbacks.current.onScene?.(raw,latest.current!,local.current,result.make_move!==undefined);
    // Offer the timer exactly what this response declared. Validation has
    // already proved the button is an enabled local-only control of the raw
    // scene; a board presentation may still have dropped it, replay and a
    // walkthrough step at the reader's pace, reduced motion keeps the manual
    // controls only, and a submission in flight is busy. Motion this
    // response started delays the step until it ends.
    const offered=result.auto_advance;
    autoAdvance.offer(offered,{context:stateContext(),motionMs:Math.max(0,motionUntil.current-Date.now()),
      eligible:!suppressAutoAdvance&&!message.replay&&!current.current.reducedMotion&&!sent.current
        &&result.make_move===undefined&&renderedRevision.current===revision.current
        &&!!offered&&!!sceneRef.current.controls?.some(control=>control.id===offered.event_id
          &&control.kind==='button'&&control.local_only===true&&!control.disabled)});
    if (result.make_move !== undefined) {
      sent.current=true;
      try {
        recordDiagnosticEvent('game_move',{
          presentation_queue_ms:queuedAt===undefined?0:Math.round(started-queuedAt),
          game_ui_round_trip_ms:Math.round(prepared.gameUiMs),
          prepare_scene_ms:Math.round(prepared.prepareSceneMs),
          apply_scene_ms:Math.max(0,Math.round(performance.now()-started-prepared.gameUiMs-prepared.prepareSceneMs)),
        });
        pendingSubmission.current=atRevision;
        // A private pass normally unmounts this renderer immediately. An
        // opt-in submission may finish a short timeline on the outgoing
        // projection first. Never route this frame into history or input.
        const actor=message.acting_for_player_index, localState=result.local_state;
        const beforeHandoff=message.local_play_mode==='pass' && actor!=null &&
          actor===message.my_player_index && message.move_count!=null &&
          localState && typeof localState==='object' && !Array.isArray(localState) &&
          localState.animate_before_handoff===true ? {
          actor, moveCount:message.move_count,
          show:async (view:Json,nextSeat:number)=>{
            const valid=()=>alive.current && revision.current===atRevision && sent.current &&
              pendingSubmission.current===atRevision && AppState.currentState!=='background';
            if(!valid())return;
            const frame:StateMessage={...message,view,state:view,acting_for_player_index:null,
              move_count:message.move_count!+1,last_move_player_index:actor,
              turn_of_player_index:nextSeat,turn_of_player_indices:[nextSeat]};
            const end=await runPreparedPresentation(spec,frame,localState,valid,()=>{});
            const sequence=end?.result.timeline;
            if(!end||!valid()||!sequence||end.result.make_move!==undefined)return;
            const plan=compileTimeline(spec,raw,end.result.scene,sequence);
            if(!plan.tracks.size||plan.duration>1000)return;
            const scene=boardPresentation?.presentScene(end.resolved,frame,next,message)??end.resolved;
            const animate=!current.current.reducedMotion;
            setDisplay(old=>({scene,previous:next,serial:old.serial+1,animate,replay:false,
              tracks:animate?plan.tracks:undefined,ghosts:animate?plan.ghosts:[],started:Date.now()}));
            await new Promise(resolve=>setTimeout(resolve,animate?plan.duration:350));
          },
        } : undefined;
        setBusy(beforeHandoff?'presentation':'move');
        try { await callbacks.current.onMove(copy(result.make_move),beforeHandoff); }
        finally { if(pendingSubmission.current===atRevision)pendingSubmission.current=null; }
        return true;
      }
      catch (reason) {
        if(atRevision===revision.current){sent.current=false;setBusy(false);}
        if (reason instanceof InvalidLocalMoveError) {
          if (alive.current && atRevision===revision.current) setError(reason.message);
        } else report(reason,'move_handling');
      }
    }
  },[spec,report,omitPieceId,boardPresentation,movePulse,movePreview,publicView,autoAdvance,stateContext,suppressAutoAdvance]);

  const messageJSON = useMemo(()=>JSON.stringify(message),[message]);
  const historyJSON = useMemo(()=>JSON.stringify(presentationHistory??null),[presentationHistory]);
  const lastHistoryJSON=useRef(historyJSON);
  useEffect(()=>{
    // Compatibility hosts can redeliver an identical snapshot while a finger
    // is down. Re-arm rejected submissions normally, but do not cancel a held
    // piece when neither authority nor history has changed.
    if(gesture.current&&!sent.current&&messageJSON===JSON.stringify(latest.current)&&historyJSON===lastHistoryJSON.current)return;
    lastHistoryJSON.current=historyJSON;
    const incoming=copy(message);
    const waitForMotion=async()=>{
      while(alive.current&&motionUntil.current>Date.now())
        await new Promise(resolve=>setTimeout(resolve,Math.min(motionUntil.current-Date.now(),10000)));
    };
    // History, player profiles and translated copy can arrive after the board is playable.
    // Refresh their presentation without cancelling input on the current turn.
    // A rejected submission must still use the normal re-arm path.
    const authorityJSON=(value:StateMessage)=>JSON.stringify({
      ...value,
      presentation_history:undefined,
      strings:undefined,
      players:Array.isArray(value.players)?value.players.map(player=>({...player,name:undefined,picture_url:undefined})):value.players,
    });
    if(!sent.current&&latest.current&&authorityJSON(incoming)===authorityJSON(latest.current)){
      const atRevision=revision.current;
      queue.current=queue.current.catch(()=>{}).then(async()=>{
        await waitForMotion();
        if(!alive.current||atRevision!==revision.current||sent.current)return;
        latest.current=incoming;await apply(incoming,atRevision,true);
      }).catch(report);
      return;
    }
    latest.current=incoming;
    // A genuine state change kills the old state's timer at once, before any
    // motion wait gives it a chance to fire into the new scene.
    autoAdvance.interrupt();
    revision.current++;const atRevision=revision.current;
    // The submitted turn is already painted. Its network acknowledgement
    // must not hold a read-only history seek behind the POST. A new revision
    // invalidates queued events, and the match still owns the input lock.
    if(incoming.replay && pendingSubmission.current!==null){
      pendingSubmission.current=null;
      queue.current=Promise.resolve();
    }
    sent.current=false;select(null);showPreview(null);dragFrames.finish('cancelled');gesture.current=null;setDrag(null);
    queue.current=queue.current.catch(()=>{}).then(async()=>{
      await waitForMotion();
      if(!alive.current||atRevision!==revision.current)return;
      const steps=presentationSteps(lastPaint.current,presentationHistory?{...incoming,presentation_history:copy(presentationHistory)}:incoming);
      for(const step of steps){
        if(!alive.current||atRevision!==revision.current)return;
        latest.current=step;await apply(step,atRevision,true);await waitForMotion();
        // Give the initial rematch position a moment on screen before the opener moves.
        if(step.move_count===0)await new Promise(resolve=>setTimeout(resolve,420));
      }
      if(!alive.current||atRevision!==revision.current)return;
      latest.current=incoming;await apply(incoming,atRevision,true);
    }).catch(report);
  },[messageJSON,historyJSON,deliveryKey,apply,report,autoAdvance]);

  // One path for the player and the timer. `autoContext` is set only for an
  // auto-advance step: it must still name the current state, both now and
  // when the queued work runs, and the event must still be a local-only
  // control of the rendered scene, so a timer that outlived its scene,
  // motion or state is inert. A player's own event cancels the pending step
  // first, which is what makes Skip and Back free.
  const dispatch = useCallback((event: UIEvent, autoContext?: string) => {
    if(autoContext===undefined)autoAdvance.userInteraction();
    else if(autoContext!==stateContext())return;
    if(!alive.current || Date.now()<motionUntil.current || renderedRevision.current!==revision.current
      || !eventAllowed(sceneRef.current,event,latest.current,sent.current))return;
    if(autoContext!==undefined&&!localOnlyControl(sceneRef.current,event))return;
    if(autoContext===undefined&&soundEnabledRef.current)unlockGameSounds();
    const atRevision=revision.current,queuedAt=performance.now();
    const input={type:'ui_event' as const,event:copy(event),state_changed:latest.current};
    const submitted=queue.current.catch(()=>{}).then(async()=>{
      if(atRevision!==revision.current||Date.now()<motionUntil.current
        ||(autoContext!==undefined&&autoContext!==stateContext())
        ||!eventAllowed(sceneRef.current,event,latest.current,sent.current))return;
      const local=!!localOnlyControl(sceneRef.current,event);
      if(autoContext!==undefined&&!local)return;
      return apply(input,atRevision,false,queuedAt,local);
    }).catch(report);
    queue.current=submitted.then(()=>{});
    return submitted;
  },[apply,report,autoAdvance,stateContext]);
  autoFire.current=(eventId,context)=>{dispatch({type:'tap',id:eventId},context);};

  const menuControl = onMenuActionChange && menuActionId
    ? display.scene.controls?.find(control=>control.id===menuActionId&&control.kind==='button'
        &&!control.local_only&&control.clock_deadline_ms===undefined)
    : undefined;
  const menuLabel = menuControl ? playerText(menuControl.label).trim() : '';
  const menuRevision = renderedRevision.current;
  const menuLive = ready && !error && !concealed && active && canMove(message);
  useLayoutEffect(()=>{
    if(!onMenuActionChange||!menuControl||!menuLabel||!menuLive||menuControl.disabled)return;
    onMenuActionChange({
      label:menuLabel,
      press:()=>{
        // The drawer can outlive the offered scene during a turn update.
        if(revision.current===menuRevision&&sceneRef.current.controls?.includes(menuControl))
          dispatch({type:'tap',id:menuControl.id});
      },
    });
    return ()=>onMenuActionChange(undefined);
  },[onMenuActionChange,menuControl,menuLabel,menuRevision,menuLive,dispatch]);

  function fitGeometry() {
    const c=current.current;
    const rect=(surface.current as unknown as {getBoundingClientRect?:()=>{width:number;height:number}})?.getBoundingClientRect?.();
    const key=`${rect?.width||c.width}:${c.framed?rect?.height||c.frameHeight:Platform.OS==='web'?window.innerHeight:c.windowHeight}:${c.framed}:${c.fill}:${fullscreen}:${fitBoard}`;
    if(fittedGeometry.current===key)return;
    fittedGeometry.current=key;
    // Compare the physical frame, not delayed layout notifications. A stale
    // notification after rotation must not cancel the first new tap or drag.
    c.camera={zoom:1,x:0,y:0};c.view={x:c.bounds.x,y:c.bounds.y,width:c.bounds.width,height:c.bounds.height};
    setCamera(c.camera);dragFrames.finish('cancelled');gesture.current=null;setDrag(null);select(null);showPreview(null);
  }
  function boardPoint(at: Point, measure=true): Point {
    // Layout notifications can lag a rotation by a frame. Hit testing must use
    // the same physical rectangle as the SVG the player is touching right now.
    const c=current.current;
    const rect=measure?(canvas.current as unknown as {getBoundingClientRect?:()=>{width:number;height:number}})?.getBoundingClientRect?.():undefined;
    if(rect?.width&&rect.height){c.width=rect.width;c.height=rect.height;}
    return scenePoint(projectCanvas(c.width,c.height,c.view,c.fill),at);
  }
  function measureOrigin() {
    fitGeometry();
    // Fabric and RN Web both provide a synchronous viewport rectangle. Waiting
    // for measureInWindow here would use the previous position on the first tap
    // after the surrounding match page scrolls.
    const rect=(canvas.current as unknown as {getBoundingClientRect?:()=>{x:number;y:number}})?.getBoundingClientRect?.();
    if(rect){origin.current={x:rect.x+(Platform.OS==='web'?window.scrollX:0),y:rect.y+(Platform.OS==='web'?window.scrollY:0)};return;}
    canvas.current?.measureInWindow((x,y)=>{origin.current={x,y};});
  }
  function setSafeCamera(next: Camera) {
    if(!cameraEnabled)return;
    const zoom=clamp(next.zoom,.25,6);
    if(zoom<=1){setCamera({zoom,x:0,y:0});return;}
    const box=current.current.bounds,l=cameraLimits(box,zoom);
    setCamera({zoom,x:clamp(next.x,l.minX-box.x-(box.width-l.width)/2,l.maxX-box.x-(box.width-l.width)/2),
      y:clamp(next.y,l.minY-box.y-(box.height-l.height)/2,l.maxY-box.y-(box.height-l.height)/2)});
  }
  function zoomAt(zoom:number, point:Point, anchor:Point) {
    const c=current.current,nextZoom=clamp(zoom,.25,6);
    const nextLimits=cameraLimits(c.bounds,nextZoom);
    const projected=scenePoint(projectCanvas(c.width,c.height,{x:0,y:0,...nextLimits},c.fill),point);
    const x=anchor.x-projected.x,y=anchor.y-projected.y;
    setSafeCamera({zoom:nextZoom,x:x-c.bounds.x-(c.bounds.width-nextLimits.width)/2,y:y-c.bounds.y-(c.bounds.height-nextLimits.height)/2});
  }
  function zoomTo(zoom:number, at?:Point) {
    const c=current.current,point=at??{x:c.width/2,y:c.height/2};
    zoomAt(zoom,point,boardPoint(point));
  }
  function transform(event: UIEvent) { const piece=sceneRef.current.pieces?.find(p=>p.id===selectedRef.current);if(piece)dispatch({...event,id:piece.id}); }

  function activatePiece(piece: Piece, previousSelection=selectedRef.current) {
    piece = sceneRef.current.pieces?.find(p=>p.id===piece.parent) ?? piece;
    const pieceInputs=pieceActions(piece);
    if(!canMove(latest.current,sent.current)||!pieceInputs.length)return;
    const taps=pieceInputs.includes('tap');
    select(!taps&&piece.id===previousSelection?null:piece.id);
    showPreview(null);
    if(taps)dispatch({type:'tap',id:piece.id});
  }
  function activateTarget(target: Target,touch=false) {
    if(!canMove(latest.current,sent.current))return;
    const piece=sceneRef.current.pieces?.find(p=>p.id===selectedRef.current);
    if(showDestinationsAfterSelection&&!piece?.move_targets?.includes(target.id))return;
    if(piece&&pieceActions(piece).includes('move')&&!piece.move_targets?.includes(target.id))return;
    if(touch&&target.preview?.length&&previewRef.current!==target.id){showPreview(target.id);return;}
    showPreview(null);
    if(piece?.move_targets?.includes(target.id)){dispatch({type:'drop',id:piece.id,piece_id:piece.id,target_id:target.id});select(null);}
    else dispatch({type:'tap',id:target.id});
  }

  // Evaluate selection in isolation. Only a release on one of the resulting
  // destinations may commit local state or send a move. A fast release can
  // await the same preview even before its destination hints have painted.
  const prepareSelection=useCallback(async(source:SelectionSource)=>{
    const message=latest.current,response=lastResponse.current,atRevision=revision.current;
    const event:UIEvent={type:'tap',id:source.tap};
    const current=()=>alive.current&&revision.current===atRevision&&renderedRevision.current===atRevision&&
      response===lastResponse.current&&message===latest.current&&Date.now()>=motionUntil.current&&
      eventAllowed(sceneRef.current,event,message,sent.current);
    if(!dragSelection||!message||!current())return;
    const options=(scene:Scene,initialLocal:Json)=>({
      current,scene,initialLocal,targets:selectionDestinations(spec,scene,dragSelection,source,turnScene.current),
    });
    if(lastTap.current===source.tap){
      const selected=options(sceneRef.current,local.current);
      if(selected.targets.length)return selected;
    }
    // Failed speculative evaluation leaves the ordinary actions available.
    const prepared=await runPreparedPresentation(spec,{type:'ui_event',event,state_changed:message},
      local.current,current,()=>{});
    if(!prepared||!current()||prepared.result.make_move!==undefined)return;
    const scene=boardPresentation!.presentScene(prepared.resolved,message,sceneRef.current,lastPaint.current);
    return options(scene,prepared.result.local_state??null);
  },[spec,dragSelection,boardPresentation]);
  const selectionCache=useRef<{tap:string;response:PresentationResult|null;revision:number;
    preview:ReturnType<typeof prepareSelection>}|null>(null);
  const previewSelection=useCallback((source:SelectionSource)=>{
    const cached=selectionCache.current;
    if(cached&&cached.tap===source.tap&&cached.response===lastResponse.current&&cached.revision===revision.current)
      return cached.preview;
    const preview=prepareSelection(source);
    selectionCache.current={tap:source.tap,response:lastResponse.current,revision:revision.current,preview};
    return preview;
  },[prepareSelection]);
  function releaseSelection(source:SelectionSource,at:Point){
    const atRevision=revision.current,queuedAt=performance.now(),preview=previewSelection(source);
    if(soundEnabledRef.current)unlockGameSounds();
    const submitted=queue.current.catch(()=>{}).then(async()=>{
      const next=await preview;
      if(!next?.current())return;
      const event=selectionEventAt(spec,next.scene,next.targets,at);
      if(!event||!eventAllowed(next.scene,event,latest.current,sent.current))return;
      select(null);showPreview(null);
      return apply({type:'ui_event',event,state_changed:latest.current},atRevision,false,queuedAt,false,next.initialLocal);
    }).catch(report);
    queue.current=submitted.then(()=>{});
    return submitted;
  }

  const actions = useRef({sources,releaseSelection,boardPoint,setSafeCamera,zoomAt,zoomTo,activatePiece,activateTarget,dispatch,transform,select,showPreview});
  actions.current={sources,releaseSelection,boardPoint,setSafeCamera,zoomAt,zoomTo,activatePiece,activateTarget,dispatch,transform,select,showPreview};
  useEffect(()=>{
    if(Platform.OS!=='web'||!cameraEnabled||concealed)return;
    const node=canvas.current as unknown as HTMLElement | null;
    if(!node)return;
    let pinch:{distance:number;zoom:number;anchor:Point;ids:number[]}|undefined;
    const trackPinch=(event:TouchEvent)=>{
      const touches=Array.from(event.touches).filter(touch=>node.contains(touch.target as Node));
      if(!touches.length){pinch=undefined;webPinching.current=false;return;}
      if(touches.length<2){pinch=undefined;return;}
      if(event.cancelable)event.preventDefault();
      const [a,b]=touches;
      const rect=node.getBoundingClientRect();
      const center={x:(a.clientX+b.clientX)/2-rect.left,y:(a.clientY+b.clientY)/2-rect.top};
      const distance=Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY);
      if(!webPinching.current){
        webPinching.current=true;
        autoAdvance.userInteraction();
        dragFrames.finish('cancelled');gesture.current=null;setGestureTick(value=>value+1);
        setDrag(null);actions.current.select(null);actions.current.showPreview(null);
      }
      if(!pinch||pinch.ids[0]!==a.identifier||pinch.ids[1]!==b.identifier){
        pinch={distance,zoom:current.current.camera.zoom,anchor:actions.current.boardPoint(center),ids:[a.identifier,b.identifier]};
        return;
      }
      actions.current.zoomAt(pinch.zoom*distance/Math.max(1,pinch.distance),center,pinch.anchor);
    };
    // Track both fingers on the canvas even when neither hit a movable piece
    // and RN Web declined the responder for the first contact.
    const events=['touchstart','touchmove','touchend','touchcancel'] as const;
    for(const name of events)node.addEventListener(name,trackPinch,{capture:true,passive:false});
    const wheel=(event:WheelEvent)=>{
      if(!event.ctrlKey&&!event.metaKey)return;
      event.preventDefault();
      const rect=node.getBoundingClientRect();
      actions.current.zoomTo(current.current.camera.zoom*(event.deltaY<0?1.15:1/1.15),
        {x:event.clientX-rect.left,y:event.clientY-rect.top});
    };
    node.addEventListener('wheel',wheel,{passive:false});
    return()=>{
      node.removeEventListener('wheel',wheel);
      for(const name of events)node.removeEventListener(name,trackPinch,true);
      webPinching.current=false;
    };
  },[cameraEnabled,concealed,dragFrames,autoAdvance]);
  const pressPiece=useCallback((piece:Piece)=>actions.current.activatePiece(piece),[]);
  const pressTarget=useCallback((target:Target)=>actions.current.activateTarget(target,Platform.OS!=='web'),[]);
  function projectDrag(at:Point,g:Gesture,piece:Piece,released=false){
    const c=current.current,size=pieceSize(spec,piece);
    const {scale,scaleX,scaleY}=projectCanvas(c.width,c.height,c.view,c.fill);
    const lifted=dragPosition(at,g.grab,{width:size.width*scaleX,height:size.height*scaleY},c,g.touch);
    const point=actions.current.boardPoint(lifted,false),scene=sceneRef.current;
    const directFirst=spec.piece_types[piece.type].touch_grid_drop_direct===true&&pieceActions(piece).includes('move');
    const finger=g.touch&&(released||directFirst)?actions.current.boardPoint(at,false):undefined;
    const target=hitDragTarget(spec,scene,piece,point,16/scale,finger,directFirst,released);
    return {id:piece.id,at:target?position(spec,target):point,target:target?.id};
  }
  const hitVisibleTarget=(scene:Scene,point:Point,piece?:Piece)=>
    showDestinationsAfterSelection&&!piece?.move_targets?.length ? undefined : hitTarget(spec,scene,point,piece);
  const claimGesture=(event:GestureResponderEvent)=>{
    if(webPinching.current)return false;
    measureOrigin();
    const e=event.nativeEvent,c=current.current;
    if((e.touches?.length||0)>1||c.camera.zoom>1)return true;
    const point=actions.current.boardPoint({x:e.pageX-origin.current.x,y:e.pageY-origin.current.y}),scene=sceneRef.current;
    const chosen=scene.pieces?.find(piece=>piece.id===selectedRef.current);
    // At the fitted view, empty board space belongs to the containing native
    // scroll view. A piece/destination still owns its complete drag gesture.
    return Date.now()>=motionUntil.current&&renderedRevision.current===revision.current&&
      canMove(latest.current,sent.current)&&Boolean(piecePickup(spec,scene,point,paintOrder.current)||hitVisibleTarget(scene,point,chosen));
  };
  const responders = useMemo(()=>PanResponder.create({
    // Native SVG's own touchable group would otherwise claim the responder
    // before the board can distinguish a drag from a two-finger camera gesture.
    onStartShouldSetPanResponderCapture:claimGesture,
    onStartShouldSetPanResponder:claimGesture,
    onMoveShouldSetPanResponder:event=>!webPinching.current&&((event.nativeEvent.touches?.length||0)>1||current.current.camera.zoom>1),
    onPanResponderTerminationRequest:()=>false,
    onPanResponderGrant:event=>{
      if(webPinching.current)return;
      autoAdvance.userInteraction();
      measureOrigin();
      const e=event.nativeEvent, at={x:e.pageX-origin.current.x,y:e.pageY-origin.current.y};
      const point=actions.current.boardPoint(at), scene=sceneRef.current;
      const mayMove=canMove(latest.current,sent.current)&&Date.now()>=motionUntil.current&&renderedRevision.current===revision.current;
      const pickup=mayMove?piecePickup(spec,scene,point,paintOrder.current):undefined;
      const piece=pickup?.piece;
      const selectedPiece=scene.pieces?.find(p=>p.id===selectedRef.current);
      const target=mayMove?hitVisibleTarget(scene,point,selectedPiece):undefined;
      if(Platform.OS==='web'){
        // Focus before RN Web grants the board its responder. Letting the
        // browser focus a destination afterward would blur the keyboard-focused
        // canvas and terminate this pointer gesture before release. This also
        // applies to panning over an inactive piece; focus grants no move rights.
        const node=event.target as unknown as {closest?:(selector:string)=>{focus?:()=>void}|null};
        node?.closest?.('[role="button"]')?.focus?.();
      }
      const c=current.current,{scaleX,scaleY}=projectCanvas(c.width,c.height,c.view,c.fill);
      const selection=piece?.move_targets?.length?undefined:selectionPickup(actions.current.sources,piece?.id,target?.id);
      const artwork=selection?scene.pieces?.find(p=>p.id===selection.artwork):piece;
      const center=artwork?position(spec,artwork):point;
      const native=e as unknown as {pointerType?:string;type?:string};
      gesture.current={kind:'press',selection,first:at,last:at,camera:current.current.camera,piece:piece?.id,target:target?.id,moved:false,
        grab:pieceGrabOffset(center,point,scaleX,scaleY,pickup?.centered),centered:pickup?.centered,
        toolbarPiece:selectedRef.current,toolbarPreview:previewRef.current,
        touch:Platform.OS!=='web'||native.pointerType==='touch'||native.type?.startsWith('touch')===true};
      // A legal destination may contain another movable piece. Preserve the
      // source for a tap there; a subsequent drag can still pick up that piece.
      const selectedDestination=target&&(pickup?.centered||selectedPiece?.move_targets?.includes(target.id));
      if(piece?.move_targets?.length&&!selectedDestination)actions.current.select(piece.id);
    },
    onPanResponderStart:event=>{
      if(Platform.OS==='web'&&cameraEnabled)return;
      const touches=event.nativeEvent.touches||[],g=gesture.current;
      if(touches.length<2||!g||g.kind==='pinch')return;
      const a={x:touches[0].pageX-origin.current.x,y:touches[0].pageY-origin.current.y};
      const b={x:touches[1].pageX-origin.current.x,y:touches[1].pageY-origin.current.y};
      g.kind='pinch';g.distance=Math.hypot(a.x-b.x,a.y-b.y);g.camera=current.current.camera;
      g.anchor=actions.current.boardPoint({x:(a.x+b.x)/2,y:(a.y+b.y)/2});g.moved=true;
      dragFrames.finish('cancelled');setDrag(null);actions.current.select(null);actions.current.showPreview(null);
    },
    onPanResponderMove:event=>{
      const g=gesture.current;if(!g)return;
      const touches=event.nativeEvent.touches||[];
      const at={x:event.nativeEvent.pageX-origin.current.x,y:event.nativeEvent.pageY-origin.current.y};
      if(touches.length>=2){
        dragFrames.finish('cancelled');setDrag(null);actions.current.select(null);actions.current.showPreview(null);
        const a={x:touches[0].pageX-origin.current.x,y:touches[0].pageY-origin.current.y};
        const b={x:touches[1].pageX-origin.current.x,y:touches[1].pageY-origin.current.y};
        const center={x:(a.x+b.x)/2,y:(a.y+b.y)/2},distance=Math.hypot(a.x-b.x,a.y-b.y);
        if(g.kind!=='pinch'){g.kind='pinch';g.distance=distance;g.camera=current.current.camera;g.anchor=actions.current.boardPoint(center);}
        if(cameraEnabled&&Platform.OS!=='web')actions.current.zoomAt(g.camera.zoom*distance/Math.max(1,g.distance!),center,g.anchor!);
        g.moved=true;return;
      }
      if(g.kind==='pinch')return;
      const dx=at.x-g.first.x,dy=at.y-g.first.y;
      if(Math.hypot(dx,dy)>7)g.moved=true;
      g.last=at;
      const piece=sceneRef.current.pieces?.find(p=>p.id===g.piece);
      if(g.selection&&g.moved&&canMove(latest.current,sent.current)){
        const selection=g.selection;
        dragFrames.move(at,next=>{
          if(gesture.current!==g||g.kind!=='press')return;
          const held={x:next.x+g.grab.x,y:next.y+g.grab.y};
          setDrag({id:selection.artwork,at:actions.current.boardPoint(held,false),selection});
        });
      }else if(piece?.move_targets?.length&&g.moved&&canMove(latest.current,sent.current)){
        if(selectedRef.current!==piece.id)actions.current.select(piece.id);
        dragFrames.move(at,next=>{
          if(gesture.current!==g||g.kind!=='press')return;
          const currentPiece=sceneRef.current.pieces?.find(item=>item.id===g.piece);
          if(!currentPiece?.move_targets?.length||!canMove(latest.current,sent.current))return;
          const projected=projectDrag(next,g,currentPiece);
          setDrag(projected);actions.current.showPreview(projected.target??null);
        });
      }else if(g.moved&&!g.piece&&(!g.target||
        spec.viewport.camera_controls===true&&current.current.camera.zoom>1)){
        g.kind='pan';
        const c=current.current,{scaleX,scaleY}=projectCanvas(c.width,c.height,c.view,c.fill);
        actions.current.setSafeCamera({...g.camera,x:g.camera.x-dx/scaleX,y:g.camera.y-dy/scaleY});
      }
    },
    onPanResponderRelease:event=>{
      const g=gesture.current;endGesture('released');
      if(!g){setDrag(null);return;}
      const at={x:event.nativeEvent.pageX-origin.current.x,y:event.nativeEvent.pageY-origin.current.y};
      if(g.kind==='pinch'||g.kind==='pan'){setDrag(null);return;}
      const scene=sceneRef.current,point=actions.current.boardPoint(at),piece=scene.pieces?.find(p=>p.id===g.piece);
      if(g.moved){
        const held=current.current;
        const released=at.x>=0&&at.x<=held.width&&at.y>=0&&at.y<=held.height;
        if(g.selection){
          setDrag(null);
          if(released)actions.current.releaseSelection(g.selection,point);
          return;
        }
        // Resolve release using the same touch priority as the drag preview.
        const target=released&&piece?.move_targets?.length?projectDrag(at,g,piece,true).target:undefined;
        if(target&&piece)actions.current.dispatch({type:'drop',id:piece.id,piece_id:piece.id,target_id:target});
        setDrag(null);
        actions.current.select(null);actions.current.showPreview(null);return;
      }
      const chosen=scene.pieces?.find(p=>p.id===selectedRef.current);
      const target=hitVisibleTarget(scene,point,chosen);
      // A placement's declared artwork can itself be clicked, and selected
      // pieces always use the matching legal destination.
      if(target&&target.id===g.target&&(!piece||g.centered||implicitPieceTap(piece)||chosen?.move_targets?.includes(target.id)))actions.current.activateTarget(target,g.touch);
      else if(piece&&piecePickup(spec,scene,point,paintOrder.current)?.piece.id===piece.id)actions.current.activatePiece(piece,g.toolbarPiece);
      else if(target&&target.id===g.target)actions.current.activateTarget(target,g.touch);
    },
    onPanResponderTerminate:()=>{endGesture();setDrag(null);actions.current.select(null);actions.current.showPreview(null);},
  }),[spec,showDestinationsAfterSelection,dragFrames,autoAdvance,cameraEnabled,fullscreen]);

  const selectedPiece=display.scene.pieces?.find(piece=>piece.id===selected);
  const selectedActions=selectedPiece?pieceActions(selectedPiece):[];
  const previewTarget=display.scene.targets?.find(target=>target.id===preview);
  const painting=useMemo(()=>{
    const now=Date.now();
    const replayEffects=display.replay?historyChanges(display.previous,display.scene).effects:new Map<string,'enter'|'change'>();
    const previousById=new Map(display.previous.pieces?.map(piece=>[piece.id,piece]));
    const drawables=[
      ...(!reducedMotion?display.ghosts:[]).map(piece=>({piece,ghost:true})),
      ...(display.scene.pieces??[]).filter(piece=>!piece.hidden).map(piece=>({piece,ghost:false})),
    ];
    const paint=drawables.map(({piece,ghost})=>{
      const previous=ghost?piece:previousById.get(piece.id);
      const options={animate:ghost||display.animate&&!reducedMotion&&(display.inferGroups||display.tracks===undefined||display.tracks.has(piece.id)),
        feedback:!ghost&&Boolean(display.feedback&&!reducedMotion),effect:ghost?'exit' as const:replayEffects.get(piece.id),inferMovement:display.inferGroups||display.moves===undefined&&display.tracks===undefined,
        moveTrack:display.moves?.get(piece.id),sceneTrack:display.tracks?.get(piece.id),pulseEnabled:!reducedMotion};
      const {feedback,...animationOptions}=options;
      const motion=pieceAnimation(spec,piece,previous,{...animationOptions,elapsed:now-(display.started??now)});
      return {piece,ghost,previous,options,z:motion.layerActive?motion.z:piece.z??0,
        end:Number.isFinite(motion.layerTransition)?(display.started??now)+motion.layerTransition:Infinity};
    }).sort((a,b)=>a.z-b.z||(a.piece.z??0)-(b.piece.z??0));
    return {paint,order:new Map(paint.filter(item=>!item.ghost).map((item,index)=>[item.piece.id,index])),
      end:Math.min(Infinity,...paint.map(item=>item.end))};
  },[display,reducedMotion,spec,paintTick]);
  paintOrder.current=painting.order;
  const paintEnd=painting.end;
  useEffect(()=>{
    if(!Number.isFinite(paintEnd))return;
    const timer=setTimeout(()=>setPaintTick(value=>value+1),Math.max(1,paintEnd-Date.now()+1));
    return()=>clearTimeout(timer);
  },[paintEnd]);
  function finishBoardInput(result:BoardInputResult) {
    if(!alive.current||renderedRevision.current!==revision.current)return;
    autoAdvance.userInteraction();
    if(result.kind==='clear'){
      select(null);showPreview(null);return;
    }
    if(Date.now()<motionUntil.current||!canMove(latest.current,sent.current))return;
    const scene=sceneRef.current;
    if(result.kind==='selection')return releaseSelection(result.source,result.at);
    if(result.kind==='drop'){
      select(null);showPreview(null);
      if(result.target)return dispatch({type:'drop',id:result.piece,piece_id:result.piece,target_id:result.target});
      return;
    }
    if(selectedRef.current!==result.selected)return;
    if(result.selected!==result.source)select(result.source);
    const choice=result.choice;
    if(choice?.kind==='piece'){
      const piece=scene.pieces?.find(item=>item.id===choice.id);
      if(piece)activatePiece(piece,result.selected);
    }else if(choice?.kind==='target'){
      const target=scene.targets?.find(item=>item.id===choice.id);
      if(target)activateTarget(target,result.touch);
    }
  }

  const renderPreview=(target:Target)=>(target.preview||[]).map((cell,index)=>{
    const point=position(spec,{board:target.board,position:cell.position}),size=targetBox(spec,{...target,position:cell.position,hit_area:undefined,hit_shape:undefined});
    return <G key={`preview-${index}`} transform={`translate(${point.x} ${point.y}) rotate(${cell.rotation||0})`} opacity={.7} pointerEvents="none">
      <Rect x={-size.width/2+1} y={-size.height/2+1} width={size.width-2} height={size.height-2} fill={cell.color||target.color||'#b8ef5b'} rx={4}/>
      <Asset spec={spec} id={cell.asset} x={-size.width/2} y={-size.height/2} width={size.width} height={size.height}/>
      {!!cell.text&&<SvgText fontFamily={fontOf(spec)} textAnchor="middle" alignmentBaseline="central" fontSize={Math.min(size.width,size.height)*.42} fill="#102330">{playerText(cell.text)}</SvgText>}
    </G>;
  });
  const outlineHeldPiece=!showDestinationsAfterSelection;
  const renderHeld=(id:string)=>painting.paint.filter(item=>!item.ghost&&(item.piece.parent??item.piece.id)===id)
    .map(({piece})=><PieceGraphic key={piece.id} piece={piece} spec={spec} animate={false}
      serial={display.serial} enabled={false} selected={outlineHeldPiece} dragged/>);
  const boardInput=useBoardInput({
    spec,scene:display.scene,order:painting.order,revision:revision.current,presentedRevision:renderedRevision.current,moveCount:lastPaint.current?.move_count,active,selected,
    lastMoveWasOwn:lastPaint.current?.my_player_index!=null&&lastPaint.current.my_player_index===lastPaint.current.last_move_player_index,
    sources,selectionRequired:showDestinationsAfterSelection,width,height,view,bounds,camera,fill,cameraEnabled,
    onResult:finishBoardInput,onCamera:setSafeCamera,renderHeld,renderPreview,
    renderDestination:(target,accessible)=><TargetGraphic target={target} spec={spec} enabled selected={preview===target.id} onPress={accessible?pressTarget:undefined}/>,
  });
  const heldSelection=drag?.selection??boardInput.selection;
  const [hints,setHints]=useState<Awaited<ReturnType<typeof prepareSelection>>>();
  useEffect(()=>{
    if(!heldSelection){setHints(undefined);return;}
    let cancelled=false;
    void previewSelection(heldSelection).then(result=>{if(!cancelled&&result?.current())setHints(result);}).catch(report);
    return ()=>{cancelled=true;};
  },[heldSelection,previewSelection,report]);
  const heldId=drag?.id??boardInput.heldId;
  const targetSource=heldId?display.scene.pieces?.find(piece=>piece.id===heldId):selectedPiece;
  const hidePieceOutlines=!!heldId&&!outlineHeldPiece;
  const visibleTargets=boardInput.drawsSelectedTargets?[]:(display.scene.targets||[]).filter(target=>
    !showDestinationsAfterSelection || (active && targetSource?.move_targets?.includes(target.id)));
  const draggedId=drag?.id;
  // On iOS each SVG element is a native view. Mount shared vector artwork
  // once per canvas while retaining a separate accessible, movable piece.
  const templates=useMemo(()=>{
    type Artwork={asset:string; id:string; width:number; height:number; pieces:Piece[];lower:boolean;upper:boolean};
    const ids=new Map<Piece,string>(),lower:React.ReactNode[]=[],upper:React.ReactNode[]=[];
    if(Platform.OS==='ios'){
      const used=new Map<string,Artwork>(),assets=Object.keys(spec.assets??{});
      for(const {piece,z} of painting.paint){
        const type=spec.piece_types[piece.type],asset=piece.asset??type.asset;
        if(piece.face==='back'||type.shape!=='image'||!type.width||!type.height||!asset||
          !spec.assets?.[asset]?.uri.startsWith('data:image/svg+xml;base64,'))continue;
        const key=`${type.width}x${type.height}:${asset}`;
        let artwork=used.get(key);
        if(!artwork){
          artwork={asset,id:`buildplay-art-${assets.indexOf(asset)}-${type.width}-${type.height}`,
            width:type.width,height:type.height,pieces:[],lower:false,upper:false};
          used.set(key,artwork);
        }
        artwork.pieces.push(piece);
        if(z<=STATIC_PIECE_Z_MAX)artwork.lower=true;else artwork.upper=true;
      }
      for(const artwork of used.values()){
        const {id,asset,width,height,pieces}=artwork;
        if(pieces.length<2)continue;
        for(const piece of pieces)ids.set(piece,id);
        const definition=<G id={id} key={id}><Asset spec={spec} id={asset}
          x={-width/2} y={-height/2} width={width} height={height}/></G>;
        if(artwork.lower)lower.push(definition);
        if(artwork.upper)upper.push(definition);
      }
    }
    return {ids,lower,upper};
  },[painting,spec]);
  const artworkIds=useMemo(()=>new Set(sources?.map(source=>source.artwork)),[sources]);
  const secondaryTouchIds=useMemo(()=>new Set(active
    ? display.scene.pieces?.flatMap(piece=>piece.move_source_pieces??[]) : []),[active,display.scene]);
  const pieceLayers=useMemo(()=>{
    const lower:React.ReactNode[]=[],upper:React.ReactNode[]=[];
    for(const item of painting.paint){
      const rootId=item.piece.parent??item.piece.id;
      const graphic=<PieceGraphic key={`${item.ghost?'ghost':'piece'}:${item.piece.id}`} piece={item.piece} previous={item.previous}
        spec={spec} {...item.options} serial={display.serial} enabled={active&&!item.ghost} selected={item.piece.selected||rootId===selected}
        started={display.started} concealed={rootId===draggedId} onPress={pressPiece} hideOutline={hidePieceOutlines}
        artworkRef={templates.ids.get(item.piece)} outlineWidth={boardPresentation?.activeOutlineWidth}
        secondaryTouch={!item.ghost&&(artworkIds.has(rootId)||secondaryTouchIds.has(item.piece.id))}/>;
      (item.z<=STATIC_PIECE_Z_MAX?lower:upper).push(!item.ghost&&(artworkIds.has(rootId)||pieceActions(item.piece).length)&&boardInput.wrapPiece?
        boardInput.wrapPiece(graphic,rootId):graphic);
    }
    return {lower,upper};
  },[painting,spec,display.serial,display.started,active,selected,draggedId,hidePieceOutlines,boardInput.wrapPiece,pressPiece,templates,boardPresentation,secondaryTouchIds,artworkIds]);
  function draggedPosition(piece:Piece): Point {
    const root=display.scene.pieces!.find(p=>p.id===drag!.id)!;
    const center=position(spec,root), at=position(spec,piece);
    return {x:drag!.at.x+at.x-center.x-(at.board.x??0),y:drag!.at.y+at.y-center.y-(at.board.y??0)};
  }
  const keyboard=(event: {key:string;shiftKey?:boolean;preventDefault():void;target?:{tagName?:string}})=>{
    if(['INPUT','TEXTAREA','SELECT'].includes(event.target?.tagName||''))return;
    const key=event.key.toLowerCase();
    if(key==='escape'){endGesture();setDrag(null);select(null);showPreview(null);return;}
    if(key==='r'&&selectedActions.includes('rotate')){event.preventDefault();transform({type:'rotate',id:'',delta:event.shiftKey?-90:90});}
    else if(key==='f'&&selectedActions.includes('flip')){event.preventDefault();transform({type:'flip',id:''});}
    else if(cameraEnabled){
      if(key==='+'||key==='='){event.preventDefault();zoomTo(camera.zoom*1.25);}
      else if(key==='-'){event.preventDefault();zoomTo(camera.zoom/1.25);}
      else if(key==='0'||key==='home'){event.preventDefault();setCamera({zoom:1,x:0,y:0});}
      else if(key.startsWith('arrow')){event.preventDefault();setSafeCamera({...camera,x:camera.x+(key==='arrowleft'?-view.width*.1:key==='arrowright'?view.width*.1:0),y:camera.y+(key==='arrowup'?-view.height*.1:key==='arrowdown'?view.height*.1:0)});}
    }
  };
  const webProps: Record<string, unknown>=Platform.OS==='web'?{onKeyDown:keyboard}:{};

  const canvasWebStyle=Platform.OS==='web'&&(fullscreen||framed||camera.zoom>1)?{...styles.canvas,touchAction:'none'}:undefined;
  const svgFrame={width:'100%' as const,height:'100%' as const,preserveAspectRatio:fill?'none':undefined,
    viewBox:`${view.x} ${view.y} ${view.width} ${view.height}`};
  const nativeLayers=Platform.OS==='ios'||Platform.OS==='android';
  const boards=useMemo(()=>(visibleBoards??spec.boards).map(board=><BoardGraphic key={board.id} board={board} spec={spec}/>),[visibleBoards,spec]);
  // UIKit redraws a whole SVG surface when a checker or target changes.
  // The wood, grid and decorative paths can keep their own backing layer.
  // Both native renderers isolate the stationary pieces from the changing
  // destination hints and drag highlights. Each SVG owns its definitions.
  const lowerArt=[
    ...(Platform.OS==='ios'?[]:boards),
    ...(display.scene.paths||[]).map(path=><Polyline key={`path:${path.id}`} points={path.points.map(p=>`${p.x},${p.y}`).join(' ')} fill="none" stroke={path.color||'#d2ff5a'} strokeWidth={path.width||3}/>),
    ...pieceLayers.lower,
  ];
  const upperArt=[
    ...(previewTarget&&!boardInput.heldId?renderPreview(previewTarget):[]),
    boardInput.destinationHints,
    ...visibleTargets.map(target=><TargetGraphic key={`target:${target.id}`} target={target} spec={spec}
      dragSource={sources?.some(source=>source.tap===target.id)}
      enabled={active&&(!targetSource?.move_targets?.length||targetSource.move_targets.includes(target.id))}
      selected={preview===target.id||drag?.target===target.id} onPress={pressTarget}/>),
    ...(display.scene.labels||[]).map(label=>{
      if(!display.replay&&label.clock_deadline_ms!=null)
        return <CountdownLabel key={`label:${label.id}`} label={label} deadline={label.clock_deadline_ms} fontFamily={fontOf(spec)}/>;
      if(inputPending&&!display.replay&&!movePreview&&label.id===pendingTurnLabelId)return null;
      return sceneLabel(label,playerText(label.text),fontOf(spec));
    }),
    ...pieceLayers.upper,
    ...(heldSelection&&hints?.current()?hints.targets.map(({id,center,box})=>{
      const r=Math.min(box.width,box.height)*.24;
      return <Circle key={`hint:${id}`} pointerEvents="none" cx={center.x} cy={center.y} r={r}
        fill="#143529" fillOpacity={.45} stroke="#cbff80" strokeWidth={Math.max(2,r*.22)}/>;
    }):[]),
    practiceGesture && <PracticeGuide key="guide" spec={spec} scene={display.scene} gesture={practiceGesture}
      unit={Math.max(view.width/Math.max(1,width),view.height/Math.max(1,height))}/>,
    ...(drag?display.scene.pieces?.filter(piece=>!piece.hidden && (piece.parent??piece.id)===drag.id)||[]:[]).map(piece=><PieceGraphic key={`drag:${piece.id}`} piece={{...piece,hand:undefined,position:draggedPosition(piece)}} spec={spec} animate={false} serial={display.serial} enabled={false} selected={outlineHeldPiece} dragged/>),
  ];
  const boardCanvas=<View ref={canvas} collapsable={false} focusable style={[styles.canvas,framed?{flex:1,minHeight:0}:{height},canvasWebStyle]} {...webProps} {...(!boardInput.wrapCanvas&&responders.panHandlers)}
      onLayout={event=>{setWidth(event.nativeEvent.layout.width);setCanvasHeight(event.nativeEvent.layout.height);measureOrigin();}}
      accessibilityLabel={copyText("Game board. Use pieces and highlighted destinations.")}>
      {Platform.OS==='ios'&&ready&&<Svg {...svgFrame} pointerEvents="none" style={{direction:'ltr'}}>{boards}</Svg>}
      {(Platform.OS!=='ios'||ready)&&<Svg {...svgFrame} style={[Platform.OS==='ios'&&StyleSheet.absoluteFill,{direction:'ltr'}]}>
        {templates.lower.length>0&&<Defs>{templates.lower}</Defs>}
        {nativeLayers?lowerArt:[...lowerArt,...upperArt]}
      </Svg>}
      {nativeLayers&&(Platform.OS!=='ios'||ready)&&<Svg {...svgFrame} style={[StyleSheet.absoluteFill,{direction:'ltr'}]}>
        {templates.upper.length>0&&<Defs>{templates.upper}</Defs>}{upperArt}</Svg>}
      {boardInput.feedback}
    </View>;
  // Leave the browser focus outline inside the board at either edge.
  const boardControls=menuControl&&menuLabel?display.scene.controls?.filter(control=>control!==menuControl):display.scene.controls;
  const insetFields=Platform.OS==='web'&&boardControls?.some(control=>control.kind==='text'||control.kind==='number');
  const controls=boardControls?.length ? <View style={[styles.controls,insetFields&&{paddingHorizontal:4}]}>
    {renderControls(boardControls,active,localActive,dispatch,fontOf(spec))}
  </View> : null;
  const cameraControlsEnabled=spec.viewport.camera_controls===true&&cameraEnabled;
  const focusedCameraControls=!showToolbar&&cameraControlsEnabled&&framed;
  // Use the full frame so adding the button row cannot change the layout decision.
  const fittedBoardWidth=Math.min(width,(frameHeight??0)*bounds.width/bounds.height);
  const showSideCameraControls=focusedCameraControls&&width>frameHeight&&
    frameHeight>=170&&(width-fittedBoardWidth)/2>=64;
  const cameraTools=(vertical=false)=><View style={vertical?styles.cameraColumn:styles.row}>
    <Tool label={copyText("Zoom out")} text="−" disabled={camera.zoom<=.25} onPress={()=>zoomTo(camera.zoom/1.5)}/>
    <Tool label={copyText("Reset board view")} text="1:1" onPress={()=>setSafeCamera({zoom:1,x:0,y:0})}/>
    <Tool label={copyText("Zoom in")} text="+" disabled={camera.zoom>=6} onPress={()=>zoomTo(camera.zoom*1.5)}/>
  </View>;
  if(concealed)return <View ref={surface} testID="private-turn-pending"
    style={[styles.container,styles.canvas,{height:frameHeight||height,justifyContent:'center'}]}>
    {!error&&<ActivityIndicator accessibilityLabel={copyText('Preparing turn…')} color="#91d7c4"/>}
  </View>;
  return <View ref={surface} style={[styles.container,framed&&{height:frameHeight,minHeight:0}]}>
    {showToolbar&&<View style={styles.toolbar}>
      <Text style={styles.status} accessibilityLiveRegion="polite">{message.replay?copyText("Reviewing match"):busy?copyText("Sending move…"):message.status!=='ongoing'?copyText("Game finished"):active?copyText("Your turn"):copyText("Waiting for a move")}</Text>
      {cameraControlsEnabled&&cameraTools()}
    </View>}
    {!ready&&!error&&<ActivityIndicator accessibilityLabel={copyText("Loading game board")} color="#91d7c4" style={styles.loading}/>}
    {!!error&&<Text accessibilityRole="alert" style={styles.error}>{playerText(error)}</Text>}
    {!boardPresentation?.controlsBelowBoard&&controls}
    {boardInput.wrapCanvas?boardInput.wrapCanvas(boardCanvas):boardCanvas}
    {boardPresentation?.controlsBelowBoard&&controls}
    {focusedCameraControls&&cameraTools(showSideCameraControls)}
  </View>;
}

function Tool({label,text,onPress,disabled=false,fontFamily}:{label:string;text:string;onPress:()=>void;disabled?:boolean;fontFamily?:string}) {
  return <Pressable accessibilityRole="button" accessibilityLabel={playerText(label)} accessibilityState={{disabled}} disabled={disabled} onPress={onPress} style={({pressed})=>[styles.tool,disabled&&styles.disabled,pressed&&styles.pressed]}><Text style={[styles.toolText,fontFamily?{fontFamily}:null]}>{playerText(text)}</Text></Pressable>;
}

// Artwork is immutable within a validated game spec. A stack of identical
// pieces, its drag preview and its lifted copy can share one parsed document.
const svgArtwork=new WeakMap<{uri:string},ReturnType<typeof parse>>();
function parsedArtwork(asset:{uri:string},uri:string) {
  if(svgArtwork.has(asset))return svgArtwork.get(asset)??null;
  let ast:ReturnType<typeof parse>=null;
  try {
    const bytes=atob(uri.slice(uri.indexOf(',')+1));
    // ASCII is already valid UTF-8. Most tabletop artwork consists entirely of
    // ASCII paths and colors, so avoid allocating an encoded string per byte.
    const source=/[^\x00-\x7f]/.test(bytes)
      ? decodeURIComponent(Array.from(bytes,c=>`%${c.charCodeAt(0).toString(16).padStart(2,'0')}`).join(''))
      : bytes;
    if(source.length<=120000&&!/<(?:script|foreignObject|iframe|object|embed|style)\b|\son\w+\s*=|(?:href\s*=\s*["']\s*(?!#)|url\(\s*(?!#))|<!ENTITY/i.test(source))ast=parse(source);
  }catch{/* Ignore invalid embedded artwork. */}
  svgArtwork.set(asset,ast);
  return ast;
}

const Asset = memo(function Asset({spec,id,x,y,width,height}:{spec:GameSpec;id?:string;x:number;y:number;width:number;height:number}) {
  const asset=id?spec.assets?.[id]:undefined,uri=assetURI(asset);
  if(!uri)return null;
  // Native nested SVG viewports draw at (0, 0), ignoring the root's x/y props.
  // Translate a parent group so centered piece artwork shares its hit geometry
  // on iOS, Android and web, including negative half-width/height offsets.
  if(uri.startsWith('data:image/svg+xml;base64,'))return <G transform={`translate(${x} ${y})`}><SvgAst ast={parsedArtwork(asset!,uri)} override={{x:0,y:0,width,height}}/></G>;
  return <SvgImage href={{uri}} x={x} y={y} width={width} height={height} preserveAspectRatio="xMidYMid meet"/>;
});

const BoardGraphic=memo(function BoardGraphic({board,spec}:{board:Board;spec:GameSpec}) {
  const cells=[];
  if(board.kind==='grid')for(let row=0;row<board.rows!;row++)for(let column=0;column<board.columns!;column++)cells.push(<Rect key={`${row}:${column}`} x={column*board.width/board.columns!} y={row*board.height/board.rows!} width={board.width/board.columns!} height={board.height/board.rows!} fill={(row+column)%2?board.alternate_color||board.color||'#1c394b':board.color||'#24485d'} stroke={board.line_color||'#476173'} strokeWidth={1}/>);
  return <G transform={`translate(${board.x||0} ${board.y||0})`} pointerEvents="none">
    <Rect width={board.width} height={board.height} rx={board.kind==='zone'?12:2} fill={board.color||'#152b3a'} stroke={board.line_color||'#4c6575'}/>
    <Asset spec={spec} id={board.background_asset} x={0} y={0} width={board.width} height={board.height}/>{cells}
    {board.links?.map((link,index)=>{const from=boardCell(board,link.from),to=boardCell(board,link.to);return <Line key={`link-${index}`} x1={from.x} y1={from.y} x2={to.x} y2={to.y} stroke={board.line_color||'#91a7b7'} strokeWidth={3}/>;})}
    {board.cells?.map(cell=>{
      const radius=Math.min(board.width/Math.max(2,board.columns||7),board.height/Math.max(2,board.rows||7))*.48;
      return <G key={cell.id}>
        {board.kind==='hex'?<Polygon points={Array.from({length:6},(_,i)=>`${cell.x+Math.cos((i*60+30)*Math.PI/180)*radius},${cell.y+Math.sin((i*60+30)*Math.PI/180)*radius}`).join(' ')} fill={cell.color||board.color||'#264d53'} stroke={board.line_color||'#829e9c'}/>:<Circle cx={cell.x} cy={cell.y} r={12} fill={cell.color||'#476474'} stroke={board.line_color||'#91a7b7'}/>}
        {!!cell.label&&<SvgText fontFamily={fontOf(spec)} x={cell.x} y={cell.y} textAnchor="middle" alignmentBaseline="central" fill="#ffffff" stroke="#102330" strokeWidth={.3} fontSize={12}>{playerText(cell.label)}</SvgText>}
      </G>;
    })}
  </G>;
});

const PieceGraphic=memo(function PieceGraphic({piece,previous,spec,animate,feedback=false,serial,enabled,selected,onPress,effect,inferMovement=true,moveTrack,sceneTrack,started,pulseEnabled=false,concealed=false,dragged=false,hideOutline=false,artworkRef,outlineWidth=2,secondaryTouch=false}:{piece:Piece;previous?:Piece;spec:GameSpec;animate:boolean;feedback?:boolean;serial:number;enabled:boolean;selected?:boolean;onPress?:(piece:Piece)=>void;effect?:'enter'|'change'|'exit';inferMovement?:boolean;moveTrack?:MoveTrack;sceneTrack?:SceneTrack;started?:number;pulseEnabled?:boolean;concealed?:boolean;dragged?:boolean;hideOutline?:boolean;artworkRef?:string;outlineWidth?:number;secondaryTouch?:boolean}) {
  const [frameState,setFrameState]=useState({serial:-1,phase:1});
  const animation=pieceAnimation(spec,piece,previous,
    {animate,effect,inferMovement,moveTrack,sceneTrack,pulseEnabled});
  const {newEffect,next,before,popAnimation,duration,delay}=animation;
  const feedbackAnimation=feedback&&newEffect&&(piece.animation?.kind==='roll'||piece.animation?.kind==='flip');
  const needsAnimation=animation.needsAnimation||feedbackAnimation;
  const type=spec.piece_types[piece.type],size=pieceSize(spec,piece);
  useEffect(()=>{
    if(!needsAnimation)return;
    let cancelled=false,frame=0;const start=(started??Date.now())+delay;
    const tick=()=>{if(cancelled)return;const t=clamp((Date.now()-start)/Math.max(1,duration),0,1);setFrameState({serial,phase:t});if(t<1)frame=requestAnimationFrame(tick);};
    frame=requestAnimationFrame(tick);return()=>{cancelled=true;cancelAnimationFrame(frame);};
  },[serial,needsAnimation,duration,delay,started]);
  const p=!needsAnimation?1:frameState.serial===serial?frameState.phase:0,eased=spec.motion?.easing==='ease-in-out-quad'?(p<.5?2*p*p:1-(-2*p+2)**2/2):1-(1-p)**3;
  const authored=animate&&sceneTrack?(sceneTrack.sample ? sceneTrack.sample(p) : sceneTransform(sceneTrack,eased)):undefined;
  const at=authored??(animate&&moveTrack?trackPosition(moveTrack,p*duration,spec.motion?.easing):animate&&inferMovement?{x:before.x+(next.x-before.x)*eased,y:before.y+(next.y-before.y)*eased}:next);
  const x=at.x,y=at.y;
  const rotation=authored?.rotation??(animate&&inferMovement?(previous?.rotation||0)+((piece.rotation||0)-(previous?.rotation||0))*eased:piece.rotation||0);
  const scale=authored?.scale??(animate&&inferMovement?(previous?.scale??1)+((piece.scale??1)-(previous?.scale??1))*eased:piece.scale??1);
  const pulseScale=popAnimation&&needsAnimation?(p<.48?.46+.72*p/.48:1.18-.18*(p-.48)/.52):1;
  const shotKind=piece.type==='mark_hit'?'hit':piece.type==='mark_miss'?'miss':undefined;
  const entryKind=!sceneTrack&&animate&&newEffect&&piece.animation?.kind==='pulse'?shotKind:undefined;
  const impactScale=entryKind==='hit'?3.4-2.4*eased:1;
  const missScale=entryKind==='miss'?(eased<.78?.01+1.15*eased/.78:1.16-.16*(eased-.78)/.22):1;
  const eventOpacity=entryKind==='miss'?Math.min(1,eased*1.8):entryKind==='hit'?.9+.1*eased:1;
  const travelled=before.x!==next.x||before.y!==next.y;
  const travelLift=animate&&needsAnimation&&(!!moveTrack||inferMovement&&travelled)?1+.08*Math.sin(Math.PI*eased):1;
  const exitScale=effect==='exit'?1-.22*eased:1;
  const flipActive=(animate||feedback)&&needsAnimation&&newEffect&&piece.animation?.kind==='flip';
  const flipScaleX=flipActive?Math.max(.045,Math.abs(Math.cos(Math.PI*p))):1;
  const visualScale=pulseScale*impactScale*missScale*travelLift*exitScale;
  const actions=pieceActions(piece);
  const boardButton=type.board_button&&piece.actions?.length===1&&actions.length===1&&actions[0]==='tap';
  const buttonOpacity=boardButton&&!enabled ? .4 : 1;
  const movable=enabled&&actions.includes('move');
  const outline=hideOutline?'transparent':selected?'#b8ff67':movable?'#39ef58':enabled&&actions.length?'#79d5ff':'transparent';
  const strokeWidth=movable?Math.max(6,outlineWidth):selected?4:outlineWidth;
  const roll=!sceneTrack&&needsAnimation&&newEffect&&piece.animation?.kind==='roll'?(1-p)*360:0;
  const notice=!sceneTrack&&piece.animation?.kind==='notice'?(animate&&newEffect&&p>.02&&p<.96?1:0):1;
  const fade=sceneTrack?1:effect==='enter'?p:effect==='change'?.25+.75*p:effect==='exit'?(p<.65?1-p/.65*.2:.8*(1-(p-.65)/.35)):1;
  // Group members inherit hit testing and drag feedback from their root.
  // Only the root owns the action, including keyboard and assistive clicks.
  const interactive=!piece.parent&&actions.length>0;
  const accessibleName=`${playerText(pieceName(piece))}${enabled&&interactive?`: ${actions.map(pieceActionLabel).join(', ')}`:''}`;
  const toggle=interactive&&actions.length===1&&actions[0]==='tap' ? piece.selected : undefined;
  const accessibility:Record<string,unknown>=effect==='exit'||concealed||dragged?{accessible:false,accessibilityElementsHidden:true,importantForAccessibility:'no-hide-descendants','aria-hidden':true,testID:effect==='exit'?'history-ghost':dragged?'dragged-piece':'held-piece-origin',pointerEvents:'none'}:
    piece.parent&&actions.length>0&&!piece.aria_label?{accessible:false,accessibilityElementsHidden:true,importantForAccessibility:'no-hide-descendants'}:
    {accessible:true,accessibilityLabel:accessibleName,accessibilityRole:interactive?'button':'image',
      ...(Platform.OS==='web'&&toggle!==undefined?{'aria-pressed':toggle}:{}),
      accessibilityState:{disabled:!enabled,selected:toggle??!!selected},onPress:enabled&&interactive&&onPress?()=>onPress(piece):undefined};
  // Keep the original SVG subtree mounted while dragging. Browser touch
  // sequences retain their initial target; removing it severs subsequent
  // touchMove/touchEnd delivery even though mouse dragging still appears fine.
  const touchStyle:Record<string,unknown>=Platform.OS==='web'&&(actions.includes('move')||secondaryTouch)?{style:{touchAction:'none',userSelect:'none',WebkitUserSelect:'none'}}:{};
  if(type.shape==='group'&&!actions.length)return null;
  const flipFace=flipActive&&p<.5?previous:undefined;
  const visualPiece=flipFace??piece;
  const visualType=spec.piece_types[visualPiece.type]||type;
  const shared = visualPiece.face==='back' || ['card','card_pile','dice','counter'].includes(visualType.shape);
  const customFace = visualPiece.face==='back' ? visualType.back_asset : visualPiece.asset??visualType.asset;
  const scaleX=scale*visualScale*flipScaleX*(piece.mirror_x?-1:1),scaleY=scale*visualScale*(piece.mirror_y?-1:1);
  return <G transform={`translate(${x} ${y}) rotate(${rotation+roll}) scale(${scaleX} ${scaleY})`} opacity={concealed?0:(authored?.opacity??piece.opacity??1)*notice*fade*eventOpacity*buttonOpacity} {...accessibility} {...touchStyle}>
    {shared ? <TabletopGraphic piece={visualPiece} type={visualType} width={size.width} height={size.height} fontFamily={fontOf(spec)}
      artwork={customFace && <Asset spec={spec} id={customFace} x={-size.width/2} y={-size.height/2} width={size.width} height={size.height}/>}/> :
     visualType.shape==='group' ? null : visualType.shape==='circle'?<Ellipse rx={size.width/2} ry={size.height/2} fill={visualType.color||'#d2ff5a'} stroke={visualType.border_color||'#0d202c'} strokeWidth={2}/>:visualType.shape==='hex'?<Polygon points={Array.from({length:6},(_,i)=>`${Math.cos((i*60+30)*Math.PI/180)*size.width/2},${Math.sin((i*60+30)*Math.PI/180)*size.height/2}`).join(' ')} fill={visualType.color||'#d2ff5a'} stroke={visualType.border_color||'#0d202c'} strokeWidth={2}/>:visualType.shape==='rect'?<Rect x={-size.width/2} y={-size.height/2} width={size.width} height={size.height} rx={4} fill={visualType.color||'#e4eced'} stroke={visualType.border_color||'#1d3544'} strokeWidth={2}/>:null}
    {!shared && (artworkRef?<Use href={`#${artworkRef}`}/>:<Asset spec={spec} id={visualPiece.asset??visualType.asset} x={-size.width/2} y={-size.height/2} width={size.width} height={size.height}/>)}
    {!shared&&visualPiece.text!==undefined&&<SvgText fontFamily={fontOf(spec)} textAnchor="middle" alignmentBaseline="central" fill={visualType.text_color||(visualType.shape==='text'?'#ecf4fa':'#122735')} fontSize={visualType.font_size??Math.min(size.width*.5,size.height*.6,40)} fontWeight="700">{playerText(visualPiece.text||'')}</SvgText>}
    {type.action_outline!=='none'&&(type.action_outline==='ellipse'?<Ellipse rx={size.width/2+4} ry={size.height/2+4} fill="none" stroke={outline} strokeWidth={strokeWidth}/>:<Rect x={-size.width/2-4} y={-size.height/2-4} width={size.width+8} height={size.height+8} rx={8} fill="none" stroke={outline} strokeWidth={strokeWidth}/>)}
  </G>;
});

const TargetGraphic=memo(function TargetGraphic({target,spec,enabled,selected,onPress,dragSource}:{dragSource?:boolean;target:Target;spec:GameSpec;enabled:boolean;selected:boolean;onPress?:(target:Target)=>void}) {
  const point=position(spec,target),box=targetBox(spec,target),art=!!target.asset,board=point.board,shape=targetShape(spec,target);
  const label=target.label&&!art?playerText(target.label):'';
  // Grid labels are centered in their cells. Split at the nearest word
  // boundary before shrinking long labels, preserving the spoken name.
  const lines=[label];
  const units=(line:string)=>Array.from(line).reduce((n,c)=>n+(/^[a-z0-9 ]$/.test(c) ? .58 : 1),0);
  const graph=board.kind==='graph'&&!shape;
  const fit=(board.kind==='grid'||graph)&&!shape;
  const available=graph?23:Math.max(1,box.width-8);
  if(fit&&box.height>=36&&units(label)*14>available){
    let split=0;
    for(const space of label.matchAll(/\s+/g)){
      if(Math.abs(space.index-label.length/2)<Math.abs(split-label.length/2))split=space.index;
    }
    if(split)lines.splice(0,1,label.slice(0,split),label.slice(split).trimStart());
  }
  const size=fit?Math.min(14,available/Math.max(1,...lines.map(units)),(graph?20:box.height)/(lines.length*1.25)):14;
  // Keep the accessible group's geometry in scene coordinates. Android SVG
  // virtual-node bounds misplace a translated group under a scaled viewBox;
  // its reported Cell 1 rectangle can otherwise physically hit Cell 4.
  // Keep the browser focus outline inside cells at the clipped SVG edge.
  const focusStyle:Record<string,unknown>=Platform.OS==='web'?{style:{outlineOffset:-3,...(dragSource?{touchAction:'none'}:{})}}:{};
  return <G opacity={enabled?selected?1:.72:.18} {...focusStyle}
    accessible={!!onPress} accessibilityRole={onPress?'button':undefined} pointerEvents={onPress?undefined:'none'}
    accessibilityLabel={onPress?playerText(target.aria_label||target.label||copyText("Destination {v0}",{v0:target.id})):undefined}
    accessibilityState={{disabled:!enabled,selected}} onPress={enabled&&onPress?()=>onPress(target):undefined}>
    {shape?<>
      {shape.kind==='line'
        ?<Line x1={shape.from.x} y1={shape.from.y} x2={shape.to.x} y2={shape.to.y} strokeLinecap="round" strokeWidth={shape.width} stroke={art?'transparent':target.color||'#b8ef5b'}/>
        :<Polygon points={shape.points.map(p=>`${p.x},${p.y}`).join(' ')} strokeLinejoin="round" fill={art?'transparent':target.color||'#b8ef5b'} stroke={selected?'#ffffff':'#c9ff63'} strokeWidth={selected?4:2}/>}
      {selected&&shape.kind==='line'&&<Line x1={shape.from.x} y1={shape.from.y} x2={shape.to.x} y2={shape.to.y} strokeLinecap="round" strokeWidth={shape.width+8} stroke="#ffffff" opacity={.5}/>}
      <Asset spec={spec} id={target.asset} x={box.x} y={box.y} width={box.width} height={box.height}/>
    </>:board.kind==='graph'?<>
      <Rect x={box.x} y={box.y} width={box.width} height={box.height} fill="transparent" stroke="none"/>
      <Circle cx={point.x} cy={point.y} r={14} fill={art?'transparent':target.color||'#b8ef5b'} fillOpacity={art?1:.32} stroke={selected?'#ffffff':'#c9ff63'} strokeWidth={selected?3:2}/>
      {!art&&<Circle cx={point.x} cy={point.y} r={label?13:5} fill="#f4ffe4"/>}
      <Asset spec={spec} id={target.asset} x={box.x} y={box.y} width={box.width} height={box.height}/>
    </>:<>
      <Rect x={box.x} y={box.y} width={box.width} height={box.height} rx={5} fill={art?'transparent':target.color||'#b8ef5b'} stroke={selected?'#ffffff':'#c9ff63'} strokeWidth={selected?4:2}/>
      <Asset spec={spec} id={target.asset} x={box.x} y={box.y} width={box.width} height={box.height}/>
    </>}
    {!!label&&lines.map((line,i)=><SvgText key={i} fontFamily={fontOf(spec)} x={point.x}
      y={point.y+(i-(lines.length-1)/2)*size*1.2} textAnchor="middle" alignmentBaseline="central"
      fill="#102330" fontSize={size}>{line}</SvgText>)}
  </G>;
});

function renderControls(controls:Control[],active:boolean,localActive:boolean,dispatch:(event:UIEvent)=>void,fontFamily?:string) {
  const items=[];
  for(let i=0;i<controls.length;i++){
    const control=controls[i],next=controls[i+1];
    const enabled=controlEnabled(control,active,localActive);
    // Pair an editable number with its immediate action. Later buttons and
    // independent local or timed controls don't depend on this draft.
    const action=enabled&&control.kind==='number'&&!control.local_only&&next?.kind==='button'&&
      !next.local_only&&next.clock_deadline_ms===undefined ? next : undefined;
    if(action)i++;
    items.push(<SceneControl key={control.id} control={control} enabled={enabled} action={action} dispatch={dispatch} fontFamily={fontFamily}/>);
  }
  return items;
}

function numberInputError({min,max,step}:Control) {
  // A range alone suggests that intermediate, off-step values are valid.
  if(min!==undefined&&max!==undefined&&step!==undefined&&step>1&&
      Number.isSafeInteger(min)&&Number.isSafeInteger(max)&&Number.isSafeInteger(step)){
    const count=Math.floor((max-min)/step)+1;
    if(count>0&&count<=8){
      const choices=Array.from({length:count},(_,index)=>min+index*step);
      return copyText('Enter a valid number.')+' ('+choices.join(', ')+')';
    }
  }
  return min!==undefined&&max!==undefined
    ? copyText('Enter a number from {min} to {max}.',{min,max})
    : copyText('Enter a valid number.');
}

function SceneControl({control,enabled,action,dispatch,fontFamily}:{control:Control;enabled:boolean;action?:Control;dispatch:(event:UIEvent)=>void;fontFamily?:string}) {
  const [edit,setEdit]=useState<string>(),last=useRef<unknown>(control.value);
  const draft=edit??String(control.value??'');
  const value=control.kind==='number'?Number(draft):draft;
  const invalid=control.kind==='number'&&(!draft.trim()||!validNumber(control,value));
  const showError=enabled&&edit!==undefined&&invalid;
  const invalidLabel=showError?numberInputError(control):'';
  useEffect(()=>{if(showError)recordDiagnosticLog('warn','visible_game_input_error',control.id);},[showError,control.id]);
  useEffect(()=>{setEdit(undefined);last.current=control.value;},[control.value,enabled]);
  const submit=()=>{
    if(invalid){setEdit(draft);return;}
    if(Object.is(last.current,value))return;
    last.current=value;dispatch({type:'change',id:control.id,value});
  };
  if(control.kind==='button'){
    const press=()=>dispatch({type:'tap',id:control.id});
    return control.clock_deadline_ms===undefined
      ? <Tool label={control.label} text={control.label} disabled={!enabled} onPress={press} fontFamily={fontFamily}/>
      : <DeadlineButton label={control.label} deadline={control.clock_deadline_ms} enabled={enabled} onPress={press} fontFamily={fontFamily}/>;
  }
  return <><View style={styles.field}>
    <Text style={[styles.fieldLabel,fontFamily?{fontFamily}:null]}>{playerText(control.label)}</Text>
    {control.kind==='choice'?<ScrollView horizontal contentContainerStyle={styles.row}>{control.options?.map((option,index)=><Pressable key={index} accessibilityRole="radio" accessibilityState={{checked:Object.is(option.value,control.value),disabled:!enabled}} disabled={!enabled}
      onPress={()=>dispatch({type:'change',id:control.id,value:option.value})} style={[styles.tool,Object.is(option.value,control.value)&&styles.chosen,!enabled&&styles.disabled]}><Text style={[styles.toolText,fontFamily?{fontFamily}:null]}>{Object.is(option.value,control.value)?'✓ ':''}{playerText(option.label)}</Text></Pressable>)}</ScrollView>:
      <TextInput accessibilityLabel={playerText(control.label)} editable={enabled} value={draft} maxLength={control.kind==='number'?undefined:8000} keyboardType={control.kind==='number'?'numeric':'default'} onChangeText={value=>setEdit(control.kind==='text'?Array.from(value).slice(0,4000).join(''):value)} onBlur={Platform.OS==='web'?submit:undefined}
        onEndEditing={Platform.OS==='web'?undefined:submit} onSubmitEditing={submit} style={[styles.input,fontFamily?{fontFamily}:null,!enabled&&styles.disabled]}/>}
    {showError&&<Text accessibilityRole="alert" style={styles.inputError}>{invalidLabel}</Text>}
  </View>
  {action&&<Tool label={action.label} text={action.label} disabled={invalid||action.disabled} fontFamily={fontFamily}
    onPress={()=>{
      if(invalid)return;
      // Native taps can precede end-editing. Queue the current value before the tap.
      submit();
      dispatch({type:'tap',id:action.id});
    }}/>}
  </>;
}

function DeadlineButton({label,deadline,enabled,onPress,fontFamily}: {label:string;deadline:number;enabled:boolean;onPress:()=>void;fontFamily?:string}) {
  const [now,setNow]=useState(Date.now);
  useEffect(()=>{
    let timer:ReturnType<typeof setTimeout>|undefined;
    const check=()=>{
      const current=Date.now();
      setNow(current);
      if(current<deadline)timer=setTimeout(check,Math.min(deadline-current,2_147_483_647));
    };
    check();
    return ()=>clearTimeout(timer);
  },[deadline]);
  return <Tool label={label} text={label} disabled={!enabled||now<deadline} fontFamily={fontFamily}
    onPress={()=>{if(Date.now()>=deadline)onPress();}}/>;
}

type SceneLabel = NonNullable<Scene['labels']>[number];

function sceneLabel(label: SceneLabel, value: string, fontFamily?: string) {
  return <SvgText key={`label:${label.id}`} fontFamily={fontFamily} x={label.x} y={label.y} textAnchor="start" fill={label.color||'#e4edf4'}
    fontSize={label.font_size||18} alignmentBaseline="hanging">{value}</SvgText>;
}

function CountdownLabel({label,deadline,fontFamily}: {label:SceneLabel;deadline:number;fontFamily?:string}) {
  const [now,setNow] = useState(Date.now);
  useEffect(() => {
    setNow(Date.now());
    if (deadline <= Date.now()) return;
    const timer = setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (deadline <= current) clearInterval(timer);
    }, 250);
    return () => clearInterval(timer);
  }, [deadline]);
  const seconds = Math.max(0,Math.ceil((deadline-now)/1000));
  return sceneLabel(label,`${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}`,fontFamily);
}

const styles=StyleSheet.create({
  container:{width:'100%',minWidth:0,gap:8},toolbar:{flexDirection:'row',alignItems:'center',justifyContent:'space-between',gap:10,flexWrap:'wrap'},row:{flexDirection:'row',alignItems:'center',gap:6,flexWrap:'wrap'},
  status:{color:'#b7ced9',fontSize:13},canvas:{width:'100%',backgroundColor:'#0a1924',overflow:'hidden'},
  loading:{padding:20},error:{color:'#ffc8b9',backgroundColor:'#4a2527',padding:12,borderRadius:8},
  cameraColumn:{position:"absolute",top:8,right:8,zIndex:10,gap:6},
  tool:{minWidth:44,minHeight:44,maxWidth:'100%',flexShrink:1,paddingHorizontal:12,paddingVertical:11,borderRadius:10,borderWidth:1,borderColor:'#355469',backgroundColor:'#172f40',alignItems:'center',justifyContent:'center'},
  toolText:{color:'#eff8fc',fontSize:14,fontWeight:'600',flexShrink:1,minWidth:0,maxWidth:'100%'},disabled:{opacity:.4},pressed:{backgroundColor:'#2a5365'},chosen:{borderColor:'#a7e6ba',backgroundColor:'#225247'},
  controls:{flexDirection:'row',flexWrap:'wrap',justifyContent:'center',alignItems:'center',gap:10,minWidth:0,maxWidth:'100%'},
  inputError:{color:'#ffc8b9',fontSize:13},
  field:{gap:5,minWidth:130,maxWidth:'100%',flexGrow:1},fieldLabel:{color:'#cbdce5',fontSize:13},
  // Keep game inputs at 16px so focusing them doesn't zoom the page on iOS.
  input:{fontSize:16,borderWidth:1,borderColor:'#365165',backgroundColor:'#102635',borderRadius:9,minHeight:44,color:'#ffffff',paddingHorizontal:12},
});
