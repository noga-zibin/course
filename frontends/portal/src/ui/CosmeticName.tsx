import React, {type ReactNode, useEffect, useRef, useState} from 'react';
import {AccessibilityInfo, Animated, Platform, Text, type StyleProp, type TextStyle} from 'react-native';
import {colors} from './components';

// Native Text has no background-clip. Keep a single accessible, truncatable
// line and distribute the effect colors over whole graphemes.
const gradients: Record<string, string[]> = {
  'effect-sunset':['#fff2cc','#ffa77e','#ee9ac8','#ffcd96'],
  'effect-arcade':['#91eac3','#d3ffe7','#91eac3'],
  'effect-pulse':['#a3b9ed','#f2d7ff','#ffffff','#94e7de','#b19adf'],
  'effect-royal':['#efc76c','#fff2bf','#bb8c40','#fce4a4'],
  'effect-aurora':['#84e6c3','#9ec9f5','#d4acf0','#8be8cc'],
  'effect-inferno':['#ff9169','#ffe2a4','#fff7db','#ed8845'],
  'effect-cosmic':['#a5b7ee','#e5c2f3','#ffffff','#a2ebed','#c9b6ef'],
  'effect-moonstone':['#fff5c9','#d0c3f5','#ad9bda','#eee5ff'],
  'effect-opal':['#a0e4d6','#f9e7cb','#d8b7ed','#b4dbf2','#f5d7df'],
  'effect-rose-quartz':['#fff0ee','#f2b5c8','#eab2d6','#ffd7d5'],
  'effect-jade':['#e6ffe1','#8fdcb8','#a4e8bd','#d9f9bf'],
  'effect-frosted':['#ffffff','#cceafb','#96bddc','#eefaff','#b2d5ec'],
};

function gradientName(name: ReactNode, effect?: string, color?: string) {
  const stops = gradients[effect || ''];
  if (!stops || typeof name !== 'string') return name;
  const parts = typeof Intl.Segmenter === 'function'
    ? Array.from(new Intl.Segmenter().segment(name), part => part.segment)
    : /^[\x20-\x7e]+$/.test(name) ? Array.from(name) : [name];
  if (parts.length < 2) return name;
  const palette = color ? [color, ...stops] : stops;
  return parts.map((part, i) => {
    const at = i * (palette.length - 1) / (parts.length - 1);
    const left = Math.floor(at), mix = at - left;
    const a = parseInt(palette[left].slice(1), 16), b = parseInt(palette[Math.ceil(at)].slice(1), 16);
    const rgb = [16,8,0].map(shift => Math.round(((a >> shift) & 255)*(1-mix) + ((b >> shift) & 255)*mix));
    return <Text key={i} style={{color:'rgb('+rgb.join(',')+')'}}>{part}</Text>;
  });
}

export function CosmeticName({effect,color,children,style,testID,numberOfLines}:{effect?:string;color?:string;children:ReactNode;style?:StyleProp<TextStyle>;testID?:string;numberOfLines?:number}) {
  const phase=useRef(new Animated.Value(0)).current;
  const [reduce,setReduce]=useState(true);
  const moving=['effect-pulse','effect-aurora','effect-inferno','effect-cosmic'].includes(effect||'');
  useEffect(()=>{
    if(!moving)return;
    let active=true;
    AccessibilityInfo.isReduceMotionEnabled().then(value=>{if(active)setReduce(value);}).catch(()=>{});
    const sub=AccessibilityInfo.addEventListener('reduceMotionChanged',setReduce);
    return()=>{active=false;sub.remove();};
  },[moving]);
  useEffect(()=>{
    phase.setValue(0);
    if(!moving||reduce)return;
    const anim=Animated.loop(Animated.sequence([
      Animated.timing(phase,{toValue:1,duration:2400,useNativeDriver:false,isInteraction:false}),
      Animated.timing(phase,{toValue:0,duration:2400,useNativeDriver:false,isInteraction:false}),
    ]));
    anim.start();return()=>anim.stop();
  },[effect,moving,reduce,phase]);
  const serif=Platform.OS==='android'?'serif':'Georgia';
  const mono=Platform.OS==='ios'?'Menlo':'monospace';
  const shadow=(tint:string,radius:number,x=0,y=0):TextStyle=>({textShadowColor:tint,textShadowRadius:radius,textShadowOffset:{width:x,height:y}});
  const styles:Record<string,TextStyle>={
    'effect-serif':{fontFamily:serif,fontWeight:'600',letterSpacing:.3},
    'effect-rounded':{fontFamily:'sans-serif',fontWeight:'900',letterSpacing:-.4},
    'effect-shadow':{...shadow('#030712',1,2,3),fontWeight:'900',letterSpacing:.4},
    'effect-signature':{fontFamily:serif,fontStyle:'italic',fontWeight:'600',letterSpacing:.3},
    'effect-typewriter':{fontFamily:mono,fontWeight:'500',letterSpacing:-.5,color:color||'#e4dcc7'},
    'effect-spaced':{letterSpacing:2.4,fontWeight:'500'},
    'effect-outline':{color:color||'#d7effa',...shadow('#587e9c',1,1,1),fontFamily:serif,letterSpacing:.7},
    'effect-glow':{...shadow(color||'#bda8ff',9)},
    'effect-neon':{color:color||'#a7fff0',...shadow(color||'#32c8c0',14),fontWeight:'500',letterSpacing:.8},
    'effect-sunset':{color:color||'#ffc192',...shadow('#bf4c88',1,0,3),fontStyle:'italic',fontWeight:'900',letterSpacing:.4},
    'effect-arcade':{fontFamily:mono,color:color||'#ffe19a',fontWeight:'900',...shadow('#b36d38',0,2,2)},
    'effect-electric':{color:color||'#d0e9ff',fontWeight:'900',fontStyle:'italic',...shadow('#6c73e8',0,-2,2),letterSpacing:.5},
    'effect-moonstone':{fontFamily:serif,fontWeight:'700',letterSpacing:.7,color:color||'#ded0f6',...shadow('#76618f',1,0,1)},
    'effect-opal':{fontStyle:'italic',fontWeight:'600',letterSpacing:.5,color:color||'#c5e7df',...shadow('#b7a3d0',4)},
    'effect-rose-quartz':{fontWeight:'900',letterSpacing:.4,color:color||'#f5c7dc',...shadow('#8e4e77',0,0,2)},
    'effect-jade':{fontFamily:serif,fontWeight:'700',letterSpacing:1.2,color:color||'#b1e9c8',...shadow('#316e5a',0,0,1)},
    'effect-frosted':{fontWeight:'800',letterSpacing:.6,color:color||'#e0f4ff',...shadow('#7499b7',3,0,2)},
    'effect-pulse':{color:color||'#e0d5ff',...shadow(color||'#bda8ff',10),letterSpacing:.9},
    'effect-royal':{fontFamily:serif,letterSpacing:1.1,color:color||'#ffe1a0',...shadow('#b49045',4,0,1),fontWeight:'700'},
    'effect-aurora':{color:color||'#9bf4d5',...shadow('#7b83cf',10),letterSpacing:.7},
    'effect-inferno':{fontFamily:serif,fontStyle:'italic',color:color||'#ffd59c',...shadow('#ed7547',10,0,-2)},
    'effect-cosmic':{fontFamily:mono,fontWeight:'700',letterSpacing:1,color:color||'#b9dfff',...shadow('#916dd7',10)},
  };
  const content=React.useMemo(()=>gradientName(children,effect,color),[children,effect,color]);
  const animatedTint=effect==='effect-aurora'?['#9bf4d5','#cca9ff']:effect==='effect-inferno'?['#ffde9e','#ff9169']:['#b9dfff','#e0b4ff'];
  return <Animated.Text testID={testID} numberOfLines={numberOfLines} style={[
    {color:color||colors.text,fontWeight:'700'},style,styles[effect||''],
    moving&&!reduce&&(effect==='effect-pulse'?{opacity:phase.interpolate({inputRange:[0,1],outputRange:[1,.65]})}:{textShadowColor:phase.interpolate({inputRange:[0,1],outputRange:animatedTint})}),
  ]}>{content}</Animated.Text>;
}
