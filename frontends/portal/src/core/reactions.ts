// In-match reactions: quick character emotes a player sends during a match.
// The emotes are the site's puppy character in six expressions, drawn as SVG
// (see ui/ReactionEmote) in the flat style of the site's avatar art; the
// server only carries the emote id. The server keeps each reaction for a few
// seconds and the match poll delivers it; the client shows it once and drops
// it. Nothing is stored in match history.

export const ANIMAL_EMOJI = ['🐶', '🐱', '🐰', '🦊', '🐼', '🐯'];
export const REACTION_EMOTES = ['laugh', 'cheer', 'wow', 'love', 'cool', 'gg'] as const;
export type ReactionEmoteId = (typeof REACTION_EMOTES)[number];

/** Short label under each emote in the picker. */
export const REACTION_EMOTE_LABELS: Record<ReactionEmoteId, string> = {
  laugh: 'Laugh',
  cheer: 'Cheer',
  wow: 'Wow',
  love: 'Love',
  cool: 'Nice!',
  gg: 'GG',
};

/** How long the picker stays disabled after a send, so one player cannot
 * flood the match. The server enforces the same cooldown. */
export const REACTION_COOLDOWN_MS = 3000;
/** How long an incoming reaction stays on screen. */
export const REACTION_DISPLAY_MS = 4000;

export interface MatchReaction {
  id: string;
  sender_user_id: string;
  sender_name: string;
  emote: string;
  created_at: string;
}

export const isReactionEmote = (value: string): value is ReactionEmoteId =>
  (REACTION_EMOTES as readonly string[]).includes(value);

export const canSendReaction = (lastSentAt: number | null, now: number = Date.now()): boolean =>
  lastSentAt === null || now - lastSentAt >= REACTION_COOLDOWN_MS;

export const cooldownRemainingMs = (lastSentAt: number | null, now: number = Date.now()): number =>
  lastSentAt === null ? 0 : Math.max(0, REACTION_COOLDOWN_MS - (now - lastSentAt));

/** Reactions the client has not shown yet, in arrival order. */
export const unseenReactions = (
  reactions: readonly MatchReaction[],
  seenIds: ReadonlySet<string>,
): MatchReaction[] => reactions.filter(reaction => !seenIds.has(reaction.id));

export const reactionSenderLabel = (reaction: MatchReaction, ownUserId: string | null): string =>
  reaction.sender_user_id === ownUserId ? 'You' : reaction.sender_name;
