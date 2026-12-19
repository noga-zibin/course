import media from './media.json';
export const baseUrl=location.origin;
const files=new Map();
const fetchOriginal=window.fetch.bind(window);
window.fetch=(url,options)=>{
  const file=files.get(String(url).split('/').pop());
  return file?Promise.resolve(new Response(file)):fetchOriginal(url,options);
};
export async function materialize(index){
  const {name,mime,data}=media[index];
  const file=new File([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],name,{type:mime});
  return {id:'file'+index,file,name,mime,size:file.size};
}
export async function store({id,file}){files.set(id,file);}
