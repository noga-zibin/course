import {GameServices} from './GameServices';
import {Progressive} from './PagedScrollView';
import {PlayerIdentity} from './PlayerIdentity';
import React, {useEffect, useState} from 'react';
import {StyleSheet, View} from 'react-native';
import {Button, Card, Choices, Copy, Notice, Row} from './components';
import {useApp} from './context';
import {copyText, leaderboardRecordLabel, tokenCountLabel} from '../platform/i18n';
import type {LeaderboardData, LeaderboardEntry, LeaderboardFilters} from '../core/feature-bundle';

function Standings({period, scope, metric}: LeaderboardFilters) {
  const {p, openAccount} = useApp();
  const [data, setData] = useState<LeaderboardData | null>(null);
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
        const path = `/leaderboard?scope=${scope}&period=${period}&metric=${metric}`;
        const result = await p.actions.request('GET', path);
        if (current) setData(result);
      } catch (failure) {
        if (current) setError(failure instanceof Error ? failure.message : String(failure));
      }
    })();
    return () => {
      current = false;
    };
  }, [period, scope, metric, p.baseUrl, p.account?.id, needsSignIn, version]);

  const renderEntry = (entry: LeaderboardEntry, index: number) => {
    return <Card key={entry.user_id} testID={`leaderboard-entry-${entry.user_id}`} style={s.entry}>
      <Row>
        <Copy style={s.rank}>{index + 1}</Copy>
        <PlayerIdentity profile={entry} label={entry.display_name} style={{flex: 1}}>
          {metric === 'wins' && <Copy small muted>{leaderboardRecordLabel(entry.wins, entry.draws, entry.losses)}</Copy>}
        </PlayerIdentity>
        {metric === 'tokens' && <Copy style={s.tokens}>{tokenCountLabel(entry.tokens_earned)}</Copy>}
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
  if (data.entries.length === 0) return <Copy muted>{metric === 'tokens'
    ? copyText('No tokens earned yet.') : copyText('No players yet. Finish a multiplayer match to qualify.')}</Copy>;
  return <Progressive items={data.entries.slice(0, 20)} render={renderEntry}/>;
}

export function Leaderboard() {
  const {p} = useApp();
  const [period, setPeriod] = useState<LeaderboardFilters['period']>('all');
  const [scope, setScope] = useState<LeaderboardFilters['scope']>(p.account ? 'friends' : 'global');
  const [metric, setMetric] = useState<LeaderboardFilters['metric']>('tokens');
  // Discard old rows in the same render so they never appear under a new selection.
  const boardKey = JSON.stringify([period, scope, metric, p.baseUrl, p.account?.id, p.accountGeneration]);
  const label = copyText('Leaderboard');

  return <View style={s.page}>
    <View style={s.filters}>
      <Choices label={label} hideLabel value={period} onChange={setPeriod} options={[
        {value: 'all', label: copyText('All time')},
        {value: 'monthly', label: copyText('Monthly')},
        {value: 'weekly', label: copyText('Weekly')},
      ]}/>
      <Choices label={label} hideLabel value={scope} onChange={setScope} options={[
        {value: 'friends', label: copyText('Friends')},
        {value: 'global', label: copyText('Global')},
      ]}/>
      <Choices label={label} hideLabel value={metric} onChange={setMetric} options={[
        {value: 'tokens', label: copyText('Tokens')},
        {value: 'wins', label: copyText('Wins')},
      ]}/>
    </View>
    {period === 'all' && scope === 'global' && metric === 'wins' && <GameServices view="leaderboard"/>}
    <Standings key={boardKey} period={period} scope={scope} metric={metric}/>
  </View>;
}

const s = StyleSheet.create({
  page: {gap: 14},
  filters: {gap: 8},
  note: {gap: 12},
  entry: {padding: 14},
  tokens: {fontWeight: '700', maxWidth: '45%'},
  rank: {fontWeight: '800', minWidth: 24},
});
