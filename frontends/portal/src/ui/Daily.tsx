import {ActivityWeek} from './Streak';
import {PlayerIdentity} from './PlayerIdentity';
// The home page's streak badge and daily missions, and a game page's leaderboard.
import React, {useEffect, useRef, useState} from 'react';
import {AppState, Pressable, StyleSheet, View} from 'react-native';
import {copyText, playerText} from '../platform/i18n';
import {getItem, setItem} from '../platform/storage';
import {type DailyStatus, type Leaderboard, type WeeklyBoard, WELCOME_BACK_SHOWN_KEY, bonusLabel, canBuyFreeze, canRevive, missionLabel, reviveLabel, shouldShowWelcomeBack, standing, streakStatusLabel} from '../core/daily';
import {Button, Card, Choices, Copy, Dialog, Row, Title, colors, usePendingAction} from './components';
import {useApp} from './context';

function useAnswer<T>(path: string | null, refreshInForeground = false, pendingFinishes = 0) {
  const {p} = useApp();
  const [answer, setAnswer] = useState<{scope: string; value: T} | null>(null);
  const [failure, setFailure] = useState<{scope: string; message: string} | null>(null);
  const scope = JSON.stringify([p.baseUrl, p.account?.id, path]);
  const requestNumber = useRef(0);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    if (!path || !p.network) return;
    let current = true;
    const read = () => {
      const number = ++requestNumber.current;
      p.actions.request('GET', path)
        .then((value: T) => {
          if (current && number === requestNumber.current) {
            setAnswer({scope, value});
            setFailure(null);
          }
        })
        .catch(error => {
          if (current && number === requestNumber.current) {
            setFailure({scope, message: error instanceof Error ? error.message : String(error)});
          }
        });
    };
    read();
    if (!refreshInForeground) return () => { current = false; };
    const timer = setInterval(() => { if (AppState.currentState === 'active') read(); }, 60000);
    const subscription = AppState.addEventListener('change', state => { if (state === 'active') read(); });
    return () => { current = false; clearInterval(timer); subscription.remove(); };
  }, [scope, p.network, version, refreshInForeground, pendingFinishes]);
  return {value: answer?.scope === scope ? answer.value : null,
    error: failure?.scope === scope ? failure.message : '', set: (value: T) => {
    requestNumber.current++;
    setAnswer({scope, value});
  }, reload: () => setVersion(count => count + 1)};
}

/** Shows mission progress and opens the daily streak controls. */
export function DailyBadge({onBalanceChanged}: {onBalanceChanged: (balance: number) => void}) {
  const {p, run, navigate, showSelectedMatch} = useApp();
  const pendingFinishes = p.localMatches?.filter(match =>
    match.match_kind === 'computer' && match.status === 'over' && match.cloud_pending).length ?? 0;
  // A read started before the final upload completes can still show the progress from before the match.
  const {value: daily, error, set, reload} = useAnswer<DailyStatus>(p.account ? '/users/me/daily' : null, true, pendingFinishes);
  const [open, setOpen] = useState(false);
  const {pending, perform} = usePendingAction();
  const [welcomeOpen, setWelcomeOpen] = useState(false);
  const welcomeChecked = useRef(false);
  // The welcome-back popup shows once per server day, on the first home visit
  // after the daily answer loads. The day it showed is stored, so later visits
  // today — and any reload — stay quiet. Guests never see it: they have no
  // streak, and shouldShowWelcomeBack keeps them out.
  useEffect(() => {
    if (!daily || welcomeChecked.current) return;
    welcomeChecked.current = true;
    getItem(WELCOME_BACK_SHOWN_KEY).catch(() => null).then(shownDay => {
      if (shouldShowWelcomeBack(daily, shownDay)) {
        setWelcomeOpen(true);
        void setItem(WELCOME_BACK_SHOWN_KEY, daily.day).catch(() => {});
      }
    });
  }, [daily]);
  if (!daily) {
    if (!p.network) return <Copy muted>{copyText('Offline')}</Copy>;
    if (error) return <Copy style={{color: colors.error}}>{error}</Copy>;
    return <Copy muted>{copyText('Loading…')}</Copy>;
  }
  const social = daily.weekly_social;
  const finished = daily.missions.filter(mission => mission.done).length;
  const unfinished = daily.missions.filter(mission => !mission.done);
  const quickMission = unfinished.find(mission => mission.id !== 'people_finish') ?? unfinished[0];
  const playMission = () => {
    const mission = quickMission?.id;
    if (mission === 'moves' || mission === 'computer_finish' || mission === 'people_finish') {
      return perform(() => run(async () => {
        const match = await p.actions.playDailyMission(mission);
        setOpen(false);
        if (match) showSelectedMatch(match.id, match.invite_code);
        else navigate('games');
      }));
    }
    setOpen(false);
    navigate(mission === 'challenge_finish' ? 'daily-seed' : 'games');
  };
  const buy = (what: 'freeze' | 'revive') => perform(() => run(async () => {
    const updated: DailyStatus = await p.actions.request('POST', `/users/me/daily/${what}`, {});
    set(updated);
    onBalanceChanged(updated.token_balance);
  }));
  const dismissWelcome = () => setWelcomeOpen(false);
  const viewStreak = () => { setWelcomeOpen(false); setOpen(true); };
  return <>
    <ActivityWeek daily={daily}/>
    <Pressable testID="daily-badge" accessibilityRole="button" hitSlop={8}
      accessibilityLabel={`${copyText('Daily missions')}, ${copyText('{count}-day streak', {count: daily.streak})}`}
      onPress={() => { reload(); setOpen(true); }}
      style={({pressed}) => [styles.flame, daily.counted_today && styles.flameLit, pressed && {opacity: 0.7}]}>
      <Copy style={{fontWeight: '800', color: daily.counted_today ? colors.ink : colors.text}}>
        {copyText('Daily missions')} · {`${daily.streak === 0 && daily.lost_streak > 0 ? '💔' : '🔥'} ${daily.streak}`}
      </Copy>
    </Pressable>
    <Dialog visible={open} title={copyText('Daily missions')} onClose={() => setOpen(false)}>
      <Copy testID="daily-streak" style={{fontWeight: '800', fontSize: 22}}>{`🔥 ${copyText('{count}-day streak', {count: daily.streak})}`}</Copy>
      <Copy testID="daily-streak-status" style={{fontWeight: '700'}}>{streakStatusLabel(daily, copyText)}</Copy>
      {daily.missions.map(mission => <View key={mission.id} testID={`mission-${mission.id}`} style={{gap: 4}}>
        <Row style={{justifyContent: 'space-between', flexWrap: 'nowrap'}}>
          <Copy style={{flexShrink: 1}}>{`${mission.done ? '✅ ' : ''}${missionLabel(mission, copyText)}`}</Copy>
          <Row style={{flexShrink: 0}}>
            <Copy small muted>{`${mission.progress}/${mission.target}${mission.reward && daily.rewards_eligible ? `  ·  +${mission.reward} ✦` : ''}`}</Copy>
            {mission === quickMission && <Button compact secondary testID="daily-mission-play" disabled={pending}
              onPress={playMission}>{copyText('Play')}</Button>}
          </Row>
        </Row>
        <View style={styles.track}><View style={[styles.fill, {width: `${Math.round(100 * mission.progress / mission.target)}%`}]}/></View>
      </View>)}
      <View testID="daily-bonus" style={[styles.bonus, daily.bonus.done && styles.bonusDone]}>
        <Copy style={{fontWeight: '700'}}>{`🎁 ${finished}/${daily.missions.length} · ${bonusLabel(daily, copyText)}`}</Copy>
      </View>
      <Copy small muted>{copyText('Multiplayer finishes count after 4 total moves. Stay until the end to earn credit.')}</Copy>
      {social && <View testID="weekly-social" style={[styles.bonus, {gap: 6}, social.paid && styles.bonusDone]}>
        <Copy style={{fontWeight: '700'}}>{`🤝 ${copyText('Weekly social challenge')}`}</Copy>
        <Row style={{justifyContent: 'space-between', flexWrap: 'nowrap'}}>
          <Copy style={{flexShrink: 1}}>{copyText('Play with {count} different friends', {count: social.target})}</Copy>
          <Copy small muted>{`${social.progress}/${social.target}`}</Copy>
        </Row>
        <View style={styles.track}><View style={[styles.fill, {width: `${100 * social.progress / social.target}%`}]}/></View>
        <Copy small>{social.paid
          ? copyText('✅ You earned {count} tokens this week.', {count: social.reward})
          : copyText('Make a move with each friend to earn {count} tokens.', {count: social.reward})}</Copy>
        <Copy small muted>{copyText('Resets Mondays at midnight UTC.')}</Copy>
      </View>}
      <Copy small muted>{daily.rewards_eligible ? copyText('For tokens and weekly progress, everyone in the match must be signed in with Google, email or phone.')
        : copyText('Log in with Google, email or phone to earn tokens and weekly progress.')}</Copy>
      {daily.lost_streak > 0 && <View testID="daily-revive" style={styles.lost}>
        <Copy style={{fontWeight: '700'}}>{reviveLabel(daily, copyText)}</Copy>
        <Row><Button compact disabled={!canRevive(daily) || pending || !p.network} onPress={() => buy('revive')}>
          {copyText('Revive it · {price} tokens', {price: daily.revive_price})}</Button></Row>
      </View>}
      <Row style={{alignItems: 'center', justifyContent: 'space-between'}}>
        <Copy small>{`🧊 ${copyText('Streak freezes: {count} of {max}', {count: daily.freezes, max: daily.max_freezes})}  ·  ${daily.token_balance} ✦`}</Copy>
        <Button compact secondary testID="daily-buy-freeze" disabled={!canBuyFreeze(daily) || pending || !p.network} onPress={() => buy('freeze')}>
          {copyText('Buy a freeze · {price} tokens', {price: daily.freeze_price})}</Button>
      </Row>
      <Copy small muted>{copyText('A freeze covers one missed day, and you earn one every 7 days. Days change at midnight UTC.')}</Copy>
      <Copy small muted>{copyText('Best streak: {best}', {best: daily.best_streak})}</Copy>
    </Dialog>
    <Dialog visible={welcomeOpen} title={copyText('Welcome back!')} onClose={dismissWelcome}>
      {daily.streak > 0 && <>
        <Copy testID="welcome-back-streak" style={{fontWeight: '800', fontSize: 22}}>{`🔥 ${copyText('{count}-day streak', {count: daily.streak})}`}</Copy>
        <Copy muted small>{streakStatusLabel(daily, copyText)}</Copy>
      </>}
      {daily.lost_streak > 0 && <Copy testID="welcome-back-revive" style={{fontWeight: '700'}}>
        {`${reviveLabel(daily, copyText)} ${copyText('Revive it for {price} tokens in My Streak.', {price: daily.revive_price})}`}</Copy>}
      {daily.freezes > 0 && <Copy small>{`🧊 ${copyText('Streak freezes: {count} of {max}', {count: daily.freezes, max: daily.max_freezes})}`}</Copy>}
      <Row>
        <Button testID="welcome-back-record" onPress={viewStreak}>{copyText('My Streak')}</Button>
        <Button secondary testID="welcome-back-dismiss" onPress={dismissWelcome}>{copyText('Not now')}</Button>
      </Row>
    </Dialog>
  </>;
}

/** The week's mission points, for everyone or among friends. */
export function WeeklyBadge() {
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState<'everyone' | 'friends'>('everyone');
  const {value: board} = useAnswer<WeeklyBoard>(open ? '/leaderboards/weekly' : null);
  const displayedScope = board?.friends ? scope : 'everyone';
  const rows = displayedScope === 'friends' ? board?.friends : board?.everyone;
  return <>
    <Pressable testID="weekly-badge" accessibilityRole="button" hitSlop={8}
      accessibilityLabel={copyText('Weekly leaderboard')} onPress={() => setOpen(true)}
      style={({pressed}) => [styles.flame, pressed && {opacity: 0.7}]}>
      <Copy style={{fontWeight: '800'}}>🏆 {copyText('Weekly leaderboard')}</Copy>
    </Pressable>
    <Dialog visible={open} title={copyText('Weekly leaderboard')} onClose={() => setOpen(false)}>
      {board?.friends && <Choices label={copyText('Show')} value={displayedScope} onChange={setScope}
        options={[{value: 'everyone' as const, label: copyText('Everyone')}, {value: 'friends' as const, label: copyText('Friends')}]}/>}
      {rows?.length === 0 && <Copy muted>{copyText('No points yet this week.')}</Copy>}
      {rows?.map(row => <Row key={`${displayedScope}:${row.rank}`} style={row.you ? [styles.row, styles.mine] : styles.row}>
        <Copy style={styles.rank}>{row.rank <= 3 && row.points > 0 ? ['🥇', '🥈', '🥉'][row.rank - 1] : `#${row.rank}`}</Copy>
        <PlayerIdentity profile={row} label={playerText(row.display_name)} singleLine size={32} style={{flex:1}} nameStyle={{fontWeight:row.you?'800':'400'}}/>
        <Copy style={{fontWeight: '800'}}>{String(row.points)}</Copy>
      </Row>)}
      {board?.you && <Copy style={{color: colors.blue}}>{copyText('Your points this week: {count}', {count: board.you.points})}</Copy>}
      <Copy small muted>{copyText('One point per daily mission. Ties go to whoever finishes earlier in the day. Resets Monday (UTC).')}</Copy>
    </Dialog>
  </>;
}

const SHOWN = 10;

export function GameLeaderboard({gameId}: {gameId: string}) {
  const {value: board} = useAnswer<Leaderboard>(`/games/${encodeURIComponent(gameId)}/leaderboard`);
  const [all, setAll] = useState(false);
  if (!board) return null;
  const line = standing(board, copyText);
  const rows = all ? board.entries : board.entries.filter(row => row.rank <= SHOWN || row.you);
  return <Card testID="game-leaderboard">
    <Title small>{`🏆 ${copyText('Leaderboard')}`}</Title>
    {rows.length === 0 && <Copy muted>{copyText('No ranked players yet.')}</Copy>}
    {rows.map(row => <Row key={row.rank} style={row.you ? [styles.row, styles.mine] : styles.row}>
      <Copy style={styles.rank}>{row.rank <= 3 ? ['🥇', '🥈', '🥉'][row.rank - 1] : `#${row.rank}`}</Copy>
      <PlayerIdentity profile={row} label={playerText(row.display_name)} singleLine size={32} style={{flex:1}} nameStyle={{fontWeight:row.you?'800':'400'}}/>
      <Copy style={{fontWeight: '800'}}>{String(row.rating)}</Copy>
    </Row>)}
    {board.entries.length > SHOWN && <Row><Button compact secondary expanded={all} onPress={() => setAll(value => !value)}>
      {all ? copyText('Show less') : copyText('Show more')}</Button></Row>}
    {line && <Copy testID="leaderboard-standing" style={{color: colors.blue}}>{line}</Copy>}
    <Copy small muted>{copyText('Ranked by rating in matches against people, after {count} placement matches.', {count: board.placement_matches})}</Copy>
  </Card>;
}

const styles = StyleSheet.create({
  flame: {borderRadius: 999, paddingHorizontal: 12, paddingVertical: 6, borderWidth: 1, borderColor: colors.border},
  flameLit: {backgroundColor: colors.accent, borderColor: colors.accent},
  track: {height: 8, borderRadius: 4, backgroundColor: colors.raised, overflow: 'hidden'},
  fill: {height: 8, backgroundColor: colors.accent},
  bonus: {padding: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.border},
  bonusDone: {borderColor: colors.accent, backgroundColor: colors.raised},
  lost: {gap: 8, padding: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.pink},
  row: {flexWrap: 'nowrap', alignItems: 'center', gap: 12, paddingVertical: 6, paddingHorizontal: 8, borderRadius: 8},
  mine: {backgroundColor: colors.raised},
  rank: {width: 40},
});
