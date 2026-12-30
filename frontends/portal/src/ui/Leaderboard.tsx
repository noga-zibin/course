import {GameServices} from './GameServices';
import {Progressive} from './PagedScrollView';
import {PlayerIdentity} from './PlayerIdentity';
import React, {useEffect, useState} from 'react';
import {StyleSheet, View} from 'react-native';
import {Button, Card, Choices, Copy, Notice, Row, colors} from './components';
import {useApp} from './context';
import {copyText, playerText, leaderboardRecordLabel, tokensEarnedLabel} from '../platform/i18n';
import type {LeaderboardData, LeaderboardEntry} from '../core/feature-bundle';
import type {WeeklyBoard} from '../core/daily';

type Scope = 'weekly' | 'global' | 'friends';

function WeeklyStandings({board}: {board: WeeklyBoard}) {
  return <Card testID="weekly-standings" style={s.note}>
    {board.you && <Copy style={{color: colors.blue}}>{copyText('Your points this week: {count}', {count: board.you.points})}</Copy>}
    {board.everyone.length === 0 && <Copy muted>{copyText('No points yet this week.')}</Copy>}
    {board.everyone.slice(0, 20).map(row => <Row key={row.rank} testID={`weekly-rank-${row.rank}`}
      style={row.you ? [s.weeklyRow, s.mine] : s.weeklyRow}>
      <Copy style={s.rank}>{row.rank <= 3 && row.points > 0 ? ['🥇', '🥈', '🥉'][row.rank - 1] : `#${row.rank}`}</Copy>
      <PlayerIdentity profile={row} label={playerText(row.display_name)} singleLine size={32} style={{flex:1}} nameStyle={{fontWeight:row.you?'800':'400'}}/>
      <Copy style={{fontWeight: '800'}}>{String(row.points)}</Copy>
    </Row>)}
  </Card>;
}

function Standings({scope}: {scope: Scope}) {
  const {p, openAccount} = useApp();
  const [data, setData] = useState<LeaderboardData | WeeklyBoard | null>(null);
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);

  const needsSignIn = scope === 'friends' && !p.account;

  useEffect(() => {
    let current = true;
    setData(null);
    setError('');
    if (needsSignIn) return;
    (async () => {
      try {
        const path = scope === 'weekly' ? '/leaderboards/weekly?include_friends=false' : `/leaderboard?scope=${scope}`;
        const result = await p.actions.request('GET', path);
        if (current) setData(result);
      } catch (failure) {
        if (current) setError(failure instanceof Error ? failure.message : String(failure));
      }
    })();
    return () => {
      current = false;
    };
  }, [scope, p.baseUrl, p.account?.id, needsSignIn, version]);

  const renderEntry = (entry: LeaderboardEntry, index: number) => {
    return <Card key={entry.user_id} testID={`leaderboard-entry-${entry.user_id}`} style={s.entry}>
      <Row>
        <Copy style={s.rank}>{index + 1}</Copy>
        <PlayerIdentity profile={entry} label={entry.display_name} style={{flex:1, minWidth:130}}>
          <Copy small muted>{leaderboardRecordLabel(entry.wins, entry.losses, entry.draws)}</Copy>
        </PlayerIdentity>
        <Copy small muted>{tokensEarnedLabel(entry.tokens_earned)}</Copy>
      </Row>
    </Card>;
  };

  if (needsSignIn) return <Card style={s.note}>
    <Copy muted>{copyText('Sign in to see the friends leaderboard.')}</Copy>
    <Button secondary onPress={openAccount}>{copyText('Log in')}</Button>
  </Card>;
  if (error) return <Card style={s.note}>
    {p.error !== error && <Notice error>{error}</Notice>}
    <Button compact secondary onPress={() => setVersion(current => current + 1)}>{copyText('Try again')}</Button>
  </Card>;
  if (!data) return <Copy muted>{copyText('Loading…')}</Copy>;
  if ('everyone' in data) return <WeeklyStandings board={data}/>;
  if (data.entries.length === 0) return <Copy muted>{copyText(scope === 'friends'
    ? 'No friends appear in the global top 20 yet.' : 'No players yet. Finish a multiplayer match to qualify.')}</Copy>;
  return <Progressive items={data.entries.slice(0, 20)} render={renderEntry}/>;
}

export function Leaderboard() {
  const {p} = useApp();
  const [scope, setScope] = useState<Scope>('weekly');
  const [showDetails, setShowDetails] = useState(false);
  // A tab or account change must discard the old rows in the same render.
  // Clearing them in an effect can label global players as friends for a frame.
  const boardKey = JSON.stringify([scope, p.baseUrl, p.account?.id, p.accountGeneration]);

  return <View style={s.page}>
    <Choices
      label={copyText('Leaderboard')}
      hideLabel
      value={scope}
      options={[
        {value: 'weekly' as const, label: copyText('Weekly')},
        {value: 'global' as const, label: copyText('Global')},
        {value: 'friends' as const, label: copyText('Friends')},
      ]}
      onChange={setScope}
    />
    {scope === 'weekly' ? <Copy small muted>{copyText('One point per daily mission. Ties go to whoever finishes earlier in the day. Resets Monday (UTC).')}</Copy> : <>
      {scope === 'global' && <GameServices view="leaderboard"/>}
      <Copy small muted>{copyText('Most wins rank first. Fewer losses break a tie.')}</Copy>
      <Button compact secondary expanded={showDetails} onPress={() => setShowDetails(value => !value)}>
        {copyText('How the leaderboard works')}
      </Button>
      {showDetails && <Card style={s.note}>
        <Copy>{copyText('Wins, losses and draws count across all games when a multiplayer match finishes normally with at least two different human accounts.')}</Copy>
        <Copy>{copyText('Tokens earned are rewards credited for wins, daily challenges (including the streak challenge) and pass tiers. They do not affect rank.')}</Copy>
        <Copy>{copyText('Global shows up to 20 players. Friends filters that list to you, your friends, past opponents and players connected by an invitation.')}</Copy>
      </Card>}
    </>}
    <Standings key={boardKey} scope={scope}/>
  </View>;
}

const s = StyleSheet.create({
  page: {gap: 14},
  note: {gap: 12},
  entry: {padding: 14},
  weeklyRow: {flexWrap: 'nowrap', alignItems: 'center', paddingVertical: 6, paddingHorizontal: 8, borderRadius: 8},
  mine: {backgroundColor: colors.raised},
  rank: {fontWeight: '800', minWidth: 28},
});
