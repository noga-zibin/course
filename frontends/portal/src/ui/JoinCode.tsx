import React, {useEffect, useRef, useState} from 'react';
import {StyleSheet, TextInput, View} from 'react-native';
import * as Clipboard from 'expo-clipboard';
import {Button, Copy, Row, Title, colors} from './components';
import {useApp} from './context';
import {formatActivityTimestamp} from './activity-timestamp';
import {copyText} from '../platform/i18n';
import {joinCodeLive, type JoinCodeData} from '../core/feature-bundle';
import type {Match} from '../core/types';

// Join codes: an 8 character code seats a player in a waiting match. The
// share card slot and the join panel below have fixed heights and stay
// resident in every state; only their content swaps in place. The live code
// is always read back with GET, never cached from a create response (a GET
// with no live code answers code and time fields all null).
export const JOIN_CODE_SHARE_HEIGHT = 112;
export const JOIN_WITH_CODE_HEIGHT = 148;

export function JoinCodeShareCard({matchId}: {matchId: string}) {
  const {p, run, notify} = useApp();
  const [data, setData] = useState<JoinCodeData | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState('');
  const scope = useRef('');
  scope.current = `${p.baseUrl}:${p.account?.id ?? ''}:${matchId}`;

  const load = async () => {
    const own = scope.current;
    try {
      const result: JoinCodeData = await p.actions.request('GET', `/matches/${encodeURIComponent(matchId)}/join-code`);
      if (scope.current === own) {
        setData(result);
        setError('');
      }
    } catch (failure) {
      if (scope.current === own) setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      if (scope.current === own) setLoaded(true);
    }
  };

  useEffect(() => {
    setData(null);
    setLoaded(false);
    setError('');
    void load();
    const timer = setInterval(() => {
      void load();
    }, 30000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [matchId, p.baseUrl, p.account?.id]);

  const live = joinCodeLive(data);
  const mutate = (path: string, method: string) => run(async () => {
    await p.actions.request(method, path);
    await load();
  });

  return <View testID="join-code-share" style={s.shareCard}>
    <Row style={{justifyContent: 'space-between'}}>
      <Title small>{copyText('Join code')}</Title>
      <Row>
        {live
          ? <>
              <Button compact secondary onPress={() => void Clipboard.setStringAsync(data!.code!).then(() => notify(copyText('Join code copied.')))}>{copyText('Copy code')}</Button>
              <Button compact secondary onPress={() => mutate(`/matches/${encodeURIComponent(matchId)}/join-code`, 'POST')}>{copyText('New code')}</Button>
              <Button compact secondary danger onPress={() => mutate(`/matches/${encodeURIComponent(matchId)}/join-code/revoke`, 'POST')}>{copyText('Revoke')}</Button>
            </>
          : <Button compact disabled={!p.account} onPress={() => mutate(`/matches/${encodeURIComponent(matchId)}/join-code`, 'POST')}>{copyText('Create code')}</Button>}
      </Row>
    </Row>
    {error
      ? <Copy small style={{color: colors.error}}>{error}</Copy>
      : live
        ? <>
            <Copy selectable style={s.code}>{data!.code}</Copy>
            <Copy small muted>{data!.expires_at ? copyText('Expires {time}', {time: formatActivityTimestamp(data!.expires_at,p.locale,{style:'deadline'})}) : copyText('No live code. Create one to invite players.')}</Copy>
          </>
        : <Copy small muted>{loaded ? copyText('No live code. Create one to invite players.') : copyText('Loading…')}</Copy>}
  </View>;
}

export function JoinWithCodePanel() {
  const {p, run, openMatch, openAccount} = useApp();
  const [code, setCode] = useState('');
  const [status, setStatus] = useState('');

  const redeem = () => {
    if (!p.account) {
      openAccount();
      return;
    }
    void run(async () => {
      try {
        const match: Match = await p.actions.request('POST', '/join-codes/redeem', {code: code.trim()});
        setStatus(copyText('You joined the match.'));
        await openMatch(match.id, match);
      } catch {
        setStatus(copyText('That code did not work. Check it and try again.'));
      }
    });
  };

  return <View testID="join-with-code" style={s.joinPanel}>
    <Title small>{copyText('Join with a code')}</Title>
    <Row>
      <TextInput
        value={code}
        onChangeText={setCode}
        placeholder={copyText('Enter a join code')}
        placeholderTextColor={colors.muted}
        accessibilityLabel={copyText('Enter a join code')}
        autoCapitalize="characters"
        autoCorrect={false}
        maxLength={16}
        style={s.input}
      />
      <Button compact disabled={!code.trim()} onPress={redeem}>{copyText('Join match')}</Button>
    </Row>
    <Copy small muted>{status}</Copy>
  </View>;
}

const s = StyleSheet.create({
  shareCard: {height: JOIN_CODE_SHARE_HEIGHT, overflow: 'hidden', backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 14, padding: 12, gap: 6},
  joinPanel: {height: JOIN_WITH_CODE_HEIGHT, overflow: 'hidden', backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 14, padding: 12, gap: 10},
  code: {fontSize: 22, fontWeight: '800', letterSpacing: 3, color: colors.text},
  input: {flex: 1, minWidth: 140, backgroundColor: colors.background, color: colors.text, fontSize: 16, borderWidth: 1, borderColor: colors.border, borderRadius: 8, paddingHorizontal: 14, paddingVertical: 10, minHeight: 44},
});
