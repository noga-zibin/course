import {PagedScrollView} from './PagedScrollView';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {getDirection} from '../platform/i18n';
import {NativeGestureRoot} from './NativeGestureRoot';
import {registerDialog,useNativeBugReport} from './bugModal';
import {recordDiagnosticLog,recordDiagnosticEvent} from '../core/diagnostics';
import {copyText,playerText} from '../platform/i18n';
import React, { ReactNode, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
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

export const pagePadding = (width: number) => width < 600 ? 14 : 28;

export function Title({children, small = false, numberOfLines, initialFocus}: {children: ReactNode; small?: boolean; numberOfLines?: number; initialFocus?: boolean}) {
  // The web modal focuses its first focusable descendant. Keep the heading
  // out of the tab order so Tab still goes straight to the first action.
  const focusTarget = Platform.OS === 'web' && initialFocus;
  return <Text accessibilityRole="header" numberOfLines={numberOfLines} {...(focusTarget ? {tabIndex: -1 as const} : {})}
    style={[styles.title, small && {fontSize: 21}, focusTarget && {outlineStyle: 'solid', outlineWidth: 0}]}>{playerCopy(children)}</Text>;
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
  return <Pressable android_ripple={{color:secondary?'#596583':'#4692ad'}} accessibilityRole="button" accessibilityLabel={label===undefined?undefined:playerText(label)} accessibilityState={{disabled: Boolean(disabled || pending), busy: Boolean(pending), selected, expanded}} {...(Platform.OS==='web'?{'aria-busy':pending||undefined,'aria-pressed':selected,'aria-expanded':expanded}:{})} testID={testID}
    disabled={disabled || pending} onPress={() => {
      if (!onPress || disabled || pending) return;
      return perform(() => {recordDiagnosticEvent('press',{label:label||textContent(children)}); return onPress();});
    }}
    style={({pressed, focused}: any) => [styles.button, secondary && styles.secondary, danger && styles.danger, selected && styles.selected, compact && {paddingVertical: 8, paddingHorizontal: 12, minHeight: 40}, (disabled || pending) && {opacity: 0.5}, pressed && {opacity: 0.8}, focused && {outlineColor: colors.blue, outlineStyle: 'solid', outlineWidth: 2}]}>
    {pending ? <LoadingSpinner decorative color={secondary || danger ? colors.accent : colors.ink} /> : icon}
    {children!=null&&<Text style={[styles.buttonText, secondary && {color: colors.text}, danger && {color: colors.error}, selected && {color: colors.accent}]}>{playerCopy(children)}</Text>}
  </Pressable>;
}

export function Field({label, hint, labelStatus, ...props}: React.ComponentPropsWithRef<typeof TextInput> & {label: string; hint?: string; labelStatus?: string}) {
  const caption = <Copy small style={{fontWeight: '600'}}>{label}</Copy>;
  return <View style={styles.fieldGroup}>
    {labelStatus ? <Row style={{justifyContent:'space-between'}}>
      {caption}
      <Copy small muted accessibilityLiveRegion="polite">{labelStatus}</Copy>
    </Row> : caption}
    <TextInput {...props} accessibilityLabel={playerText(label)} placeholderTextColor={colors.muted} selectionColor={colors.accent} style={[styles.field, props.multiline && {minHeight: 96, textAlignVertical: 'top'}, props.style]} />
    {hint && <Copy small muted>{hint}</Copy>}
  </View>;
}

export function Choices<T extends string | number>({label, value, options, onChange}: {label: string; value: T; options: {value: T; label: string; accessibilityLabel?: string}[]; onChange: (value: T) => void}) {
  return <View style={styles.fieldGroup}><Copy small style={{fontWeight: '600'}}>{label}</Copy><Row>{options.map(option => <Button key={option.value} compact secondary selected={value === option.value} onPress={() => onChange(option.value)} label={`${label}: ${option.accessibilityLabel ?? option.label}`}>{option.label}</Button>)}</Row></View>;
}

export function Row({children, style, testID}: {children?: ReactNode; style?: ViewStyle | ViewStyle[]; testID?:string}) {
  return <View testID={testID} style={[styles.row, style]}>{children}</View>;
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

function ScrollPosition({height,content,offset,testID}:{height:number;content:number;offset:number;testID:string}) {
  const overflow=content-height;
  if(height<=0||overflow<=1)return null;
  const thumb=Math.min(height,Math.max(24,height*height/content));
  return <View pointerEvents="none" aria-hidden
    style={{position:'absolute',top:0,bottom:0,end:0,width:4,borderRadius:2,backgroundColor:colors.border}}>
    <View testID={testID} style={{height:thumb,borderRadius:2,backgroundColor:colors.muted,
      top:(height-thumb)*Math.max(0,Math.min(1,offset/overflow))}}/>
  </View>;
}

// Touch browsers hide their scrollbars until the first swipe. Keep a position
// indicator visible whenever the drawer has more rows than fit on screen.
function DrawerBody({children,footer}:{children:ReactNode;footer?:ReactNode}) {
  const web=Platform.OS==='web';
  const scroll=useRef<React.ComponentRef<typeof ScrollView>>(null);
  const [overlay,setOverlay]=React.useState(!web);
  const [gutter,setGutter]=React.useState(0);
  const [height,setHeight]=React.useState(0);
  const [content,setContent]=React.useState(0);
  const [offset,setOffset]=React.useState(0);
  // WebKit can hide its scrollbar even when maxTouchPoints is zero. Preserve
  // a desktop scrollbar when the browser reserves a gutter for it.
  function measureWeb(){
    const node=scroll.current?.getScrollableNode() as unknown as HTMLElement|undefined;
    if(!node)return;
    setGutter(node.offsetWidth-node.clientWidth);
    setOverlay(node.clientWidth===node.offsetWidth||window.matchMedia('(pointer: coarse)').matches);
    setHeight(node.clientHeight);
    setContent(node.scrollHeight);
    setOffset(node.scrollTop);
  }
  // Reserve space for the trusted actions and let the regular menu scroll above them.
  return <View style={{flex:1,minHeight:0,gap:8}}>
    <View style={{flex:1,minHeight:0}} onLayout={web?measureWeb:event=>setHeight(event.nativeEvent.layout.height)}>
      <ScrollView ref={scroll} testID={web?'portal-dialog-scroll':undefined} style={{flex:1,minHeight:0}}
        keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={web}
        contentContainerStyle={{gap:18,paddingBottom:footer?0:10,paddingEnd:8}}
        onContentSizeChange={web?measureWeb:(_,size)=>setContent(size)} scrollEventThrottle={32}
        onScroll={overlay?event=>setOffset(event.nativeEvent.contentOffset.y):undefined}>
        {children}
      </ScrollView>
      {overlay&&<ScrollPosition height={height} content={content} offset={offset} testID="drawer-scroll-position"/>}
    </View>
    {footer&&<View style={{borderTopWidth:1,borderColor:colors.border,paddingTop:8,paddingEnd:8+gutter}}>{footer}</View>}
  </View>;
}

function WebDialogScrollPosition({children}:{children:ReactNode}) {
  const wrapper=useRef<HTMLDivElement>(null);
  const [position,setPosition]=useState<{height:number;content:number;offset:number}>();
  useLayoutEffect(()=>{
    const scroll=wrapper.current?.firstElementChild;
    if(!(scroll instanceof HTMLElement))return;
    const measure=()=>{
      const height=scroll.clientHeight,content=scroll.scrollHeight,offset=scroll.scrollTop;
      // A browser that reserves space already provides a visible scrollbar.
      const show=scroll.offsetWidth===scroll.clientWidth&&content-height>1;
      setPosition(previous=>!show?undefined:
        previous?.height===height&&previous.content===content&&previous.offset===offset
          ?previous:{height,content,offset});
    };
    const observer=new ResizeObserver(measure);
    observer.observe(scroll);
    if(scroll.firstElementChild)observer.observe(scroll.firstElementChild);
    scroll.addEventListener('scroll',measure,{passive:true});
    measure();
    return ()=>{
      observer.disconnect();
      scroll.removeEventListener('scroll',measure);
    };
  },[]);
  return <div ref={wrapper} style={{display:'flex',flexDirection:'column',position:'relative',flex:'1 1 auto',minHeight:0}}>
    {children}
    {position&&<ScrollPosition {...position} testID="dialog-scroll-position"/>}
  </div>;
}

export function DialogContent({title,children,onClose,wide,compact,avoidKeyboard,bottomClearance,drawer,scrollBody=true,fullScreen,hideHeader,headerAction,beforeBody,webPage,drawerFooter,footer,scrollRef,persistentWebScroll}: {title:string;children:ReactNode;onClose?:()=>void;wide?:boolean;compact?:boolean;avoidKeyboard?:boolean;bottomClearance?:number;drawer?:boolean;scrollBody?:boolean;fullScreen?:boolean;hideHeader?:boolean;headerAction?:ReactNode;beforeBody?:ReactNode;webPage?:boolean;drawerFooter?:ReactNode;footer?:ReactNode;scrollRef?:React.Ref<React.ComponentRef<typeof ScrollView>>;persistentWebScroll?:boolean}) {
  const web=Platform.OS==='web';
  const insets=useSafeAreaInsets();
  const fullScreenStyle:ViewStyle|false|undefined=fullScreen&&{
    height:'100%',maxHeight:'100%',maxWidth:'100%',borderRadius:0,borderWidth:0,gap:8,
    paddingTop:Math.max(insets.top+8,web?52:48),paddingBottom:insets.bottom+8,
    paddingHorizontal:12,backgroundColor:colors.background,
  };
  const header=!hideHeader&&<Row style={{justifyContent:'space-between',flexWrap:'nowrap'}}><Title small initialFocus={!!headerAction}>{title}</Title>{headerAction}{onClose&&<Button compact secondary label={copyText('Close dialog')} onPress={onClose}>×</Button>}</Row>;
  // Required web sign-in has no dismissible backdrop. Use one browser
  // scroll surface for the entire page, including the header and actions.
  // Its contents size naturally even when a nested flex scroller would
  // measure zero in a constrained in-app browser.
  if (web && webPage) return <div data-testid="web-login-page" dir={getDirection()} style={{
    position:'fixed',inset:0,overflowY:'auto',overflowX:'hidden',background:colors.background,
    padding:'max(16px, env(safe-area-inset-top)) 14px max(16px, env(safe-area-inset-bottom))',
  }}>
    <div style={{maxWidth:460,margin:'0 auto',borderRadius:16,background:colors.surface,
      border:'1px solid '+colors.border,padding:18,display:'grid',gridTemplateColumns:'minmax(0,1fr)',gap:16}}>
      {header}
      {beforeBody}
      {children}
    </div>
  </div>;
  // Extend the web scroll viewport around focus outlines without moving the controls.
  const scroller=scrollBody&&!drawer&&<PagedScrollView ref={scrollRef} testID={web?'portal-dialog-scroll':undefined} keyboardShouldPersistTaps="handled"
    style={[web&&{marginStart:-4},web&&!!beforeBody&&{flexBasis:'auto',minHeight:64},footer?{minHeight:0,flexShrink:1}:undefined]}
    contentContainerStyle={{gap:18,paddingBottom:10,paddingStart:web?4:undefined,paddingEnd:web?8:undefined}}>
    {children}
  </PagedScrollView>;
  const content=<>
    {onClose&&(web
      ? <div aria-hidden="true" onClick={onClose} style={{position:'absolute',inset:0}}/>
      : <Pressable accessible={false} focusable={false} importantForAccessibility="no" onPress={onClose} style={StyleSheet.absoluteFill}/>)}
    <View testID={web&&drawer?"portal-drawer":undefined} style={[styles.modal,wide&&{maxWidth:760},compact&&{maxHeight:'100%',padding:14,gap:12},fullScreenStyle,
      fullScreen&&hideHeader&&{direction:getDirection(),paddingTop:insets.top,paddingBottom:insets.bottom,paddingLeft:insets.left,paddingRight:insets.right},
      drawer&&{direction:getDirection(),gap:12,width:'90%',maxWidth:360,maxHeight:'100%',height:'100%',borderRadius:0,paddingTop:Math.max(insets.top+6,16),paddingBottom:insets.bottom+12}]}>
      {header}
      {beforeBody}
      {scrollBody&&drawer?<DrawerBody footer={drawerFooter}>{children}</DrawerBody>:scroller
        ? web&&persistentWebScroll ? <WebDialogScrollPosition>{scroller}</WebDialogScrollPosition> : scroller
        : <View style={fullScreen?{flex:1,minHeight:0}:{flexShrink:1}}>{children}</View>}
      {!drawer&&footer}
    </View>
  </>;
  const shade=[styles.modalShade,compact&&{paddingHorizontal:10,paddingTop:Math.max(10,insets.top),paddingBottom:Math.max(10,insets.bottom)},drawer&&{direction:'ltr' as const,alignItems:'flex-start' as const,padding:0},fullScreen&&{padding:0},fullScreen&&hideHeader&&{backgroundColor:colors.background},!drawer&&bottomClearance?{paddingBottom:bottomClearance}:undefined];
  return avoidKeyboard&&Platform.OS!=='web'?<KeyboardAvoidingView behavior={Platform.OS==='ios'?'padding':'height'} style={shade}>{content}</KeyboardAvoidingView>:<View style={shade}>{content}</View>;
}
export function Dialog({visible,fixedBody,avoidKeyboard,title,children,onClose,onShow,onDismiss,wide,compact,reporting,instant,bottomClearance,drawer,fullScreen,hideHeader,headerAction,beforeBody,webPage,drawerFooter,footer,scrollRef,persistentWebScroll}: {visible:boolean;fixedBody?:boolean;avoidKeyboard?:boolean;title:string;children:ReactNode;onClose?:()=>void;onShow?:()=>void;onDismiss?:()=>void;wide?:boolean;compact?:boolean;reporting?:boolean;instant?:boolean;bottomClearance?:number;drawer?:boolean;fullScreen?:boolean;hideHeader?:boolean;headerAction?:ReactNode;beforeBody?:ReactNode;webPage?:boolean;drawerFooter?:ReactNode;footer?:ReactNode;scrollRef?:React.Ref<React.ComponentRef<typeof ScrollView>>;persistentWebScroll?:boolean}) {
  const id=useRef(Symbol('dialog')).current,captureView=useRef<React.ComponentRef<typeof View>>(null),report=useNativeBugReport();
  useLayoutEffect(()=>{if(visible&&!reporting)return registerDialog(id,captureView);},[visible,reporting,id]);
  // Web fade-out keeps focusable controls mounted after close, including when
  // another dialog opens immediately. Remove the closed web modal at once.
  if(Platform.OS==='web'&&!visible)return null;
  return <Modal visible={visible} transparent animationType={reporting||instant?'none':'fade'} onShow={onShow} onDismiss={onDismiss} onRequestClose={()=>{if(report)report.onClose();else onClose?.();}} accessibilityViewIsModal accessibilityLabel={title}>
    <NativeGestureRoot>
      <View ref={captureView} collapsable={false} style={{flex:1}}>
        <View style={{flex:1}} accessibilityElementsHidden={Boolean(report&&!reporting)} importantForAccessibility={report&&!reporting?'no-hide-descendants':'auto'}>
          <DialogContent scrollRef={scrollRef} persistentWebScroll={persistentWebScroll} drawerFooter={drawerFooter} footer={footer} title={title} onClose={onClose} wide={wide} compact={compact} drawer={drawer} headerAction={headerAction} beforeBody={beforeBody} webPage={webPage}
            avoidKeyboard={avoidKeyboard||fixedBody||reporting||(fullScreen&&hideHeader&&Platform.OS==='ios')} scrollBody={!fixedBody&&!reporting&&!fullScreen}
            fullScreen={fullScreen} hideHeader={hideHeader} bottomClearance={bottomClearance}>{children}</DialogContent>
        </View>
        {Platform.OS!=='web'&&report&&!reporting&&<View style={[StyleSheet.absoluteFill,{zIndex:2147483646,elevation:99}]}>{report.content}</View>}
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
