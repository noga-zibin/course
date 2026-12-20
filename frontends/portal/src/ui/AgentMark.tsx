import React from 'react';
import Svg,{Ellipse,Path} from 'react-native-svg';

export function AgentMark({size=28}:{size?:number}){
  return <Svg width={size} height={size} viewBox="0 0 36 36" accessible={false}>
    <Path fill="#9480fc" d="M3 20Q2 14 8 11C10 4 20 2 25 10Q33 10 33 19C36 26 29 32 20 30L12 34L12 30Q3 29 3 20Z"/>
    <Path fill="#b9b1ff" d="M3 19Q2 13 8 11C10 4 20 2 25 10Q33 10 33 19C33 30 4 30 3 19Z"/>
    <Path fill="#18213c" d="M8 18C8 10 28 10 28 18C28 27 8 27 8 18Z"/>
    <Ellipse cx="14" cy="18" rx="1.65" ry="3.2" fill="#bffaff"/>
    <Ellipse cx="22" cy="18" rx="1.65" ry="3.2" fill="#bffaff"/>
    <Path fill="#cef76b" d="M29 0Q30 5 35 6Q30 7 29 12Q28 7 23 6Q28 5 29 0Z"/>
  </Svg>;
}
