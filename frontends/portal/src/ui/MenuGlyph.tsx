import React from 'react';
import {View} from 'react-native';
import Svg,{Path} from 'react-native-svg';
import {CountBadge} from './CountBadge';

export function MenuGlyph({count=0}:{count?:number}){
  return <View pointerEvents="none" style={{width:26,height:26,alignItems:'center',justifyContent:'center'}}>
    <Svg width={20} height={20} viewBox="0 0 24 24" fill="none" aria-hidden><Path d="M4 6h16M4 12h16M4 18h16" stroke="#eef0f5" strokeWidth={1.8} strokeLinecap="round"/></Svg>
    <CountBadge count={count}/>
  </View>;
}
