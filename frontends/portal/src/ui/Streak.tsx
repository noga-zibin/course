import {reward} from './achievementLabels';
import React, {useEffect, useState} from 'react';
import {View} from 'react-native';
import {streakStatusLabel, type DailyStatus} from '../core/daily';
import type {RecordData} from '../core/feature-bundle';
import {copyText} from '../platform/i18n';
import {Button, Card, Copy, Row, Title, colors} from './components';
import {Countdown} from './Countdown';
import {useApp} from './context';

export function ActivityWeek({daily}:{daily:DailyStatus}) {
  const {p} = useApp();
  const midnight = Date.parse(daily.day+'T00:00:00Z');
  if (!Number.isFinite(midnight)) return null;
  const days = Array.from({length:7},(_,i)=>new Date(midnight-(6-i)*86400000));
  return <View style={{gap:10}}>
    <Row testID="daily-streak" style={{justifyContent:'space-between'}}>
      <Title small>🔥 {copyText('My Streak')} · {daily.streak}</Title>
      <Countdown reset={new Date(midnight+86400000).toISOString()} fallback={copyText('Daily missions')}/>
    </Row>
    <Row style={{flexWrap:'nowrap',gap:4}}>
      {days.map((date,i)=>{
        const key=date.toISOString().slice(0,10);
        const counted=daily.activity?.includes(key)||(i===6&&daily.counted_today);
        return <View key={key} style={{flex:1,alignItems:'center',gap:4}}>
          <Copy small muted>{date.toLocaleDateString(p.locale||'en',{weekday:'narrow',timeZone:'UTC'})}</Copy>
          <View style={{alignItems:'center',justifyContent:'center',width:30,height:30,borderRadius:15,
            backgroundColor:counted?colors.accent:colors.raised,borderWidth:1,borderColor:i===6?colors.accent:colors.border}}>
            <Copy small style={{color:counted?colors.ink:colors.text}}>{counted?'✓':date.getUTCDate()}</Copy>
          </View>
        </View>;
      })}
    </Row>
    <Copy small muted testID="daily-streak-status">{copyText('Best streak: {best}',{best:daily.best_streak})} · {streakStatusLabel(daily, copyText)}</Copy>
  </View>;
}

export function Milestones({revision,refresh}:{revision:number;refresh:()=>void}) {
  const {p,run} = useApp();
  const [data,setData] = useState<RecordData>();
  const [error,setError] = useState('');
  useEffect(()=>{
    let live=true;
    if (p.network && p.account) p.actions.request('GET','/me/record')
      .then(value=>{if(live){setData(value);setError('');}})
      .catch(reason=>{if(live)setError(reason instanceof Error?reason.message:String(reason));});
    return ()=>{live=false;};
  },[p.account?.id,p.baseUrl,p.network,revision]);
  if (error) return <Copy muted>{error}</Copy>;
  if (!data?.pass || !data.daily) return null;
  return <Card style={{gap:12}}>
    <Title small>{copyText('Streak milestones')}</Title>
    {[3,7,14,30].map(target=>{
      const tier=data.pass.tiers.find(t=>t.id.includes('streak')&&t.target===target);
      const progress=Math.min(data.daily.best_streak,target);
      return <Row key={target} testID={`streak-milestone-${target}`} style={{justifyContent:'space-between'}}>
        <View style={{gap:4}}>
          <Copy>{progress===target?'✓ ':'🔥 '}{copyText('{count}-day streak',{count:target})}</Copy>
          <Copy muted small>{progress}/{target} {tier ? reward(tier) : ''}</Copy>
        </View>
        {tier?.claimed ? <Copy small muted>{copyText('Claimed')}</Copy> :
          tier?.done && <Button compact disabled={!p.network} onPress={()=>run(async()=>{
            setData(await p.actions.request('POST','/me/pass/claim',{tier_id:tier.id}));
            refresh();
          })}>{copyText('Claim')}</Button>}
      </Row>;
    })}
  </Card>;
}
