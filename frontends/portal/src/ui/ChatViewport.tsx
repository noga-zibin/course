import React, {type ReactNode} from 'react';
import {KeyboardAvoidingView, Platform} from 'react-native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';

export function ChatViewport({children, callHeight}: {children: ReactNode; callHeight: number}) {
  const insets = useSafeAreaInsets();
  // The parent starts below the safe area. iOS reports the keyboard in screen
  // coordinates, while KeyboardAvoidingView measures relative to that parent.
  return <KeyboardAvoidingView testID="chat-viewport" enabled={Platform.OS === 'ios'}
    behavior={Platform.OS === 'ios' ? 'padding' : undefined} keyboardVerticalOffset={insets.top}
    style={{flex:1, minWidth:0, minHeight:0, marginBottom:Platform.OS === 'web' ? callHeight : 0}}>
    {children}
  </KeyboardAvoidingView>;
}
