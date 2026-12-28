import React, {useEffect, useRef, useState} from 'react';
import {AppState, Platform, Pressable, View} from 'react-native';
import Svg, {Circle, Line, Path, Text as SvgText} from 'react-native-svg';
import {copyText,t} from '../platform/i18n';
import {OAUTH_PROVIDER_LABELS} from '../core/feature-bundle';
import {Button, Card, colors, Copy, Dialog, Field, Notice, Row, Title} from './components';
import {useApp} from './context';

type Series = {label:string; total:number; unique?:number; points?:(number|null)[]};
type Range = {start:number; end:number};
type Acquisition = {total:number; sources:Record<string,number>; logins:Record<string,number>};
type FunnelCounts = {visitors:number; signups:number; match_starts:number};
type Funnel = FunnelCounts & {sources:(FunnelCounts & {source:string})[]};
type Report = Range & {step:number; series:Series[]; samples:number; warming:boolean; estimated_unique?:boolean;
  acquisition?:Acquisition|null; web_funnel?:Funnel|null};
type Labels = Record<string,string>;
const day=24*60,week=7*day;
const now=()=>Math.floor(Date.now()/60000);
const relative=(minutes:number,end=now())=>({start:end-minutes+1,end});
const date=(minute:number)=>new Date(minute*60000);
function localTime(minute:number){
  const value=date(minute);
  const pad=(v:number)=>String(v).padStart(2,'0');
  return String(value.getFullYear()).padStart(4,'0')+'-'+pad(value.getMonth()+1)+'-'+pad(value.getDate())
    +'T'+pad(value.getHours())+':'+pad(value.getMinutes());
}
function parseTime(value:string){
  // Some datetime-local controls include seconds. Reports include the entire minute.
  const normalized=value.trim().replace(' ','T').replace(/(:\d{2}):\d{2}(?:\.\d+)?$/,'$1');
  if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(normalized)||normalized.startsWith('0000'))return NaN;
  const minute=Math.ceil(Date.parse(normalized)/60000);
  return Number.isFinite(minute)&&localTime(minute)===normalized?minute:NaN;
}
const earliest=parseTime('0001-01-01T00:00'),latest=parseTime('9999-12-31T23:59');
function stamp(minute:number,locale:string){
  const value=date(minute);
  return value.toLocaleString(locale,{year:value.getFullYear()===new Date().getFullYear()?undefined:'numeric',
    month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
}
function caption(metric:string,step:number,locale:string){
  const unit=step%day===0?'day':step%60===0?'hour':'minute';
  const count=step/(unit==='day'?day:unit==='hour'?60:1);
  const interval=new Intl.NumberFormat(locale,{style:'unit',unit,unitDisplay:'long'}).format(count);
  return metric==='live'?copyText('Peak live users per {interval}',{interval}):
    metric==='unique'?copyText('Unique users per {interval}',{interval}):copyText('Total per {interval}',{interval});
}

function DateField({label,value,change}:{label:string;value:string;change:(v:string)=>void}){
  if(Platform.OS==='web')return <View style={{gap:5}}>
    <Copy small>{label}</Copy>
    <input aria-label={label} type="datetime-local" value={value}
      onChange={event=>change(event.target.value)} style={{colorScheme:'dark',fontSize:16,color:colors.text,
        background:colors.background,border:'1px solid '+colors.border,borderRadius:8,padding:10,minWidth:0}}/>
  </View>;
  return <Field label={label} value={value.replace('T',' ')} placeholder="YYYY-MM-DD HH:mm"
    onChangeText={change} autoCorrect={false} autoCapitalize="none"/>;
}

function RangePicker({range,apply,close}:{range:Range;apply:(range:Range)=>void;close:()=>void}){
  const [from,setFrom]=useState(localTime(range.start)),[to,setTo]=useState(localTime(range.end));
  const start=parseTime(from),end=parseTime(to);
  const valid=start<=end;
  return <Dialog visible title={copyText('Time range')} onClose={close}>
    <Copy muted>{Intl.DateTimeFormat().resolvedOptions().timeZone}</Copy>
    <DateField label={copyText('From')} value={from} change={setFrom}/>
    <DateField label={copyText('To')} value={to} change={setTo}/>
    {!valid&&<Copy muted>{copyText('Enter valid dates with the start at or before the end.')}</Copy>}
    <Button disabled={!valid} onPress={()=>apply({start,end})}>{copyText('Apply')}</Button>
  </Dialog>;
}

type OptionGroup = {title:string; options:Labels};

function PickerGroup({title,options,value,choose}:OptionGroup & {value:string;choose:(key:string)=>void}){
  const [expanded,setExpanded]=useState(()=>Object.hasOwn(options,value));
  return <View style={{gap:6}}>
    <Button secondary label={title} expanded={expanded} onPress={()=>setExpanded(!expanded)}
      icon={<Copy muted>{expanded?'⌄':'›'}</Copy>}>{title}</Button>
    {expanded&&<View style={{gap:6,marginStart:12,paddingStart:10,borderStartWidth:1,borderColor:colors.border}}>
      {Object.entries(options).map(([key,name])=>
        <Button key={key} secondary selected={value===key} label={title+' · '+name}
          onPress={()=>choose(key)}>{name}</Button>)}
    </View>}
  </View>;
}

function Picker({label,value,labels,change,options=labels,groups=[]}:{
  label:string;value:string;labels:Labels;change:(key:string)=>void;options?:Labels;groups?:OptionGroup[];
}){
  const [open,setOpen]=useState(false);
  const choose=(key:string)=>{change(key);setOpen(false);};
  return <View style={{flex:1,minWidth:126,gap:5}}>
    <Copy muted small>{label}</Copy>
    <Pressable accessibilityRole="button" accessibilityLabel={label+' · '+labels[value]} onPress={()=>setOpen(true)}
      style={{backgroundColor:colors.raised,padding:12,borderRadius:9,flexDirection:'row',alignItems:'center',gap:6}}>
      <Copy style={{fontWeight:'700',flex:1}}>{labels[value]}</Copy><Copy muted>⌄</Copy>
    </Pressable>
    {open&&<Dialog visible title={label} onClose={()=>setOpen(false)}>
      <View style={{gap:6}}>
        {Object.entries(options).map(([key,title])=>
          <Button key={key} secondary selected={value===key} onPress={()=>choose(key)}>{title}</Button>)}
        {groups.map(group=><PickerGroup key={group.title} {...group} value={value} choose={choose}/>)}
      </View>
    </Dialog>}
  </View>;
}

const palette=['#c6f432','#70d5ff','#ff85b7','#ffc268','#bda8ff','#4be0bb','#ffa598','#86a2ff','#e2e9f4','#e27bf8'];

// Find the nearest drawn segment, including isolated samples. Never connect gaps.
function tappedLine(lines:Series[],px:number,py:number,x:(i:number)=>number,y:(v:number)=>number){
  let closest:string|undefined,best=9*9;
  for(const line of lines){
    const points=line.points!;
    for(let i=0;i<points.length;i++){
      const value=points[i],next=points[i+1];
      if(value==null)continue;
      const ax=x(i),ay=y(value);
      const dx=next==null?0:x(i+1)-ax,dy=next==null?0:y(next)-ay;
      const t=dx===0?0:Math.max(0,Math.min(1,((px-ax)*dx+(py-ay)*dy)/(dx*dx+dy*dy)));
      const distance=(px-ax-t*dx)**2+(py-ay-t*dy)**2;
      if(distance<=best){best=distance;closest=line.label;}
    }
  }
  return closest;
}

function Chart({data,names,locale,zoom,picked,toggle}:{
  data:Report;names:Labels;locale:string;zoom:(range:Range)=>void;picked:string[];toggle:(key:string)=>void;
}){
  const [width,resize]=useState(0),[cursor,select]=useState<number|null>(null);
  const tap=useRef<{x:number;y:number}|null>(null);
  const lines=data.series.slice(0,10).map((row,i)=>({...row,color:palette[i]}));
  const visible=picked.length?lines.filter(row=>picked.includes(row.label)):lines;
  const n=lines[0].points!.length;
  const peak=Math.max(1,...visible.flatMap(row=>row.points!.map(v=>v??0)));
  const unit=10**Math.floor(Math.log10(peak));
  const top=Math.ceil(peak/unit*4)*unit/4;
  const ticks=peak<=4?peak:4;
  const max=peak<=4?peak:Math.ceil(top/4)*4;
  const left=String(max).length*8+12,right=Math.max(left+1,width-9);
  const x=(i:number)=>n===1?(left+right)/2:left+i*(right-left)/(n-1);
  const y=(v:number)=>16+190*(1-v/max);
  const minute=(i:number)=>data.start+i*data.step;
  let last=n-1;
  while(last>0&&lines[0].points![last]===null)last--;
  const selected=Math.min(n-1,cursor??last);
  const from=minute(selected),to=Math.min(data.end,from+data.step-1);
  const span=data.end-data.start+1;
  const crossYear=date(data.start).getFullYear()!==date(data.end).getFullYear();
  const label=(i:number)=>date(minute(i)).toLocaleString(locale,span>day?
    {year:crossYear?'numeric':undefined,month:'short',day:'numeric'}:{hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
  const tickCount=Math.min(n,width<480?(crossYear?2:3):6);
  const gesture=useRef<{gap:number;mid:number;last:number}|null>(null);
  const clamp=(v:number)=>Math.max(0,Math.min(n-1,Math.round((v-left)/(right-left)*(n-1))));
  function zoomAt(factor:number,center:number){
    const size=Math.max(1,Math.min(latest-earliest+1,Math.round(span*factor)));
    const end=Math.max(earliest+size-1,Math.min(Math.max(now(),data.end),center+Math.floor(size/2)));
    zoom(relative(size,end));
  }
  return <>
    <Row style={{justifyContent:'space-between'}}>
      <Copy small style={{fontVariant:['tabular-nums']}}>{stamp(from,locale)}{to>from?' – '+(
        date(from).toDateString()===date(to).toDateString()?
          date(to).toLocaleTimeString(locale,{hour:'2-digit',minute:'2-digit',hourCycle:'h23'}):stamp(to,locale)):''}</Copy>
      <Row>
        <Button compact secondary label={copyText('Zoom out')} disabled={span>=latest-earliest+1} onPress={()=>zoomAt(2,minute(selected))}>−</Button>
        <Button compact secondary label={copyText('Zoom in')} disabled={span<=1} onPress={()=>zoomAt(.5,minute(selected))}>+</Button>
      </Row>
    </Row>
    <View testID="analytics-chart" style={{height:240,direction:'ltr'}} onLayout={e=>resize(Math.floor(e.nativeEvent.layout.width))}
      onStartShouldSetResponder={()=>true}
      onResponderGrant={({nativeEvent:{locationX,locationY}})=>{
        gesture.current=null;
        tap.current={x:locationX,y:locationY};
        select(clamp(locationX));
      }}
      onResponderStart={e=>{if(e.nativeEvent.touches.length>1)tap.current=null;}}
      onResponderTerminate={()=>{gesture.current=null;tap.current=null;}}
      onResponderMove={({nativeEvent:{touches,locationX,locationY}})=>{
        const start=tap.current;
        if(touches.length>1||(start&&Math.hypot(locationX-start.x,locationY-start.y)>6))tap.current=null;
        if(touches.length===2){
          const gap=Math.abs(touches[1].pageX-touches[0].pageX);
          if(gesture.current)gesture.current.last=gap;
          else if(gap>0)gesture.current={gap,last:gap,mid:clamp((touches[0].locationX+touches[1].locationX)/2)};
        }else if(!gesture.current)select(clamp(locationX));
      }}
      onResponderRelease={()=>{
        const pinch=gesture.current,start=tap.current;
        tap.current=null;
        if(pinch&&pinch.last>0)zoomAt(pinch.gap/pinch.last,minute(pinch.mid));
        else if(start){
          const hit=tappedLine(visible,start.x,start.y,x,y);
          if(hit!==undefined)toggle(hit);
        }
      }}>
      {width>0&&<View pointerEvents="none"><Svg width={width} height={240}>
        {Array.from({length:ticks+1},(_,i)=>{
          const v=i*max/ticks;
          return <React.Fragment key={i}>
            <Line x1={left} x2={right} y1={y(v)} y2={y(v)} stroke={colors.border} strokeDasharray={i?'3 5':undefined}/>
            <SvgText x={left-8} y={y(v)+4} fontSize={11} textAnchor="end" fill={colors.muted}>{String(v)}</SvgText>
          </React.Fragment>;
        })}
        {Array.from({length:tickCount},(_,j)=>{
          const i=tickCount===1?0:Math.round((n-1)*j/(tickCount-1));
          return <SvgText key={i} x={x(i)} y={229} fontSize={11} fill={colors.muted}
            textAnchor={n===1?'middle':!i?'start':i===n-1?'end':'middle'}>{label(i)}</SvgText>;
        })}
        <Line x1={x(selected)} x2={x(selected)} y1={12} y2={206} stroke={colors.muted} strokeDasharray="4 3"/>
        {visible.map(({label,points,color})=>{
          const values=points!,v=values[selected];
          const path=values.map((value,i)=>value===null?'':(values[i-1]==null?'M':'L')+x(i)+','+y(value)).join(' ');
          return <React.Fragment key={label}>
            <Path d={path} stroke={color} strokeWidth={2.25} fill="none" strokeLinejoin="round"/>
            {values.map((value,i)=>value!==null&&values[i-1]==null&&values[i+1]==null?
              <Circle key={i} cx={x(i)} cy={y(value)} r={3} fill={color}/>:null)}
            {v!=null&&<Circle cx={x(selected)} cy={y(v)} r={4} fill={color} stroke={colors.surface}/>}
          </React.Fragment>;
        })}
      </Svg></View>}
    </View>
    <Row style={{gap:8}}>{lines.map(row=>{
      const active=picked.includes(row.label),muted=picked.length>0&&!active;
      const name=names[row.label]??row.label,value=row.points![selected]?.toLocaleString(locale)??'—';
      return <Pressable key={row.label} testID={'analytics-series-'+row.label}
        accessibilityRole="button" accessibilityLabel={name+' · '+value} accessibilityState={{selected:active}}
        {...(Platform.OS==='web'?{'aria-pressed':active}:{})} onPress={()=>toggle(row.label)}
        style={({pressed})=>({flexDirection:'row',alignItems:'center',gap:6,minHeight:44,maxWidth:'100%',
          paddingHorizontal:10,borderRadius:9,borderWidth:1,borderColor:active?row.color:colors.border,
          backgroundColor:pressed||active?colors.raised:colors.surface})}>
        <View style={{backgroundColor:row.color,opacity:muted?0.45:1,width:14,height:4,borderRadius:2}}/>
        <Copy small muted={muted} style={{fontWeight:active?'700':'500'}}>{name}</Copy>
        <Copy muted={muted} style={{fontWeight:'700',fontVariant:['tabular-nums']}}>{value}</Copy>
      </Pressable>;
    })}</Row>
  </>;
}

function Table({data,names,title,live,locale}:{data:Report;names:Labels;title:string;live:boolean;locale:string}){
  const number={flex:1,textAlign:'right',fontVariant:['tabular-nums']};
  return <View testID="analytics-table">
    <Row style={{paddingBottom:10}}>
      <Copy small muted style={{flex:1.5}}>{title}</Copy>
      <Copy small muted style={number}>{live?copyText('User-minutes'):copyText('Total')}</Copy>
      {live&&<Copy small muted style={number}>{copyText('Unique users')}</Copy>}
    </Row>
    {data.series.map(row=><View key={row.label} style={{flexDirection:'row',gap:10,alignItems:'center',borderTopWidth:1,borderColor:colors.border,paddingVertical:12}}>
      <Copy style={{flex:1.5,fontWeight:'600'}}>{names[row.label]??row.label}</Copy>
      <Copy style={number}>{row.total.toLocaleString(locale)}</Copy>
      {live&&<Copy style={number}>{row.unique?.toLocaleString(locale)}</Copy>}
    </View>)}
  </View>;
}

function AcquisitionTables({data,locale}:{data:Acquisition;locale:string}){
  const sources:Labels={direct:copyText('Direct (no invitation)'),chat:copyText('Chat invitation'),
    match:copyText('Match invitation'),unknown:copyText('Unknown')};
  const providers:Labels={google:'Google',...OAUTH_PROVIDER_LABELS,email:t('ui.auth.email',{},'Email'),
    phone:t('ui.auth.phone',{},'Phone number'),none:copyText('No verified login')};
  const counts:Record<string,number>={google:0,apple:0,none:0,...data.logins};
  const methods=Object.keys(counts).filter(k=>k!=='none')
    .sort((a,b)=>counts[b]-counts[a]||a.localeCompare(b));
  const percent=new Intl.NumberFormat(locale,{style:'percent',maximumFractionDigits:1});
  const number={flex:1,textAlign:'right',fontVariant:['tabular-nums']};
  function rows(title:string,labels:Labels,values:Record<string,number>,keys:string[]){
    return <View>
      <Row style={{paddingBottom:10}}>
        <Copy small muted style={{flex:2}}>{title}</Copy>
        <Copy small muted style={number}>{copyText('New users')}</Copy>
        <Copy small muted style={number}>%</Copy>
      </Row>
      {keys.map(key=><View key={key} testID={'analytics-acquisition-'+key}
        style={{flexDirection:'row',alignItems:'center',gap:10,borderTopWidth:1,borderColor:colors.border,paddingVertical:11}}>
        <Copy style={{flex:2,fontWeight:'600'}}>{labels[key]??key}</Copy>
        <Copy style={number}>{values[key].toLocaleString(locale)}</Copy>
        <Copy muted style={number}>{data.total?percent.format(values[key]/data.total):'—'}</Copy>
      </View>)}
    </View>;
  }
  return <>
    <Card testID="analytics-acquisition" style={{padding:14,gap:12}}>
      <Title small>{copyText('User acquisition')}</Title>
      <Row style={{justifyContent:'space-between',backgroundColor:colors.raised,borderRadius:9,padding:12}}>
        <Copy style={{flex:1,fontWeight:'600'}}>{copyText('Total new users')}</Copy>
        <Copy testID="analytics-new-users" style={{fontSize:22,fontWeight:'700'}}>{data.total.toLocaleString(locale)}</Copy>
      </Row>
      {rows(copyText('Source'),sources,data.sources,Object.keys(data.sources))}
    </Card>
    <Card testID="analytics-logins" style={{padding:14,gap:12}}>
      <Title small>{copyText('Verified logins of new users')}</Title>
      {rows(copyText('Verified login'),providers,counts,[...methods,'none'])}
      <Copy muted small>{copyText('Each user counts once per currently linked login method.')}</Copy>
    </Card>
  </>;
}

function WebsiteFunnel({data,locale}:{data:Funnel;locale:string}){
  const [source,selectSource]=useState('all');
  const sourceNames:Labels={direct:copyText('Direct or unknown'),google_search:copyText('Google Search'),
    google_ads:copyText('Google Ads'),bing:'Bing',duckduckgo:'DuckDuckGo',yahoo:'Yahoo',
    facebook:'Facebook',instagram:'Instagram',meta:copyText('Facebook or Instagram'),reddit:'Reddit',
    youtube:'YouTube',tiktok:'TikTok',linkedin:'LinkedIn',x:'X',
    campaign_link:copyText('Campaign link'),other_campaign:copyText('Other tagged campaign'),
    other_referral:copyText('Other referral'),shared_link:copyText('Shared link')};
  const labels:Labels={all:copyText('All sources')};
  for(const row of data.sources){
    labels[row.source]=(sourceNames[row.source]??row.source)+' · '+row.visitors.toLocaleString(locale);
  }
  const selected=data.sources.find(row=>row.source===source);
  const {visitors,signups,match_starts}=selected??data;
  const percent=new Intl.NumberFormat(locale,{style:'percent',maximumFractionDigits:1});
  const stages=[
    {label:copyText('Visited website'),count:visitors},
    {label:copyText('Created an account'),count:signups,previous:visitors},
    {label:copyText('Started or joined a match'),count:match_starts,previous:signups},
  ];
  return <Card testID="analytics-web-funnel" style={{padding:14,gap:12}}>
    <Title small>{copyText('New website visitor funnel')}</Title>
    <Copy muted small>{copyText('The selected dates group browsers by their first recorded visit. Account creation and the first match count within seven days of that visit. Recent cohorts are still in progress.')}</Copy>
    {data.visitors===0?<Copy muted>{copyText('No website visits recorded in this time range.')}</Copy>:<>
      <Row><Picker label={copyText('First traffic source')} value={selected?source:'all'} labels={labels} change={selectSource}/></Row>
      {stages.map(({label,count,previous})=><View key={label} style={{gap:5}}>
        <Row style={{justifyContent:'space-between'}}>
          <Copy style={{flex:1,fontWeight:'600'}}>{label}</Copy>
          <Copy style={{fontWeight:'700',fontVariant:['tabular-nums']}}>{count.toLocaleString(locale)}</Copy>
        </Row>
        <View style={{height:7,backgroundColor:colors.raised,borderRadius:4,overflow:'hidden'}}>
          <View style={{height:7,width:`${100*count/visitors}%`,backgroundColor:palette[0]}}/>
        </View>
        {previous!==undefined&&previous>0&&<Copy muted small>{copyText('{count} did not reach this step ({rate})',{
          count:(previous-count).toLocaleString(locale),rate:percent.format((previous-count)/previous)})}</Copy>}
      </View>)}
    </>}
  </Card>;
}

export function Analytics(){
  const {p,navigate}=useApp();
  const [metric,setMetric]=useState('live'),[dimension,group]=useState('all');
  const [range,setRange]=useState<Range|number>(week),[editing,edit]=useState(false);
  const [table,showTable]=useState(false),[attempt,retry]=useState(0);
  const [picked,setPicked]=useState<string[]>([]);
  useEffect(()=>{setPicked([]);},[metric,dimension]);
  function toggle(label:string){
    setPicked(current=>current.includes(label)?current.filter(key=>key!==label):[...current,label]);
  }
  const [report,setReport]=useState<{key:string;data:Report}|null>(null);
  const [failed,fail]=useState(false);
  const key=JSON.stringify([metric,dimension,range]);
  const data=report?.key===key?report.data:null;
  useEffect(()=>{
    let active=true,timer:ReturnType<typeof setTimeout>;
    async function refresh(){
      const {start,end}=typeof range==='number'?relative(range):range;
      try{
        const result:Report=await p.actions.analyticsRequest('GET',
          '?metric='+encodeURIComponent(metric)+'&dimension='+dimension+'&start='+start+'&end='+end);
        if(!active)return;
        fail(false);
        // Rankings may change on refresh or zoom. An empty selection shows all lines.
        const labels=new Set(result.series.slice(0,10).map(row=>row.label));
        if(!result.warming)setPicked(current=>current.filter(label=>labels.has(label)));
        setReport({key,data:result});
        if(result.warming||typeof range==='number'){
          const poll=()=>{
            if(AppState.currentState==='active'&&(Platform.OS!=='web'||!document.hidden))void refresh();
            else timer=setTimeout(poll,10000);
          };
          timer=setTimeout(poll,result.warming?3000:60000);
        }
      }catch(error:any){
        if(!active)return;
        setReport(null);
        if(error?.status===403||error?.status===401)navigate('games');
        else fail(true);
      }
    }
    fail(false);
    void refresh();
    return ()=>{active=false;clearTimeout(timer);};
  },[key,attempt]);

  // A direct link must also wait for the server's trust check.
  if(!report&&!failed)return <Notice busy>{copyText('Loading…')}</Notice>;
  const pages:Labels={games:copyText('Games'),game:copyText('Game details'),match:copyText('Match'),
    matches:copyText('Matches'),calls:copyText('Calls'),chats:copyText('Chats'),account:copyText('Account menu'),
    notifications:copyText('Notifications'),store:copyText('Store'),local:copyText('Single-player matches'),
    'daily-seed':copyText('Daily Challenge'),streak:copyText('Streak'),leaderboard:copyText('Leaderboard'),
    record:copyText('Achievements'),build:copyText('Build'),feedback:copyText('Feedback'),approvals:copyText('Approvals'),
    analytics:copyText('Analytics')};
  const actions={chat:copyText('Messages sent'),multiplayer:copyText('Multiplayer starts'),
    pass_and_play:copyText('Pass and play starts'),computer:copyText('Computer match starts'),
    video:copyText('Video calls started'),audio:copyText('Audio calls started')};
  const metrics:Labels={live:copyText('Live users'),unique:copyText('Unique users'),actions:copyText('Actions'),
    pages:copyText('Page views'),...actions,
    streak_saved:copyText('Streak days earned'),challenge_mission_finish:copyText('Daily Challenge missions completed'),
    challenge_start:copyText('Ranked challenge starts'),challenge_finish:copyText('Verified challenge finishes'),
    challenge_return:copyText('Consecutive daily finishes'),challenge_replay:copyText('Featured games played again')};
  for(const [id,name] of Object.entries(pages))metrics['page/'+id]=metrics.pages+' · '+name;
  metrics.web_funnel=copyText('New website visitor funnel');
  const metricOptions={web_funnel:metrics.web_funnel,live:metrics.live,unique:metrics.unique};
  const metricGroups:OptionGroup[]=[
    {title:metrics.actions,options:{actions:copyText('Total'),...actions}},
    {title:metrics.pages,options:{pages:copyText('Total'),...Object.fromEntries(
      Object.entries(pages).map(([id,name])=>['page/'+id,name]))}},
    {title:copyText('Daily missions'),options:{streak_saved:metrics.streak_saved,
      challenge_mission_finish:metrics.challenge_mission_finish}},
    {title:copyText('Daily Challenge'),options:{challenge_start:metrics.challenge_start,
      challenge_finish:metrics.challenge_finish,challenge_return:metrics.challenge_return,
      challenge_replay:metrics.challenge_replay}},
  ];
  const dimensions:Labels={all:copyText('No breakdown'),platform:copyText('Platform'),country:copyText('Country'),
    trust:copyText('Trust status')};
  if(metric==='pages')dimensions.page=copyText('Page');
  if(metric==='actions')dimensions.action=copyText('Action');
  const names:Labels={all:metrics[metric],ios:'iOS',android:'Android',web:'Web',unknown:copyText('Unknown'),
    trusted:copyText('Trusted'),regular:copyText('Not trusted'),...pages,...actions};
  if(dimension==='country'&&typeof Intl.DisplayNames==='function'){
    const regions=new Intl.DisplayNames([p.locale],{type:'region'});
    for(const {label} of data?.series??[])if(/^[A-Z]{2}$/.test(label))names[label]=regions.of(label)??label;
  }
  const activeRange=typeof range==='number'?(data??relative(range)):range;
  const duration=activeRange.end-activeRange.start+1;
  const offsetRange=(delta:number)=>relative(duration,
    Math.max(earliest+duration-1,Math.min(latest,activeRange.end+delta)));
  const format=(m:number)=>stamp(m,p.locale);
  return <>
    {metric!=='web_funnel'&&<Row>{[false,true].map(mode=><Button key={String(mode)} compact secondary selected={table===mode}
      onPress={()=>showTable(mode)}>{mode?copyText('Table'):copyText('Graph')}</Button>)}</Row>}
    <Card style={{padding:14,gap:12}}>
      <Row style={{alignItems:'stretch'}}>
        <Picker label={copyText('Metric')} labels={metrics} options={metricOptions} groups={metricGroups} value={metric} change={m=>{
          setMetric(m);
          if(m==='pages')group('page');else if(m==='actions')group('action');
          else if(m==='web_funnel'||dimension==='page'||dimension==='action')group('all');
        }}/>
        {metric!=='web_funnel'&&<Picker label={copyText('Break down by')} labels={dimensions} value={dimension} change={group}/>}
      </Row>
      <Row>{[60,360,1440,week].map((minutes,i)=>
        <Button key={minutes} compact secondary selected={range===minutes} onPress={()=>setRange(minutes)}>
          {[copyText('1 hour'),copyText('6 hours'),copyText('24 hours'),copyText('7 days')][i]}
        </Button>)}</Row>
      <View style={{flexDirection:'row',alignItems:'center',gap:6,direction:'ltr'}}>
        <Button compact secondary disabled={activeRange.start<=earliest}
          label={format(offsetRange(-duration).start)} onPress={()=>setRange(offsetRange(-duration))}>‹</Button>
        <View style={{flex:1}}>
          <Button compact secondary selected={typeof range!=='number'} onPress={()=>edit(true)} label={copyText('Time range')}>
            {format(activeRange.start)+'  –  '+format(activeRange.end)+'  ⌄'}
          </Button>
        </View>
        <Button compact secondary disabled={activeRange.end>=latest}
          label={format(offsetRange(duration).end)} onPress={()=>setRange(offsetRange(duration))}>›</Button>
      </View>
    </Card>
    {editing&&<RangePicker range={activeRange} close={()=>edit(false)} apply={next=>{setRange(next);edit(false);}}/>}
    {failed?<><Notice error>{copyText('Could not load analytics.')}</Notice><Button secondary compact onPress={()=>retry(attempt+1)}>{copyText('Try again')}</Button></>
      : !data||(metric==='web_funnel'&&data.warming)?<Notice busy>{copyText('Loading…')}</Notice>
      : metric==='web_funnel'?data.web_funnel?<WebsiteFunnel data={data.web_funnel} locale={p.locale}/>:
        <Notice error>{copyText('Website visitor data is unavailable.')}</Notice>
      : <Card testID="analytics-plot" style={{padding:14,gap:12}}>
        <Title small>{metrics[metric]}</Title>
        {data.warming&&<Copy muted small>{copyText('Loading earlier samples…')}</Copy>}
        {!data.series.length?(data.warming?null:<Copy muted>{copyText('No data in this time range.')}</Copy>):table?
          <Table data={data} names={names} title={dimension==='all'?copyText('Metric'):dimensions[dimension]} live={metric==='live'} locale={p.locale}/>:
          <>
            <Copy muted small>{caption(metric,data.step,p.locale)}</Copy>
            <Chart key={key} picked={picked} toggle={toggle} data={data} names={names} locale={p.locale} zoom={setRange}/>
            {data.series.length>10&&<Button compact secondary onPress={()=>showTable(true)}>
              {copyText('Showing the top 10. View all {n} in the table',{n:data.series.length})}
            </Button>}
          </>}
        {data.estimated_unique&&(metric==='unique'||table)&&
          <Copy small muted>{copyText('Unique user counts are estimates.')}</Copy>}
        {dimension==='country'&&<Copy small muted>{copyText('Country uses the device region.')}</Copy>}
      </Card>}
    {data?.acquisition&&<AcquisitionTables data={data.acquisition} locale={p.locale}/>}
  </>;
}
