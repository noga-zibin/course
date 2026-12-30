import type {GameRendererProps} from './GameRenderer';
import type {Piece, PieceType, Point, Scene, StateMessage} from './types';
import {pieceActions} from './validation';

type Path = string[];
type GridMoveIdentity = {
  board: string; id_prefix: string; origin: Point; step: Point; rows: number; columns: number;
  from_row: Path; from_column: Path; to_row: Path; to_column: Path;
};
export type MovePulse = {piece_types: string[]; boards: string[]; duration_ms: number};
type MoveEquality = Record<string, string | boolean | number>;
type ProjectionPaths = {before?: Record<string, Path>; after: Record<string, Path>};
export type LocalProjectionFeedback = ProjectionPaths & {when_move: MoveEquality | MoveEquality[]};
export type MoveProjectionBranch = ProjectionPaths & {when_move: MoveEquality};
export type LocalProjectionFeedbackConfig = LocalProjectionFeedback | {branches: MoveProjectionBranch[]};
export type MatchDisplay = {
  drag_selection?: import('./dragSelection').DragSelection;
  compact_landscape?: boolean;
  fixed_frame?: boolean;
  fit_board?: boolean;
  camera_enabled?: boolean;
  landscape_max_aspect?: number;
  reveal_boards_in_landscape?: boolean;
  active_outline_width?: number;
  animate_own_paths?: boolean;
  controls_below_board?: boolean;
  show_destinations?: boolean;
  destinations_from_version?: number;
  instructions_piece?: string;
  computer_setup_hint?: Record<string, string>;
  menu_action?: string;
  hidden_boards?: string[];
  hide_labels?: boolean;
  hidden_labels?: string[];
  pending_turn_label?: {game_version:number;label_id:string} | null;
  hidden_pieces?: string[];
  hidden_control_strings?: string[];
  conditional_labels?: Record<string, {path: Path; test: 'truthy' | 'present'}[]>;
  label_positions?: Record<string, Point>;
  piece_min_y?: Record<string, number>;
  alternate_tap_pieces?: Record<string, string>;
  piece_styles?: Record<string, Partial<PieceType>>;
  grid_move_identity?: GridMoveIdentity;
  roll_settle_ms?: number;
  turn_pause_ms?: number;
  move_pulse?: MovePulse;
  turn_feedback?: {string_key: string; when?: Record<string, string | boolean | number>; parameters?: string[]}[];
  local_projection_feedback?: LocalProjectionFeedbackConfig | null;
  feedback_strings?: Record<string, Record<string, string>>;
};

export function pendingTurnLabel(
    game: {id:string;version:number;match_display?:MatchDisplay|null} | null | undefined,
    match: {game_id:string;game_version:number}): string | undefined {
  const selector=game?.match_display?.pending_turn_label;
  if(!selector||typeof selector!=='object'||Object.getPrototypeOf(selector)!==Object.prototype||
      Reflect.ownKeys(selector).length!==2||!Object.hasOwn(selector,'game_version')||
      !Object.hasOwn(selector,'label_id'))return;
  if(!game||game.id!==match.game_id||game.version!==match.game_version||
      !Number.isSafeInteger(selector.game_version)||selector.game_version<1||
      selector.game_version!==match.game_version||
      typeof selector.label_id!=='string'||!/^[A-Za-z0-9_.:-]{1,80}$/.test(selector.label_id))return;
  return selector.label_id;
}

export function fillsMatchLandscape(display: MatchDisplay | null | undefined, width: number, height: number) {
  return Boolean(display?.compact_landscape && width > height && height < 600);
}

export function matchBoardFrame(display: MatchDisplay | null | undefined, landscape: boolean,
    frame: {width: number; height: number} | undefined) {
  if (!display?.landscape_max_aspect || !landscape || !frame || frame.width <= 0 || frame.height <= 0) return;
  return {width: Math.min(frame.width, display.landscape_max_aspect * frame.height),
    height: Math.min(frame.height, frame.width)};
}

function readPath(value: unknown, path: Path): unknown {
  for (const key of path) {
    if (!value || typeof value !== 'object' || !Object.hasOwn(value, key)) return undefined;
    value = (value as Record<string, unknown>)[key];
  }
  return value;
}

function remapMovingPiece(grid: GridMoveIdentity, message: StateMessage, pieces: Piece[] | undefined,
    previousScene?: Scene, previousMessage?: StateMessage | null): Piece[] | undefined {
  if (!previousScene || !previousMessage || message.replay || previousMessage.replay ||
      !Number.isSafeInteger(message.move_count) || message.move_count !== previousMessage.move_count! + 1 ||
      !Number.isInteger(message.last_move_player_index)) return pieces;
  const at = (candidates: Piece[] | undefined, rowPath: Path, columnPath: Path) => {
    const row = readPath(message.view, rowPath), column = readPath(message.view, columnPath);
    if (typeof row !== 'number' || !Number.isInteger(row) || row < 0 || row >= grid.rows ||
        typeof column !== 'number' || !Number.isInteger(column) || column < 0 || column >= grid.columns) return;
    return candidates?.find(piece => piece.board === grid.board && piece.id.startsWith(grid.id_prefix) &&
      'x' in piece.position && piece.position.x === grid.origin.x + column * grid.step.x &&
      piece.position.y === grid.origin.y + row * grid.step.y);
  };
  const from = at(previousScene.pieces, grid.from_row, grid.from_column);
  const to = at(pieces, grid.to_row, grid.to_column);
  if (!from || !to || from.id === to.id || pieces?.some(piece => piece.id === from.id)) return pieces;
  return pieces?.map(piece => piece === to ? {...piece, id: from.id} : piece);
}

export function matchBoardPresentation(display: MatchDisplay | null | undefined, landscape: boolean):
    GameRendererProps['boardPresentation'] {
  if (!display) return;
  const {
    hidden_boards: hiddenBoards, hidden_labels: hiddenLabels, hidden_pieces: hiddenPieces,
    alternate_tap_pieces: alternatePieces, label_positions: positions, piece_min_y: minimums,
    conditional_labels: conditions, hidden_control_strings: hiddenControls, grid_move_identity: grid,
    roll_settle_ms: roll, turn_pause_ms: pause,
  } = display;
  return {
    dragSelection: display.drag_selection,
    visibleBoard: landscape && display.reveal_boards_in_landscape ? () => true :
      hiddenBoards?.length ? board => !hiddenBoards.includes(board.id) : undefined,
    presentScene(scene, message, previousScene, previousMessage) {
      const view = message.view ?? message.state;
      const labels = display.hide_labels ? [] : scene.labels?.flatMap(label => {
        if (hiddenLabels?.includes(label.id)) return [];
        if (conditions && Object.hasOwn(conditions, label.id) && !conditions[label.id].some(condition => {
          const value = readPath(view, condition.path);
          return condition.test === 'present' ? value != null : Boolean(value);
        })) return [];
        return [positions && Object.hasOwn(positions, label.id) ? {...label, ...positions[label.id]} : label];
      });
      const pieces = scene.pieces?.flatMap(piece => {
        if (hiddenPieces?.includes(piece.id)) return [];
        if (alternatePieces && Object.hasOwn(alternatePieces, piece.id) &&
            scene.pieces?.some(other => other.id === alternatePieces[piece.id] && !other.hidden && pieceActions(other).includes('tap'))) return [];
        const minY = minimums && Object.hasOwn(minimums, piece.id) ? minimums[piece.id] : undefined;
        return [minY !== undefined && 'y' in piece.position && piece.position.y < minY
          ? {...piece, position: {...piece.position, y: minY}} : piece];
      });
      const suppressed = new Set(hiddenControls?.map(key => readPath(message.strings, [key])));
      const controls = scene.controls?.filter(control => !suppressed.has(control.label));
      return {...scene, labels, controls, pieces: grid ? remapMovingPiece(grid, message, pieces, previousScene, previousMessage) : pieces};
    },
    pieceTypeOverrides: display.piece_styles,
    activeOutlineWidth: display.active_outline_width,
    fitBoard: display.fit_board,
    cameraEnabled: display.camera_enabled,
    controlsBelowBoard: display.controls_below_board,
    animateOwnPaths: display.animate_own_paths,
    motion: roll === undefined && pause === undefined ? undefined : {
      ...(roll === undefined ? {} : {roll_settle_ms: roll}),
      ...(pause === undefined ? {} : {turn_pause_ms: pause}),
    },
  };
}

export type TurnFeedback = {stringKey: string; parameters: Map<string, string>};

export function readTurnFeedback(display: MatchDisplay | null | undefined, receipt: unknown): TurnFeedback | null {
  if (!receipt || typeof receipt !== 'object' || !display?.turn_feedback) return null;
  for (const entry of display.turn_feedback) {
    if (!Object.entries(entry.when ?? {}).every(([key, value]) => readPath(receipt, [key]) === value)) continue;
    const parameters = new Map<string, string>();
    for (const key of entry.parameters ?? []) {
      const value = readPath(receipt, [key]);
      if ((typeof value === 'string' && value.length <= 80) || (typeof value === 'number' && Number.isFinite(value))) {
        parameters.set(key, String(value));
      }
    }
    if (parameters.size === (entry.parameters?.length ?? 0)) return {stringKey: entry.string_key, parameters};
  }
  return null;
}

export function turnFeedbackText(display: MatchDisplay | null | undefined, feedback: TurnFeedback | null,
    locale: string, gameStrings?: Record<string, string>): string | null {
  if (!feedback) return null;
  const {stringKey, parameters} = feedback;
  const template = display?.feedback_strings?.[locale]?.[stringKey] ??
    gameStrings?.[stringKey] ?? display?.feedback_strings?.en?.[stringKey];
  if (typeof template !== 'string' || !template.trim()) return null;
  return template.replace(/\{(\w+)\}/g, (token, key) => parameters.get(key) ?? token);
}
