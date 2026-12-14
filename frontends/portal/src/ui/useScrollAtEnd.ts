import {useCallback, useRef} from 'react';
import type {ComponentRef} from 'react';
import type {NativeScrollEvent, NativeSyntheticEvent, ScrollView} from 'react-native';

/** Open at the end and keep it visible until the reader scrolls away. */
export function useScrollAtEnd() {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const atEnd = useRef(true);
  const alignEnd = useCallback(() => {
    if (atEnd.current) ref.current?.scrollToEnd({animated: false});
  }, []);
  const onScroll = useCallback(({nativeEvent}: NativeSyntheticEvent<NativeScrollEvent>) => {
    const {contentOffset, contentSize, layoutMeasurement} = nativeEvent;
    atEnd.current = contentSize.height - layoutMeasurement.height - contentOffset.y <= 32;
  }, []);

  return {ref, onLayout: alignEnd, onContentSizeChange: alignEnd, onScroll, scrollEventThrottle: 16};
}
