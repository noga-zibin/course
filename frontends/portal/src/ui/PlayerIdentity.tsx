import React, {type ReactNode, useState} from 'react';
import {Image, View, type TextStyle, type ViewStyle} from 'react-native';
import type {PublicAppearance} from '../core/types';
import {CosmeticFrame} from './CosmeticFrame';
import {CosmeticName} from './CosmeticName';
import {PresenceDot} from './Presence';
import {usePlayerInteractions} from './player-interaction-context';
import {ProfileBackdrop} from './ProfileBackdrop';
import {Copy} from './components';
import {useApp} from './context';

function imageUrl(path: string | undefined, baseUrl: string) {
  if (!path) return;
  try {return new URL(path, baseUrl).href;} catch {return;}
}

export function PlayerName({profile, label, style, singleLine}: {
  profile?: PublicAppearance; label: string; style?: TextStyle; singleLine?: boolean;
}) {
  const lines = singleLine ? 1 : undefined;
  if (!profile?.name_effect && !profile?.name_color) {
    return <Copy numberOfLines={lines} style={[{fontWeight: '700'}, style]}>{label}</Copy>;
  }
  return <CosmeticName numberOfLines={lines} color={profile.name_color} effect={profile.name_effect}
    style={style}>{label}</CosmeticName>;
}

/** Keep the picture, presence and name together. Only shade the player's own area. */
export function PlayerIdentity({profile, label, presence, size = 40, index = 0, stacked, singleLine,
  style, nameStyle, trailing, children, profilePress=true}: {
  profile?: PublicAppearance; label: string; presence?: string | null; size?: number; index?: number;
  stacked?: boolean; singleLine?: boolean; style?: ViewStyle; nameStyle?: TextStyle;
  trailing?: ReactNode; children?: ReactNode; profilePress?: boolean;
}) {
  const {p} = useApp();
  const interactions = usePlayerInteractions();
  const me = [p.account?.id, p.account?.canonical_user_id, p.profile?.id];
  const open = profilePress && presence && p.network && p.messengerAvailable && interactions && !me.includes(presence)
    ? () => interactions.open({id: presence, name: label, appearance: profile, index}) : undefined;
  const [failed, setFailed] = useState<string>();
  const picture = imageUrl(profile?.picture_url, p.baseUrl);
  const background = imageUrl(profile?.background, p.baseUrl);
  const avatar = picture && picture !== failed
    ? <Image testID="player-picture" accessible={false} source={{uri: picture}}
        style={{width:'100%', height:'100%'}} onError={() => setFailed(picture)}/>
    : <View style={{flex:1, alignItems:'center', justifyContent:'center',
        backgroundColor:['#bacbff','#b3eddf','#efc5e9','#f5d4a1'][index%4]}}>
        <Copy style={{color:'#192438', fontWeight:'800', fontSize:Math.max(12,size*.4)}}>
          {Array.from(label.trim())[0]?.toUpperCase()}
        </Copy>
      </View>;
  return <ProfileBackdrop picture={background} shade onPress={open} label={label} style={[{
    flexDirection:stacked?'column':'row', alignItems:'center', gap:stacked?12:8,
    minWidth:0, padding:background?(stacked?12:4):0,
  }, style]}>
    <View style={{width:size,height:size,flexShrink:0}}>
      {profile?.frame ? <CosmeticFrame id={profile.frame} size={size}>{avatar}</CosmeticFrame>
        : <View style={{flex:1,borderRadius:size/2,overflow:'hidden'}}>{avatar}</View>}
      {presence && <PresenceDot id={presence} overlay/>}
    </View>
    <View style={stacked?{maxWidth:'100%'}:{flex:1,minWidth:0,gap:4}}>
      <View style={{flexDirection:'row',alignItems:'center',gap:5}}>
        <PlayerName label={label} profile={profile} singleLine={singleLine}
          style={{...(stacked?{textAlign:'center',flexShrink:1}:{flex:1}),fontSize:16,...nameStyle}}/>
        {trailing}
      </View>
      {children}
    </View>
  </ProfileBackdrop>;
}
