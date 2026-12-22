import React, {useEffect, useState} from 'react';
import {Image, Platform, StyleSheet, View, type ImageProps} from 'react-native';

// Static images share the server's visitor queue. A tab switch can mount
// 25 different frames at once. Leave room for the preview and other reads.
const waiting = new Set<() => void>();
let loading = 0;

function startNext() {
  if (loading >= 3) return;
  const next = waiting.values().next().value;
  if (!next) return;
  waiting.delete(next);
  loading++;
  next();
}

function WebGridImage(props: ImageProps) {
  const [finish, setFinish] = useState<() => void>();
  useEffect(() => {
    let done = false;
    const start = () => setFinish(() => release);
    function release() {
      // A filter can remove an image either before or after it starts.
      // A completed image will also run cleanup when its card unmounts.
      if (done) return;
      done = true;
      if (!waiting.delete(start)) loading--;
      startNext();
    }
    waiting.add(start);
    startNext();
    return release;
  }, []);
  if (!finish) {
    const {width,height,borderRadius,position,top,left} = StyleSheet.flatten(props.style) || {};
    return <View pointerEvents="none" style={{width,height,borderRadius,position,top,left,backgroundColor:'#ffffff10'}}/>;
  }
  return <Image {...props} onLoadEnd={() => {
    finish();
    props.onLoadEnd?.();
  }}/>;
}

export const StoreGridImage = Platform.OS === 'web' ? WebGridImage : Image;
