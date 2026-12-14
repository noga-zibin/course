import React from 'react';
import {requireNativeViewManager} from 'expo-modules-core';
import type {ViewProps} from 'react-native';
import type {PhotoPasteProps} from './PhotoPaste';

type Photo = {uri:string;name:string;mime:string;size:number};
const PasteView=requireNativeViewManager<ViewProps & {
  onPhotoPaste:(event:{nativeEvent:Photo})=>void; onPasteError:()=>void;
}>('ChatPhotoPaste');

export function PhotoPaste({children,onPhoto,onError}:PhotoPasteProps) {
  return <PasteView style={{flex:1,minWidth:120}} onPhotoPaste={event=>onPhoto(event.nativeEvent)}
    onPasteError={onError}>{children}</PasteView>;
}
