import {PageBoundary,Progressive} from './PagedScrollView';
import {PlayerIdentity} from './PlayerIdentity';
import {usePresenceRefresh} from './Presence';
import type {PublicAppearance} from '../core/types';
import {copyText} from '../platform/i18n';
import {visibleErrorMessage} from '../core/account-scope';
import {friendInviteUrl} from '../core/links';
import React, {useEffect, useState} from 'react';
import {Linking, Platform, View} from 'react-native';
import {Button, Copy, Field, Notice, Row, Title} from './components';
import {useApp} from './context';

export type Recipients = {members: string[]};
type Person = PublicAppearance & {id: string; name: string; blocked?: boolean; is_friend?: boolean};

export function RecipientPicker({actions}: {
  actions: (recipients: Recipients, disabled: boolean) => React.ReactNode;
}) {
  const {p, run} = useApp();
  const api = p.actions.messengerRequest;
  const refreshPresence = usePresenceRefresh();
  const [people, setPeople] = useState<Person[]>([]);
  const [error, setError] = useState('');
  const [contactsFailed, setContactsFailed] = useState(false);
  const [loadingContacts, setLoadingContacts] = useState(false);
  const [revision, reload] = useState(0);
  const [contactsRevision, retryContacts] = useState(0);
  const [selected, setSelected] = useState<Person[]>([]);
  const [search, setSearch] = useState('');
  const [limit, setLimit] = useState(12);
  useEffect(() => {
    let active = true;
    api('GET', '/messenger/people').then(rows => {
      if (active) {setPeople(rows); setError('');}
    }, err => {if (active) setError(err.message);});
    return () => {active = false;};
  }, [api, revision]);

  useEffect(() => {
    let active = true;
    setContactsFailed(false);
    setLoadingContacts(Boolean(p.account && p.network && p.supportsSavedContacts && !p.savedAddressBook));
    void p.actions.loadSavedContacts().catch(error => {
      if (active) setContactsFailed(visibleErrorMessage(error) !== null);
    }).finally(() => {
      if (active) setLoadingContacts(false);
    });
    return () => {active = false;};
  }, [p.actions, p.account?.id, p.baseUrl, p.network, p.supportsSavedContacts, contactsRevision]);

  const ownCode = p.profile?.user_code || p.account?.user_code;
  const inviteUrl = friendInviteUrl(ownCode, p.baseUrl);
  const recipients = {members: selected.map(person => person.id)};
  const count = selected.length;
  const disabled = !p.network || !count || count > 7;
  const term = search.trim().toLowerCase();
  const matches = (value: string) => value.toLowerCase().includes(term);
  const matchingPeople = people.filter(person => matches(person.name));
  const found = (p.savedAddressBook?.found ?? []).filter(person => matches(person.name));
  const phones = p.savedAddressBook?.unmatched ?? [];
  const known = new Set(people.map(person => person.id));
  const groups: [string, Person[]][] = [
    ['Friends', matchingPeople.filter(person => person.is_friend)],
    ['Random opponents', matchingPeople.filter(person => !person.is_friend)],
    ['Imported contacts', found.filter(person => !known.has(person.id))],
  ];
  const invitations = phones.filter(contact => [contact.name, ...contact.identifiers].some(matches));
  const toggle = (person: Person) => setSelected(current => current.some(item => item.id === person.id)
    ? current.filter(item => item.id !== person.id) : [...current, person]);
  const invite = async (address: string) => {
    if (!inviteUrl) return;
    const body = encodeURIComponent(copyText('Chat and play with me on BuildPlay {url}', {url: inviteUrl}));
    const destination = encodeURIComponent(address);
    await Linking.openURL(address.includes('@') ? 'mailto:'+destination+'?body='+body
      : 'sms:'+destination+(Platform.OS==='ios'?'&':'?')+'body='+body);
  };
  return <View style={{gap: 12}}>
    <Field label={copyText('Search people')} value={search} onChangeText={value => {setSearch(value); setLimit(12);}}/>
    {!!selected.length && <Copy>Selected · {selected.map(person => person.name).join(', ')}</Copy>}
    {count > 7 && <Notice error>{copyText('Choose up to seven other players.')}</Notice>}
    {actions(recipients, disabled)}
    {!!error && <Row><Notice error>{error}</Notice><Button compact secondary onPress={() => reload(n => n+1)}>{copyText('Retry')}</Button></Row>}
    {loadingContacts && !p.savedAddressBook && <Notice busy role="status">{copyText('Loading saved contacts…')}</Notice>}
    {contactsFailed && <Row><Notice error>{copyText('Could not load saved contacts.')}</Notice><Button compact secondary onPress={() => retryContacts(n => n+1)}>{copyText('Retry')}</Button></Row>}
    {groups.map(([label, visible]) => {
      return visible.length > 0 && <View key={label} style={{gap: 6}}>
        <Title small>{copyText(label)}</Title>
        <Progressive items={visible} render={person => <Row key={person.id}>
          <PlayerIdentity profile={person} label={person.name} presence={person.id} size={32} style={{flex:1,minWidth:110}}/>
          {person.blocked ? <Button compact secondary onPress={() => run(async () => {
            await api('PUT','/messenger/blocks/'+encodeURIComponent(person.id)+'?blocked=false');
            refreshPresence?.();
            reload(n => n+1);
          })}>{copyText('Unblock')}</Button> : <Button compact secondary onPress={() => toggle(person)}>
            {selected.some(item => item.id === person.id) ? copyText('Remove') : copyText('Select')}
          </Button>}
        </Row>}/>
      </View>;
    })}
    {(found.length > 0 || invitations.length > 0) && <Copy muted>{found.length} on BuildPlay · {invitations.length} to invite</Copy>}
    {invitations.length > 0 && <Title small>{copyText('Invite to BuildPlay')}</Title>}
    {invitations.slice(0,limit).map(contact => <Row key={JSON.stringify([contact.name,contact.identifiers])}>
      <Copy>{contact.name}</Copy><Button compact secondary disabled={!inviteUrl}
        onPress={() => run(() => invite(contact.identifiers[0]))}>{copyText('Invite')}</Button>
    </Row>)}
    {invitations.length > limit && <PageBoundary key={limit} load={()=>setLimit(limit+12)}><Button compact secondary onPress={() => setLimit(n => n+50)}>{copyText('More contacts')}</Button></PageBoundary>}
  </View>;
}
