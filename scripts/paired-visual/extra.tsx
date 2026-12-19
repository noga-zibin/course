import React from 'react';
import {ScrollView,View} from 'react-native';
import {Context} from './src/ui/context';
import {ContactSelection} from './src/ui/ContactSelection';
import {PortalDrawerItems,TrustedDrawerItems} from './src/ui/PortalHeader';
import {Catalog} from './src/ui/screens';
import {CatalogViewport} from './src/ui/catalog-viewport';
import {AccountDialog} from './src/ui/AccountDialog';
import {NotificationInbox} from './src/ui/Notifications';
import {PrivacyDialog} from './src/ui/PrivacyDialog';
import {GameInstructions} from './src/ui/GameInstructions';
import {GameSearch} from './src/ui/GameSearch';
import {Title,Dialog} from './src/ui/components';
import {Leaderboard} from './src/ui/Leaderboard';
import {Store} from './src/ui/Store';
import {AIConfirmation} from './src/ui/AIConsent';
import animals from './animals.json';
import backgrounds from './visual-backgrounds.json';
import starter from './src/core/bundled-tictactoe.json';

const noop=()=>{};
const game={...starter,id:'bundled-tictactoe',version:1};
const players=['Ada','Sam','Alex','Bea','Noah'];
const people=players.map((name,i)=>({name,identifiers:[name.toLowerCase()+'@example.test', '+1 212 555 010'+i]}));
const entries=players.map((display_name,i)=>({user_id:i===1?'sample':String(i),display_name,rank:i+1,
  picture_url:Object.values(animals)[i],wins:10-i,draws:1,losses:i,tokens_earned:[22,11,7,1,0][i]}));
const shop=Object.entries(animals).map(([name,picture],i)=>({
  id:'avatar-'+name,name:name[0].toUpperCase()+name.slice(1),price:[1,4,10,20,30][i],
  picture,kind:'avatar',rarity:i<2?'Common':'Rare',
})).concat(backgrounds.slice(0,5).map(bg=>({kind:'background',name:bg.name,id:'background-'+bg.id,picture:bg.uri,price:20,rarity:'Rare'})));
const items=['Your turn','Invitation to play','New message'].map((title,i)=>({id:String(i),title,
  body:['Ada made a move in Tic-tac-toe.','Bea invited you to play.','Alex sent a photo.'][i],
  url:'/portal#matches',created_at:new Date(Date.now()-(i+1)*60000).toISOString()}));

export function Extra({state}){
  const viewport=React.useMemo(()=>new CatalogViewport(()=>null),[]);
  const account=state==='login'?null:{id:'sample',display_name:'Sam',picture_url:animals.bat,linked:[]};
  const actions={
    async request(method,path){
      if(path.startsWith('/leaderboard')){
        if(state==='leaders-error')throw Error('Rankings unavailable');
        return {entries:state==='leaders-empty'?[]:entries};
      }
      if(path==='/store/cosmetics')return shop;
      if(path==='/users/me/store')return {token_balance:state==='shop-empty'?0:19,owned_cosmetic_ids:['avatar-bat'],equipped_cosmetic_ids:['avatar-bat']};
      if(path==='/users/sample')return account;
      return new Promise(()=>{});
    },
    suggestGames:async()=>[],refresh:noop,
  };
  const p={account,accounts:[],authConfig:{},network:true,actions,baseUrl:'http://127.0.0.1:8734',
    notifications:items,locale:'en-US',network:true,games:[game],savedGames:[game],myMatches:[],localMatches:[],
    recentGames:[game],popularGames:[game],profiles:{},gameCategories:[],cursors:{},presentation:{}};
  const value={p,run:async task=>task(),openAccount:noop,notify:noop,navigate:noop,openGame:noop};
  return <Context.Provider value={value}>
    {state.startsWith('contacts')?<ContactSelection rows={state==='contacts-empty'?[]:people} busy={state==='contacts-busy'} close={noop} save={noop}/>:
     state==='privacy'?<PrivacyDialog visible onClose={noop}/>:
     state==='login'?<AccountDialog visible onClose={noop}/>:
     state==='inbox'?<NotificationInbox visible onClose={noop} onOpen={noop}/>:
     state==='consent'?<AIConfirmation busy={false} confirm={noop} cancel={noop}/>:
     state==='menu'||state==='trusted'?<Dialog visible drawer title="Menu" onClose={noop}>
       <PortalDrawerItems account={account} selected="games" baseUrl={p.baseUrl} ready unread={3}
         gamesLabel="Games" matchesLabel="Matches" attention={{matches:1,feedback:2}}/>
       {state==='trusted'&&<TrustedDrawerItems approvals={2} selected="games"/>}
     </Dialog>:
     <ScrollView contentContainerStyle={{padding:14,gap:14}}>
       {state==='catalog'?<Catalog viewport={viewport}/>:state==='search'?<GameSearch/>:
        state==='instructions'?<><Title>{game.name}</Title><GameInstructions game={{...game,tutorial_text:game.description}}/></>:
        state.startsWith('leaders')?<Leaderboard/>:state.startsWith('shop')?<Store/>:null}
     </ScrollView>}
  </Context.Provider>;
}
