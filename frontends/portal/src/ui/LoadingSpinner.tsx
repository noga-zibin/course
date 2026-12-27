import React from 'react';
import {ActivityIndicator, StyleSheet, Text} from 'react-native';
import {copyText, t} from '../platform/i18n';

export function LoadingSpinner({color, decorative=false, label, testID='loading-spinner'}: {color?: string; decorative?: boolean; label?:string; testID?:string}) {
  return <ActivityIndicator testID={testID} size="small" color={color}
    accessible={!decorative} aria-hidden={decorative} accessibilityRole="progressbar" accessibilityLabel={decorative?undefined:label??t('ui.state.loading',{},'Loading…')}/>;
}

export function BoardInputPending({compact = false}: {compact?: boolean}) {
  const label = copyText('Loading game board');
  return <Text testID="board-input-pending" accessibilityRole="progressbar" accessibilityLabel={label} accessibilityLiveRegion="polite"
    numberOfLines={1} style={styles.pending}>
    {compact ? t('ui.state.loading', {}, 'Loading…') : label}
  </Text>;
}

const styles = StyleSheet.create({
  pending: {flexShrink: 1, minWidth: 0, fontSize: 11, lineHeight: 13, color: '#d7e0ed'},
});
