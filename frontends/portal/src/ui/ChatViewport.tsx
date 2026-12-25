import React, {type ReactNode} from 'react';
import {KeyboardAvoidingView, Platform} from 'react-native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';

export const CHAT_SPLIT_WIDTH=820;
export const CHAT_INBOX_WIDTH=330;
export const CHAT_BAR_HEIGHT=62;
export const CHAT_DAY_HEIGHT=36;

export function ChatViewport({children, callHeight, keyboardEnabled=true, topOffset=0}: {children: ReactNode; callHeight: number; keyboardEnabled?:boolean; topOffset?:number}) {
  const insets = useSafeAreaInsets();
  // The parent starts below the safe area. Native platforms report the keyboard in screen
  // coordinates, while KeyboardAvoidingView measures relative to that parent.
  // Android edge-to-edge windows may keep their full height. Padding uses
  // only the remaining overlap when the OS already resized the window.
  return <KeyboardAvoidingView testID={keyboardEnabled?"chat-viewport":undefined} enabled={keyboardEnabled && Platform.OS !== 'web'}
    behavior="padding" keyboardVerticalOffset={insets.top+topOffset}
    style={{flex:1, minWidth:0, minHeight:0, marginBottom:Platform.OS === 'web' ? callHeight : 0}}>
    {children}
  </KeyboardAvoidingView>;
}
