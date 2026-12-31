import React, {useEffect, useState} from 'react';
import {Image, Platform, Pressable, StyleSheet, View} from 'react-native';
import {Copy, Notice, Title, colors} from './components';
import {NavigationGlyph} from './NavigationGlyph';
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
export function AvatarPicker({showTitle = true}: {showTitle?: boolean}) {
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

  return <View testID="avatar-picker" style={s.picker}>
    {showTitle && <Title small>{copyText('Change profile picture')}</Title>}
    {!p.network ? <Copy muted>{copyText('Offline')}</Copy> : error ? <Notice error>{error}</Notice> : null}
    {p.network && !choices && !error ? <Copy muted>{copyText('Loading…')}</Copy> : null}
    {p.network && choices ? <PictureGrid choices={choices} absolute={absolute} choose={choose}/> : null}
  </View>;
}

function PictureGrid({choices, absolute, choose}: {
  choices: AvatarCatalogEntry[];
  absolute: (path: string) => string;
  choose: (path: string) => void;
}) {
  // Reserve every slot, but only start two browser image requests at a time.
  // Selection updates preserve the order. A new catalog remounts the grid.
  const [pending, setPending] = useState(() => Platform.OS === 'web' ? choices.map((_, i) => i) : []);
  const [failed, setFailed] = useState<number[]>([]);
  const finish = (index: number) => setPending(queue => queue.filter(i => i !== index));
  return <View style={s.grid}>
    {choices.map((entry, index) => {
      const position = pending.indexOf(index);
      const retry = failed.includes(index);
      const disabled = !entry.owned || position >= 0;
      const label = entry.name || (entry.selected ? copyText('Current picture') : `${copyText('Profile picture')} ${index + 1}`);
      return <Pressable
        key={entry.picture_url}
        testID={`avatar-choice-${entry.picture_url}`}
        accessibilityRole="button"
        accessibilityLabel={label}
        accessibilityHint={retry ? copyText('Retry') : undefined}
        accessibilityState={{selected: entry.selected, disabled}}
        {...(Platform.OS==='web'?{'aria-pressed':entry.selected}:{})}
        disabled={disabled}
        onPress={() => {
          if (!retry) return choose(entry.picture_url);
          setFailed(previous => previous.filter(i => i !== index));
          setPending(queue => [...queue, index]);
        }}
        style={[s.choice,entry.selected && {borderColor:colors.accent}]}>
        {Platform.OS !== 'web' ? <Image source={{uri: absolute(entry.picture_url)}} style={s.picture}/> :
          retry ? <NavigationGlyph kind="earlier"/> :
          position < 2 ? <img src={absolute(entry.picture_url)} alt="" draggable={false}
            style={{width:'100%', height:'100%', objectFit:'cover'}}
            onLoad={() => finish(index)}
            onError={() => {
              setFailed(previous => [...previous, index]);
              finish(index);
            }}/> : null}
      </Pressable>;
    })}
  </View>;
}

const s = StyleSheet.create({
  picker: {gap: 12},
  grid: {flexDirection: 'row', flexWrap: 'wrap', gap: 10},
  choice: {width: 60, height: 60, borderRadius: 30, borderWidth: 3, borderColor: 'transparent', overflow: 'hidden',
    alignItems: 'center', justifyContent: 'center'},
  // The 54px image sits inside the selection ring. On iOS a transparent
  // ring clips only the outer corners, leaving flat edges on the image.
  picture: {width: '100%', height: '100%', borderRadius: 27, backgroundColor: '#26321c'},
});
