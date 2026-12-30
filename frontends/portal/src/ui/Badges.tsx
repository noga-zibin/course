import {GameServices} from './GameServices';
import {requirement, reward} from './achievementLabels';
import React, {useState} from 'react';
import {Pressable, View} from 'react-native';
import type {RecordData, PassTierState} from '../core/feature-bundle';
import {tierProgressPercent} from '../core/pass';
import {copyText} from '../platform/i18n';
import {Button, Card, Copy, Dialog, Row, Title, colors} from './components';
import {useApp} from './context';

const art: Record<string, [string,string]> = {
  'first-match':['🎮','First match'], 'ten-matches':['🕹️','Regular'], 'hundred-matches':['💯','Veteran'],
  'first-win':['🏆','First victory'], 'five-wins':['🎯','Sharpshooter'], 'ten-wins':['🥉','Challenger'],
  'twenty-five-wins':['👑','Champion'], 'fifty-wins':['⚡','Legend'],
  'three-games':['🧭','Scout'], 'five-games':['🌍','Explorer'], 'ten-games':['🚀','Voyager'],
  'world-tour':['🪐','World tour'], 'play-friend':['🤝','Teammates'], invite:['💌','Host'],
  design:['✏️','Designer'], publish:['🛠️','Creator'], audience:['🎟️','Audience'],
  applause:['👏','Applause'], wardrobe:['🎨','Stylist'], collector:['💎','Collector'],
};
const groups: Record<string,string> = {
  matches:'Playing', wins:'Winning', games:'Exploring', social:'Social',
  creating:'Creating', community:'Community', collecting:'Collecting',
};
const icon = (id:string) => art[id]?.[0] ?? '🏅';
const name = (b:PassTierState) => copyText(art[b.id]?.[1] ?? b.name);
export function Showcase({ids}: {ids?:string[]}) {
  if (!ids?.length) return null;
  return <Row>{ids.map(id => art[id] && <Copy small key={id}>{icon(id)} {copyText(art[id][1])}</Copy>)}</Row>;
}

function Meter({percent}: {percent:number}) {
  return <View style={{width:'100%',height:6,borderRadius:3,backgroundColor:colors.border,overflow:'hidden'}}>
    <View style={{height:6,width:`${percent}%`,backgroundColor:colors.accent}}/>
  </View>;
}

export function Badges({data, update}:{data:RecordData; update:(data:RecordData)=>void}) {
  const {p,run,showSelectedMatch,navigate} = useApp();
  const [selected,select] = useState('');
  const [group,filter] = useState('');
  // Older record responses can lack both rewards formats. The player's
  // statistics and match history are still usable without a badge panel.
  const badges = data.badges ?? data.pass?.tiers?.filter(b=>!b.id.includes('streak'));
  if (!badges?.length) return null;
  const visible = badges.filter(b=>!group||b.category===group);
  const earned = badges.filter(b=>b.done).length;
  const active = badges.find(b=>b.id===selected);
  const closest = badges.filter(b=>!b.done).sort((a,b)=>tierProgressPercent(b)-tierProgressPercent(a))[0];
  // Legacy pass tiers are all match goals once streaks have been filtered out.
  const canPlay = closest && (!data.badges || ['matches','wins','games'].includes(closest.category ?? '') ||
    ['play-friend','invite','collector'].includes(closest.id));
  const pins = data.showcased_badges ?? [];
  const pinned = pins.includes(selected);
  const save = (path:string, body:object) => run(async()=>{
    const next:RecordData = await p.actions.request('POST',path,body);
    update(next);
  });
  const categories = Object.keys(groups).filter(key=>badges.some(b=>b.category===key));
  return <Card testID="record-pass" style={{gap:12}}>
    <Title small>{copyText('{count} of {total} badges earned',{count:earned,total:badges.length})}</Title>
    <Meter percent={100*earned/Math.max(1,badges.length)}/>
    <Copy small muted>{copyText('Your badges never expire. Choose up to three for your public profile.')}</Copy>
    <GameServices view="achievements"/>
    <Showcase ids={pins}/>
    {closest && <View style={{backgroundColor:colors.raised,padding:12,borderRadius:12,gap:8}}>
      <Row style={{flexWrap:'nowrap',justifyContent:'space-between'}}>
        <Pressable accessibilityRole="button" onPress={()=>select(closest.id)} style={{flex:1,gap:4}}>
          <Copy small style={{fontWeight:'800',color:colors.accent}}>{copyText('Almost there')}</Copy>
          <Copy>{icon(closest.id)} {name(closest)} · {closest.progress}/{closest.target}</Copy>
        </Pressable>
        {canPlay && <Button compact testID="achievement-play" disabled={!p.network} onPress={()=>run(async()=>{
          const match = await p.actions.playAchievement(closest,data);
          if (match) showSelectedMatch(match.id,match.invite_code);
          else navigate('games');
        })}>{copyText('Play')}</Button>}
      </Row>
      <Copy small muted>{requirement(closest)} {reward(closest)}</Copy>
      <Meter percent={tierProgressPercent(closest)}/>
    </View>}
    {categories.length>0 && <Row>{['',...categories].map(key=>
      <Button key={key} compact secondary selected={group===key} onPress={()=>filter(key)}>{copyText(groups[key] || 'All')}</Button>)}</Row>}
    <View style={{flexDirection:'row',flexWrap:'wrap',justifyContent:'space-between',rowGap:10}}>
      {visible.map(b=>
        <Pressable key={b.id} testID={'pass-tier-'+b.id} accessibilityRole="button" onPress={()=>select(b.id)}
          style={({pressed})=>({width:'31.8%',borderRadius:14,paddingVertical:12,paddingHorizontal:5,gap:6,
            alignItems:'center',backgroundColor:colors.raised,borderWidth:1,borderColor:b.done?'#d8ae4c':colors.border,opacity:pressed ? .7 : 1})}>
          <Copy style={{fontSize:30,opacity:b.done?1:.48}}>{icon(b.id)}</Copy>
          <Copy small style={{fontWeight:'700',textAlign:'center'}}>{name(b)}</Copy>
          <Copy small muted={!b.done} style={{textAlign:'center'}}>{b.done ? b.reward_name && !b.claimed ? '🎁 '+copyText('Claim') : '✓ '+copyText('Earned') : b.progress+'/'+b.target}</Copy>
          <Meter percent={tierProgressPercent(b)}/>
        </Pressable>)}
      {visible.length%3===2 && <View style={{width:'31.8%'}}/>}
    </View>
    {active && <Dialog visible title={icon(active.id)+' '+name(active)} onClose={()=>select('')}>
      <Copy>{requirement(active)}</Copy>
      {(active.category === 'matches' || active.category === 'wins' || active.category === 'games' || active.id === 'play-friend') &&
        <Copy small muted>{copyText('Only matches that reach the end of the game with at least two human players count.')}</Copy>}
      <Meter percent={tierProgressPercent(active)}/>
      <Copy muted>{active.progress}/{active.target} · {active.done ? copyText('Earned') : copyText('Locked')} {active.earned_on}</Copy>
      {active.reward_name ? <Copy>🎁 {reward(active)} {active.claimed ? '✓ '+copyText('Claimed') : ''}</Copy> : null}
      {active.done && active.reward_name && !active.claimed ?
        <Button disabled={!p.network} onPress={()=>save('/me/pass/claim',{tier_id:active.id})}>{copyText('Claim')}</Button> : null}
      {active.done && data.badges && <>
        <Button secondary disabled={!p.network||(!pinned&&pins.length>=3)}
          onPress={()=>save('/me/achievements/showcase',{badges:pinned?pins.filter(id=>id!==selected):[...pins,selected]})}>
          {pinned?copyText('Remove from profile'):copyText('Show on profile')}</Button>
        <Copy small muted>{copyText('Public profile')} · {pins.length}/3</Copy>
      </>}
    </Dialog>}
  </Card>;
}
