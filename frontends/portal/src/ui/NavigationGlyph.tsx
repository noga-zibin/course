import React from 'react';
import Svg,{Path} from 'react-native-svg';
import {colors} from './components';

const paths={
  chevronDown:'m5 9 7 7 7-7',
  chevronUp:'m5 15 7-7 7 7',
  analytics:'M3 3v18h18M6 15l5-6 4 4 6-9',
  build:'M3 16h18v4H3Zm2 0 4 4m2-4 4 4m2-4 4 4M5 20v2m14-2v2M4 13v-2a8 8 0 0 1 5-7m6 0a8 8 0 0 1 5 7v2M9 7V3h6v4M2 13h20',
  share:'M12 15V3m-5 5 5-5 5 5M5 13v7h14v-7',
  back:'m10 5-7 7 7 7M4 12h17',
  forward:'m14 5 7 7-7 7M20 12H3',
  trash:'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  leave:'M11 4H4v16h7m3-12 5 4-5 4m-6-4h11',
  flag:'M5 21V3c5-4 9 4 14 0v10c-5 4-9-4-14 0',
  info:'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20Zm0-11v6m0-10h.01',
  help:'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm-3-12a3 3 0 1 1 5 2.2c-1.7 1-2 1.4-2 3m0 2.7h.01',
  sound:'M3 9h4l5-5v16l-5-5H3Zm13-1a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
  muted:'M3 9h4l5-5v16l-5-5H3Zm13 1 5 5m0-5-5 5',
  doubleCheck:'m2 12 4 4L17 5m-7 9 3 3L23 7',
  bellOff:'M3 3l18 18M7 7c-1 2-1 4-1 6l-2 4h12M11 3a6 6 0 0 1 7 6c0 2 0 4 1 6M10 20h4',
  check:'m4 12 5 5L20 6',
  play:'m6 3 15 9-15 9Z',

  plus:'M12 5v14M5 12h14',
  close:'m6 6 12 12M18 6 6 18',
  video:'M3 6h12v12H3ZM15 10l6-4v12l-6-4Z',
  incoming:'M19 5 5 19M5 7v12h12',
  outgoing:'M5 19 19 5M7 5h12v12',
  callInfo:'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20ZM5.5 12s2.4-3.7 6.5-3.7 6.5 3.7 6.5 3.7-2.4 3.7-6.5 3.7S5.5 12 5.5 12Zm8 0a1.5 1.5 0 1 0-3 0 1.5 1.5 0 0 0 3 0Z',
  earlier:'M3 10a9 9 0 1 1 1 7M3 4v6h6m3-3v6l3 2',
  record:'M3 10a9 9 0 1 1 1 7M3 4v6h6m3-3v6l3 2',
  chats:'M20.5 11a7.8 7.8 0 0 1-8 7.5 9 9 0 0 1-3.5-.7L4 20l1-4.5A7 7 0 0 1 3.5 11a8.5 8.5 0 0 1 17 0Z',
  calls:'M6 3 9 2.8l2 5-2.5 2a14 14 0 0 0 5.7 5.7l2-2.5 5 2-.2 3c-.2 2-1.8 3-3.6 2.8C10.8 20 4 13.2 3.2 6.6 3 4.8 4 3.2 6 3Z',
  games:'M7 6h10c2 0 3 2 3.5 4.5l1 5c.5 3-1.7 4.3-3.6 2.5L15 15H9l-2.9 3c-1.9 1.8-4.1.5-3.6-2.5l1-5C4 8 5 6 7 6ZM8 9v4m-2-2h4m6-1h.1m2 2h.1',
  matches:'M3 4l4 1 11 11-2 2L5 7 3 4Zm18 0-4 1-4 4m-4 4-3 3 2 2 3-3m2 3 5-5m-12 0 5 5m6-1 4 4M7 17l-4 4',
  notifications:'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4',
  account:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-2a8 8 0 0 1 16 0v2',
  store:'M4 8h16l-1.5 12h-13L4 8Zm4 0a4 4 0 0 1 8 0',
  'daily-seed':'M4 6h16v15H4ZM8 3v5m8-5v5M4 10h16m-11 6 2 2 4-5',
  streak:'M13 2c1 5-4 6-3 10l-3-3c-5 7-2 13 5 13s11-8 4-15c1 4-1 5-2 6 1-4 1-7-1-11Z',
  leaderboard:'M4 20v-6m5.5 6V5M15 20v-9M3 20h18',
};
type Icon=keyof typeof paths;
export function NavigationGlyph({kind,color=colors.text,size=22}:{kind:Icon;color?:string;size?:number}){
  return <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden><Path d={paths[kind]}/></Svg>;
}

