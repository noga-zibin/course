import React, {useEffect, useState} from 'react';
import {Image, StyleSheet, View} from 'react-native';
import {Button, Card, colors, Copy, Notice, Row, Title} from './components';
import {useApp, text} from './context';
import {copyText} from '../platform/i18n';
import type {RecordData} from '../core/feature-bundle';
import {canBuyFreeze, canRevive} from '../core/daily';
import {claimableTiers, nextGoal, tierProgressPercent} from '../core/pass';
import {finishedRecordMatches, recentForm, type FormResult} from '../core/record';
import {matchGameName} from './match-game';
import {MatchOutcome} from './MatchOutcome';
import {formatActivityTimestamp} from './activity-timestamp';
import type {Match} from '../core/types';

// The caller's record: accrued stats, the streak with its Duolingo-style
// safety nets, the pass track, and finished matches. Data comes from
// GET /me/record; the finished list reuses the loaded matches, and opening
// a row shows the finished board with its replay.
//
// The streak here is the one the home badge shows: it counts any day the
// player plays, win or lose, and a freeze covers a missed day while a revive
// buys back a lost streak. The competitive streak from the record stays in
// the API for history; the page headlines the streak the player keeps alive.
export function Record() {
  const {p, run, openAccount, openMatch} = useApp();
  const [data, setData] = useState<RecordData | null>(null);
  const [error, setError] = useState('');
  const [rematching, setRematching] = useState('');
  const [claiming, setClaiming] = useState('');
  const [version, setVersion] = useState(0);
  const accountId = p.account?.id;

  useEffect(() => {
    setData(null);
    setError('');
    if (!accountId) return;
    let current = true;
    (async () => {
      try {
        const result: RecordData = await p.actions.request('GET', '/me/record');
        if (current) setData(result);
      } catch (failure) {
        if (current) setError(failure instanceof Error ? failure.message : String(failure));
      }
    })();
    return () => {
      current = false;
    };
  }, [p.baseUrl, accountId, version]);

  const refresh = () => setVersion(count => count + 1);
  const identity = p.profile?.id || p.account?.canonical_user_id || p.account?.id || 'visitor';
  const finished = finishedRecordMatches(p.myMatches);
  const form = recentForm(p.myMatches, identity);
  const rematch = (match: Match) => run(async () => {
    if (rematching) return;
    setRematching(match.id);
    try {
      const next = await p.actions.requestRematch(match);
      await openMatch(next.id, next);
    } finally {
      setRematching('');
    }
  });

  const claim = (tierId: string) => run(async () => {
    if (claiming) return;
    setClaiming(tierId);
    try {
      // The claim answers the updated record, so the pass refreshes in one
      // round trip instead of a second fetch.
      const result: RecordData = await p.actions.request('POST', '/me/pass/claim', {tier_id: tierId});
      setData(result);
    } finally {
      setClaiming('');
    }
  });

  const buyStreak = (what: 'freeze' | 'revive') => run(async () => {
    await p.actions.request('POST', `/users/me/daily/${what}`, {});
    refresh();
  });

  const renderFormMark = (result: FormResult, index: number) => {
    const color = result === 'win' ? colors.accent : result === 'loss' ? colors.error : result === 'draw' ? colors.purple : colors.muted;
    const letter = result === 'win' ? 'W' : result === 'loss' ? 'L' : result === 'draw' ? 'D' : '–';
    const label = result === 'win' ? copyText('Win') : result === 'loss' ? copyText('Loss') : result === 'draw' ? copyText('Draw') : copyText('No result');
    return <View key={index} accessibilityLabel={label} style={[s.formMark, {borderColor: color}]}>
      <Copy style={{color, fontWeight: '800'}}>{letter}</Copy>
    </View>;
  };

  const renderFinished = (match: Match) => {
    const name = matchGameName(match, p) || match.game_id;
    const opponents = match.players.filter(player => player.user_id !== identity).map(player =>
      player.name || p.profiles[player.user_id || '']?.display_name || copyText('Player {v0}', {v0: player.player_index + 1}));
    const title = opponents.length ? copyText('{v0} against {v1}', {v0: name, v1: opponents.join(', ')}) : name;
    const date = formatActivityTimestamp(match.updated_at || match.created_at, p.locale);
    const rematchLabel = match.rematch_match_id ? copyText('Open rematch')
      : match.bet_per_player ? copyText('Rematch · {v0} tokens', {v0: match.bet_per_player}) : copyText('Play again');
    return <Card key={match.id} testID={`record-match-${match.id}`} style={s.entry}>
      <View style={{gap: 2}}>
        <Copy style={{fontWeight: '700'}}>{title}</Copy>
        <Copy small muted>{date} · {copyText('{count} moves', {count: match.move_count})}</Copy>
        <MatchOutcome match={match} />
      </View>
      <Row>
        <Button secondary compact onPress={() => run(() => openMatch(match.id))}>{text(p, 'ui.action.open', 'Open match')}</Button>
        <Button compact disabled={rematching === match.id || !p.network} busy={rematching === match.id} onPress={() => rematch(match)}>{rematchLabel}</Button>
      </Row>
    </Card>;
  };

  let picture = '';
  try {
    picture = data?.picture_url ? new URL(data.picture_url, p.baseUrl).href : '';
  } catch {
    picture = '';
  }

  const daily = data?.daily;
  const pass = data?.pass;
  const claimable = pass ? claimableTiers(pass) : [];
  const goal = pass ? nextGoal(pass) : null;

  const renderStat = (value: string, label: string) => <View key={label} style={s.tile}>
    <Copy style={{fontWeight: '800', fontSize: 20}}>{value}</Copy>
    <Copy small muted>{label}</Copy>
  </View>;

  return <View style={s.page}>
    <Title>{copyText('My record')}</Title>
    {!p.account
      ? <Card style={s.note}>
          <Copy muted>{copyText('Log in to see your record.')}</Copy>
          <Button secondary onPress={openAccount}>{copyText('Log in')}</Button>
        </Card>
      : error
        ? <Card style={s.note}>
            <Notice error>{error}</Notice>
            <Button compact secondary onPress={refresh}>{copyText('Try again')}</Button>
          </Card>
        : !data
          ? <Copy muted>{copyText('Loading…')}</Copy>
          : <>
            <Card style={s.entry}>
              <Row>
                {picture ? <Image source={{uri: picture}} accessibilityLabel={data.display_name} style={s.picture} /> : <View style={s.picture} />}
                <View style={{flex: 1, gap: 2}}>
                  <Copy style={{fontWeight: '700'}}>{data.display_name}</Copy>
                  <Copy small muted>{copyText('{tokens} tokens earned', {tokens: data.tokens_earned})}</Copy>
                </View>
              </Row>
              <View style={s.tiles}>
                {renderStat(String(data.wins), copyText('Wins'))}
                {renderStat(String(data.losses), copyText('Losses'))}
                {renderStat(String(data.draws), copyText('Draws'))}
                {renderStat(data.win_rate === null ? '–' : `${Math.round(data.win_rate * 100)}%`, copyText('Win rate'))}
                {renderStat(String(data.matches_played), copyText('Matches'))}
              </View>
            </Card>
            {daily && <Card testID="record-streak" style={s.entry}>
              <Row style={{justifyContent: 'space-between'}}>
                <Copy style={{fontWeight: '800', fontSize: 22}}>{`🔥 ${copyText('{count}-day streak', {count: daily.streak})}`}</Copy>
                <Copy small muted>{copyText('Best: {count} days', {count: daily.best_streak})}</Copy>
              </Row>
              <Copy small>{daily.counted_today
                ? copyText('Today counts toward your streak. Nice — you showed up.')
                : copyText('Finish one mission today to keep your streak.')}</Copy>
              {daily.lost_streak > 0 && <View testID="record-revive" style={s.lost}>
                <Copy style={{fontWeight: '700'}}>{copyText('You lost your {count}-day streak.', {count: daily.lost_streak})}</Copy>
                <Row><Button compact disabled={!canRevive(daily) || !p.network} onPress={() => buyStreak('revive')}>
                  {copyText('Revive it · {price} tokens', {price: daily.revive_price})}</Button></Row>
                {daily.revive_until && <Copy small muted>{copyText('You have until {date} to bring it back.', {date: daily.revive_until})}</Copy>}
              </View>}
              <Row style={{alignItems: 'center', justifyContent: 'space-between'}}>
                <Copy small>{`🧊 ${copyText('Streak freezes: {count} of {max}', {count: daily.freezes, max: daily.max_freezes})}  ·  ${daily.token_balance} ✦`}</Copy>
                <Button compact secondary testID="record-buy-freeze" disabled={!canBuyFreeze(daily) || !p.network} onPress={() => buyStreak('freeze')}>
                  {copyText('Buy a freeze · {price} tokens', {price: daily.freeze_price})}</Button>
              </Row>
              <Copy small muted>{copyText('You earn a free freeze every 7 days of streak. Days change at midnight UTC.')}</Copy>
            </Card>}
            {pass && <Card testID="record-pass" style={s.entry}>
              <Row style={{justifyContent: 'space-between'}}>
                <Title small>{`🎖️ ${copyText('Pass')}`}</Title>
                <Copy small muted>{copyText('{claimed} of {total} claimed', {claimed: pass.claimed, total: pass.total})}</Copy>
              </Row>
              <Copy small muted>{copyText('Lifetime goals — they never expire. Finish one, claim its reward.')}</Copy>
              {goal && <Copy small>{copyText('Next up: {goal}', {goal: goal.name})}</Copy>}
              {claimable.length > 0 && <Copy small style={{fontWeight: '700', color: colors.accent}}>
                {claimable.length === 1 ? copyText('You have 1 reward to claim!') : copyText('You have {count} rewards to claim!', {count: claimable.length})}</Copy>}
              {pass.tiers.map(tier => <View key={tier.id} testID={`pass-tier-${tier.id}`} style={[s.tier, tier.claimed && s.tierClaimed]}>
                <Row style={{justifyContent: 'space-between'}}>
                  <Copy style={{flexShrink: 1, fontWeight: tier.done && !tier.claimed ? '800' : '400'}}>
                    {`${tier.claimed ? '✅ ' : tier.done ? '🎉 ' : ''}${tier.name}`}
                  </Copy>
                  <Copy small muted>{`${tier.progress}/${tier.target}`}</Copy>
                </Row>
                <View style={s.track}><View style={[s.fill, {width: `${tierProgressPercent(tier)}%`}]}/></View>
                <Row style={{justifyContent: 'space-between'}}>
                  <Copy small muted>{`🎁 ${tier.reward_name}`}</Copy>
                  {tier.claimed
                    ? <Copy small muted>{copyText('Claimed')}</Copy>
                    : tier.done
                      ? <Button compact disabled={claiming === tier.id || !p.network} busy={claiming === tier.id} onPress={() => claim(tier.id)}>
                          {copyText('Claim')}</Button>
                      : <Copy small muted>{copyText('Locked')}</Copy>}
                </Row>
              </View>)}
              <Copy small muted>{copyText('Rewards are tokens at first, then frames and avatars from the store. Already own a reward? You get its token price instead.')}</Copy>
            </Card>}
            <Card style={s.entry}>
              <Title small>{copyText('By game')}</Title>
              {data.played_games.length === 0
                ? <Copy small muted>{copyText('No games played yet.')}</Copy>
                : data.played_games.map(entry => {
                    const game = p.games.find(item => item.id === entry.game_id);
                    const winShare = entry.matches ? Math.round(100 * entry.wins / entry.matches) : 0;
                    return <View key={entry.game_id} style={{gap: 4}}>
                      <Row style={{justifyContent: 'space-between'}}>
                        <Copy style={{fontWeight: '700'}}>{game?.name || entry.game_id}</Copy>
                        <Copy small muted>{copyText('{wins}W · {losses}L · {draws}D · {matches} played', {wins: entry.wins, losses: entry.losses, draws: entry.draws, matches: entry.matches})}</Copy>
                      </Row>
                      <View style={s.track}><View style={[s.fill, {width: `${winShare}%`}]}/></View>
                    </View>;
                  })}
            </Card>
            <Card style={s.entry}>
              <Title small>{copyText('Recent form')}</Title>
              {form.length === 0
                ? <Copy small muted>{copyText('No finished matches yet.')}</Copy>
                : <Row>{form.map(renderFormMark)}</Row>}
            </Card>
            <Title small>{copyText('Finished matches')}</Title>
            {finished.length === 0
              ? <Copy muted>{copyText('No finished multiplayer matches yet. Play a match to start your record.')}</Copy>
              : finished.map(renderFinished)}
            {p.cursors.myMatches && <Button secondary onPress={() => run(() => p.actions.loadMore('myMatches'))}>{copyText('Load more matches')}</Button>}
          </>}
    {p.account && data && <Card style={s.note}>
      <Copy small muted>{copyText('Only multiplayer matches count toward your record. Single-player practice never does.')}</Copy>
    </Card>}
  </View>;
}

const s = StyleSheet.create({
  page: {padding: 16, gap: 14, width: '100%', maxWidth: 960, alignSelf: 'center'},
  entry: {gap: 8},
  note: {gap: 8},
  picture: {width: 44, height: 44, borderRadius: 22, backgroundColor: colors.border},
  formMark: {width: 28, height: 28, borderRadius: 14, borderWidth: 2, alignItems: 'center', justifyContent: 'center'},
  tiles: {flexDirection: 'row', flexWrap: 'wrap', gap: 8},
  tile: {flexGrow: 1, minWidth: 64, alignItems: 'center', paddingVertical: 8, paddingHorizontal: 4, backgroundColor: colors.raised, borderRadius: 10},
  lost: {gap: 8, padding: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.pink},
  track: {height: 8, borderRadius: 4, backgroundColor: colors.raised, overflow: 'hidden'},
  fill: {height: 8, backgroundColor: colors.accent},
  tier: {gap: 6, padding: 10, borderRadius: 12, borderWidth: 1, borderColor: colors.border},
  tierClaimed: {opacity: 0.65},
});
