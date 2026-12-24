"""Replay validation for guided walkthroughs (see docs/declarative-games.md).

A walkthrough is a script of blurbs and moves. Before a game carrying one is
published, the script is replayed here against the game's own server code,
from a fresh match with deterministic seeds and context. Every scripted move must
be accepted by applyMove in sequence, played by the seat whose turn it is,
and every resulting state and view must satisfy the game's schemas (the
engine validates each call's result itself). The replay mirrors how the
portal will play the same script locally, so a walkthrough that validates
here steps through genuine positions only.
"""
from game_platform.game_logic import GameLogic, GameLogicError, InvalidMoveError

# Preserve the fixed opening of existing walkthroughs unless their author chooses a seed.
WALKTHROUGH_SEED = 0


def _players(count):
    return [{
        'id': f'walkthrough-player-{seat + 1}',
        'kind': 'human',
        'display_name': f'Player {seat + 1}',
        'picture_url': '',
        'max_loss': 0,
        'active': True,
    } for seat in range(count)]


def replay_walkthrough(server_code, game_schemas, walkthrough, allowed_player_counts, *,
                       all_state_public=False, observe=None):
    """Replay [walkthrough] ({"steps": [{"text", "move"}, ...]}) against
    [server_code]. Returns a list of problems, each naming its step; an empty
    list means the walkthrough replays cleanly from the initial state."""
    steps = (walkthrough or {}).get('steps') or []
    if not steps:
        return ['walkthrough has no steps']
    seed = walkthrough.get('seed', WALKTHROUGH_SEED)
    count = walkthrough.get('player_count') or min(allowed_player_counts)
    if count not in allowed_player_counts:
        return ['walkthrough player_count must be one of the supported seat counts']
    players = _players(count)
    ctx = {'players': players, 'pot': 0, 'move_count': 0}
    logic = GameLogic(server_code, game_schemas=game_schemas)
    try:
        result = logic.call('newMatch', ctx=ctx, seed=seed)
    except Exception as exc:
        return [f'walkthrough cannot start: newMatch failed: {exc}']
    state, turn = result.get('state'), result.get('turn')
    # Verified public games may omit the projection callback entirely. Older
    # public games with derived views still replay their actual projection.
    viewers = [] if all_state_public and logic.view_for_source() is None else players
    problems = _check_views(logic, state, viewers, ctx, 'walkthrough step 1', seed)
    if problems:
        return problems
    if observe is not None:
        observe('Opening position', logic, result, ctx, seed)
    move_count = 0
    for index, step in enumerate(steps):
        label = f'walkthrough step {index + 1}'
        move = step.get('move')
        if move is None:
            continue
        if not turn:
            return [f'{label}: the game is already over, so this step\'s move cannot be played']
        if move_count < 3 and not step.get('text'):
            return [f'{label}: explain each of the first three moves']
        if observe is not None and index == len(steps) - 1:
            observe('Finishing choice', logic, result, {**ctx, 'move_count': move_count}, seed)
        mover = turn[0]
        try:
            result = logic.call('applyMove', state, mover, move,
                                ctx={**ctx, 'move_count': move_count},
                                seed=(seed + move_count + 1) % (2**32) if walkthrough.get('vary_seed') else seed)
        except InvalidMoveError as exc:
            return [f'{label}: move rejected by the game rules: {exc}']
        except GameLogicError as exc:
            return [f'{label}: the game failed on this step\'s move: {exc}']
        except Exception as exc:
            return [f'{label}: the game failed on this step\'s move: {exc}']
        move_count += 1
        state, turn = result.get('state'), result.get('turn')
        problems = _check_views(logic, state, viewers, {**ctx, 'move_count': move_count}, label, seed)
        if problems:
            return problems
    if steps[-1].get('move') is None or not steps[-1].get('text'):
        return ['the last walkthrough step must explain and play the finishing move']
    if turn is not None:
        return ['the finishing walkthrough move must end the match']
    if observe is not None:
        observe('Finished match', logic, result, {**ctx, 'move_count': move_count}, seed)
    return []


def _check_views(logic, state, players, ctx, label, seed):
    """Every seat's view of a walkthrough position must compute cleanly: the
    portal renders exactly these views while stepping."""
    for player in players:
        try:
            logic.call('viewFor', state, player['id'], ctx=ctx, seed=seed)
        except Exception as exc:
            return [f'{label}: viewFor failed for {player["id"]}: {exc}']
    return []
