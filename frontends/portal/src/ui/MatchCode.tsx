import React, {useState} from 'react';
import {Platform, View} from 'react-native';
import * as Clipboard from 'expo-clipboard';
import {matchCodeFromInput} from '../core/links';
import {copyText} from '../platform/i18n';
import {Button, Copy, Field, Row, colors, usePendingAction} from './components';
import {useApp} from './context';

export function MatchCode({code}: {code: string}) {
  const {run, notifyStatus} = useApp();
  const copy = () => run(async () => {
    if (await Clipboard.setStringAsync(code)) notifyStatus(copyText('Match code copied.'));
  });
  return <Row>
    <Copy muted>{copyText('Match code')}</Copy>
    {/* Make wrapping depend on the space available, independent of the letters in the code. */}
    <Copy selectable testID="match-code" style={{direction: 'ltr', fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace',
      fontSize: 21, fontWeight: '800', letterSpacing: 2}}>{code}</Copy>
    <Button compact secondary onPress={copy}>{copyText('Copy code')}</Button>
  </Row>;
}

export function MatchCodeEntry({onOpen}: {onOpen: (code: string) => Promise<void>}) {
  const {p, run} = useApp();
  const [value, setValue] = useState('');
  const [invalid, setInvalid] = useState(false);
  const {pending, perform} = usePendingAction();
  const submit = () => perform(async () => {
    if (!value.trim()) return;
    const code = matchCodeFromInput(value, p.baseUrl);
    if (!code) {
      setInvalid(true);
      return;
    }
    await run(() => onOpen(code));
  });
  return <View style={{gap: 6}}>
    <Row style={{alignItems: 'flex-end'}}>
      <View style={{flexGrow: 1, flexBasis: 160, minWidth: 0}}>
        <Field label={copyText('Match code or link')} value={value} autoCorrect={false}
          autoCapitalize="none" returnKeyType="go" editable={!pending}
          onChangeText={text => {setValue(text); setInvalid(false);}}
          onSubmitEditing={submit} style={{direction: 'ltr'}}/>
      </View>
      <Button disabled={!value.trim()} busy={pending} onPress={submit}>{copyText('Join match')}</Button>
    </Row>
    {invalid && <Copy small accessibilityLiveRegion="polite" style={{color: colors.error}}>
      {copyText('Enter a valid match code or link.')}
    </Copy>}
  </View>;
}
