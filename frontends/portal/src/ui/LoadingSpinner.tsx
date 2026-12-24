import React from 'react';
import {ActivityIndicator} from 'react-native';
import {t} from '../platform/i18n';

export function LoadingSpinner({color, decorative=false, label, testID='loading-spinner'}: {color?: string; decorative?: boolean; label?:string; testID?:string}) {
  return <ActivityIndicator testID={testID} size="small" color={color}
    accessible={!decorative} aria-hidden={decorative} accessibilityRole="progressbar" accessibilityLabel={decorative?undefined:label??t('ui.state.loading',{},'Loading…')}/>;
}
