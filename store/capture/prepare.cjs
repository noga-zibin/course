// Run only in a disposable Actions checkout. Feed demo data to the native screens.
const fs = require('node:fs'), vm = require('node:vm');
if (process.env.GITHUB_ACTIONS !== 'true') throw Error('Use a disposable runner');
const read = path => fs.readFileSync(path, 'utf8');
const write = (path, text) => fs.writeFileSync(path, text);
const assets = {}, covers = {}, boards = {};
const games = ['chess','checkers','connect4','backgammon','mancala','reversi','hex'];
for (const id of games) {
  const raw = JSON.parse(read('games/declarative/'+id+'.json'));
  const name = raw.name.replace(/ \(Declarative\)/i,'');
  covers[id] = raw.images[0].svg;
  assets[id] = {id, name, version:1, renderer_type:'declarative', description:raw.description,
    cover_url:'/cover/'+id, allowed_player_counts:raw.allowed_player_counts, supports_local_practice:true};
  if (!games.slice(0,4).includes(id)) continue;
  const game = assets[id];
  Object.assign(game, {all_state_public:raw.all_state_public, server_code:raw.server_code,
    game_logic_rules:raw.rules, game_ui_rules:raw.ui_instructions, tutorial_text:raw.tutorial,
    declarative_ui:JSON.parse(JSON.stringify(raw.declarative_ui).replaceAll(' (Declarative)',''))});
  const players = ['Maya','Eli'].map((name,i)=>({name, display_name:name, id:'seat'+i,
    player_index:i, active:true, kind:'human', user_id:i?'eli':'maya',picture_url:'',max_loss:0}));
  const rules = vm.runInNewContext(raw.server_code+'\n;game;', {InvalidMove:Error},{timeout:3000});
  let roll=0;
  const ctx={players,pot:0,random:()=>[.88,.31,.48,.22][roll++%4],now:Date.now(),move_count:0};
  let result=rules.newMatch(ctx);
  const moves = id==='connect4' ? [3,2,4,3,1,5,2,1,2,3,3,2,5,4,6,0,4,5,1,4,0,6].map(column=>({column}))
    :id==='chess'?['e2e4','e7e5','g1f3','b8c6','f1c4','f8c5','c2c3','g8f6','d2d4','e5d4','c3d4','c5b4','b1c3','f6e4'].map(([a,b,c,d])=>({fr:8-b,fc:a.charCodeAt(0)-97,tr:8-d,tc:c.charCodeAt(0)-97}))
    :raw.walkthrough.steps.filter(s=>s.move).slice(0,id==='checkers'?16:2).map(s=>s.move);
  boards[id]=[];
  for (const move of moves) {
    if(!result.turn)break;
    const previous=players.findIndex(p=>p.id===result.turn[0]);
    try {
      result=rules.applyMove(result.state,result.turn[0],move,ctx);
      if(!result.turn)break;
      ctx.move_count++;
      const state = rules.viewFor ? rules.viewFor(result.state,players[0].id,ctx) : result.state;
      boards[id].push(structuredClone({id:'match-'+id,game_id:id,game_version:1,owner_user_id:'maya',
        players,status:'ongoing',match_kind:'multiplayer',state,move_count:ctx.move_count,
        turn_of_player_indices:[players.findIndex(p=>p.id===result.turn[0])],
        last_move_player_index:previous,created_at:new Date().toISOString(),token_pot:0,bet_per_player:0}));
    } catch(error){ console.log(id, error.message); break; }
  }
  console.log(name, boards[id].length);
}
const dir='frontends/portal/';
write(dir+'studio.json', JSON.stringify({assets,covers,boards}));
write(dir+'index.ts',read('store/capture/entry.tsx'));
function substitute(file, from, to){
  const path=dir+'src/'+file, before=read(path), after=before.replace(from,to);
  if (before===after)throw Error('Update staging hook for '+file);
  write(path,after);
}
substitute('App.tsx','await nativeLaunch()','{url:null,matchId:null,bootstrap:Promise.resolve()}');
substitute('App.tsx','setCall(null);setIncomingCall(null);','setCall((globalThis as any).demoCall);setIncomingCall(null);');
substitute('App.tsx',"useState<Screen>('games')","useState<Screen>((globalThis as any).demoScreen)");
substitute('App.tsx',"[chat,setChat]=useState('')","[chat,setChat]=useState((globalThis as any).demoRoom)");
// Reuse the actual call document and tile placement. Substitute two local camera inputs.
const photo=fs.readFileSync('store/capture/callers.jpg').toString('base64');
const media=read('static/shared/native-call.js').replace(/const video=tile.firstElementChild;.*$/m,
  "tile.firstElementChild.style.background='url(data:image/jpeg;base64,"+photo+") '+(id==='maya'?'0%':'100%')+' 50% / 200% auto no-repeat';");
const html=read('static/call-media.html').replace(/<meta http-equiv=.*$/m,'').replace(/<script.*?<\/script>/g,'')
  .replace('</body>', '<script>window.BuildPlayCall={start(o){o.changed({maya:{},eli:{}});return {close(){}}}};'+media+'</script></body>');
write(dir+'media.json',JSON.stringify({html}));
substitute('ui/CallOverlay.native.tsx',/source=\{\{uri:url\}\} originWhitelist=.*$/m, "source={require('../../media.json')} originWhitelist={['*']}");
substitute('ui/CallOverlay.native.tsx',"if(Platform.OS==='android'){","if(false){");
substitute('ui/CallOverlay.native.tsx','useState<Record<string,Point>>({})',
  "useState<Record<string,Point>>({maya:{x:require('react-native').Dimensions.get('window').width-240,y:Platform.OS==='ios'?175:143},eli:{x:require('react-native').Dimensions.get('window').width-124,y:Platform.OS==='ios'?175:143}})");
