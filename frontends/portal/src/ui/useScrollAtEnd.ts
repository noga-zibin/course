import {useCallback, useRef} from 'react';
import type {ComponentRef} from 'react';
import type {NativeScrollEvent, NativeSyntheticEvent, ScrollView} from 'react-native';

/** Open at the end and keep it visible until the reader scrolls away. */
export function useScrollAtEnd() {
  const ref = useRef<ComponentRef<typeof ScrollView>>(null);
  const atEnd = useRef(true);
  const lastOffset = useRef(0);
  const alignEnd = useCallback(() => {
    if (atEnd.current) ref.current?.scrollToEnd({animated: false});
  }, []);
  const onScroll = useCallback(({nativeEvent}: NativeSyntheticEvent<NativeScrollEvent>) => {
    const {contentOffset, contentSize, layoutMeasurement} = nativeEvent;
    // A delayed scroll event can see the newly appended bubble before the layout callback.
    // Only scrolling up should stop following the end.
    if (contentSize.height - layoutMeasurement.height - contentOffset.y <= 32) atEnd.current = true;
    else if (contentOffset.y < lastOffset.current) atEnd.current = false;
    lastOffset.current = contentOffset.y;
  }, []);

  return {ref, onLayout: alignEnd, onContentSizeChange: alignEnd, onScroll, scrollEventThrottle: 16};
}
