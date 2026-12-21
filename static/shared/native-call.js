(() => {
  const root=document.querySelector('main'), callbacks=new Map(), tiles=new Map();
  const post=message=>window.ReactNativeWebView.postMessage(JSON.stringify(message));
  let next=0,session,options,layout={compact:false,positions:{}};
  function position(){
    // Older apps rely on the document's grid and plain text labels.
    const placed=layout.compact||layout.nativeLabels;
    root.className=placed?'compact':'';
    for(const [id,tile] of tiles){
      const point=layout.positions[id];
      const native=layout.nativeLabels&&point;
      tile.lastElementChild.hidden=!!native;
      tile.style.width=native?point.width+'px':'';
      tile.style.height=native?point.height+'px':'';
      tile.style.left=placed && point?point.x+'px':'';
      tile.style.top=placed && point?point.y+'px':'';
    }
  }
  function changed(streams){
    for(const [id,tile] of tiles)if(!streams[id]){tile.remove();tiles.delete(id);}
    for(const [id,stream] of Object.entries(streams)){
      let tile=tiles.get(id);
      if(!tile){
        tile=document.createElement('article');const video=document.createElement('video');
        video.autoplay=true;video.playsInline=true;video.muted=id===options.me;
        const label=document.createElement('b');label.textContent=id===options.me?'You':options.members[id]||'Participant';
        tile.append(video,label);root.append(tile);tiles.set(id,tile);
      }
      const video=tile.firstElementChild;if(video.srcObject!==stream){video.srcObject=stream;void video.play().catch(()=>{});}
    }
    position();post({type:'streams',ids:Object.keys(streams)});
  }
  window.buildPlayMedia=message=>{
    if(message.type==='result'){
      const cb=callbacks.get(message.id);if(cb){callbacks.delete(message.id);message.error?cb.reject(Error(message.error)):cb.resolve(message.value);}
    }else if(message.type==='start'&&!session){
      options=message;
      session=window.BuildPlayCall.start({...options,changed,ended:error=>post({type:'ended',error}),
        request:(method,suffix,body)=>new Promise((resolve,reject)=>{
          const id=++next;callbacks.set(id,{resolve,reject});post({type:'request',id,method,suffix,body});
        })});
    }else if(message.type==='layout'){layout=message;position();}
    else if(message.type==='mute')session?.mute(message.value);
    else if(message.type==='camera')session?.camera(message.value);
    else if(message.type==='close')session?.close();
  };
  post({type:'ready'});
})();
