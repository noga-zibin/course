import type {Match, MatchKind} from '../core/types';
import {matchKind, multiplayerMatches, singlePlayerMatches} from './match-kind';

// Bulk deletion mirrors the Matches screen's per-match Delete/Leave button
// exactly: the same matches are eligible, and each one is removed through the
// same store action the card uses. There is no bulk endpoint and no wider
// permission — this module only decides which matches the card would let the
// user remove, then runs those removals one at a time.

export type BulkTarget = {match: Match; local: boolean};

export type BulkKindCounts = Record<MatchKind, number>;

export type BulkIdentities = {
  accountId?: string | null;
  profileId?: string | null;
  canonicalUserId?: string | null;
};

export type BulkDeleteOps = {
  deleteLocal: (id: string) => Promise<unknown>;
  leaveMatch: (id: string) => Promise<unknown>;
};

export type BulkDeleteResult = {
  deletedIds: string[];
  failures: {id: string; message: string}[];
};

// The identity the match cards check seats against: local (single-player)
// cards use the account id; cloud cards prefer the profile id, then the
// canonical account id, then the account id.
export function bulkIdentity(local: boolean, ids: BulkIdentities): string {
  return (local ? ids.accountId : ids.profileId || ids.canonicalUserId || ids.accountId) || 'visitor';
}

// Exactly the card's predicate: its Delete/Leave button is actionable when
// (status is over || the user holds an active seat) and the match is not
// pending. Pending covers cloud_pending / pending / conflict — the card
// hides the button for pending local matches and disables it for pending
// cloud matches, and the store actions refuse pending matches anyway.
// Offline state disables the card's button, so callers gate on the network
// separately, the same way.
export function matchBulkEligible(match: Match, local: boolean, identity: string): boolean {
  if (match.cloud_pending || match.pending || match.conflict) return false;
  if (local) return true;
  if (match.status === 'over') return true;
  const seat = match.players.find(player => player.user_id === identity);
  return Boolean(seat && seat.active !== false);
}

// The screen's matches in the composition Matches() renders: single-player
// matches (the device copy wins over the cloud copy) as local targets, then
// the multiplayer matches as cloud targets.
export function bulkTargets(myMatches: Match[], localMatches: Match[]): BulkTarget[] {
  const local = singlePlayerMatches(myMatches, localMatches).map(match => ({match, local: true}));
  const cloud = multiplayerMatches(myMatches).map(match => ({match, local: false}));
  return [...local, ...cloud];
}

export function eligibleBulkTargets(myMatches: Match[], localMatches: Match[], ids: BulkIdentities): BulkTarget[] {
  return bulkTargets(myMatches, localMatches)
    .filter(target => matchBulkEligible(target.match, target.local, bulkIdentity(target.local, ids)));
}

export function breakdownByKind(targets: BulkTarget[]): BulkKindCounts {
  const counts: BulkKindCounts = {computer: 0, pass_and_play: 0, multiplayer: 0};
  for (const target of targets) counts[matchKind(target.match)]++;
  return counts;
}

// Sequential on purpose: each store action re-reads and re-checks its match
// before mutating, and one failure must never stop or hide the rest.
export async function deleteMatchesBulk(
  targets: BulkTarget[],
  ops: BulkDeleteOps,
  onProgress?: (done: number, total: number) => void,
): Promise<BulkDeleteResult> {
  const deletedIds: string[] = [], failures: {id: string; message: string}[] = [];
  let done = 0;
  for (const target of targets) {
    try {
      if (target.local) await ops.deleteLocal(target.match.id);
      else await ops.leaveMatch(target.match.id);
      deletedIds.push(target.match.id);
    } catch (error) {
      failures.push({id: target.match.id, message: error instanceof Error ? error.message : String(error)});
    }
    done++;
    onProgress?.(done, targets.length);
  }
  return {deletedIds, failures};
}
