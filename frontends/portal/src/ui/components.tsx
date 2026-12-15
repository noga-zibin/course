import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {getDirection} from '../platform/i18n';
import {NativeGestureRoot} from './NativeGestureRoot';
import {registerNativeDialog,useNativeBugReport} from './bugModal';
import {recordDiagnosticLog,recordDiagnosticEvent} from '../core/diagnostics';
import {BugButton} from './BugButton';
import {copyText,playerText} from '../platform/i18n';
import React, { ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View, ViewStyle } from 'react-native';

import {LoadingSpinner} from './LoadingSpinner';
export {LoadingSpinner} from './LoadingSpinner';

import {themePalette} from './theme';

// The live palette: every screen reads these values at render time.
// applyTheme (below) rewrites them in place from the chosen theme's
// palette and rebuilds the shared styles, so a signed-in user's theme
// choice restyles the portal without a reload.
export const colors = {...themePalette('')};

// Style sheets outside this module that bake palette values can register
// a rebuild to run on every theme change (see GameCover).
const styleRebuilders = new Set<() => void>();
export function registerStyleRebuild(rebuild: () => void) {
  styleRebuilders.add(rebuild);
}

export function applyTheme(key: string | undefined) {
  Object.assign(colors, themePalette(key));
  styles = buildStyles();
  styleRebuilders.forEach(rebuild => rebuild());
}

function playerCopy(children: ReactNode): ReactNode {
  return React.Children.map(children, child => typeof child === 'string' ? playerText(child) : child);
}

export function Copy({children, muted, small, style, ...props}: {children?: ReactNode; muted?: boolean; small?: boolean; style?: any; selectable?: boolean; numberOfLines?: number; accessibilityRole?: 'header' | 'text'; accessibilityLiveRegion?: 'none' | 'polite' | 'assertive'; testID?: string}) {
  return <Text {...props} style={[styles.copy, muted && styles.muted, small && styles.small, style]}>{playerCopy(children)}</Text>;
}

export function Title({children, small = false}: {children: ReactNode; small?: boolean}) {
  return <Text accessibilityRole="header" style={[styles.title, small && {fontSize: 21}]}>{playerCopy(children)}</Text>;
}

export function usePendingAction() {
  const active = useRef(false);
  const [pending, setPending] = useState(false);
  const perform = useCallback(async (action: () => void | Promise<unknown>) => {
    if (active.current) return;
    active.current = true;
    try {
      const result = action();
      if (result) {
        setPending(true);
        await result;
      }
    } finally {
      active.current = false;
      setPending(false);
    }
  }, []);
  return {pending, perform};
}

export function Button({children, icon, onPress, secondary, danger, disabled, busy, label, testID, compact, selected, expanded}: {
  children: ReactNode; icon?:ReactNode; onPress?: () => void | Promise<unknown>; secondary?: boolean; danger?: boolean; disabled?: boolean; busy?: boolean; label?: string; testID?: string; compact?: boolean; selected?: boolean; expanded?: boolean;
}) {
  const {pending:working, perform} = usePendingAction();
  const pending = busy || working;
  return <Pressable android_ripple={{color:secondary?'#596583':'#4692ad'}} accessibilityRole="button" accessibilityLabel={label===undefined?undefined:playerText(label)} accessibilityState={{disabled: Boolean(disabled || pending), busy: Boolean(pending), selected, expanded}} {...(Platform.OS==='web'?{'aria-pressed':selected,'aria-expanded':expanded}:{})} testID={testID}
    disabled={disabled || pending} onPress={() => {
      if (!onPress || disabled || pending) return;
      return perform(() => {recordDiagnosticEvent('press',{label:label||textContent(children)}); return onPress();});
    }}
    style={({pressed, focused}: any) => [styles.button, secondary && styles.secondary, danger && styles.danger, selected && styles.selected, compact && {paddingVertical: 8, paddingHorizontal: 12, minHeight: 40}, (disabled || pending) && {opacity: 0.5}, pressed && {opacity: 0.8}, focused && {outlineColor: colors.blue, outlineStyle: 'solid', outlineWidth: 2}]}>
    {pending ? <LoadingSpinner decorative color={secondary || danger ? colors.accent : colors.ink} /> : icon}
    <Text style={[styles.buttonText, secondary && {color: colors.text}, danger && {color: colors.error}, selected && {color: colors.accent}]}>{playerCopy(children)}</Text>
  </Pressable>;
}

export function Field({label, hint, ...props}: React.ComponentPropsWithRef<typeof TextInput> & {label: string; hint?: string}) {
  return <View style={styles.fieldGroup}><Copy small style={{fontWeight: '600'}}>{label}</Copy>
    <TextInput {...props} accessibilityLabel={playerText(label)} placeholderTextColor={colors.muted} selectionColor={colors.accent} style={[styles.field, props.multiline && {minHeight: 96, textAlignVertical: 'top'}, props.style]} />
    {hint && <Copy small muted>{hint}</Copy>}
  </View>;
}

export function Choices<T extends string | number>({label, value, options, onChange}: {label: string; value: T; options: {value: T; label: string}[]; onChange: (value: T) => void}) {
  return <View style={styles.fieldGroup}><Copy small style={{fontWeight: '600'}}>{label}</Copy><Row>{options.map(option => <Button key={option.value} compact secondary selected={value === option.value} onPress={() => onChange(option.value)} label={`${label}: ${option.label}`}>{option.label}</Button>)}</Row></View>;
}

export function Row({children, style}: {children?: ReactNode; style?: ViewStyle | ViewStyle[]}) {
  return <View style={[styles.row, style]}>{children}</View>;
}

export function Card({children, style, testID}: {children: ReactNode; style?: ViewStyle | ViewStyle[]; testID?: string}) {
  return <View testID={testID} style={[styles.card, style]}>{children}</View>;
}

function textContent(value:ReactNode):string {return React.Children.toArray(value).map(child=>typeof child==='string'||typeof child==='number'?String(child):React.isValidElement<{children?:ReactNode}>(child)?textContent(child.props.children):'').join(' ').slice(0,1000);}
export function Notice({children, error, onDismiss, busy, role='alert'}: {children: ReactNode; error?: boolean; onDismiss?: () => void; busy?:boolean; role?:'alert'|'status'}) {
  const message=textContent(children);
  useEffect(()=>{if(error)recordDiagnosticLog('error','visible_error',message);},[error,message]);
  return <View role={role} style={[styles.notice, error && {borderColor: colors.error}]}>{busy&&<LoadingSpinner decorative color={colors.accent}/>}<Copy style={[{flex: 1}, error && {color: colors.error}]}>{children}</Copy>{onDismiss && <Button secondary compact label={copyText("Dismiss message")} onPress={onDismiss}>×</Button>}</View>;
}

export function DialogContent({title,children,onClose,wide,avoidKeyboard,bottomClearance,drawer,startAtEnd=false,scrollBody=true,fullScreen,fillBody}: {title:string;children:ReactNode;onClose:()=>void;wide?:boolean;avoidKeyboard?:boolean;bottomClearance?:number;drawer?:boolean;startAtEnd?:boolean;scrollBody?:boolean;fullScreen?:boolean;fillBody?:boolean}) {
  const web=Platform.OS==='web';
  const insets=useSafeAreaInsets();
  const scrollRef=useRef<React.ComponentRef<typeof ScrollView>>(null);
  const followEnd=useRef(startAtEnd);
  const fullScreenStyle:ViewStyle|false|undefined=fullScreen&&{
    height:'100%',maxHeight:'100%',maxWidth:'100%',borderRadius:0,borderWidth:0,gap:8,
    paddingTop:Math.max(insets.top+8,web?52:48),paddingBottom:insets.bottom+8,
    paddingHorizontal:12,backgroundColor:colors.background,
  };
  const content=<>
    {web
      ? <div aria-hidden="true" onClick={onClose} style={{position:'absolute',inset:0}}/>
      : <Pressable accessible={false} focusable={false} importantForAccessibility="no" onPress={onClose} style={StyleSheet.absoluteFill}/>}
    <View testID={web&&drawer?"portal-drawer":undefined} style={[styles.modal,wide&&{maxWidth:760},fillBody&&{height:'90%',padding:12,gap:8},fullScreenStyle,drawer&&{direction:getDirection(),width:'90%',maxWidth:360,maxHeight:'100%',height:'100%',borderRadius:0,paddingTop:Math.max(insets.top+12,48),paddingBottom:insets.bottom+12}]}>
      <Row style={{justifyContent:'space-between'}}><Title small>{title}</Title><Button compact secondary label={copyText('Close dialog')} onPress={onClose}>×</Button></Row>
      {scrollBody
        ? <ScrollView ref={scrollRef} onTouchStart={()=>{followEnd.current=false;}}
            {...(web?{onWheel:()=>{followEnd.current=false;}}:{})}
            onContentSizeChange={()=>{if(followEnd.current)scrollRef.current?.scrollToEnd({animated:false});}}
            testID={web?'portal-dialog-scroll':undefined} keyboardShouldPersistTaps="handled" contentContainerStyle={{gap:18,paddingBottom:10,paddingEnd:web?8:undefined}}>{children}</ScrollView>
        : <View style={fullScreen||fillBody?{flex:1,minHeight:0}:{flexShrink:1}}>{children}</View>}
    </View>
  </>;
  const shade=[styles.modalShade,drawer&&{direction:'ltr' as const,alignItems:'flex-start' as const,padding:0},fullScreen&&{padding:0},!drawer&&bottomClearance?{paddingBottom:bottomClearance}:undefined];
  return avoidKeyboard&&Platform.OS!=='web'?<KeyboardAvoidingView behavior={Platform.OS==='ios'?'padding':'height'} style={shade}>{content}</KeyboardAvoidingView>:<View style={shade}>{content}</View>;
}
export function Dialog({visible,title,children,onClose,onDismiss,wide,reporting,instant,bottomClearance,drawer,startAtEnd,fullScreen,fillBody}: {visible:boolean;title:string;children:ReactNode;onClose:()=>void;onDismiss?:()=>void;wide?:boolean;reporting?:boolean;instant?:boolean;bottomClearance?:number;drawer?:boolean;startAtEnd?:boolean;fullScreen?:boolean;fillBody?:boolean}) {
  const id=useRef(Symbol('dialog')).current,captureView=useRef<React.ComponentRef<typeof View>>(null),report=useNativeBugReport();
  useEffect(()=>{if(Platform.OS!=='web'&&visible&&!reporting)return registerNativeDialog(id,captureView);},[visible,reporting,id]);
  // Web fade-out keeps focusable controls mounted after close, including when
  // another dialog opens immediately. Remove the closed web modal at once.
  if(Platform.OS==='web'&&!visible)return null;
  return <Modal visible={visible} transparent animationType={reporting||instant?'none':'fade'} onDismiss={onDismiss} onRequestClose={()=>{if(report)report.onClose();else onClose();}} accessibilityViewIsModal accessibilityLabel={title}>
    <NativeGestureRoot>
      <View ref={captureView} collapsable={false} style={{flex:1}}>
        <View style={{flex:1}} accessibilityElementsHidden={Boolean(report&&!reporting)} importantForAccessibility={report&&!reporting?'no-hide-descendants':'auto'}>
          <DialogContent startAtEnd={startAtEnd} title={title} onClose={onClose} wide={wide} drawer={drawer}
            avoidKeyboard={reporting||(fillBody&&Platform.OS==='ios')} scrollBody={!reporting&&!fullScreen&&!fillBody}
            fullScreen={fullScreen} fillBody={fillBody} bottomClearance={bottomClearance}>{children}</DialogContent>
        </View>
        {Platform.OS!=='web'&&report&&!reporting&&<View style={[StyleSheet.absoluteFill,{zIndex:2147483646,elevation:99}]}>{report.content}</View>}
        {Platform.OS!=='web'&&<BugButton/>}
      </View>
    </NativeGestureRoot>
  </Modal>;
}

export function Empty({children}: {children: ReactNode}) { return <Copy muted style={{paddingVertical: 20, lineHeight: 23}}>{children}</Copy>; }

function buildStyles() {
  return StyleSheet.create({
  copy: {fontSize: 15, lineHeight: 23, color: colors.text, flexShrink: 1, minWidth: 0}, muted: {color: colors.muted}, small: {fontSize: 13, lineHeight: 20},
  title: {color: colors.text, fontSize: 30, fontWeight: '800', letterSpacing: -0.5, flexShrink: 1},
  button: {backgroundColor: colors.accent, borderWidth: 1, borderColor: colors.accent, borderRadius: 8, minHeight: 44, maxWidth: '100%', paddingVertical: 11, paddingHorizontal: 18, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 9},
  buttonText: {color: colors.ink, fontWeight: '700', fontSize: 14, textAlign: 'center', flexShrink: 1, minWidth: 0},
  secondary: {backgroundColor: colors.surface, borderColor: colors.border}, danger: {backgroundColor: colors.surface, borderColor: '#8c4f60'}, selected: {borderColor: colors.accent, backgroundColor: colors.selectedBackground},
  fieldGroup: {gap: 8, flexShrink: 1}, field: {backgroundColor: colors.background, color: colors.text, fontSize: 16, borderWidth: 1, borderColor: colors.border, borderRadius: 8, paddingHorizontal: 14, paddingVertical: 12, minHeight: 46},
  row: {flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: 10, minWidth: 0, maxWidth: '100%'},
  card: {backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 14, padding: 22, gap: 16, minWidth: 0, maxWidth: '100%'},
  notice: {backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, padding: 14, borderRadius: 8, flexDirection: 'row', alignItems: 'center', gap: 10},
  modalShade: {flex: 1, backgroundColor: '#050915bb', justifyContent: 'center', alignItems: 'center', padding: 18},
  modal: {width: '100%', maxWidth: 530, maxHeight: '90%', backgroundColor: colors.surface, borderRadius: 16, borderWidth: 1, borderColor: colors.border, padding: 22, gap: 22},
  });
}

// Rebuilt by applyTheme whenever the signed-in user's theme changes;
// importers read the current binding at render time.
export let styles = buildStyles();
