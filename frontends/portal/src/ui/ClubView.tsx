import React,{useEffect,useState} from 'react';
import {ActivityIndicator,ScrollView,View,useWindowDimensions} from 'react-native';
import {useSafeAreaInsets} from 'react-native-safe-area-context';
import {portal} from '../core';
import {Context,type AppContext,type Portal} from './context';
import {useDestinations} from './destinations';
import {useNotificationDelivery} from './useNotificationDelivery';
import {Button,Copy,Notice,Row,colors} from './components';
import type {MatchHistoryController} from './matchHistory';
import {matchDockSize} from './bugPosition';
import type {PageNavigation} from './pageHistory';

// A separate root keeps Portal sign-in callbacks, app handoffs, recovery,
// notifications and account switching out of the Clubs document.
export function ClubView({p,slug,history,toolbar,focused,menuOpen,closeMenu,detailsOpen,closeDetails}:{
  p:Portal;slug:string;history:MatchHistoryController;toolbar:(navigation:PageNavigation)=>React.ReactNode;
  focused:boolean;menuOpen:boolean;closeMenu:()=>void;detailsOpen:boolean;closeDetails:()=>void;
}){
  const back=()=>window.location.assign('/clubs/'+encodeURIComponent(slug));
  const regular=()=>window.location.assign('/portal');
  const [target]=useState(()=>new URLSearchParams(location.hash.slice(1)));
  const match=target.get('match');
  const [feedback,setFeedback]=useState(target.get('feedback')??'');
  const [notice,setNotice]=useState('');
  const [failed,setFailed]=useState(false);
  const destinations=useDestinations(true);
  const {width}=useWindowDimensions(),insets=useSafeAreaInsets();
  const delivery=useNotificationDelivery(p,async()=>{},setNotice,true);
  useEffect(()=>{
    const changed=(event:StorageEvent)=>{
      if(!event.key||event.key==='buildplay.clubs.current-account.v1'||event.key==='buildplay.clubs.accounts.v1')location.reload();
    };
    window.addEventListener('storage',changed);
    void portal.bootstrapClub(match).catch(error=>{setFailed(true);setNotice(error.message);});
    return ()=>window.removeEventListener('storage',changed);
  },[match]);
  useEffect(()=>{
    if(!p.ready||!p.selectedMatch||p.selectedMatch.status==='over')return;
    let busy=false;
    const refresh=async()=>{
      if(busy||document.hidden)return;
      busy=true;
      try{await p.actions.refreshMatch();}catch{/* Keep the board and retry on the next poll. */}
      finally{busy=false;}
    };
    const timer=setInterval(refresh,4000);
    window.addEventListener('focus',refresh);
    return ()=>{clearInterval(timer);window.removeEventListener('focus',refresh);};
  },[p.ready,p.selectedMatch?.id,p.selectedMatch?.status]);
  const openGame=async(_id:string,code?:string)=>window.location.assign(code?'/game/'+encodeURIComponent(code):'/portal');
  const context:AppContext={p,notify:setNotice,notifyStatus:setNotice,notificationDelivery:delivery,
    run:async task=>{try{await task();}catch(error){setNotice(String(error));}},
    navigate:back,openAccount:back,openGame,openMatch:async()=>back(),showSelectedMatch:back};
  const links=<Row><Button secondary onPress={back}>Back to club</Button>
    <Button secondary onPress={regular}>BuildPlay.fun</Button></Row>;
  const board=!!p.selectedMatch?.club_match&&!!match&&!!destinations&&!failed;
  return <Context.Provider value={context}>
    <View style={{flex:1,backgroundColor:colors.background,paddingTop:board&&!focused?matchDockSize(width,insets,true).height+4:0}}>
      {!board&&links}
      {(notice||p.error||p.storageError)&&<Notice error onDismiss={()=>{setNotice('');p.actions.clearError();}}>
        {notice||p.error||p.storageError}</Notice>}
      {failed?<Copy>Open your club to sign in or choose another board.</Copy>:
        !destinations||!p.ready?<ActivityIndicator/>:
        board?<destinations.MatchStage history={history} focused={focused} menuHeader={links}
          openChat={back} closeChat={closeMenu} menuOpen={menuOpen} onCloseMenu={closeMenu}
          detailsOpen={detailsOpen} onCloseDetails={closeDetails}/>:
        match?<Copy>This board is unavailable.</Copy>:
        feedback?<destinations.Build selected={feedback} onSelect={setFeedback} readable onGame={openGame}/>:
        <ScrollView><destinations.Build selected="" onSelect={setFeedback} readable onGame={openGame}/></ScrollView>}
    </View>
    {board&&toolbar({canGoBack:true,onBack:()=>{back();return true;}})}
  </Context.Provider>;
}
