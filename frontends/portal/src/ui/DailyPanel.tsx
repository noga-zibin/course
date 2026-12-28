import {Milestones} from './Streak';
import {DailySeedPage} from './DailySeed';
import React, {useEffect, useState} from 'react';
import {StyleSheet, View} from 'react-native';
import {Button, Copy, Row, colors} from './components';
import {useApp} from './context';
import {DailyBadge, WeeklyBadge} from './Daily';
import {copyText} from '../platform/i18n';
import type {DailyPanelData} from '../core/feature-bundle';

export function DailyPanel() {
  const {p, openAccount, navigate} = useApp();
  const [panel, setPanel] = useState<DailyPanelData | null>(null);
  const [error, setError] = useState('');
  const accountId = p.account?.id;
  const [revision, refresh] = React.useReducer((n:number)=>n+1,0);

  useEffect(() => {
    let current = true;
    setPanel(null);
    setError('');
    if (!accountId) return () => {
      current = false;
    };
    (async () => {
      try {
        const result: DailyPanelData = await p.actions.dailyPanel();
        if (current) setPanel(result);
      } catch (failure) {
        if (current) setError(failure instanceof Error ? failure.message : String(failure));
      }
    })();
    return () => {
      current = false;
    };
  }, [accountId, p.baseUrl, p.network, p.account?.free_tokens_granted, p.account?.last_token_grant_day, revision]);

  let content: React.ReactNode;
  if (!p.account) {
    content = <>
      <Copy muted>{copyText('Log in to see your streak, daily challenges and token grant.')}</Copy>
      <Row><Button compact secondary onPress={openAccount}>{copyText('Log in')}</Button></Row>
    </>;
  } else if (error && !p.network) {
    content = <Copy muted>{copyText('Offline')}</Copy>;
  } else if (error) {
    content = <Copy style={{color: colors.error}}>{error}</Copy>;
  } else if (!panel) {
    content = <Copy muted>{copyText('Loading…')}</Copy>;
  } else {
    const grant = panel.daily_grant;
    content = <>
      <Row style={s.summaryRow}>
        <Copy small muted>{panel.token_balance===1 ? copyText('1 token') : copyText('{tokens} tokens', {tokens: panel.token_balance})}</Copy>
        {grant.can_earn_full_grant && <Copy small muted>{grant.can_claim
          ? copyText('Daily grant ready: {amount} tokens', {amount: grant.amount})
          : copyText('Come back another day for {amount} more tokens.', {amount: grant.amount})}</Copy>}
      </Row>
      <View style={s.challenges}>
        {panel.challenges.map(challenge => <Row key={challenge.id} style={s.challenge}>
          <Copy small style={{fontWeight: '600'}}>{challenge.name}</Copy>
          <Copy small muted>{copyText('{progress} of {target}', {progress: challenge.progress, target: challenge.target})}</Copy>
          <Copy small muted>{challenge.completed ? copyText('Completed') : challenge.reward===1 ? copyText('1 token') : copyText('{reward} tokens', {reward: challenge.reward})}</Copy>
        </Row>)}
      </View>
    </>;
  }

  return <View testID="daily-panel" style={{gap:12}}>
    <Row>
      <Button secondary compact onPress={()=>navigate('leaderboard')}>{copyText('Global')} · {copyText('Leaderboard')}</Button>
      <WeeklyBadge/>
      <Button secondary compact onPress={()=>navigate('record')}>{copyText('Achievements')}</Button>
    </Row>
    <View style={s.panel}>
      {p.account && <DailyBadge key={accountId} onBalanceChanged={()=>refresh()}/>}
      {content}
    </View>
    {p.account && <Milestones key={p.account.id} revision={revision} refresh={refresh}/>}
    {p.account && p.network && <DailySeedPage/>}
  </View>;
}

const s = StyleSheet.create({
  panel: {backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 14, padding: 12, gap: 6},
  summaryRow: {rowGap: 2},
  challenges: {flexDirection: 'row', flexWrap: 'wrap', columnGap: 16, rowGap: 4},
  challenge: {flexBasis: 235, flexGrow: 1, rowGap: 2},
});
