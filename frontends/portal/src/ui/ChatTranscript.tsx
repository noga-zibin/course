import React,{useEffect,useRef,useState} from 'react';
import {AppState,StyleSheet,View} from 'react-native';
import {CHAT_DAY_HEIGHT} from './ChatViewport';
import {Copy,colors} from './components';
import {calendarDay,formatActivityTimestamp} from './activity-timestamp';

export function useToday(){
  const [today,setToday]=useState(()=>calendarDay(new Date()));
  useEffect(()=>{
    let timer:ReturnType<typeof setTimeout>;
    function refresh(){
      clearTimeout(timer);
      const now=new Date(),next=new Date(now);
      setToday(calendarDay(now));
      next.setHours(24,0,0,0);
      timer=setTimeout(refresh,next.getTime()-now.getTime());
    }
    refresh();
    const subscription=AppState.addEventListener('change',state=>{if(state==='active')refresh();});
    return ()=>{clearTimeout(timer);subscription.remove();};
  },[]);
  return today;
}

export function chatBubble(own:boolean){
  return [s.bubble,own?s.mine:s.theirs];
}

// The history is chronological. Older personal-agent entries have no timestamp,
// so leave that prefix unlabelled until the first dated group reaches the top.
export function useChatDays<T extends {key:string;stamp?:number}>(
  timeline:T[],locale:string,renderRow:(row:T,showTime:boolean)=>React.ReactNode,
  testID='chat-pinned-day',
){
  const today=useToday();
  const days=new Map<number|null,T[]>();
  for(const row of timeline){
    const day=row.stamp!==undefined&&Number.isFinite(row.stamp)?calendarDay(new Date(row.stamp)):null;
    const rows=days.get(day);
    if(rows)rows.push(row);
    else days.set(day,[row]);
  }
  // Keep the floating pill outside the scroll content. Native sticky wrappers
  // otherwise participate in the bottom-aligned flex layout of short threads.
  const offsets=useRef(new Map<number,number>());
  const scrollY=useRef(0);
  const [readingDay,setReadingDay]=useState<number|null|undefined>();
  const firstDay=days.keys().next().value;
  const pinned=readingDay!==undefined&&days.has(readingDay)?readingDay:firstDay;
  const onScroll=(y:number)=>{
    scrollY.current=y;
    let next=firstDay;
    for(const day of days.keys()){
      if(day===firstDay||day===null)continue;
      if((offsets.current.get(day)??Infinity)>y)break;
      next=day;
    }
    setReadingDay(next);
  };
  const datePill=(day:number)=><View style={s.datePill}>
    <Copy small accessibilityRole="header" style={{fontWeight:'700'}}>
      {formatActivityTimestamp(days.get(day)![0].stamp,locale,{today,style:day<today?'activity':'day-heading'})}
    </Copy>
  </View>;
  const header=pinned!=null&&<View testID={testID} pointerEvents="none" style={s.dateHeader}>{datePill(pinned)}</View>;
  const content=Array.from(days,([day,rows])=>
    <View key={day??'undated'} style={s.dayRows} onLayout={event=>{
      if(day!==null)offsets.current.set(day,event.nativeEvent.layout.y);
      onScroll(scrollY.current);
    }}>
      {/* Keep the divider's measured height when it becomes the pinned heading. */}
      {day!==null&&day!==firstDay&&<View pointerEvents="none" aria-hidden={day===pinned}
        style={[s.dateHeader,day===pinned&&{opacity:0}]}>
        {datePill(day)}
      </View>}
      {rows.map(row=><React.Fragment key={row.key}>{renderRow(row,day===today)}</React.Fragment>)}
    </View>
  );
  return {header,content,onScroll};
}

const s=StyleSheet.create({
  dateHeader:{alignItems:'center',justifyContent:'center',minHeight:CHAT_DAY_HEIGHT,paddingVertical:4},
  datePill:{borderRadius:16,paddingHorizontal:12,paddingVertical:4,backgroundColor:colors.raised},
  dayRows:{direction:'ltr',gap:6,flexShrink:0},
  bubble:{minWidth:60,maxWidth:'86%',borderRadius:14,paddingHorizontal:11,paddingVertical:6,gap:2},
  mine:{alignSelf:'flex-end',backgroundColor:'#294244',borderBottomRightRadius:4},
  theirs:{alignSelf:'flex-start',backgroundColor:colors.raised,borderBottomLeftRadius:4},
});
