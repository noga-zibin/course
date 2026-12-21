import {PageBoundary,Progressive} from './PagedScrollView';
import {PlayerIdentity} from './PlayerIdentity';
import React, {useEffect, useState} from 'react';
import {StyleSheet, View} from 'react-native';
import {Button, Card, colors, Copy, Notice, Row, Title} from './components';
import {useApp, text} from './context';
import {copyText, tokensEarnedLabel, rematchCostLabel} from '../platform/i18n';
import type {RecordData} from '../core/feature-bundle';
import {Badges} from './Badges';
import {finishedRecordMatches, recentForm, type FormResult} from '../core/record';
import {matchGameName, recordGameNames} from './match-game';
import {MatchOutcome} from './MatchOutcome';
import {formatActivityTimestamp} from './activity-timestamp';
import type {Match} from '../core/types';

export function Record() {
  const {p, run, openAccount, openMatch} = useApp();
  const [data, setData] = useState<RecordData | null>(null);
  const [error, setError] = useState('');
  const [rematching, setRematching] = useState('');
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
  // The record totals cover all pages. The first page can contain only active matches.
  const cursor=p.matchCursors?.finished??p.cursors.myMatches;
  const more=()=>run(()=>p.matchCursors?p.actions.loadMatchRow('finished'):p.actions.loadMore('myMatches'));
  const emptyHistory = data?.matches_played === 0 && finished.length === 0 && !cursor;
  const names = recordGameNames(p);
  for (const match of finished) {
    if (names.has(match.game_id)) continue;
    const title = matchGameName(match, p);
    if (title) names.set(match.game_id, title);
  }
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

  const renderFormMark = (result: FormResult, index: number) => {
    const color = result === 'win' ? colors.accent : result === 'loss' ? colors.error : result === 'draw' ? colors.purple : colors.muted;
    const letter = result === 'win' ? 'W' : result === 'loss' ? 'L' : result === 'draw' ? 'D' : '–';
    const label = result === 'win' ? copyText('Win') : result === 'loss' ? copyText('Loss') : result === 'draw' ? copyText('Draw') : copyText('No result');
    return <View key={index} accessibilityLabel={label} style={[s.formMark, {borderColor: color}]}>
      <Copy style={{color, fontWeight: '800'}}>{letter}</Copy>
    </View>;
  };

  const renderFinished = (match: Match) => {
    const name = matchGameName(match, p) || names.get(match.game_id) || copyText('Multiplayer game');
    const opponents = match.players.filter(player => player.user_id !== identity).map(player =>
      player.name || p.profiles[player.user_id || '']?.display_name || copyText('Player {v0}', {v0: player.player_index + 1}));
    const title = opponents.length ? copyText('{v0} against {v1}', {v0: name, v1: opponents.join(', ')}) : name;
    const date = formatActivityTimestamp(match.updated_at || match.created_at, p.locale);
    const rematchLabel = match.rematch_match_id ? copyText('Open rematch')
      : match.bet_per_player ? rematchCostLabel(match.bet_per_player) : copyText('Play again');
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

  const renderStat = (value: string, label: string) => <View key={label} style={s.tile}>
    <Copy style={{fontWeight: '800', fontSize: 20}}>{value}</Copy>
    <Copy small muted>{label}</Copy>
  </View>;

  return <View style={s.page}>
    {!p.account
      ? <Card style={s.note}>
          <Copy muted>{copyText('Log in to see your achievements.')}</Copy>
          <Button secondary onPress={openAccount}>{copyText('Log in')}</Button>
        </Card>
      : error
        ? <Card style={s.note}>
            {p.error !== error && <Notice error>{error}</Notice>}
            <Button compact secondary onPress={refresh}>{copyText('Try again')}</Button>
          </Card>
        : !data
          ? <Copy muted>{copyText('Loading…')}</Copy>
          : <>
            <Badges data={data} update={setData}/>
            <Card style={s.entry}>
              <PlayerIdentity profile={data} label={data.display_name} size={44}>
                <Copy small muted>{tokensEarnedLabel(data.tokens_earned)}</Copy>
              </PlayerIdentity>
              <View style={s.tiles}>
                {renderStat(String(data.wins), copyText('Wins'))}
                {renderStat(String(data.losses), copyText('Losses'))}
                {renderStat(String(data.draws), copyText('Draws'))}
                {renderStat(data.win_rate === null ? '–' : `${Math.round(data.win_rate * 100)}%`, copyText('Win rate'))}
                {renderStat(String(data.matches_played), copyText('Matches'))}
              </View>
            </Card>
            <Card style={s.entry}>
              <Title small>{copyText('By game')}</Title>
              {data.played_games.length === 0
                ? <Copy small muted>{copyText('No games played yet.')}</Copy>
                : <Progressive items={data.played_games} render={entry => {
                    const name = names.get(entry.game_id) || copyText('Multiplayer game');
                    const winShare = entry.matches ? Math.round(100 * entry.wins / entry.matches) : 0;
                    return <View key={entry.game_id} style={{gap: 4}}>
                      <Row style={{justifyContent: 'space-between'}}>
                        <Copy style={{fontWeight: '700'}}>{name}</Copy>
                        <Copy small muted>{copyText('{wins}W · {losses}L · {draws}D · {matches} played', {wins: entry.wins, losses: entry.losses, draws: entry.draws, matches: entry.matches})}</Copy>
                      </Row>
                      <View style={s.track}><View style={[s.fill, {width: `${winShare}%`}]}/></View>
                    </View>;
                  }}/>}
            </Card>
            {(form.length > 0 || emptyHistory) && <Card style={s.entry}>
              <Title small>{copyText('Recent form')}</Title>
              {form.length === 0
                ? <Copy small muted>{copyText('No finished matches yet.')}</Copy>
                : <Row>{form.map(renderFormMark)}</Row>}
            </Card>}
            {(finished.length > 0 || emptyHistory || !!cursor) && <Title small>{copyText('Finished matches')}</Title>}
            {emptyHistory
              ? <Copy muted>{copyText('No finished multiplayer matches yet. Play a match to start your record.')}</Copy>
              : <Progressive items={finished} render={renderFinished} size={6}/>}
            {cursor && <PageBoundary key={cursor} load={more}><Button secondary onPress={more}>{copyText('Load more matches')}</Button></PageBoundary>}
          </>}
    {p.account && data && <Card style={s.note}>
      <Copy small muted>{copyText('Only multiplayer matches count toward your record. Single-player practice never does.')}</Copy>
    </Card>}
  </View>;
}

const s = StyleSheet.create({
  page: {gap: 14},
  entry: {gap: 8},
  note: {gap: 8},
  formMark: {width: 28, height: 28, borderRadius: 14, borderWidth: 2, alignItems: 'center', justifyContent: 'center'},
  tiles: {flexDirection: 'row', flexWrap: 'wrap', gap: 8},
  tile: {flexGrow: 1, minWidth: 64, alignItems: 'center', paddingVertical: 8, paddingHorizontal: 4, backgroundColor: colors.raised, borderRadius: 10},
  track: {height: 8, borderRadius: 4, backgroundColor: colors.raised, overflow: 'hidden'},
  fill: {height: 8, backgroundColor: colors.accent},
});
