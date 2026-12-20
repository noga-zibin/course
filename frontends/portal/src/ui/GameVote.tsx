// 👍 / 👎 for a game: the card at the end of a finished match, and the rating line with
// "You rated this 👍 · Change" on the game's details page.
import React, {useEffect, useRef, useState} from 'react';
import {Pressable, StyleSheet, View} from 'react-native';
import {getItem, setItem} from '../platform/storage';
import {copyText} from '../platform/i18n';
import {GAME_VOTE_COMMENT_MAX, type GameVote, type GameVoteValue, type VoteMatch, ratingLabel, shouldAskForVote, voteComment} from '../core/game-vote';
import {createRatingsBatcher, type CardRating, type RatingsBatcher} from '../core/game-card-ratings';
import {Button, Copy, Field, Row, colors} from './components';
import {useApp} from './context';

// One batcher per server, shared by every game card on screen.
const batchers = new Map<string, RatingsBatcher>();
function ratingsBatcher(baseUrl: string, request: (method: string, path: string) => Promise<any>): RatingsBatcher {
  const fetch = async (ids: string[]) =>
    ((await request('GET', `/games/ratings?ids=${ids.map(encodeURIComponent).join(',')}`)) as {ratings: Record<string, CardRating>}).ratings;
  let batcher = batchers.get(baseUrl);
  if (!batcher) batchers.set(baseUrl, batcher = createRatingsBatcher(fetch));
  else batcher.setFetch(fetch);
  return batcher;
}

/** Tells the game cards about a rating the server just sent (after a vote or a load). */
function shareRating(baseUrl: string, vote: GameVote) {
  const batcher = batchers.get(baseUrl);
  if (batcher) batcher.set(vote.game_id, vote.ratings != null && vote.percent_up != null
    ? {ratings: vote.ratings, percent_up: vote.percent_up} : null);
}

function useGameVote(gameId: string | undefined) {
  const {p} = useApp();
  const [vote, setVote] = useState<GameVote | null>(null);
  const scope = JSON.stringify([p.baseUrl, p.account?.id, gameId]);
  useEffect(() => {
    setVote(null);
    if (!gameId || !p.network) return;
    let current = true;
    p.actions.request('GET', `/games/${encodeURIComponent(gameId)}/vote`)
      .then((answer: GameVote) => { if (current) { setVote(answer); shareRating(p.baseUrl, answer); } })
      .catch(() => {});  // The rating is a nicety: stay quiet when it can't load.
    return () => { current = false; };
  }, [scope, p.network]);
  const send = async (value: GameVoteValue, extra: {match_id?: string; comment?: string} = {}) => {
    const answer: GameVote = await p.actions.request('PUT', `/games/${encodeURIComponent(gameId!)}/vote`, {vote: value, ...extra});
    setVote(answer);
    shareRating(p.baseUrl, answer);
    return answer;
  };
  return {vote, send};
}

function Thumb({value, selected, disabled, onPress, testID}: {value: GameVoteValue; selected?: boolean; disabled?: boolean; onPress: () => void; testID: string}) {
  return <Pressable testID={testID} accessibilityRole="button" disabled={disabled}
    accessibilityLabel={value === 'up' ? copyText('Thumbs up') : copyText('Thumbs down')}
    accessibilityState={{selected: Boolean(selected), disabled: Boolean(disabled)}}
    onPress={onPress} hitSlop={6}
    style={({pressed}) => [styles.thumb, selected && styles.thumbSelected, (pressed || disabled) && {opacity: 0.6}]}>
    <Copy style={styles.thumbText}>{value === 'up' ? '👍' : '👎'}</Copy>
  </Pressable>;
}

/** The optional "What could be better?" box after a 👎. */
function CommentBox({initial, onSend, onSkip, onRemove, busy}: {
  initial?: string;
  onSend: (text: string) => void;
  onSkip: () => void;
  onRemove?: () => void;
  busy: boolean;
}) {
  const [text, setText] = useState(initial || '');
  return <View style={{gap: 8}}>
    <Field testID="game-vote-comment" label={copyText('What could be better?')} multiline maxLength={GAME_VOTE_COMMENT_MAX}
      value={text} onChangeText={setText} hint={copyText('Optional · {count}/{max}', {count: text.length, max: GAME_VOTE_COMMENT_MAX})}/>
    <Row>
      <Button compact disabled={busy || !voteComment(text)} onPress={() => onSend(voteComment(text))}>{copyText('Send')}</Button>
      <Button compact secondary disabled={busy} onPress={onSkip}>{copyText('Skip')}</Button>
      {initial && onRemove && <Button compact secondary disabled={busy} onPress={onRemove}>{copyText('Remove comment')}</Button>}
    </Row>
  </View>;
}

/** Under the end-of-match bar: "Did you enjoy <game>? 👍 👎", skippable. */
export function GameVoteCard({match, gameTitle}: {match: VoteMatch & {game_id: string}; gameTitle: string}) {
  const {p, run} = useApp();
  const {vote, send} = useGameVote(match.game_id);
  const [stage, setStage] = useState<'ask' | 'comment' | 'thanks' | 'closed'>('ask');
  const [busy, setBusy] = useState(false);
  const asked = useRef(false);
  const dismissKey = JSON.stringify(['buildplay.vote.dismissed', p.baseUrl, p.account?.canonical_user_id || p.account?.id, match.game_id]);
  const [promptKey, setPromptKey] = useState('');
  useEffect(() => {
    let current = true;
    getItem(dismissKey).then(value => { if (current && !value) setPromptKey(dismissKey); }).catch(() => {});
    return () => { current = false; };
  }, [dismissKey]);
  const dismiss = () => {
    setStage('closed');
    void setItem(dismissKey, '1').catch(() => {});
  };
  const ids = [p.account?.id, p.account?.canonical_user_id, p.profile?.id];
  useEffect(() => { setStage('ask'); asked.current = false; }, [match.id, p.account?.id]);
  useEffect(() => {
    if (stage !== 'thanks') return;
    const timer = setTimeout(() => setStage('closed'), 2500);
    return () => clearTimeout(timer);
  }, [stage]);
  if (promptKey !== dismissKey || stage === 'closed') return null;
  if (stage === 'ask' && !asked.current && !shouldAskForVote(match, ids, vote)) return null;
  asked.current = true;  // Keep the card while it's being answered, even after the vote saves.
  const act = (work: () => Promise<void>) => run(async () => { setBusy(true); try { await work(); } finally { setBusy(false); } });
  return <View testID="game-vote-card" accessibilityLiveRegion="polite" style={styles.card}>
    {stage === 'ask' && <Row style={{alignItems: 'center', flexWrap: 'wrap'}}>
      <Copy style={{fontWeight: '700', flexShrink: 1}}>{copyText('Did you enjoy {game}?', {game: gameTitle})}</Copy>
      <Row style={{gap: 8, flexWrap: 'nowrap'}}>
        <Thumb testID="game-vote-up" value="up" disabled={busy || !p.network} onPress={() => act(async () => { await send('up', {match_id: match.id}); setStage('thanks'); })}/>
        <Thumb testID="game-vote-down" value="down" disabled={busy || !p.network} onPress={() => act(async () => { await send('down', {match_id: match.id}); setStage('comment'); })}/>
      </Row>
      <View style={{flex: 1}}/>
      <Button compact secondary testID="game-vote-skip" onPress={dismiss}>{copyText('Not now')}</Button>
    </Row>}
    {stage === 'comment' && <CommentBox busy={busy} onSkip={() => setStage('thanks')}
      onSend={text => act(async () => { await send('down', {comment: text}); setStage('thanks'); })}/>}
    {stage === 'thanks' && <Copy muted>{copyText('Thanks for rating {game}!', {game: gameTitle})}</Copy>}
  </View>;
}

/** On the game's details page: the rating (from 5 votes) and your vote, which you can change. */
export function GameRating({gameId}: {gameId: string}) {
  const {p, run} = useApp();
  const {vote, send} = useGameVote(gameId);
  const [changing, setChanging] = useState(false);
  const [commenting, setCommenting] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setChanging(false); setCommenting(false); }, [gameId, p.account?.id]);
  if (!vote) return null;
  const label = ratingLabel(vote, copyText);
  const act = (work: () => Promise<void>) => run(async () => { setBusy(true); try { await work(); } finally { setBusy(false); } });
  const choose = (value: GameVoteValue) => act(async () => {
    await send(value);
    setChanging(false);
    setCommenting(value === 'down');
  });
  if (!label && !vote.my_vote) return null;
  return <View testID="game-rating" style={{gap: 8}}>
    {label && <Copy small testID="game-rating-label" style={{color: colors.blue}}>{label}</Copy>}
    {vote.my_vote && !changing && !commenting && <Row style={{alignItems: 'center'}}>
      <Copy small muted>{vote.my_vote === 'up' ? copyText('You rated this 👍') : copyText('You rated this 👎')}</Copy>
      <Pressable testID="game-vote-change" accessibilityRole="button" disabled={!p.network} onPress={() => setChanging(true)} hitSlop={8}>
        <Copy small style={{color: colors.accent, fontWeight: '700'}}>{copyText('Change')}</Copy>
      </Pressable>
    </Row>}
    {changing && <Row style={{alignItems: 'center'}}>
      <Copy small muted>{copyText('Your rating:')}</Copy>
      <Thumb testID="game-vote-up" value="up" selected={vote.my_vote === 'up'} disabled={busy} onPress={() => choose('up')}/>
      <Thumb testID="game-vote-down" value="down" selected={vote.my_vote === 'down'} disabled={busy} onPress={() => choose('down')}/>
      <Button compact secondary disabled={busy} onPress={() => setChanging(false)}>{copyText('Cancel')}</Button>
    </Row>}
    {commenting && <CommentBox busy={busy} initial={vote.my_comment} onSkip={() => setCommenting(false)}
      onSend={text => act(async () => { await send('down', {comment: text}); setCommenting(false); })}
      onRemove={() => act(async () => { await send('down', {comment: ''}); setCommenting(false); })}/>}
  </View>;
}

/** On a game card: "92% 👍 · 25 ratings" once the game has 5 votes. Before that (and for
 * games that can't be rated) the line stays as an empty placeholder of the same height,
 * so the Play buttons of a row of cards line up. */
export function GameCardRating({gameId, ratable = true}: {gameId: string; ratable?: boolean}) {
  const {p} = useApp();
  const batcher = ratingsBatcher(p.baseUrl, p.actions.request);
  const [rating, setRating] = useState(() => batcher.get(gameId));
  useEffect(() => {
    setRating(batcher.get(gameId));
    if (!ratable) return;
    const unsubscribe = batcher.subscribe(() => setRating(batcher.get(gameId)));
    if (p.network) batcher.request(gameId);
    return unsubscribe;
  }, [batcher, gameId, ratable, p.network]);
  const label = ratable ? ratingLabel(rating ?? null, copyText) : null;
  if (label) return <Copy small numberOfLines={1} testID="game-card-rating" style={{color: colors.blue}}>{label}</Copy>;
  return <View testID="game-card-rating-empty" accessibilityElementsHidden importantForAccessibility="no-hide-descendants" aria-hidden>
    <Copy small>{'\u00a0'}</Copy>
  </View>;
}

const styles = StyleSheet.create({
  card: {paddingHorizontal: 14, paddingVertical: 8, gap: 8, backgroundColor: colors.surface, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border},
  thumb: {minWidth: 44, minHeight: 40, paddingHorizontal: 10, alignItems: 'center', justifyContent: 'center', borderRadius: 20, borderWidth: 1, borderColor: colors.border},
  thumbSelected: {borderColor: colors.accent, borderWidth: 2},
  thumbText: {fontSize: 20, lineHeight: 26},
});
