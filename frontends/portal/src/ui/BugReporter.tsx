import {useBuildConsent} from './AIConsent';
import {visibleErrorMessage} from '../core/account-scope';
import {copyText} from '../platform/i18n';
import React,{useEffect,useRef,useState} from 'react';
import {Image,Platform,ScrollView,type TextInput,View,useWindowDimensions} from 'react-native';
import Constants from 'expo-constants';
import {Button,Copy,Field,Notice} from './components';
import {BugReportDialog} from './BugReportDialog';
import {configureBugControl,type BugReportSource} from './bugControl';
import {useScrollAtEnd} from './useScrollAtEnd';
import {captureBugScreenshot} from '../platform/screenshot';
import {previousMatchRun} from '../platform/match-diagnostics';
import {diagnosticPath,diagnosticSnapshot,recordDiagnosticEvent,recordDiagnosticLog} from '../core/diagnostics';
import {portalBugReports} from '../core/bug-report-outbox';
import type {PortalState} from '../core/types';

// Unsent text remains recoverable when returning to an account in this app
// session. Images and diagnostics are always captured again for that account.
const accountDrafts=new Map<string,{current:string}>();
type CaptureContext = {
  context: Record<string,unknown>;
  capturedAt: string;
  started: number;
  captureMs: number;
};

// Native reports are presented inside the already-open Modal. Keep the input's
// state in that rendered tree: relaying each controlled value through the
// parent/modal effect can overwrite newer native keystrokes with an older value.
function BugReportForm({p,source,screenshot,captureError,captured,draft,inputRef,onClose,onSent,onFeedback}: {
  p:PortalState;source?:BugReportSource;screenshot:string|null;captureError:string;captured:CaptureContext;
  draft:{current:string};inputRef:React.RefObject<React.ComponentRef<typeof TextInput>|null>;onClose:()=>void;onSent:(submittedText:string)=>void;onFeedback:(id:string)=>void;
}) {
  const [text,setText]=useState(draft.current),[error,setError]=useState(''),[sent,setSent]=useState<{id?:string}|null>(null);
  const [submitting,setSubmitting]=useState(false);
  const consent=useBuildConsent(p.baseUrl,p.account,'report');
  const [includeImage,setIncludeImage]=useState(true);
  const sending=useRef(false);
  const layoutRecorded=useRef(false);
  const formScroll=useScrollAtEnd();
  const {height,width}=useWindowDimensions();
  const compactPreview=Platform.OS==='web'&&height<600;
  if(sent)return <View style={{gap:18}}><Notice>{sent.id?copyText("Thanks! Your report was sent."):copyText("Report saved on this device. It will send when you reconnect.")}</Notice>{sent.id&&<Copy small muted>{copyText("Report {v0}",{v0:sent.id})}</Copy>}<Button secondary onPress={()=>{onClose();onFeedback(p.account ? sent.id ?? '' : '');}}>{copyText("View conversation")}</Button><Button onPress={onClose}>{copyText("Close")}</Button></View>;
  const agentReply=source==='personal-agent';
  const compactHeight=56;
  // On narrow web dialogs the title and instructions wrap. Reserve room
  // for both above the pinned composer before sizing the contained image.
  const previewHeight=compactPreview?compactHeight:
    Platform.OS==='web'&&width<530?Math.min(220,Math.floor(height*.9)-460):220;
  const thumbnail=screenshot&&includeImage&&<Image source={{uri:screenshot}}
    accessibilityLabel={copyText("Screenshot captured before opening this report")} resizeMode="contain"
    style={{width:compactPreview?'30%':'100%',height:previewHeight,borderRadius:8,backgroundColor:'#10141f'}}/>;
  const toggle=screenshot&&<Button compact secondary onPress={()=>{setIncludeImage(value=>!value);setError('');}}>
    {copyText(includeImage?'Remove screenshot':'Restore screenshot')}
  </Button>;
  const preview=<>
    <View collapsable={false} onLayout={()=>{
      if(layoutRecorded.current)return;
      layoutRecorded.current=true;
      recordDiagnosticEvent('bug_form_laid_out',{capture_ms:captured.captureMs,total_ms:Math.round(performance.now()-captured.started)});
    }}>
    <Copy muted small={compactPreview}>{copyText(agentReply?"Tell us which reply concerned you and why. You can quote the relevant part.":"Describe what happened, what you expected, or the feature you would like.")}</Copy>
    </View>
    {compactPreview&&screenshot?<View style={{minHeight:compactHeight,flexDirection:'row',alignItems:'center',gap:10}}>
      {thumbnail}<View style={{flex:1}}>{toggle}</View>
    </View>:<>{thumbnail}{toggle}</>}
    {captureError&&<Notice error>{copyText("Screenshot unavailable: {v0}",{v0:captureError})}</Notice>}
  </>;
  const input=<Field ref={inputRef} label={copyText(agentReply?"Concern about the reply":"Bug or feature request")} multiline value={text} onChangeText={value=>{draft.current=value;setText(value);setError('');}} maxLength={10000}/>;
  const sendError=error&&<Notice error>{error}</Notice>;
  const submit=async(approved=false)=>{
    if(sending.current)return;
    sending.current=true;setSubmitting(true);setError('');
    try {
      if(!await consent.authorize(approved))return;
      let safeText=text.trim();
      for(const account of p.accounts)if(account.password)safeText=safeText.split(account.password).join('[redacted]');
      const previous=agentReply?[]:previousMatchRun(p.baseUrl,p.account?.id);
      const result=await portalBugReports(p.baseUrl,p.account,p.locale).submit({
        text:safeText,screenshot:includeImage?screenshot:null,diagnostics:diagnosticSnapshot({...captured.context,screenshotCapturedAt:agentReply?undefined:captured.capturedAt,
          ...(previous.length?{previousMatchRun:previous}:{})}),
      });
      recordDiagnosticEvent(result?.id?'bug_report_sent':'bug_report_queued',result?.id?{id:result.id}:undefined);
      onSent(text);
      setSent(result??{});
    } catch(e){setError(visibleErrorMessage(e)??'');}
    finally{sending.current=false;setSubmitting(false);}
  };
  const review=consent.dialog(submitting,()=>submit(true));
  if(review)return <ScrollView keyboardShouldPersistTaps="handled">{review}{sendError}</ScrollView>;
  const send=<Button disabled={text.trim().length<5||submitting||!p.ready||!p.baseUrl} onPress={()=>submit()}>{copyText("Send report")}</Button>;
  // Keep the help and attachment together when only a few pixels would
  // scroll. The outer gap already separates the preview from the input.
  const formGap=compactPreview?8:12;
  if(Platform.OS==='web')return <View style={{gap:formGap,flexShrink:1,minHeight:0}}>
    <ScrollView {...formScroll} testID="bug-report-scroll" keyboardShouldPersistTaps="handled"
      style={{flexShrink:1,minHeight:0,marginHorizontal:-4}}
      contentContainerStyle={{paddingHorizontal:4,gap:compactPreview?8:18,paddingBottom:height<700?0:10}}>
      {preview}
    </ScrollView>
    <View style={{gap:formGap,flexShrink:0}}>{input}{sendError}{send}</View>
  </View>;
  return <View style={{flexShrink:1,gap:12}}>
    <ScrollView {...formScroll} style={{flexShrink:1}} keyboardShouldPersistTaps="handled" contentContainerStyle={{gap:18,paddingBottom:10}}>
      {preview}{input}{sendError}
    </ScrollView>
    {send}
  </View>;
}

export function BugReporter({p,screen,onFeedback}: {p:PortalState;screen:string;onFeedback:(id:string)=>void}) {
  const [report,setReport]=useState<{screenshot:string|null;error:string;captured:CaptureContext;source?:BugReportSource}|null>(null);
  const scope=JSON.stringify([p.baseUrl,p.account?.id??'visitor',report?.source]);
  if(!accountDrafts.has(scope))accountDrafts.set(scope,{current:''});
  const draft=accountDrafts.get(scope)!;
  const inputRef=useRef<React.ComponentRef<typeof TextInput>>(null);
  const busy=useRef(false),opened=useRef(false);
  const current=useRef({p,screen});current.current={p,screen};
  const mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  const dimensions=useWindowDimensions();
  useEffect(()=>configureBugControl(source=>{
    if(opened.current){inputRef.current?.focus();return;}
    if(busy.current)return;
    busy.current=true;
    const started=performance.now();
    if(!source)recordDiagnosticEvent('bug_capture_started');
    const context=current.current;
    void (async()=>{
      let image:string|null=null,failure='',captureFailed=false,failureDetail:unknown;
      let timer:ReturnType<typeof setTimeout>|undefined;
      try {
        // The report starts over a private conversation. Let the player quote only the relevant text.
        if(!source){
          const capture=captureBugScreenshot();
          // Web applies its timeout after the browser's permission picker closes.
          image=Platform.OS==='web'?await capture:await Promise.race([capture,new Promise<never>((_,reject)=>{
            timer=setTimeout(()=>reject(new Error('Screenshot capture timed out. You can still send the report.')),8000);
          })]);
        }
      } catch(e) {
        failure=e instanceof Error?e.message:String(e);captureFailed=true;failureDetail=e;
      } finally {
        clearTimeout(timer);
      }
      if(!mounted.current||context.p.baseUrl!==current.current.p.baseUrl||context.p.account?.id!==current.current.p.account?.id){busy.current=false;return;}
      const captureMs=Math.round(performance.now()-started);
      const capturedAt=new Date().toISOString();
      if(!source)recordDiagnosticEvent('bug_capture_finished',{duration_ms:captureMs,succeeded:!captureFailed});
      if(captureFailed)recordDiagnosticLog('error','screenshot_capture',failureDetail);
      const reportContext={platform:Platform.OS,platformVersion:Platform.Version,appVersion:Constants.expoConfig?.version,expoSdk:Constants.expoConfig?.sdkVersion,
        nativeBuild:Platform.OS==='ios'?Constants.platform?.ios?.buildNumber:Platform.OS==='android'?Constants.platform?.android?.versionCode:undefined,
        user:context.p.account?{id:context.p.account.id,displayName:context.p.account.display_name}:null,locale:context.p.locale,screen:context.screen,reportSource:source,
        gameId:context.p.game?.id||context.p.selectedGameId,gameVersion:context.p.game?.version,matchId:context.p.selectedMatch?.id,matchStatus:context.p.selectedMatch?.status,moveCount:context.p.selectedMatch?.move_count,
        network:context.p.network,pending:context.p.pending,blockedSaves:context.p.blockedSaves,
        syncingSaves:context.p.syncingSaves,saveSyncIssue:context.p.saveSyncIssue,
        blockedSaveReasons: context.p.blockedMatchSaves.slice(0, 12).map(save => ({
          kind: save.kind, count: save.count, hasConflictWithServer: save.hasConflictWithServer,
          reason: save.reason.slice(0, 240),
        })),
        viewport:dimensions,screenshotError:failure||undefined,
        ...(Platform.OS==='web'?{userAgent:navigator.userAgent,timeZone:Intl.DateTimeFormat().resolvedOptions().timeZone,online:navigator.onLine,
          webAssets:Array.from(document.scripts).filter(script=>script.src&&new URL(script.src).origin===location.origin).map(script=>diagnosticPath(script.src)).slice(0,20)}:{}),
      };
      // Keep the screen context from this capture. Build the full diagnostics
      // payload only when sending, so the form can render without that work.
      opened.current=true;
      setReport({screenshot:image,error:failure,source,captured:{context:reportContext,capturedAt,started,captureMs}});
      busy.current=false;
    })();
  }),[dimensions.width,dimensions.height]);
  const close=()=>{opened.current=false;setReport(null);recordDiagnosticEvent('bug_report_closed');};
  return <BugReportDialog visible={report!==null} title={copyText(report?.source==="personal-agent"?"Report an agent reply":"Report a bug or feature request")} onClose={close} wide>
    {dismiss=>report&&<BugReportForm onFeedback={onFeedback} p={p} source={report.source} screenshot={report.screenshot} captureError={report.error} captured={report.captured} draft={draft} inputRef={inputRef} onClose={dismiss} onSent={submittedText=>{
      // A late response must not erase edits made while it was in flight.
      if(draft.current===submittedText)draft.current='';
    }}/>}
  </BugReportDialog>;
}
