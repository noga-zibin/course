// External viewers use the basename as the title. Keep readable names,
// including non-Latin ones, without allowing paths, URLs or hidden files.
export function attachmentName(name:string){
  const clean=name.replace(/[^\p{L}\p{M}\p{N}_. ()-]/gu,'_').replace(/^[. ]+/,'').trimEnd();
  if(!clean)return 'Attachment';
  // Android limits a component to 255 bytes. Preserve the extension when
  // shortening a multibyte name. Iterate by code point to avoid splitting it.
  const suffix=clean.match(/\.[a-zA-Z0-9]{1,16}$/)?.[0]??'';
  const stem=clean.slice(0,clean.length-suffix.length);
  let remaining=255-suffix.length,result='';
  for(const char of stem){
    const code=char.codePointAt(0)!;
    remaining-=code<128?1:code<2048?2:code<65536?3:4;
    if(remaining<0)break;
    result+=char;
  }
  return result+suffix;
}
