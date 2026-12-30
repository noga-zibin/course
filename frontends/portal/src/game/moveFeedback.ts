import type {GameSpec, MoveAnimation, Piece, Scene} from './types';

export type MoveSound = 'move' | 'place' | 'capture' | 'hit' | 'miss' | 'card' | 'dice';

function pieceShape(spec: GameSpec, piece: Piece | undefined) {
  return piece ? spec.piece_types[piece.type]?.shape : undefined;
}

function samePosition(a: Piece, b: Piece) {
  return a.board === b.board && JSON.stringify(a.position) === JSON.stringify(b.position);
}

function eventKey(moveCount: number, pieceId: string) {
  let hash = 2166136261;
  for (let i = 0; i < pieceId.length; i++) hash = Math.imul(hash ^ pieceId.charCodeAt(i), 16777619);
  return `move-${moveCount}-${(hash >>> 0).toString(36)}`;
}

/** Add small, replay-safe flourishes to ordinary declarative scenes on accepted moves. */
export function animateMoveScene(spec: GameSpec, before: Scene, after: Scene, moveCount: number, paths?: MoveAnimation[] | null): Scene {
  if (!after.pieces?.length) return after;
  const movingPieces = new Set(paths?.filter(path => path.path.length > 1).map(path => path.piece_id));
  const previous = new Map((before.pieces || []).map(piece => [piece.id, piece]));
  return {
    ...after,
    pieces: after.pieces.map(piece => {
      const prior = previous.get(piece.id);
      const shape = pieceShape(spec, piece);
      let kind: 'roll' | 'flip' | 'pulse' | undefined;
      if (piece.animation || piece.hidden || shape === 'group') return piece;
      if (shape === 'dice' && (!prior || prior.die_value !== piece.die_value || prior.rotation !== piece.rotation)) kind = 'roll';
      else if (shape === 'card' && prior && piece.face !== 'back' &&
        (prior.face !== piece.face || prior.type !== piece.type)) {
        // A slot can be reassigned while taps already target its new card.
        // Show the replacement immediately, without a flip or fallback pulse.
        if (prior.face !== 'back' && pieceShape(spec, prior) === 'card') return piece;
        kind = 'flip';
      } else if (!prior) kind = 'pulse';
      else if (!samePosition(prior, piece) || prior.rotation !== piece.rotation || prior.scale !== piece.scale || prior.type !== piece.type) kind = 'pulse';
      // Destination-based IDs can make a moving piece look newly placed.
      // Its authored travel already provides feedback for the accepted move.
      if (!kind || (kind === 'pulse' && movingPieces.has(piece.id))) return piece;
      const duration_ms = kind === 'roll' ? 480 : kind === 'flip' ? 420 : 400;
      return {...piece, animation: {kind, key: eventKey(moveCount, piece.id), duration_ms}};
    }),
  };
}

/** Pick one quiet, synthesized cue for a committed scene change. */
export function moveSoundForScene(spec: GameSpec, before: Scene, after: Scene): MoveSound {
  const oldPieces = new Map((before.pieces || []).map(piece => [piece.id, piece]));
  const newPieces = after.pieces || [];
  const newById = new Map(newPieces.map(piece => [piece.id, piece]));
  const changedDice = newPieces.some(piece => pieceShape(spec, piece) === 'dice' &&
    (!oldPieces.has(piece.id) || oldPieces.get(piece.id)?.die_value !== piece.die_value));
  if (changedDice) return 'dice';
  const hasCards = [...(before.pieces || []), ...newPieces].some(piece => pieceShape(spec, piece) === 'card');
  const changedCard = newPieces.some(piece => {
    const prior = oldPieces.get(piece.id);
    return pieceShape(spec, piece) === 'card' && (!prior || !samePosition(prior, piece) || prior.face !== piece.face || prior.type !== piece.type);
  }) || (before.pieces || []).some(piece => pieceShape(spec, piece) === 'card' && !newById.has(piece.id));
  if (hasCards && changedCard) return 'card';
  if (newPieces.some(piece => piece.type === 'mark_hit' && oldPieces.get(piece.id)?.type !== 'mark_hit')) return 'hit';
  if (newPieces.some(piece => piece.type === 'mark_miss' && oldPieces.get(piece.id)?.type !== 'mark_miss')) return 'miss';
  if ((before.pieces || []).some(piece => !newById.has(piece.id))) return 'capture';
  if (newPieces.some(piece => !oldPieces.has(piece.id))) return 'place';
  if (newPieces.some(piece => {
    const prior = oldPieces.get(piece.id);
    return prior && (!samePosition(prior, piece) || prior.rotation !== piece.rotation);
  })) return 'move';
  return 'move';
}
