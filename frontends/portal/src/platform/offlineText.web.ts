import type {Dictionary} from './fullDictionary';
export let offlineText:Dictionary=require('./login-copy.json');
export function installFullDictionary(dictionary:Dictionary) {offlineText=dictionary;}
