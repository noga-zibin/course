export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type Point = { x: number; y: number };
export type Position = Point | { cell: string };
export type Board = {
  id: string; kind: 'grid' | 'hex' | 'graph' | 'track' | 'free' | 'zone';
  x?: number; y?: number; width: number; height: number; rows?: number; columns?: number;
  color?: string; alternate_color?: string; line_color?: string; background_asset?: string;
  cells?: (Point & { id: string; label?: string; color?: string })[];
  links?: { from: string; to: string }[];
};
export type PieceType = {
  shape: 'group' | 'card_pile' | 'counter' | 'circle' | 'hex' | 'rect' | 'card' | 'dice' | 'image' | 'text'; width?: number; height?: number;
  color?: string; border_color?: string; text_color?: string; font_size?: number;
  asset?: string; back_asset?: string; action_outline?: 'rect' | 'ellipse' | 'none';
  /** Dim explicit tap-only buttons while the renderer denies play. */
  board_button?: boolean;
  /** Prefer a unique direct eligible grid hit for touch drag previews and drops. */
  touch_grid_drop_direct?: boolean;
};
export type Motion = {
  move_ms?: number; roll_ms?: number; roll_settle_ms?: number; turn_pause_ms?: number;
  animate_own?: boolean; scene_transitions?: boolean; easing?: 'ease-out' | 'ease-in-out-quad';
};
/** Opt-in scene typeface, chosen from host-owned families only. Absent
 * keeps the platform default existing games were laid out against;
 * 'rounded' is a playful rounded face where the platform ships one. */
export type GameFont = { family: 'rounded' | 'sans' };
export type GameSpec = {
  format: 'buildplay-ui'; version: 1; viewport: { width: number; height: number; camera_enabled?: boolean; camera_controls?: boolean };
  boards: Board[]; piece_types: Record<string, PieceType>; assets?: Record<string, { uri: string }>;
  strings?: Record<string, string>; ui_code: string; motion?: Motion; font?: GameFont;
};
export type PieceAction = 'tap' | 'move' | 'rotate' | 'flip' | 'scale';
export type Piece = {
  id: string; type: string; board: string; position: Position; text?: string; aria_label?: string;
  asset?: string; rotation?: number; scale?: number; opacity?: number; z?: number;
  face?: 'front' | 'back'; move_targets?: string[]; selected?: boolean; hidden?: boolean;
  /** Visible passive pieces whose ordinary footprints can pick up this move source. */
  move_source_pieces?: string[];
  hand?: {index:number;count:number;spacing:number;columns?:number;row_spacing?:number};
  parent?: string; pivot?: Point; mirror_x?: boolean; mirror_y?: boolean;
  count?: number; die_value?: number;
  /** @deprecated Use move_targets to offer legal destinations. */
  draggable?: boolean;
  actions?: PieceAction[];
  animation?: { kind: 'roll' | 'move' | 'notice' | 'pulse' | 'flip'; key: string; duration_ms?: number; delay_ms?: number; z?:number };
};
export type HitShape =
  | { kind: 'line'; from: Point; to: Point; width: number }
  | { kind: 'polygon'; points: Point[] };
export type Target = {
  id: string; board: string; position: Position; label?: string; aria_label?: string; color?: string;
  asset?: string; hit_area?: Point & { width: number; height: number }; hit_shape?: HitShape;
  preview?: { position: Position; color?: string; asset?: string; rotation?: number; text?: string }[];
};
export type Control = {
  id: string; label: string; kind: 'button' | 'number' | 'choice' | 'text';
  value?: string | number | boolean | null; min?: number; max?: number; step?: number;
  disabled?: boolean; clock_deadline_ms?: number; options?: { value: string | number | boolean; label: string }[];
  /** Presentation-only: stays usable off-turn, while spectating, in replay
   * and after the game ends. The host rejects `make_move` in any response
   * to this control, so it can never affect the match. */
  local_only?: boolean;
};
export type Scene = {
  pieces?: Piece[]; targets?: Target[]; controls?: Control[];
  labels?: (Point & { id: string; text: string; color?: string; font_size?: number; clock_deadline_ms?: number })[];
  paths?: { id: string; points: Point[]; color?: string; width?: number }[];
};
export type MoveAnimationPoint = { board: string; position: Position };
export type MoveAnimation = {
  piece_id: string; path: MoveAnimationPoint[]; duration_ms?: number; z?:number;
};
export type SceneAnimation = {
  piece_id: string; key: string;
  from: { board?: string; position?: Position; rotation?: number; scale?: number; opacity?: number };
  duration_ms?: number; delay_ms?: number; z?:number;
};
export type AnimationClip = Pick<SceneAnimation, 'piece_id' | 'duration_ms' | 'delay_ms' | 'z'> & {
  from?: SceneAnimation['from']; to?: SceneAnimation['from']; exit?: boolean;
};
export type Timeline = {key: string; steps: AnimationClip[][]};
export type StateMessage = {
  type: 'state_changed'; status: string; move_count?: number; my_player_index?: number | null;
  acting_for_player_index?: number | null; last_move_player_index?: number | null;
  view?: Json; state?: Json; replay?: Json; [key: string]: unknown;
};
export type UIEvent = {
  type: 'tap' | 'drop' | 'rotate' | 'flip' | 'scale' | 'change'; id: string;
  piece_id?: string; target_id?: string; delta?: number; factor?: number; value?: string | number | boolean;
};
/** Ask the host to tap an enabled `local_only` button after a delay, so a
 * recap can play itself while staying skippable. `key` names this step: the
 * same key and event redelivered keep the running timer. The host owns the
 * timer, caps a sequence, and never schedules in replay, a walkthrough or
 * under reduced motion; the tapped control is local-only, so a timer can
 * never submit a move. */
export type AutoAdvance = { key: string; delay_ms: number; event_id: string };
/** Optional, read-only final frame for the person passing a private board.
 * Only the outgoing player's view may be delivered to their mounted renderer. */
export type HandoffPresentation = {
  actor: number; moveCount: number;
  show: (view: Json, nextSeat: number) => Promise<void>;
};
export type PresentationResult = {
  scene: Scene; local_state?: Json; make_move?: Json;
  auto_advance?: AutoAdvance;
  last_move_animations?: MoveAnimation[] | null;
  animations?: SceneAnimation[];
  timeline?: Timeline;
};
