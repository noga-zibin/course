import React,{createContext,forwardRef,useCallback,useContext,useEffect,useRef,useState} from 'react';
import {Dimensions,Platform,ScrollView,View,type ScrollViewProps,type ViewStyle} from 'react-native';

// These histories already compensate for the height of prepended rows.
// Browser anchoring can otherwise update scrollTop before the resize callback
// and cause the same height change to be applied twice.
export const manualHistoryAnchor = Platform.OS==='web' ? {overflowAnchor:'none'} as ViewStyle : undefined;

// A page can contain several lists and horizontal rows. Listen to their
// actual vertical scroll owner without re-rendering the page on each tick.
const ScrollListeners=createContext<Set<()=>void>|null>(null);
export const PagedScrollView=forwardRef<React.ComponentRef<typeof ScrollView>,ScrollViewProps>(
  function PagedScrollView({children,onScroll,onContentSizeChange,onLayout,...props},ref){
    const listeners=useRef(new Set<()=>void>()).current;
    const update=()=>{for(const listener of listeners)listener();};
    return <ScrollListeners.Provider value={listeners}>
      <ScrollView {...(Platform.OS==="web"?{dataSet:{pagedScroll:"true"}}:{})} ref={ref} scrollEventThrottle={32} {...props}
        onLayout={event=>{onLayout?.(event);update();}}
        onContentSizeChange={(width,height)=>{onContentSizeChange?.(width,height);update();}}
        onScroll={event=>{onScroll?.(event);update();}}>
        {children}
      </ScrollView>
    </ScrollListeners.Provider>;
  });

export function useNearViewport(disabled=false){
  const listeners=useContext(ScrollListeners);
  const ref=useRef<React.ComponentRef<typeof View>>(null);
  const [near,setNear]=useState(false);
  const measure=useCallback(()=>{
    if(disabled||(Platform.OS==='web'&&typeof IntersectionObserver==='function'))return;
    const view=ref.current;
    view?.measureInWindow((_x,y,width,height)=>{
      if(view===ref.current)setNear(width>0&&y+height>=-320&&y<Dimensions.get('window').height+320);
    });
  },[disabled]);
  useEffect(()=>{
    if(disabled)return;
    if(Platform.OS==='web'&&typeof IntersectionObserver==='function'&&ref.current){
      const observer=new IntersectionObserver(entries=>setNear(entries[0].isIntersecting),
        {root:(ref.current as unknown as HTMLElement).closest('[data-paged-scroll]'),rootMargin:'320px 0px'});
      observer.observe(ref.current as unknown as Element);
      return ()=>observer.disconnect();
    }
    measure();
    listeners?.add(measure);
    return ()=>{listeners?.delete(measure);};
  },[measure,listeners,disabled]);
  return {near,anchor:{ref,onLayout:measure,collapsable:false}};
}

// Remount when the cursor changes so a short page fills the viewport, but
// never automatically retry the same failed cursor in a tight loop.
export function PageBoundary({load,children}:{load:()=>unknown;children?:React.ReactNode}){
  const {near,anchor}=useNearViewport();
  const latest=useRef(load);latest.current=load;
  useEffect(()=>{if(near)void latest.current();},[near]);
  return <View {...anchor} style={{minHeight:1}}>{children}</View>;
}

export function Progressive<T>({items,render,size=12}:{items:T[];render:(item:T,index:number)=>React.ReactNode;size?:number}){
  const [limit,setLimit]=useState(size);
  return <>{items.slice(0,limit).map(render)}
    {items.length>limit&&<PageBoundary key={limit} load={()=>setLimit(limit+size)}/>}
  </>;
}

// Reserve the final dimensions before the thumbnail mounts so loading an
// older photo doesn't move the reader. Keep an opened viewer mounted.
export function DeferredPhoto({children}:{children:React.ReactNode}){
  const [shown,setShown]=useState(false);
  const {near,anchor}=useNearViewport(shown);
  useEffect(()=>{if(near)setShown(true);},[near]);
  return <View {...anchor} style={{width:240,maxWidth:'100%',minHeight:180,alignSelf:'flex-start'}}>
    {shown&&children}
  </View>;
}
