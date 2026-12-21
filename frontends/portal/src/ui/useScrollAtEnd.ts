import {useCallback, useRef} from 'react';
import type {ComponentRef} from 'react';
import type {NativeScrollEvent, NativeSyntheticEvent, ScrollView} from 'react-native';

// A delayed scroll event can already see a taller transcript or a shorter
// viewport. Only moving up should stop following the end.
export function followsEnd(event: NativeScrollEvent, lastOffset: number, following: boolean) {
  const {contentOffset, contentSize, layoutMeasurement} = event;
  if (contentSize.height - layoutMeasurement.height - contentOffset.y <= 32) return true;
  return following && contentOffset.y >= lastOffset;
}

/** Open at the end and keep it visible until the reader scrolls away. */
export function useScrollAtEnd() {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const atEnd = useRef(true);
  const lastOffset = useRef(0);
  const alignEnd = useCallback(() => {
    if (atEnd.current) ref.current?.scrollToEnd({animated: false});
  }, []);
  const onScroll = useCallback(({nativeEvent}: NativeSyntheticEvent<NativeScrollEvent>) => {
    atEnd.current = followsEnd(nativeEvent, lastOffset.current, atEnd.current);
    lastOffset.current = nativeEvent.contentOffset.y;
  }, []);

  return {ref, onLayout: alignEnd, onContentSizeChange: alignEnd, onScroll, scrollEventThrottle: 16};
}
