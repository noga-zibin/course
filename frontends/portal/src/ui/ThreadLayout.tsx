import {manualHistoryAnchor,PagedScrollView} from './PagedScrollView';
import {AgentAttachmentButton,AgentAttachmentDrafts,type AttachmentDraft} from './AgentAttachments';
import React, {useEffect, useRef, useState} from 'react';
import {Keyboard, Platform, ScrollView, View} from 'react-native';
import {Button, Field, Row} from './components';
import {useScrollAtEnd} from './useScrollAtEnd';

type ThreadReply = {
  label: string;
  sendLabel: string;
  value: string;
  maxLength: number;
  onChangeText: (value: string) => void;
  onSend: () => Promise<void>;
  busy: boolean;
  disabled?: boolean;
  attachments: AttachmentDraft;
};

/** Let the history scroll independently while keeping the header and composer in view. */
export function ThreadLayout({historyStart,loadEarlier,children, renderHeader, reply, overlay, footer, days}: {
  historyStart?:number;
  loadEarlier?:()=>void;
  children: React.ReactNode;
  days: {header: React.ReactNode; onScroll: (y: number) => void};
  renderHeader?: (compact: boolean) => React.ReactNode;
  reply?: ThreadReply;
  overlay?: React.ReactNode;
  footer?: React.ReactNode;
}) {
  const viewport = useRef<React.ComponentRef<typeof View>>(null);
  const historyScroll = useScrollAtEnd(historyStart,loadEarlier);
  const [keyboardFrame, setKeyboardFrame] = useState<{top: number; height: number} | null>(null);
  const webHeightBeforeFocus = useRef(0);

  useEffect(() => {
    let version = 0;
    const resize = (bottom: number | null, top = 0) => {
      const revision = ++version;
      if (bottom === null) {
        setKeyboardFrame(null);
        return;
      }
      viewport.current?.measureInWindow((_x, y, _width, height) => {
        if (version !== revision) return;
        setKeyboardFrame({top, height: Math.max(0, Math.min(height - top, bottom - y))});
      });
    };
    if (Platform.OS === 'web') {
      const visual = window.visualViewport;
      const change = () => {
        const height = visual?.height ?? window.innerHeight;
        const reduced = webHeightBeforeFocus.current > height + 60;
        // Pan with the toolbar, preserving the space already reserved for it above the thread.
        resize(reduced ? height : null, visual?.offsetTop);
      };
      visual?.addEventListener('resize', change);
      visual?.addEventListener('scroll', change);
      window.addEventListener('resize', change);
      return () => {
        version++;
        visual?.removeEventListener('resize', change);
        visual?.removeEventListener('scroll', change);
        window.removeEventListener('resize', change);
      };
    }
    const show = Keyboard.addListener(Platform.OS === 'ios' ? 'keyboardWillShow' : 'keyboardDidShow',
      event => resize(event.endCoordinates.screenY));
    const frame = Platform.OS === 'ios' ? Keyboard.addListener('keyboardWillChangeFrame',
      event => resize(event.endCoordinates.screenY)) : null;
    const hide = Keyboard.addListener('keyboardDidHide', () => resize(null));
    return () => {version++;show.remove();frame?.remove();hide.remove();};
  }, []);

  const onFocus = () => {
    if (Platform.OS === 'web') {
      webHeightBeforeFocus.current = Math.max(window.innerHeight, window.visualViewport?.height ?? 0);
    }
  };
  const keyboardHeight = keyboardFrame?.height;
  // With little space above the keyboard, keep room for the status, latest message and Send.
  const compact = keyboardHeight !== undefined && keyboardHeight < 380;
  const inputHeight = keyboardHeight === undefined ? 96
    : Math.max(44, Math.min(120, keyboardHeight - (renderHeader ? 320 : 96)));
  const replyDisabled = reply?.busy || reply?.disabled;

  return <View ref={viewport} collapsable={false} style={{flex:1,minHeight:0,width:'100%',maxWidth:800,alignSelf:'center'}}>
    {/* The browser can pan as well as shrink the visible viewport. Keep the reply at its lower edge. */}
    <View style={{flex:1,minHeight:0,marginTop:keyboardFrame?.top,maxHeight:keyboardHeight,gap:10}}>
      {renderHeader?.(compact)}
      {!compact && days.header}
      <PagedScrollView {...historyScroll} onScroll={event=>{
        historyScroll.onScroll(event);
        days.onScroll(event.nativeEvent.contentOffset.y);
      }} testID="conversation-history" style={[manualHistoryAnchor,{flex:1,minHeight:0}]} keyboardShouldPersistTaps="handled" contentContainerStyle={{gap:8,paddingBottom:4}}>
        {children}
        {!compact && footer}
      </PagedScrollView>
      {reply&&<View style={{gap:8,flexShrink:0}}>
        <Field label={reply.label} multiline value={reply.value} maxLength={reply.maxLength}
          editable={!replyDisabled} onChangeText={reply.onChangeText} onFocus={onFocus}
          style={{height:inputHeight,minHeight:44}}/>
        <AgentAttachmentDrafts draft={reply.attachments} disabled={replyDisabled}/>
        <Row>
          <AgentAttachmentButton draft={reply.attachments} disabled={replyDisabled}/>
          <Button busy={reply.busy} disabled={replyDisabled||(!reply.value.trim()&&!reply.attachments.items.length)}
            onPress={reply.onSend}>{reply.sendLabel}</Button>
        </Row>
      </View>}
    </View>
    {overlay}
  </View>;
}
