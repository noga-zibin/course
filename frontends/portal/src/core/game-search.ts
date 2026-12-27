import {gameCopy} from './game-copy';
import type {Game} from './types';

// Upper/lower expansion also handles ß and final sigma in offline matching.
export function gameSearchWords(value: string): string[] {
  return value.normalize('NFC').toUpperCase().toLowerCase().replace(/ß/g,'ss').replace(/ς/g,'σ').match(/[\p{L}\p{N}_]+/gu) || [];
}

export function gameSuggestionMatches(games: Game[], query: string, limit = 6, remote: Game[] = []) {
  const words=gameSearchWords(query);
  if(!words.length)return [];
  const phrase=words.join(' ');
  const score=(name:string)=>{
    const title=gameSearchWords(name),joined=title.join(' ');
    if(!words.every(word=>title.some(part=>part.startsWith(word))))return Infinity;
    return joined===phrase?0:joined.startsWith(phrase)?1:2;
  };
  const unique=new Map<string,{game:Game;score:number;alternativeName?:string}>();
  const remoteOrder=new Map(remote.map((game,index)=>[game.id,index]));
  for(const game of [...remote,...games.filter(game=>!remoteOrder.has(game.id))]){
    if(!game||typeof game.id!=='string'||typeof game.name!=='string')continue;
    const sourceName=game._sourceText?.name;
    let rank=Math.min(score(game.name),typeof sourceName==='string'?score(sourceName):Infinity);
    let alternativeName:string|undefined;
    const copy=gameCopy(game);
    for(const name of game.alternative_names??[]){
      if(typeof name!=='string')continue;
      const alternativeRank=score(name);
      if(alternativeRank<rank){
        rank=alternativeRank;
        alternativeName=copy(name)===name?name:undefined;
      }
    }
    // A server result can match a private alias that this client cannot see.
    if(!Number.isFinite(rank)&&remoteOrder.has(game.id))rank=3;
    const existing=unique.get(game.id);
    if(Number.isFinite(rank)&&(!existing||rank<existing.score||(rank===existing.score&&existing.alternativeName&&!alternativeName))){
      unique.set(game.id,{game,score:rank,alternativeName});
    }
  }
  const position=(game:Game)=>remoteOrder.get(game.id)??remote.length;
  return [...unique.values()].sort((a,b)=>
    position(a.game)-position(b.game)||a.score-b.score||a.game.name.localeCompare(b.game.name)
  ).slice(0,limit);
}

export function gameSuggestions(games: Game[], query: string, limit = 6): Game[] {
  return gameSuggestionMatches(games,query,limit).map(({game})=>game);
}

export function gameSuggestionForSubmit(suggestions: ReturnType<typeof gameSuggestionMatches>, activeId: string | null) {
  return activeId===null?suggestions[0]:suggestions.find(({game})=>game.id===activeId);
}
