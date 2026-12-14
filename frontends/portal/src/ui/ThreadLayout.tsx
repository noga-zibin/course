import React, {useEffect, useRef, useState} from 'react';
import {Keyboard, Platform, ScrollView, View} from 'react-native';
import {useScrollAtEnd} from './useScrollAtEnd';

type ComposerLayout = {inputHeight: number; onFocus: () => void};

/** Let the history scroll independently while keeping the composer in view. */
export function ThreadLayout({children, renderComposer, overlay}: {
  children: React.ReactNode;
  renderComposer?: (layout: ComposerLayout) => React.ReactNode;
  overlay?: React.ReactNode;
}) {
  const viewport = useRef<React.ComponentRef<typeof View>>(null);
  const historyScroll = useScrollAtEnd();
  const [keyboardHeight, setKeyboardHeight] = useState<number | null>(null);
  const webHeightBeforeFocus = useRef(0);

  useEffect(() => {
    let version = 0;
    const resize = (bottom: number | null) => {
      const revision = ++version;
      if (bottom === null) {
        setKeyboardHeight(null);
        return;
      }
      viewport.current?.measureInWindow((_x, y, _width, height) => {
        if (version === revision) setKeyboardHeight(Math.max(0, Math.min(height, bottom - y)));
      });
    };
    if (Platform.OS === 'web') {
      const visual = window.visualViewport;
      const change = () => {
        const height = visual?.height ?? window.innerHeight;
        const reduced = webHeightBeforeFocus.current > height + 60;
        resize(reduced ? height + (visual?.offsetTop ?? 0) : null);
      };
      visual?.addEventListener('resize', change);
      visual?.addEventListener('scroll', change);
      window.addEventListener('resize', change);
      return () => {
        version++;
        visual?.removeEventListener('resize', change);
        visual?.removeEventListener('scroll', change);
        window.removeEventListener('resize', change);
      };
    }
    const show = Keyboard.addListener(Platform.OS === 'ios' ? 'keyboardWillShow' : 'keyboardDidShow',
      event => resize(event.endCoordinates.screenY));
    const frame = Platform.OS === 'ios' ? Keyboard.addListener('keyboardWillChangeFrame',
      event => resize(event.endCoordinates.screenY)) : null;
    const hide = Keyboard.addListener('keyboardDidHide', () => resize(null));
    return () => {version++;show.remove();frame?.remove();hide.remove();};
  }, []);

  const onFocus = () => {
    if (Platform.OS === 'web') {
      webHeightBeforeFocus.current = Math.max(window.innerHeight, window.visualViewport?.height ?? 0);
    }
  };
  const inputHeight = keyboardHeight === null ? 96 : Math.max(44, Math.min(120, keyboardHeight - 96));

  return <View ref={viewport} collapsable={false} style={{flex:1,minHeight:0,width:'100%',maxWidth:800,alignSelf:'center'}}>
    <View style={{flex:1,minHeight:0,maxHeight:keyboardHeight??undefined,flexDirection:keyboardHeight===null?'column':'column-reverse',gap:10}}>
      <ScrollView {...historyScroll} testID="conversation-history" style={{flex:1,minHeight:0}} keyboardShouldPersistTaps="handled" contentContainerStyle={{gap:14,paddingBottom:4}}>
        {children}
      </ScrollView>
      {renderComposer&&<View style={{gap:8,flexShrink:0}}>{renderComposer({inputHeight,onFocus})}</View>}
    </View>
    {overlay}
  </View>;
}
