import {Directory,File,Paths} from 'expo-file-system';
import {Platform} from 'react-native';
import media from './media.json';
const folder=new Directory(Paths.cache,'visual');
folder.create({idempotent:true});
export const baseUrl=folder.uri.replace(/\/$/,'');
export async function materialize(index){
  const {name,mime,data}=media[index===1&&Platform.OS==='android'?3:index],file=new File(folder,name);
  file.write(data,{encoding:'base64'});
  return {id:'file'+index,uri:file.uri,name,mime,size:file.size};
}
export async function store({id,uri}){
  const out=new Directory(folder,'messenger','rooms','a'.repeat(64),'attachments','me');
  out.create({intermediates:true,idempotent:true});
  new File(uri).copy(new File(out,id));
}

// Native video and audio normally download the attachment from the server.
// The disposable mailbox already holds those bytes at the exact request URI.
File.downloadFileAsync=async(url,destination)=>{
  if(!url.startsWith(baseUrl+'/messenger/'))throw Error('Unknown fixture attachment');
  new File(url).copy(destination);
  return destination;
};
