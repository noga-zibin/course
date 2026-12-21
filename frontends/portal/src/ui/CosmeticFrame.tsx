import React, {type ReactNode,useEffect,useRef,useState} from 'react';
import {StoreGridImage} from './StoreGridImage';
import {AccessibilityInfo,Animated,Image,Platform,StyleSheet,View, type ImageSourcePropType, type StyleProp, type ViewStyle} from 'react-native';

type FrameFit={left:number;top:number;width:number;height:number;diameter:number};
const FIT:Record<string,FrameFit>=require('../../assets/frames/fit.json');
const ART:Record<string,ImageSourcePropType>={
  bronze:require('../../assets/frames/bronze-cartoon-v2.png'),
  linen:require('../../assets/frames/linen-cartoon-v2.png'),
  rope:require('../../assets/frames/rope-cartoon-v2.png'),
  mint:require('../../assets/frames/mint-cartoon-v2.png'),
  ink:require('../../assets/frames/ink-cartoon-v2.png'),
  silver:require('../../assets/frames/silver-cartoon-v2.png'),
  blossom:require('../../assets/frames/blossom-cartoon-v2.png'),
  bamboo:require('../../assets/frames/bamboo-cartoon-v2.png'),
  tide:require('../../assets/frames/tide-cartoon-v2.png'),
  honey:require('../../assets/frames/honey-cartoon-v2.png'),
  gold:require('../../assets/frames/gold-cartoon-v2.png'),
  frost:require('../../assets/frames/frost-cartoon-v1.png'),
  flame:require('../../assets/frames/flame-cartoon-v1.png'),
  aurora:require('../../assets/frames/aurora-cartoon-v2.png'),
  storm:require('../../assets/frames/storm-cartoon-v2.png'),
  platinum:require('../../assets/frames/platinum-cartoon-v2.png'),
  orbit:require('../../assets/frames/orbit-cartoon-v1.png'),
  eclipse:require('../../assets/frames/eclipse-cartoon-v2.png'),
  phoenix:require('../../assets/frames/phoenix-cartoon-v2.png'),
  dragon:require('../../assets/frames/dragon-cartoon-v2-clean.png'),
  'crystal-bloom':require('../../assets/frames/crystal-bloom-cartoon-v1.png'),
  'lunar-moth':require('../../assets/frames/lunar-moth-cartoon-v2.png'),
  'koi-current':require('../../assets/frames/koi-current-cartoon-v1.png'),
  'cloud-castle':require('../../assets/frames/cloud-castle-cartoon-v1.png'),
  'enchanted-ivy':require('../../assets/frames/enchanted-ivy-cartoon-v1.png'),
};

// Artwork is static PNG. Its measured opening is aligned to one circular avatar
// size across the collection; only the border art receives aspect correction.
export function CosmeticFrame({id,size,style,children,shopPreview}:{id?:string;size:number;shopPreview?:'grid'|'look';style?:StyleProp<ViewStyle>;children?:ReactNode}){
  const phase=useRef(new Animated.Value(0)).current;
  const [reduced,setReduced]=useState(true);
  const moving=['frame-flame','frame-orbit','frame-eclipse','frame-phoenix','frame-dragon'].includes(id||'')&&size>=44;
  useEffect(()=>{if(!moving)return;let active=true;AccessibilityInfo.isReduceMotionEnabled().then(value=>{if(active)setReduced(value);}).catch(()=>{});const sub=AccessibilityInfo.addEventListener('reduceMotionChanged',setReduced);return()=>{active=false;sub.remove();};},[moving]);
  useEffect(()=>{phase.setValue(0);if(!moving||reduced)return;const loop=Animated.loop(Animated.sequence([Animated.timing(phase,{toValue:1,duration:id==='frame-flame'?1400:2600,useNativeDriver:Platform.OS!=='web',isInteraction:false}),Animated.timing(phase,{toValue:0,duration:2200,useNativeDriver:Platform.OS!=='web',isInteraction:false})]));loop.start();return()=>loop.stop();},[id,moving,reduced,phase]);
  const kind=id?.replace('frame-','')||'';
  const source=ART[kind],fit=FIT[kind];
  const framed=Boolean(source&&fit);
  // Slight overlap beneath the rim prevents a dark seam at fractional sizes.
  const diameter=framed?fit.diameter+.014:1;
  const pictureSize=size*diameter;
  // Clip only metal shop previews at the outer rim. The avatar and frame keep
  // the same registration used for an equipped frame.
  const clipMetal = shopPreview && ['bronze','silver','gold'].includes(kind);
  const inset = clipMetal ? size * 0.145 : 0;
  const artSize = size - 2*inset;
  const FrameImage = shopPreview === 'grid' ? StoreGridImage : Image;
  return <View testID={id?`cosmetic-frame-${id}`:undefined} style={[{width:size,height:size,flexShrink:0},style]}>
    <View testID="cosmetic-avatar-circle" style={[s.picture,{left:(size-pictureSize)/2,top:(size-pictureSize)/2,width:pictureSize,height:pictureSize,borderRadius:pictureSize/2}]}>
      <View style={{width:'100%',height:'100%',transform:framed?[{scale:1.19}]:[]}}>{children}</View>
    </View>
    {framed&&<View pointerEvents="none" style={[StyleSheet.absoluteFill,clipMetal&&{
      top:inset,left:inset,right:inset,bottom:inset,borderRadius:artSize/2,overflow:'hidden'
    }]}><FrameImage testID={`cosmetic-frame-art-${kind}`} source={source} pointerEvents="none" accessible={false} resizeMode="stretch"
      style={{position:'absolute',left:size*fit.left-inset,top:size*fit.top-inset,width:size*fit.width,height:size*fit.height}}/></View>}
    {moving&&!reduced&&<View testID="cosmetic-frame-motion" pointerEvents="none" accessible={false} style={StyleSheet.absoluteFill}>
      {[[.5,.13],[.84,.43],[.74,.78],[.28,.82],[.14,.4]].map(([x,y],index)=><Animated.View key={index} style={{position:'absolute',left:size*x-2,top:size*y-2,width:Math.max(2,size*.026),height:Math.max(3,size*.035),borderRadius:3,backgroundColor:id==='frame-flame'||id==='frame-phoenix'?'#ffc96f':id==='frame-dragon'?'#b6edbb':'#e3d8ff',opacity:phase.interpolate({inputRange:[0,1],outputRange:index%2?[.85,.15]:[.15,.85]}),transform:[{translateY:phase.interpolate({inputRange:[0,1],outputRange:[0,-size*.045]})},{rotate:'35deg'}]}}/>)}
    </View>}
  </View>;
}
const s=StyleSheet.create({picture:{position:'absolute',overflow:'hidden',backgroundColor:'#f8f3e7'}});
