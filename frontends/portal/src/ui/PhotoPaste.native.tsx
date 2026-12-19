import React from 'react';
import {requireNativeViewManager} from 'expo-modules-core';
import {Platform,View,type ViewProps} from 'react-native';
import type {PhotoPasteProps} from './PhotoPaste';

type Photo = {uri:string;name:string;mime:string;size:number};
const PasteView=requireNativeViewManager<ViewProps & {
  onPhotoPaste:(event:{nativeEvent:Photo})=>void; onPasteError:()=>void;
}>('ChatPhotoPaste');

export function PhotoPaste({children,onPhoto,onError}:PhotoPasteProps) {
  return <PasteView style={{flex:1,minWidth:120}} onPhotoPaste={event=>onPhoto(event.nativeEvent)}
    onPasteError={onError}>
    {/* ExpoView is a horizontal LinearLayout on Android. Keep the editor
        inside a Yoga-managed view so it cannot be remeasured at hint width. */}
    {Platform.OS==='android'
      ? <View collapsable={false} style={{flex:1,alignSelf:'stretch'}}>{children}</View>
      : children}
  </PasteView>;
}
