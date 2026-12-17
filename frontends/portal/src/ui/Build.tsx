import {AIConfirmation,allowBuilder,builderAllowed,builderKey} from './AIConsent';
import {GameSearch} from './GameSearch';
import {SafetyReport} from './SafetyReport';
import {AgentAttachmentButton,AgentAttachmentDrafts,AgentAttachmentHistory,useAgentAttachments,type AttachmentInfo} from './AgentAttachments';
import React, {useEffect, useMemo, useRef, useState} from 'react';
import {AppState, Platform, Pressable, Text, View} from 'react-native';
import {PortalApi} from '../core/api';
import {requestId} from '../core/random-id';
import {copyText} from '../platform/i18n';
import {formatActivityTimestamp} from './activity-timestamp';
import {Button, Card, colors, Copy, Dialog, Field, Notice, Row, Title} from './components';
import {useApp} from './context';
import {ThreadLayout} from './ThreadLayout';

const path = '/me/game-builds';
const stages: Record<string, string> = {
  queued: 'Waiting to start',
  checking_catalog: 'Checking the game catalog',
  awaiting_reply: 'Waiting for your reply',
  answered: 'Builder replied',
  designing: 'Building the game',
  refining: 'Making changes after validation',
  validating: 'Validating the game package',
  server_checks: 'Checking the game rules',
  play_tests: 'Running automated play tests',
  publishing: 'Publishing the game',
  updating: 'Updating the game',
  ready: 'Ready to play',
  failed: 'Build interrupted',
};
type GameLink = {id: string; name: string};
type Summary = {id: string; title: string; game_id: string | null; stage: string; updated_at: number | null};
type BuildIndex = {available: boolean; items: Summary[]; next_cursor: string | null};
type Thread = Summary & {active: boolean; before: number | null; messages: {
  sequence: number; role: 'user' | 'assistant'; text: string; attachments?: AttachmentInfo[]; links?: GameLink[];
}[]};
type Props = {selected: string; onSelect: (id: string) => void; onGame: (id: string) => void};

const stageLabel = (stage: string) => copyText(stages[stage] || 'Waiting to start');
const message = (error: unknown) => error instanceof Error ? error.message : String(error);

function PlayLink({game, onGame}: {game: GameLink; onGame: Props['onGame']}) {
  const style = {color: colors.accent, textDecorationLine: 'underline' as const, fontSize: 16};
  if (Platform.OS === 'web') return <a href={'/game/' + encodeURIComponent(game.id)}
    style={style} onClick={event => {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      onGame(game.id);
    }}>{game.name}</a>;
  return <Pressable accessibilityRole="link" onPress={() => onGame(game.id)}>
    <Text style={style}>{game.name}</Text>
  </Pressable>;
}

export function Build(props: Props) {
  const {p, openAccount} = useApp();
  const api = useMemo(() => new PortalApi(p.baseUrl, () => p.locale), [p.baseUrl, p.locale]);
  if (!p.account) return <Card>
    <Title>{copyText('Build')}</Title>
    <Copy>{copyText('Log in to build a game and return to it later.')}</Copy>
    <Row><Button onPress={openAccount}>{copyText('Log in')}</Button></Row>
  </Card>;
  return <Conversation key={JSON.stringify([p.baseUrl,p.account.id, props.selected])} {...props} api={api} />;
}

function mergeThread(previous: Thread | null, latest: Thread): Thread {
  if (!previous?.messages.length || !latest.messages.length) return latest;
  const first = latest.messages[0].sequence;
  const retained = previous.messages.filter(turn => turn.sequence < first);
  return retained.length ? {...latest, before: previous.before, messages: [...retained, ...latest.messages]} : latest;
}

function Conversation({selected, onSelect, onGame, api}: Props & {api: PortalApi}) {
  const {p} = useApp();
  const [index, setIndex] = useState<BuildIndex | null>(null);
  const [thread, setThread] = useState<Thread | null>(null);
  const [older, setOlder] = useState<{messages: Thread["messages"]; before: number | null} | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [target, setTarget] = useState<GameLink | null>(null);
  const [draft, setDraft] = useState('');
  const attachments = useAgentAttachments();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState<Summary | null>(null);
  const [refresh, setRefresh] = useState(0);
  const live = useRef(true);
  const inFlight = useRef(false);
  const attempt = useRef({id: '', key: ''});
  const endpoint = selected ? path + '/' + encodeURIComponent(selected) : path;
  const account = p.account!;
  const consentKey=builderKey(p.baseUrl,account.id);
  const [asking,setAsking]=useState(false);

  useEffect(() => {
    live.current = true;
    return () => {live.current = false;};
  }, []);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      if (AppState.currentState === 'background' && selected) {
        timer = setTimeout(load, 5000);
        return;
      }
      let keepPolling = false;
      try {
        if (selected) {
          const data = await api.request<Thread>('GET', endpoint, undefined, account);
          if (!active) return;
          setThread(previous => mergeThread(previous, data));
          keepPolling = data.active;
        } else {
          const data = await api.request<BuildIndex>('GET', path, undefined, account);
          if (!active) return;
          setIndex(data);
        }
        setError('');
      } catch (problem) {
        if (!active) return;
        setError(message(problem));
        keepPolling = Boolean(selected && !(problem instanceof Error && 'status' in problem && problem.status === 404));
      }
      if (active && keepPolling) timer = setTimeout(load, 3000);
    };
    void load();
    return () => {active = false; clearTimeout(timer);};
  }, [api, endpoint, selected, account?.id, refresh]);

  const loadMore = async () => {
    if (!index?.next_cursor || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      const page = await api.request<BuildIndex>('GET', path + '?after=' + encodeURIComponent(index.next_cursor), undefined, account);
      if (live.current) setIndex({...page, items: [...index.items, ...page.items]});
    } catch (problem) {
      if (live.current) setError(message(problem));
    } finally {
      inFlight.current = false;
      if (live.current) setBusy(false);
    }
  };

  const loadOlder = async () => {
    const before = older ? older.before : thread?.before;
    if (!before || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      const data = await api.request<Thread>('GET', endpoint + '?before=' + before, undefined, account);
      if (live.current) setOlder({before: data.before, messages: [...data.messages, ...(older?.messages || [])]});
    } catch (problem) {
      if (live.current) setError(message(problem));
    } finally {
      inFlight.current = false;
      if (live.current) setBusy(false);
    }
  };

  const deliver = async (grant:boolean) => {
    if (inFlight.current || (!draft.trim() && !attachments.items.length)) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    const text = draft.trim() || copyText('Please review the attached files.');
    const key = JSON.stringify([text,target?.id,attachments.items.map(item=>item.id)]);
    if (attempt.current.key !== key) attempt.current = {id: requestId(), key};
    try {
      if(grant)await allowBuilder(consentKey);
      if(!await builderAllowed(consentKey)){
        if(grant)throw new Error(copyText('Could not access AI preferences. Please try again.'));
        if(live.current)setAsking(true);
        return;
      }
      if(!live.current)return;
      const files = await attachments.read();
      if(!live.current)return;
      const receipt = await api.request<Thread>('POST', selected ? endpoint + '/messages' : path, {
        text, id: attempt.current.id, ...(target ? {game_id: target.id} : {}), ...(files.length ? {attachments: files} : {}),
      }, account);
      if (!live.current) return;
      setDraft('');
      setTarget(null);
      attachments.clear();
      attempt.current = {id: '', key: ''};
      if (selected) {
        setThread(previous => mergeThread(previous, receipt));
        setRefresh(current => current + 1);
      } else {
        onSelect(receipt.id);
      }
    } catch (problem) {
      if (live.current) setError(message(problem));
    } finally {
      inFlight.current = false;
      if (live.current) setBusy(false);
    }
  };

  const send=()=>deliver(false);
  const consent=asking&&<AIConfirmation builder busy={busy} cancel={()=>setAsking(false)}
    confirm={async()=>{setAsking(false);await deliver(true);}}/>;

  const deleteConversation = async () => {
    if (!deleting || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      await api.request('DELETE', path + '/' + encodeURIComponent(deleting.id), undefined, account);
      if (!live.current) return;
      setIndex(previous => previous && {
        ...previous, items: previous.items.filter(item => item.id !== deleting.id),
      });
      setDeleting(null);
    } catch (problem) {
      if (live.current) setError(message(problem));
    } finally {
      inFlight.current = false;
      if (live.current) setBusy(false);
    }
  };

  const closeDeleteDialog = () => {
    if (inFlight.current) return;
    setError('');
    setDeleting(null);
  };

  const picker = choosing && <Dialog visible title={copyText('Edit an existing game')} onClose={() => setChoosing(false)}>
    <Copy>{copyText('Changes will be published for all players.')}</Copy>
    <GameSearch onChoose={game => {setTarget({id: game.id, name: game.name}); setChoosing(false);}} />
    <Row><Button secondary onPress={() => setChoosing(false)}>{copyText('Cancel')}</Button></Row>
  </Dialog>;
  const chooseGame = <Row>
    <Button compact secondary disabled={busy || thread?.active} onPress={() => setChoosing(true)}>
      {copyText('Edit an existing game')}
    </Button>
    {target && <Button compact secondary disabled={busy} onPress={() => setTarget(null)}>{copyText('Cancel')}</Button>}
  </Row>;
  const turns = [...(older?.messages || []), ...(thread?.messages || [])];
  if (selected) return <ThreadLayout overlay={<>{consent}{picker}</>} renderHeader={compact => <View style={{gap: compact ? 4 : 14}}>
    {!compact && <Row>
      <Button compact secondary onPress={() => onSelect('')}>{copyText('Back to Build')}</Button>
      {thread && <SafetyReport reference={selected}/>}
    </Row>}
    {thread && !thread.active && !compact && chooseGame}
    <Title small={compact} numberOfLines={compact ? 1 : 2}>{target?.name || thread?.title || copyText('Build')}</Title>
    {thread && <Copy muted accessibilityLiveRegion="polite" testID="build-stage">{stageLabel(thread.stage)}</Copy>}
    {!!error && <Notice error>{error}</Notice>}
  </View>} reply={thread ? {
    label: copyText(target || thread.game_id ? 'What would you like to change?' : 'Reply to the builder'),
    sendLabel: copyText('Send'), value: draft, maxLength: 6000, onChangeText: setDraft, onSend: send,
    busy, disabled: thread.active, attachments,
  } : undefined}>
    {thread ? <>
      {!!(older ? older.before : thread.before) && <Row>
        <Button compact secondary onPress={loadOlder} disabled={busy}>{copyText('Show earlier messages')}</Button>
      </Row>}
      {turns.map(turn => <Card key={turn.sequence} style={{
        borderLeftWidth: 3, borderLeftColor: turn.role === 'user' ? colors.border : colors.accent,
      }}>
        <Copy muted small>{copyText(turn.role === 'user' ? 'You' : 'BuildPlay')}</Copy>
        <Copy selectable>{turn.text}</Copy>
        <AgentAttachmentHistory baseUrl={p.baseUrl} path={endpoint+'/attachments/'+turn.sequence} files={turn.attachments}/>
        {turn.links?.map(game => <PlayLink game={game} onGame={onGame} key={game.id} />)}
      </Card>)}
      {!!thread.game_id && <Card>
        <PlayLink game={{id: thread.game_id, name: copyText('Play {v0}', {v0: thread.title})}} onGame={onGame} />
        <Copy muted>{copyText('Keep chatting here to revise your game.')}</Copy>
      </Card>}
    </> : !error && <Copy muted>{copyText('Loading…')}</Copy>}
  </ThreadLayout>;

  return <View style={{gap: 16, width: '100%', maxWidth: 800, alignSelf: 'center'}}>
    {consent}{picker}
    <Title>{copyText('What game do you want to build?')}</Title>
    {index?.available === false ? <Notice>{copyText('Game building is currently unavailable.')}</Notice> : <>
      {chooseGame}
      {target && <Card>
        <Title small>{target.name}</Title>
        <Copy>{copyText('Changes will be published for all players.')}</Copy>
      </Card>}
      <Field label={copyText(target ? 'What would you like to change?' : 'Describe your game and give it a name')} multiline
        style={{minHeight: 150}} maxLength={6000} value={draft} onChangeText={setDraft} editable={!busy} />
      <AgentAttachmentDrafts draft={attachments} disabled={busy}/>
      <Row>
        <AgentAttachmentButton draft={attachments} disabled={busy || !index}/>
        <Button onPress={send} busy={busy} disabled={busy || !index || (!draft.trim() && !attachments.items.length)}>{copyText('Start building')}</Button>
      </Row>
    </>}
    {!!error && !deleting && <Notice error>{error}</Notice>}
    <Title small>{copyText('Your games')}</Title>
    {!index && !error && <Copy muted>{copyText('Loading…')}</Copy>}
    {index?.available && index.items.length === 0 && !index.next_cursor && <Copy muted>{copyText('Your games and build conversations will appear here.')}</Copy>}
    {index?.items.slice().sort((a, b) => (b.updated_at ?? 0) - (a.updated_at ?? 0)).map(item =>
      <Card key={item.id} testID={'build-conversation-' + item.id}>
        <Pressable accessibilityRole="button" onPress={() => onSelect(item.id)} style={{gap: 8}}>
          <Copy style={{fontWeight: '700'}}>{item.title}</Copy>
          <Row style={{justifyContent: 'space-between'}}>
            <Copy small muted>{stageLabel(item.stage)}</Copy>
            {item.updated_at != null && <Copy small muted>{formatActivityTimestamp(item.updated_at * 1000, p.locale)}</Copy>}
          </Row>
        </Pressable>
        {!!item.game_id && <PlayLink game={{id: item.game_id, name: copyText('Play {v0}', {v0: item.title})}} onGame={onGame} />}
        <Row><Button compact secondary disabled={busy}
          label={copyText('Delete conversation: {v0}', {v0: item.title})}
          onPress={() => {setError(''); setDeleting(item);}}>{copyText('Delete conversation')}</Button></Row>
      </Card>)}
    {index?.next_cursor && <Row><Button compact secondary onPress={loadMore} disabled={busy}>{copyText('Show more')}</Button></Row>}
    {deleting && <Dialog visible title={copyText('Delete conversation?')} onClose={closeDeleteDialog}>
      <Copy>{deleting.title}</Copy>
      <Copy>{copyText('Any game already published from this conversation will stay available.')}</Copy>
      {!!error && <Notice error>{error}</Notice>}
      <Row>
        <Button secondary disabled={busy} onPress={closeDeleteDialog}>{copyText('Cancel')}</Button>
        <Button danger busy={busy} onPress={deleteConversation}>{copyText('Delete conversation')}</Button>
      </Row>
    </Dialog>}
  </View>;
}
