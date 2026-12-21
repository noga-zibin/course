import {ANIMAL_EMOJI, canSendReaction, isReactionEmote, REACTION_DISPLAY_MS, REACTION_EMOTE_LABELS, REACTION_EMOTES, reactionSenderLabel, unseenReactions, type MatchReaction, type ReactionEmoteId} from '../core/reactions';
import {matchPlayerLabel} from '../core/player-label';
import type {Match} from '../core/types';
import {copyText} from '../platform/i18n';
import {matchKind} from './match-kind';
import {Copy, Dialog, colors} from './components';
import {ReactionEmote} from './ReactionEmote';
import {useApp} from './context';
import React, {useEffect, useRef, useState} from 'react';
import {Platform, Pressable, StyleSheet, View} from 'react-native';
import Animated, {FadeIn, FadeOut} from 'react-native-reanimated';

// Android can leave a newly mounted chip at zero opacity for its whole
// lifetime when the entering animation stalls. Show it on the first frame.
const enterReaction = Platform.OS === 'android' ? undefined : FadeIn.duration(200);
const exitReaction = FadeOut.duration(500);

export function MatchReactions({match, chat, openChat, closeChat}: {match: Match; openChat:()=>void; chat?:(actions:React.ReactNode)=>React.ReactNode; closeChat:()=>void}) {
  const {p, run} = useApp();
  const [lastSentAt, setLastSentAt] = useState<number | null>(null);
  const [shown, setShown] = useState<MatchReaction[]>([]);
  const seenIds = useRef(new Set<string>());
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const kind = matchKind(match);
  const local = kind === 'pass_and_play';
  const ownId = p.account?.id ?? null;

  // A new match starts with a clean slate.
  useEffect(() => {
    seenIds.current = new Set();
    setShown([]);
    timers.current.forEach(clearTimeout);
    timers.current.clear();
  }, [match.id]);

  // Incoming reactions arrive with the match poll; show each one once, then
  // drop it after a few seconds.
  useEffect(() => {
    const fresh = unseenReactions(match.recent_reactions ?? [], seenIds.current);
    if (!fresh.length) return;
    fresh.forEach(reaction => seenIds.current.add(reaction.id));
    setShown(current => [...current, ...fresh]);
    fresh.forEach(reaction => {
      timers.current.set(reaction.id, setTimeout(() => {
        setShown(current => current.filter(row => row.id !== reaction.id));
        timers.current.delete(reaction.id);
      }, REACTION_DISPLAY_MS));
    });
  }, [match.recent_reactions]);

  useEffect(() => () => {
    timers.current.forEach(clearTimeout);
    timers.current.clear();
  }, []);

  const canReact=kind!=='computer'&&match.status==='ongoing'&&(local||match.players.some(player=>
    player.active!==false&&player.user_id&&[ownId,p.account?.canonical_user_id].includes(player.user_id)));

  const coolingDown = local ? !canSendReaction(lastSentAt) : p.blockedReactionMatchIds.includes(match.id);
  const showLocal = (reaction: MatchReaction) => {
    seenIds.current.add(reaction.id);
    setShown(current => [...current, reaction]);
    timers.current.set(reaction.id, setTimeout(() => {
      setShown(current => current.filter(row => row.id !== reaction.id));
      timers.current.delete(reaction.id);
    }, REACTION_DISPLAY_MS));
  };
  const send = (emote: string) => {
    if (!isReactionEmote(emote) || coolingDown) return;
    closeChat();
    if (local) {
      setLastSentAt(Date.now());
      // Pass-and-play shares one device, so the reaction is shown locally:
      // the player whose turn it is just reacted for everyone at the table.
      const turnPlayer = match.players.find(player => match.turn_of_player_indices?.includes(player.player_index));
      showLocal({
        id: `local-${Date.now()}`,
        sender_user_id: turnPlayer?.user_id ?? 'local',
        sender_name: turnPlayer ? matchPlayerLabel(turnPlayer, p) : copyText('Player'),
        emote,
        created_at: new Date().toISOString(),
      });
      return;
    }
    void run(() => p.actions.sendMatchReaction(match.id, emote));
  };

  // The server only accepts the six emote ids; anything else never reaches
  // the picker, and an unknown id in the poll falls back to the happy face.
  const face = (emote: string): ReactionEmoteId => isReactionEmote(emote) ? emote : 'gg';

  return <><View testID="match-reactions" pointerEvents="box-none" style={styles.overlay}>
    <View pointerEvents="box-none" style={styles.chips}>
      {shown.map(reaction => (
        <Animated.View key={reaction.id} entering={enterReaction} exiting={exitReaction}>
          <Pressable style={styles.chip} accessibilityRole="button" accessibilityLabel={copyText('Chats')}
            disabled={!canReact} onPress={openChat}>
          {ANIMAL_EMOJI.includes(reaction.emote)?<Copy style={{fontSize:26,lineHeight:32}}>{reaction.emote}</Copy>:<ReactionEmote emote={face(reaction.emote)} size={28} />}
          <Copy>{reactionSenderLabel(reaction, ownId)}</Copy>
          </Pressable>
        </Animated.View>
      ))}
    </View>
    </View>
    {chat&&<Dialog visible instant fullScreen hideHeader title={copyText('Chats')} onClose={closeChat}>
      {chat(canReact && (local || !p.messengerAvailable || match.players.filter(player=>player.active!==false && player.kind==='human').length>8) && <View testID="reaction-picker" style={styles.emoteRow}>
        {REACTION_EMOTES.map(emote => (
          <Pressable key={emote} testID={`reaction-pick-${emote}`} accessibilityRole="button"
            accessibilityLabel={copyText(REACTION_EMOTE_LABELS[emote])}
            disabled={coolingDown} onPress={() => send(emote)}
            style={[styles.emoteItem, coolingDown && styles.dimmed]}>
            <ReactionEmote emote={emote} size={40} />
            <Copy small>{copyText(REACTION_EMOTE_LABELS[emote])}</Copy>
          </Pressable>
        ))}
      </View>)}
    </Dialog>}
  </>;
}

const styles = StyleSheet.create({
  overlay: {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, zIndex: 2, justifyContent: 'space-between', padding: 8},
  chips: {alignItems: 'center', gap: 6},
  chip: {flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 16, paddingHorizontal: 10, paddingVertical: 4},
  emoteRow: {flexDirection: 'row', flexWrap:'wrap', justifyContent:'center', gap: 2, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 20, padding: 6},
  emoteItem: {alignItems: 'center', gap: 2, paddingHorizontal: 4, paddingVertical: 2, minWidth: 48},
  dimmed: {opacity: 0.5},
});
