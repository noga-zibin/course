import React, {useEffect, useState} from 'react';
import {Image, Pressable, StyleSheet, View} from 'react-native';
import {Card, Copy, Notice, Title, colors} from './components';
import {useApp} from './context';
import {copyText} from '../platform/i18n';
import {visibleErrorMessage} from '../core/account-scope';
import type {AvatarCatalogEntry, AvatarPanelData} from '../core/feature-bundle';

const MAX_CHOICES = 9;

function sampleChoices(catalog: AvatarCatalogEntry[]) {
  const current = catalog.find(entry => entry.selected);
  const choices = current ? [current] : [];
  const candidates = catalog.filter(entry => entry.owned && !entry.selected);
  while (choices.length < MAX_CHOICES && candidates.length) {
    const index = Math.floor(Math.random() * candidates.length);
    choices.push(candidates[index]);
    candidates[index] = candidates[candidates.length - 1];
    candidates.pop();
  }
  return choices;
}

// The avatar picker: GET /me/avatar lists the catalog with ownership and the
// current choice; POST /me/avatar persists an owned choice on the account.
export function AvatarPicker() {
  const {p, run} = useApp();
  const [choices, setChoices] = useState<AvatarCatalogEntry[] | null>(null);
  const [error, setError] = useState('');
  const accountId = p.account?.id;

  useEffect(() => {
    let current = true;
    setChoices(null);
    setError('');
    if (!accountId || !p.network) return () => {
      current = false;
    };
    (async () => {
      try {
        const result: AvatarPanelData = await p.actions.request('GET', '/me/avatar');
        if (current) setChoices(sampleChoices(result.catalog));
      } catch (failure) {
        // A completed login invalidates the old request. The new session
        // loads its own catalog even when the linked account ID is unchanged.
        const message = visibleErrorMessage(failure);
        if (current && message !== null) setError(message);
      }
    })();
    return () => {
      current = false;
    };
  }, [accountId, p.baseUrl, p.accountGeneration, p.network]);

  if (!p.account) return null;

  const choose = (pictureUrl: string) => {
    void run(async () => {
      const updated = await p.actions.request('POST', '/me/avatar', {picture_url: pictureUrl});
      setChoices(previous => previous?.map(entry => ({
        ...entry, selected: entry.picture_url === updated.picture_url,
      })) ?? null);
      await p.actions.refreshProfile();
    });
  };

  const absolute = (path: string): string => {
    try {
      return path ? new URL(path, p.baseUrl).href : '';
    } catch {
      return '';
    }
  };

  return <Card testID="avatar-picker" style={s.card}>
    <Title small>{copyText('Profile picture')}</Title>
    {!p.network ? <Copy muted>{copyText('Offline')}</Copy> : error ? <Notice error>{error}</Notice> : null}
    {p.network && !choices && !error ? <Copy muted>{copyText('Loading…')}</Copy> : null}
    {p.network && choices ? <View style={s.grid}>
      {choices.map(entry => <Pressable
        key={entry.picture_url}
        testID={`avatar-choice-${entry.picture_url}`}
        accessibilityRole="button"
        accessibilityLabel={entry.selected ? copyText('Current picture') : copyText('Profile picture')}
        accessibilityState={{selected: entry.selected, disabled: !entry.owned}}
        disabled={!entry.owned}
        onPress={() => choose(entry.picture_url)}
        style={[s.choice,entry.selected && {borderColor:colors.accent}]}>
        <Image source={{uri: absolute(entry.picture_url)}} style={s.picture}/>
      </Pressable>)}
    </View> : null}
  </Card>;
}

const s = StyleSheet.create({
  card: {gap: 12},
  grid: {flexDirection: 'row', flexWrap: 'wrap', gap: 10},
  choice: {width: 60, height: 60, borderRadius: 30, borderWidth: 3, borderColor: 'transparent', overflow: 'hidden'},
  picture: {width: '100%', height: '100%', backgroundColor: '#26321c'},
});
