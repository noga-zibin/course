import React from 'react';
import {StyleSheet,Text} from 'react-native';
import {colors} from './components';

export const badgeColor = '#ff6868';

export function CountBadge({count}:{count:number}){
  if (count <= 0) return null;
  return <Text accessible={false} aria-hidden style={s.badge}>{count>99?'99+':count}</Text>;
}

const s=StyleSheet.create({
  badge:{position:'absolute',right:-6,top:-5,paddingHorizontal:3,borderRadius:8,backgroundColor:badgeColor,color:colors.ink,fontSize:9,lineHeight:14,fontWeight:'800'},
});
