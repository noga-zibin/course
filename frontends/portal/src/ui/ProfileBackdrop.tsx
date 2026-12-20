import React,{type ReactNode} from 'react';
import {Image,Pressable,StyleSheet,View,type StyleProp,type ViewStyle} from 'react-native';

// Only the profile card receives a background, never the page or game table.
export function ProfileBackdrop({picture,children,style,shade=false,onPress,label}:{
  picture?:string;children:ReactNode;style?:StyleProp<ViewStyle>;shade?:boolean;onPress?:()=>void;label?:string;
}){
  const backdropStyle:StyleProp<ViewStyle>=[{position:'relative',overflow:'hidden',borderRadius:12},style];
  const content=<>
    {picture&&<Image testID="profile-backdrop-image" source={{uri:picture}} accessible={false} resizeMode="cover" style={StyleSheet.absoluteFill}/>}
    {picture&&shade&&<View pointerEvents="none" style={[StyleSheet.absoluteFill,{backgroundColor:'rgba(10,17,30,.68)'}]}/>}
    {children}
  </>;
  return onPress
    ? <Pressable testID="profile-backdrop" style={backdropStyle} accessibilityRole="button" accessibilityLabel={label} onPress={onPress}>{content}</Pressable>
    : <View testID="profile-backdrop" style={backdropStyle}>{content}</View>;
}
