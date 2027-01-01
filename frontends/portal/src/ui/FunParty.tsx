import React, {useEffect, useRef, useState} from 'react';
import {AccessibilityInfo, Animated, Easing, Platform, View} from 'react-native';

const stickers = [
  require('../../assets/fun-kitten.png'),
  require('../../assets/fun-puppies.png'),
  require('../../assets/fun-unicorn.png'),
];
export const candy = ['#ff88bf', '#ffb564', '#ffe85b', '#77f6bb', '#6deaff', '#c9a5ff'];

// A short dance on arrival. Leave the controls and the board stationary.
export function FunParty({compact = false}: {compact?: boolean}) {
  const beat = useRef(new Animated.Value(0)).current;
  const [reduced, setReduced] = useState(true);
  useEffect(() => {
    let live = true;
    AccessibilityInfo.isReduceMotionEnabled().then(value => {
      if (live) setReduced(value);
    }).catch(() => {});
    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduced);
    return () => {live = false; sub.remove();};
  }, []);
  useEffect(() => {
    if (reduced) return;
    const dance = Animated.loop(Animated.timing(beat, {
      toValue: 1, duration: 1200, easing: Easing.linear,
      useNativeDriver: Platform.OS !== 'web', isInteraction: false,
    }), {iterations: 3});
    dance.start();
    return () => {dance.stop(); beat.setValue(0);};
  }, [beat, reduced]);

  const height = compact ? 80 : 124;
  return <View testID={compact ? 'fun-preview' : 'fun-party'} pointerEvents="none"
    accessibilityElementsHidden importantForAccessibility="no-hide-descendants" aria-hidden
    style={{height, borderRadius: 22, overflow: 'hidden', backgroundColor: '#57319c', alignItems: 'center'}}>
    {Array.from({length: compact ? 12 : 32}, (_, i) =>
      <View key={i} style={{position: 'absolute', left: `${(i * 37 + 2) % 99}%`,
        top: height * (.08 + (i * 29 % 81) / 100), width: 5, height: i % 3 ? 11 : 5,
        borderRadius: 3, backgroundColor: candy[i % candy.length],
        transform: [{rotate: (i * 71 + 20) + 'deg'}]}}/>)}
    <View style={{width: '100%', maxWidth: height * 4, flexDirection: 'row', alignItems: 'center', flex: 1}}>
      {stickers.map((source, i) => {
        const center = i === 1;
        const inputRange = [0, .125, .25, .375, .5, .625, .75, .875, 1];
        const hop = beat.interpolate({inputRange, outputRange: center ?
          [0, -8, 0, 0, 0, -8, 0, 0, 0] : [0, 0, 0, -5, 0, 0, 0, -5, 0]});
        const tilt = beat.interpolate({inputRange, outputRange: center ?
          ['0deg','-5deg','0deg','0deg','0deg','5deg','0deg','0deg','0deg'] :
          ['0deg','0deg','0deg','6deg','0deg','0deg','0deg','-6deg','0deg']});
        return <Animated.Image key={i} accessible={false} resizeMode="contain" source={source}
          style={{flex: center ? 1.3 : 1, height: height - (center ? 18 : 26), transform: [{translateY: hop}, {rotate: tilt}]}}/>;
      })}
    </View>
  </View>;
}
