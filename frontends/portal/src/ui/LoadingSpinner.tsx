import React from 'react';
import {ActivityIndicator} from 'react-native';
import {t} from '../platform/i18n';

export function LoadingSpinner({color, decorative=false}: {color?: string; decorative?: boolean}) {
  return <ActivityIndicator testID="loading-spinner" size="small" color={color}
    accessible={!decorative} aria-hidden={decorative} accessibilityRole="progressbar" accessibilityLabel={decorative?undefined:t('ui.state.loading',{},'Loading…')}/>;
}
