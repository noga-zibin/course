import {Milestones} from './Streak';
import {DailySeedPage} from './DailySeed';
import React from 'react';
import {StyleSheet, View} from 'react-native';
import {Button, Copy, Row, colors} from './components';
import {useApp} from './context';
import {DailyMissions, WeeklyBadge} from './Daily';
import {copyText} from '../platform/i18n';

export function DailyPanel() {
  const {p, openAccount, navigate} = useApp();
  const accountId = p.account?.id;
  const [revision, refresh] = React.useReducer((n: number) => n + 1, 0);

  return <View testID="daily-panel" style={{gap:12}}>
    <Row>
      <Button secondary compact onPress={()=>navigate('leaderboard')}>{copyText('Global')} · {copyText('Leaderboard')}</Button>
      <WeeklyBadge/>
      <Button secondary compact onPress={()=>navigate('record')}>{copyText('Achievements')}</Button>
    </Row>
    <View style={s.panel}>
      {accountId ? <DailyMissions key={accountId} onBalanceChanged={refresh}/> : <>
        <Copy muted>{copyText('Log in to see your streak.')}</Copy>
        <Row><Button compact secondary onPress={openAccount}>{copyText('Log in')}</Button></Row>
      </>}
    </View>
    {p.account && <Milestones key={p.account.id} revision={revision} refresh={refresh}/>}
    {p.account && p.network && <DailySeedPage/>}
  </View>;
}

const s = StyleSheet.create({
  panel: {backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 14, padding: 12, gap: 6},
});
