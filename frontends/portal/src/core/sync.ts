import { ApiError, GameplayBusyError, PortalApi } from './api';
import { AccountRepository, equal } from './repository';
import { isAccountUser } from './player-label';
import type { Account, AccountData, Conflict, Match } from './types';
import {syncSinglePlayerMatches} from './single-player-sync';
import {syncMatchCreations} from './match-creation-sync';
import {legacyClubSave} from './match-cache';

export interface SyncOptions {
  paginated: boolean;
  guard(): void;
  freshRequestId?: string;
  matchId?: string;
  onSending?(id: string): void;
  onCreating?(id: string): void;
  onCreated?(): void;
  onConfirmed?(before: Match, after: Match): void;
}

/** The persisted request key survives process death and a lost response.
 * Serialize move sync across tabs without locking navigation and history reads. */
export async function syncAccount(api: PortalApi, repository: AccountRepository, account: Account, options: SyncOptions): Promise<AccountData> {
  // A just-queued turn belongs to an existing online match. The move lock
  // re-reads its durable queue before sending. General recovery still syncs
  // unsent lobbies and single-player games before replaying older moves.
  if (!options.matchId || !options.freshRequestId) {
    await syncMatchCreations(api, repository, account, {...options,onSending: options.onCreating});
    await syncSinglePlayerMatches(api, repository, account, options);
  }
  return repository.lockMatchSync(account.id, 'move', async () => {
    let data = await repository.read(account.id);
    for (const id of options.matchId ? [options.matchId] : Object.keys(data.queues)) {
      if (legacyClubSave(data, id, account)) continue;
      const path = `/matches/${encodeURIComponent(id)}`;
      while (!data.conflicts[id] && data.queues[id]?.length) {
        options.guard();
        const entry = data.queues[id][0];
        const before = {...data.responses[`/matches/${id}`], state: entry.baseState, turn_of_player_indices: entry.baseTurn, move_count: entry.body.expected_move_count} as Match;
        let updated: Match | undefined, acceptedView: Match | undefined, conflict: Conflict | undefined;
        let superseded = false;
        try {
          if (entry.requestId !== options.freshRequestId) {
            updated = await api.request<Match>('GET', path, undefined, account);
            options.guard();
            if (updated.community_match && updated.move_count > entry.body.expected_move_count) {
              superseded = true;
            } else if (updated.move_count > entry.body.expected_move_count) {
              const history = await api.request('GET', options.paginated ? `/v2${path}/history?start=${entry.body.expected_move_count}&limit=1` : `${path}/moves`, undefined, account);
              options.guard();
              const previous = options.paginated ? history.items?.[0] : history[entry.body.expected_move_count];
              if (isAccountUser(account, previous?.made_by_user_id) && equal(previous.move, entry.body.move)) {
                acceptedView = {...updated, state: previous.new_state, turn_of_player_indices: previous.next_turn_player_indices, status: previous.next_turn_player_indices === null ? 'over' : 'ongoing', move_count: entry.body.expected_move_count + 1};
              } else {
                conflict = {remote: updated, message: 'Another move changed this match. Your pending action is preserved for review.'};
              }
            } else if (updated.move_count !== entry.body.expected_move_count || updated.status !== 'ongoing' || !equal(updated.state, entry.baseState) || !equal(updated.turn_of_player_indices, entry.baseTurn)) {
              conflict = {remote: updated, message: 'The server state or turn changed. Review your pending action before continuing.'};
            }
          }
          options.freshRequestId = undefined;
          if (!conflict && !acceptedView && !superseded) {
            options.onSending?.(id);
            updated = await api.request<Match>('POST', `${path}/moves`, entry.body, account, entry.requestId);
          }
        } catch (error) {
          options.guard();
          // A stale expected count may mean a previously accepted request.
          // Reconcile history before deciding whether to retry it.
          if (!(error instanceof ApiError) || error instanceof GameplayBusyError || error.status === 409 || error.status >= 500) throw error;
          conflict = {message: error.message};
        }
        options.guard();
        const committed = await repository.mutate(account.id, current => {
          options.guard();
          // Navigation or another tab can update storage while the request runs.
          if (current.queues[id]?.[0]?.requestId !== entry.requestId || current.conflicts[id]) return {data: current, confirmed: false};
          if (conflict) {
            current.conflicts[id] = conflict;
            return {data: current, confirmed: false};
          }
          current.queues[id].shift();
          if (!current.queues[id].length) delete current.queues[id];
          current.responses[`/matches/${id}`] = updated!;
          return {data: current, confirmed: true};
        });
        options.guard();
        data = committed.data;
        if (committed.confirmed && !updated?.community_match) options.onConfirmed?.(before, acceptedView || updated!);
      }
    }
    return data;
  });
}
