import React, {createContext, memo, useContext, useEffect, useMemo, useState} from 'react';
import {AccessibilityInfo, Animated, AppState, Easing, Platform, StyleSheet, Text, View, useWindowDimensions} from 'react-native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {tokenCountLabel} from '../platform/i18n';
import {useTopDialog} from './bugModal';
import {foreground} from './useLiveUpdates';

const duration = 3000;
const RewardContext = createContext<React.ReactNode>(null);

// Keep a single clock above navigation. A native Modal is a separate window,
// so the visible layer follows the top dialog as it opens or closes.
export function TokenRewardProvider({reward, finish, children}: {
  reward?: {id: number; amount: number};
  finish: (id: number) => void;
  children: React.ReactNode;
}) {
  const [reduced, setReduced] = useState<boolean>();
  const [active, setActive] = useState(foreground);
  useEffect(() => {
    let live = true;
    AccessibilityInfo.isReduceMotionEnabled().then(value => {
      if (live) setReduced(value);
    }).catch(() => { if (live) setReduced(true); });
    const motion = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduced);
    const update = () => setActive(foreground());
    const app = AppState.addEventListener('change', update);
    if (Platform.OS === 'web') document.addEventListener('visibilitychange', update);
    return () => {
      live = false;
      motion?.remove();
      app?.remove();
      if (Platform.OS === 'web') document.removeEventListener('visibilitychange', update);
    };
  }, []);

  const id = reward?.id;
  const started = useMemo(() => Date.now(), [id, active, reduced]);
  const label = reward ? '+' + tokenCountLabel(reward.amount) : '';
  useEffect(() => {
    if (id === undefined || !active || reduced === undefined) return;
    if (Platform.OS === 'ios') AccessibilityInfo.announceForAccessibility(label);
    const timer = setTimeout(() => finish(id), duration);
    return () => clearTimeout(timer);
  }, [id, label, active, reduced, finish]);

  const layer = useMemo(() => id !== undefined && active && reduced !== undefined
    ? <Celebration key={id} label={label} started={started} reduced={reduced}/> : null,
  [id, label, active, reduced, started]);
  return <RewardContext.Provider value={layer}>{children}<TokenRewardLayer/></RewardContext.Provider>;
}

export function TokenRewardLayer({dialog}: {dialog?: symbol}) {
  const layer = useContext(RewardContext);
  return useTopDialog() === dialog ? <>{layer}</> : null;
}

const palette = ['#ffca42', '#70d5ff', '#ff85b7', '#c6f432', '#bda8ff', '#fff5c7'];

const Celebration = memo(function Celebration({label, started, reduced}: {
  label: string; started: number; reduced: boolean;
}) {
  const progress = useMemo(() => new Animated.Value(0), [started]);
  useEffect(() => {
    if (reduced) return;
    const elapsed = Math.min(duration, Math.max(0, Date.now() - started));
    progress.setValue(elapsed / duration);
    const animation = Animated.timing(progress, {
      toValue: 1, duration: duration - elapsed, easing: Easing.linear,
      isInteraction: false, useNativeDriver: Platform.OS !== 'web',
    });
    animation.start();
    return () => animation.stop();
  }, [progress, reduced, started]);
  const {width, height} = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const spread = Math.min(360, width * .48);
  const fall = Math.min(420, height * .52);
  const pop = reduced ? null : {
    opacity: progress.interpolate({inputRange: [0, .045, .88, 1], outputRange: [0, 1, 1, 0]}),
    transform: [
      {translateY: progress.interpolate({inputRange: [0, .085, .14, .88, 1], outputRange: [22, -5, 0, 0, -18]})},
      {scale: progress.interpolate({inputRange: [0, .085, .14, 1], outputRange: [.62, 1.09, 1, 1]})},
    ],
  };
  return <View pointerEvents="none" style={[StyleSheet.absoluteFill, {zIndex: 1000, overflow: 'hidden'}]}>
    <View style={{alignItems: 'center', marginTop: insets.top + Math.min(106, height * .13)}}>
      {!reduced && <View testID="token-confetti" style={s.origin}>
        {Array.from({length: 36}, (_, i) => {
          const side = i % 2 ? 1 : -1;
          const x = side * spread * (.12 + (i * 7 % 19) / 21);
          const lift = 36 + (i * 29 % 83);
          const delay = i % 5 * .009;
          const end = .48 + (i * 13 % 23) / 100;
          const arc = [delay, .105 + delay, .205 + delay, .33 + delay, end];
          return <Animated.View key={i} style={{
            position: 'absolute', width: i % 3 ? 7 : 9, height: i % 3 ? 14 : 9,
            borderRadius: i % 3 ? 2 : 5, backgroundColor: palette[i % palette.length],
            opacity: progress.interpolate({inputRange: [delay, delay + .025, end - .13, end], outputRange: [0, 1, 1, 0]}),
            transform: [
              {translateX: progress.interpolate({inputRange: arc, outputRange: [0, x * .5, x * .77, x * .9, x]})},
              {translateY: progress.interpolate({inputRange: arc, outputRange: [0, -lift * .87, -lift, -lift * .5, fall]})},
              {rotate: progress.interpolate({inputRange: [0, end], outputRange: [i * 37 + 'deg', (i * 37 + side * 540) + 'deg']})},
              {scaleX: progress.interpolate({inputRange: arc, outputRange: [1, .32, 1, .38, 1]})},
            ],
          }}/>;
        })}
      </View>}
      <Animated.View style={[s.badge, pop]}>
        <View style={s.coin} accessible={false}>
          <Text allowFontScaling={false} style={s.star} accessibilityElementsHidden importantForAccessibility="no">★</Text>
        </View>
        <Text testID="token-reward" accessibilityLiveRegion="polite" style={s.amount}>{label}</Text>
      </Animated.View>
    </View>
  </View>;
});

const s = StyleSheet.create({
  origin: {position: 'absolute', top: 30, width: 0, height: 0},
  badge: {flexDirection: 'row', alignItems: 'center', gap: 12, maxWidth: '94%', paddingVertical: 10,
    paddingLeft: 12, paddingRight: 22, backgroundColor: '#171c2a', borderWidth: 2, borderColor: '#ffdb75',
    borderRadius: 36, elevation: 9, shadowColor: '#000', shadowOffset: {width: 0, height: 5}, shadowOpacity: .3, shadowRadius: 10},
  coin: {width: 38, height: 38, alignItems: 'center', justifyContent: 'center', borderRadius: 19,
    backgroundColor: '#ffbf2d', borderWidth: 3, borderColor: '#ffea99', borderBottomColor: '#d68112'},
  star: {fontSize: 24, lineHeight: 29, color: '#8d4a08'},
  amount: {flexShrink: 1, fontSize: 28, fontWeight: '900', color: '#fff2bf', textAlign: 'center'},
});
