import React,{useCallback,useLayoutEffect,useMemo,useRef,useState} from 'react';
import Animated,{useAnimatedProps,useAnimatedStyle,useSharedValue,withDelay,withTiming,type SharedValue} from 'react-native-reanimated';
import {GestureDetector,GestureStateManager,PointerType,useManualGesture} from 'react-native-gesture-handler';
import {scheduleOnRN,scheduleOnUI} from 'react-native-worklets';
import {Platform,StyleSheet,View} from 'react-native';
import Svg,{G,Path,type GProps} from 'react-native-svg';
import {recordDiagnosticEvent} from '../core/diagnostics';
import {selectionPickup,type SelectionSource} from './dragSelection';
import {pieceGrabOffset} from './dragPosition';
import {boardHit,boardInputGeometry,projectCanvas,projectPiece,scenePoint,tapChoice,type BoardCamera,type BoardRect,type InputTarget,type Projection} from './boardInputGeometry';
import type {BoardInput,BoardInputProps,BoardInputResult} from './BoardInput';
import type {Point} from './types';

const android=Platform.OS==='android';
const AnimatedGroup=Animated.createAnimatedComponent(G);
const AnimatedPath=Animated.createAnimatedComponent(Path);
const identity={matrix:[1,0,0,1,0,0]} as Partial<GProps>;

type Trace={down:number;continued:boolean;start:number;last:number;inputs:number;maxGap:number;slowGaps:number};
type Gesture={
  epoch:number; token:number; first:Point; down:number;continued:boolean;canvas:Projection; camera:BoardCamera;
  hit:ReturnType<typeof boardHit>; source:string|null; selected:string|null; grab:Point; touch:boolean; moved:boolean;
  selection?:SelectionSource; claimsTouch:boolean; pinch?:{distance:number;anchor:Point};
};
type Drag={id:string; token:number; x:number; y:number};
type Origin=Drag & {hidden:boolean};
type Feedback={piece?:string;piecePath?:string; target?:InputTarget; scale:number};

function translation(x:number,y:number) {
  'worklet';
  return x||y?{matrix:[1,0,0,1,x,y]} as Partial<GProps>:identity;
}

function MovingPiece({root,origin,feedback,glow,children}:{root:string;origin:SharedValue<Origin|null>;
  feedback:SharedValue<Feedback|null>;glow:SharedValue<number>;children:React.ReactNode}) {
  const animatedProps=useAnimatedProps<GProps>(()=>{
    const held=origin.value;
    if(held?.id===root)return android?{...translation(held.x,held.y),display:held.hidden?'none':'inline',opacity:1}:
      {...translation(held.x,held.y),opacity:held.hidden?0:1};
    return {...identity,...(android?{display:'inline'}:{}),opacity:feedback.value?.piece===root?1-.28*glow.value:1};
  });
  // The static parent lets Android SVG skip the concealed source without
  // blending an offscreen copy of the full board to achieve zero opacity.
  const group=<AnimatedGroup animatedProps={animatedProps}>{children}</AnimatedGroup>;
  return android?<G>{group}</G>:group;
}

function HeldArtwork({token,drag,origin,children}:{
  token:number;drag:SharedValue<Drag|null>;origin:SharedValue<Origin|null>;children:React.ReactNode;
}) {
  useLayoutEffect(()=>{
    scheduleOnUI(()=>{
      'worklet';
      const held=drag.value;
      if(held?.token===token)origin.value={...held,x:0,y:0,hidden:true};
    });
  },[drag,origin,token]);
  const animatedProps=useAnimatedProps(()=>{
    const held=drag.value;
    return held?.token===token?{...translation(held.x,held.y),opacity:1}:{...identity,opacity:0};
  });
  return <AnimatedGroup animatedProps={animatedProps}>{children}</AnimatedGroup>;
}

type Sprite={id:string;x:number;y:number;side:number};
function DragSprite({sprite,canvas,drag,origin,token,children}:{sprite:Sprite;canvas:Projection;drag:SharedValue<Drag|null>;
  origin:SharedValue<Origin|null>;token?:number;children:React.ReactNode}) {
  useLayoutEffect(()=>{
    if(!android||token===undefined)return;
    // The original moves on the first input. Conceal it only when the cropped
    // Android texture is mounted and ready to take over subsequent frames.
    scheduleOnUI(()=>{
      'worklet';
      const held=drag.value;
      if(held?.token===token)origin.value={...held,x:0,y:0,hidden:true};
    });
  },[drag,origin,token]);
  const {id,x,y,side}=sprite,{scaleX,scaleY}=canvas;
  const style=useAnimatedStyle(()=>{
    const held=drag.value,visible=held?.id===id&&(token===undefined||held.token===token);
    return {opacity:visible?1:0,transform:[
      {translateX:visible?held.x*scaleX:0},{translateY:visible?held.y*scaleY:0},
    ]};
  });
  return <Animated.View renderToHardwareTextureAndroid shouldRasterizeIOS style={[{
    position:'absolute',left:(x-canvas.x)*scaleX,top:(y-canvas.y)*scaleY,width:side*scaleX,height:side*scaleY,
  },style]}>
    <Svg width="100%" height="100%" preserveAspectRatio="none" viewBox={`${x} ${y} ${side} ${side}`}>{children}</Svg>
  </Animated.View>;
}

function TouchFeedback({feedback,glow}:{feedback:SharedValue<Feedback|null>;glow:SharedValue<number>}) {
  const animatedProps=useAnimatedProps(()=>{
    const mark=feedback.value,target=mark?.target;
    return {d:target?.path??mark?.piecePath??'',opacity:target||mark?.piecePath?glow.value:0,
      strokeWidth:(target?.lineWidth??0)+3/(mark?.scale??1)};
  });
  return <AnimatedPath animatedProps={animatedProps} pointerEvents="none" fill="#d5ff87" fillOpacity={.25}
    stroke="#eaffae" strokeLinecap="round" strokeLinejoin="round"/>;
}

function DragPreview({id,feedback,children}:{
  id:string;feedback:SharedValue<Feedback|null>;children:React.ReactNode;
}) {
  const animatedProps=useAnimatedProps<GProps>(()=>({...identity,display:feedback.value?.target?.id===id?'inline':'none'}));
  return <AnimatedGroup animatedProps={animatedProps}>{children}</AnimatedGroup>;
}

function DestinationHint({id,active,shown,targets,children}:{id:string;active:boolean;shown:boolean;targets:SharedValue<string[]>;children:React.ReactNode}) {
  const animatedProps=useAnimatedProps<GProps>(()=>({...identity,display:active&&(shown||targets.value.includes(id))?'inline':'none'}));
  return <AnimatedGroup animatedProps={animatedProps}>{children}</AnimatedGroup>;
}

function pinchGeometry(a:Point,b:Point) {
  'worklet';
  return {center:{x:(a.x+b.x)/2,y:(a.y+b.y)/2},distance:Math.hypot(a.x-b.x,a.y-b.y)};
}

function pinchCamera(gesture:Gesture,bounds:BoardRect,a:Point,b:Point):BoardCamera {
  'worklet';
  const {center,distance}=pinchGeometry(a,b),pinch=gesture.pinch!;
  const zoom=Math.max(.25,Math.min(6,gesture.camera.zoom*distance/Math.max(1,pinch.distance)));
  const width=bounds.width/zoom,height=bounds.height/zoom;
  const fitted=projectCanvas(gesture.canvas.width,gesture.canvas.height,{x:0,y:0,width,height},gesture.canvas.fill);
  const point=scenePoint(fitted,center);
  return {zoom,x:pinch.anchor.x-point.x-bounds.x-(bounds.width-width)/2,
    y:pinch.anchor.y-point.y-bounds.y-(bounds.height-height)/2};
}

export function useBoardInput(props:BoardInputProps):BoardInput {
  const {spec,scene,order,revision,presentedRevision,moveCount,lastMoveWasOwn,active,selected,selectionRequired,width,height,view,bounds,camera,fill,cameraEnabled}=props;
  const latest=useRef(props);
  latest.current=props;
  const play=useMemo(()=>({sources:props.sources,geometry:boardInputGeometry(spec,scene,order,android),selectionRequired}),
    [spec,scene,order,selectionRequired,props.sources]);
  const projection=useMemo(()=>projectCanvas(width,height,view,fill),[width,height,view.x,view.y,view.width,view.height,fill]);
  const sprites=useMemo(()=>{
    const pieces=scene.pieces??[],sources=pieces.filter(p=>!p.hidden&&!p.parent&&p.move_targets?.length);
    // Small standalone image pieces can be drawn before the touch. Keep the
    // original on-demand SVG path for groups, external labels and large scenes.
    // A pending save briefly disables input. Keep its prepared graphics
    // mounted so the same pieces can move again on the next turn.
    if(sources.length>8)return [];
    return sources.flatMap(piece=>{
      const geometry=play.geometry.pieces[piece.id];
      if(geometry.shape!=='image'||piece.text||pieces.some(p=>p.parent===piece.id))return [];
      const side=Math.ceil((Math.hypot(geometry.size.width+12,geometry.size.height+12)+2)*Math.abs(geometry.scale));
      if(side*Math.max(projection.scaleX,projection.scaleY)>256)return [];
      return [{id:piece.id,x:geometry.center.x-side/2,y:geometry.center.y-side/2,side}];
    });
  },[scene,play,projection]);
  const spriteIds=useMemo(()=>sprites.map(sprite=>sprite.id),[sprites]);
  const directSources=useMemo(()=>{
    const targets=scene.targets??[];
    if(targets.length>24)return [];
    return spriteIds.filter(id=>!targets.some(t=>t.preview?.length&&play.geometry.pieces[id].targets.some(dest=>dest.id===t.id)));
  },[scene,spriteIds,play]);
  const hintedTargets=useMemo(()=>selectionRequired?(scene.targets??[]).filter(t=>
    directSources.some(id=>play.geometry.pieces[id].targets.some(dest=>dest.id===t.id))):[],[selectionRequired,scene,directSources,play]);
  const pressedTargets=useSharedValue<string[]>([]);
  const snapshot=useSharedValue({epoch:0,play,active,selected,spriteIds,directSources,moveCount,lastMoveWasOwn});
  const frame=useSharedValue({width,height,view,bounds,camera,fill});
  const gesture=useSharedValue<Gesture|null>(null);
  const sequence=useSharedValue(0);
  const trace=useSharedValue<Trace|undefined>(undefined);
  const drag=useSharedValue<Drag|null>(null);
  const feedback=useSharedValue<Feedback|null>(null);
  const glow=useSharedValue(0);
  const origin=useSharedValue<Origin|null>(null);
  const pendingDrop=useSharedValue<number|null>(null);
  const nextContact=useSharedValue<{first:Point;down:number;touch:boolean;moveCount:number;width:number;height:number}|null>(null);
  const dropTiming=useRef<{ended:number;received:number;revision:number;token:number}|null>(null);
  const [lifted,setLifted]=useState<{id:string;token:number;epoch:number;selection?:SelectionSource}|null>(null);
  const epoch=useRef(0);

  const surface=useMemo(()=>({width,height,view,bounds,camera,fill}),
    [width,height,view.x,view.y,view.width,view.height,bounds,camera,fill]);
  const lastSurface=useRef<{surface:typeof surface;play:typeof play;revision:number;presentedRevision:number}|null>(null);
  useLayoutEffect(()=>{
    const nextEpoch=++epoch.current,previous=lastSurface.current;
    const reset=previous?.surface!==surface||previous.play!==play||previous.revision!==revision;
    const boardReplaced=previous?.presentedRevision!==presentedRevision ||
      previous.surface.width!==width || previous.surface.height!==height;
    lastSurface.current={surface,play,revision,presentedRevision};
    const timing=dropTiming.current;
    if(timing && presentedRevision!==timing.revision){
      recordDiagnosticEvent('game_drop_board_updated',{js_release_delay_ms:timing.received-timing.ended,
        release_to_board_commit_ms:Date.now()-timing.ended,playable:active});
      dropTiming.current=null;
    }
    scheduleOnUI(()=>{
      'worklet';
      frame.value=surface;
      snapshot.value={epoch:nextEpoch,play,active,selected,spriteIds,directSources,moveCount,lastMoveWasOwn};
      pressedTargets.value=[];
      if(pendingDrop.value!==null){
        if(!boardReplaced)return;
        pendingDrop.value=null;
        origin.value=null;
      }
      // Preserve a completed tap's brief flash during JavaScript validation.
      if(reset||gesture.value){
        drag.value=null;
        origin.value=null;
        feedback.value=null;
        glow.value=0;
      }
    });
  },[surface,play,revision,presentedRevision,moveCount,lastMoveWasOwn,width,height,active,selected,spriteIds,directSources,pressedTargets,frame,snapshot,gesture,drag,origin,feedback,glow,pendingDrop]);

  const mounted=useRef(true);
  useLayoutEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);

  const reportLift=useCallback((id:string,token:number,atEpoch:number,selection?:SelectionSource)=>{
    if(mounted.current&&epoch.current===atEpoch)setLifted({id,token,epoch:atEpoch,selection});
  },[]);
  const finish=useCallback((atEpoch:number,token:number,result:BoardInputResult|undefined,
      trace:Trace|undefined,ended:number)=>{
    if(!mounted.current)return;
    setLifted(old=>old?.token===token?null:old);
    if(trace)recordDiagnosticEvent('drag_performance',{
      surface:'game_piece',execution:'native_ui',outcome:result?.kind==='drop'?'released':'cancelled',
      input_events:trace.inputs,duration_ms:ended-trace.start,max_ui_update_gap_ms:trace.maxGap,
      touch_hold_ms:ended-trace.down,started_while_saving:trace.continued,
      ui_gaps_over_34ms:trace.slowGaps,js_release_delay_ms:Math.max(0,Date.now()-ended),
    });
    if(result?.kind==='drop'&&result.target){
      const received=Date.now();
      dropTiming.current={ended,received,revision:latest.current.presentedRevision,token};
      const submitted=epoch.current===atEpoch?latest.current.onResult(result):undefined;
      const restore=()=>{
        if(dropTiming.current?.token===token)dropTiming.current=null;
        scheduleOnUI(()=>{
          'worklet';
          if(pendingDrop.value===token){pendingDrop.value=null;origin.value=null;nextContact.value=null;}
        });
      };
      void Promise.resolve(submitted).then(accepted=>{if(!accepted)restore();},restore);
    }else if(epoch.current===atEpoch&&result)latest.current.onResult(result);
  },[pendingDrop,origin,nextContact]);
  const updateCamera=useCallback((next:BoardCamera,atWidth:number,atHeight:number)=>{
    if(mounted.current&&latest.current.width===atWidth&&latest.current.height===atHeight)
      latest.current.onCamera(next);
  },[]);

  function cancel(){
    'worklet';
    const held=gesture.value;
    if(!held)return;
    pressedTargets.value=[];
    gesture.value=null;
    drag.value=null;
    origin.value=null;
    feedback.value=null;
    glow.value=0;
    if(held?.claimsTouch)scheduleOnRN(finish,held.epoch,held.token,{kind:'clear'},trace.value,Date.now());
  }

  const cameraControls=spec.viewport.camera_controls===true;
  function beginContact(first:Point,touch:boolean,tag:number,down:number,continued:boolean){
    'worklet';
    const area=frame.value,model=snapshot.value,canvas=projectCanvas(area.width,area.height,area.view,area.fill);
    if(!(canvas.scale>0))return;
    trace.value=undefined;
    const point=scenePoint(canvas,first);
    const hit=model.active?boardHit(model.play.geometry,point,model.selected,model.play.selectionRequired):
      {piece:undefined,target:undefined,centered:false};
    const {piece,target}=hit;
    const selectedDestination=!!target&&(hit.centered||model.selected!==null&&
      !!model.play.geometry.pieces[model.selected]?.targets.some(item=>item.id===target.id));
    const source=piece?.targets.length&&!selectedDestination?piece.id:model.selected;
    const selection=piece?.targets.length?undefined:selectionPickup(model.play.sources,piece?.id,target?.id);
    const artwork=selection?model.play.geometry.pieces[selection.artwork]:piece;
    const claimsTouch=!!(piece||target||area.camera.zoom>1);
    if(!android&&model.play.selectionRequired&&model.selected===null&&piece&&model.directSources.includes(piece.id))
      pressedTargets.value=piece.targets.map(dest=>dest.id);
    gesture.value={epoch:model.epoch,token:++sequence.value,first:{x:first.x,y:first.y},down,continued,canvas,
      camera:area.camera,hit,source,selected:model.selected,touch,moved:false,claimsTouch,
      selection,grab:pieceGrabOffset(artwork?.center??point,point,canvas.scaleX,canvas.scaleY,hit.centered)};
    feedback.value=target&&(selectedDestination||!piece)?{target,scale:canvas.scale}:
      piece?{...(piece.pressPath&&(!piece.targets.length||android&&model.spriteIds.includes(piece.id))?{piecePath:piece.pressPath}:{piece:piece.id}),scale:canvas.scale}:null;
    glow.value=1;
    if(claimsTouch)GestureStateManager.activate(tag);
  }
  function resumeContact(tag:number){
    'worklet';
    const contact=nextContact.value,model=snapshot.value,area=frame.value;
    if(!contact||pendingDrop.value!==null||!model.active)return;
    if(model.moveCount===contact.moveCount)return;
    nextContact.value=null;
    // Re-hit-test the *new* legal board. A turn change remounts this
    // renderer. Replays, skipped moves and rotated boards cannot reuse a touch.
    if(model.lastMoveWasOwn&&model.moveCount===contact.moveCount+1&&area.width===contact.width&&area.height===contact.height)
      beginContact(contact.first,contact.touch,tag,contact.down,true);
  }
  const manual=useManualGesture({
    runOnJS:false,shouldCancelWhenOutside:false,cancelsTouchesInView:true,cancelsJSResponder:true,
    onTouchesDown:event=>{
      'worklet';
      const area=frame.value,current=gesture.value,model=snapshot.value;
      if(pendingDrop.value!==null){
        const first=event.changedTouches[0];
        nextContact.value=null;
        if(event.allTouches.length===1&&first&&model.moveCount!==undefined){
          nextContact.value={first:{x:first.x,y:first.y},down:Date.now(),touch:event.pointerType!==PointerType.MOUSE,
            moveCount:model.moveCount,width:area.width,height:area.height};
          GestureStateManager.activate(event.handlerTag);
        }
        return;
      }
      nextContact.value=null;
      pressedTargets.value=[];
      const canvas=current?.canvas??projectCanvas(area.width,area.height,area.view,area.fill);
      if(event.allTouches.length>=2){
        if(current?.pinch)return;
        const {center,distance}=pinchGeometry(event.allTouches[0],event.allTouches[1]);
        if(current?.claimsTouch)scheduleOnRN(finish,current.epoch,current.token,{kind:'clear'},trace.value,Date.now());
        else scheduleOnRN(finish,model.epoch,sequence.value,{kind:'clear'},undefined,Date.now());
        drag.value=null;origin.value=null;feedback.value=null;glow.value=0;
        trace.value=undefined;
        gesture.value={epoch:model.epoch,token:++sequence.value,first:center,down:Date.now(),continued:false,canvas,camera:area.camera,
          hit:{piece:undefined,target:undefined,centered:false},source:null,selected:null,grab:{x:0,y:0},touch:true,moved:true,claimsTouch:true,
          pinch:{distance,anchor:scenePoint(projectCanvas(area.width,area.height,area.view,area.fill),center)}};
        GestureStateManager.activate(event.handlerTag);
        return;
      }
      if(current)return;
      const first=event.changedTouches[0];
      if(!first||!(canvas.scale>0))return;
      beginContact(first,event.pointerType!==PointerType.MOUSE,event.handlerTag,Date.now(),false);
    },
    onTouchesMove:event=>{
      'worklet';
      resumeContact(event.handlerTag);
      const held=gesture.value;
      if(!held?.claimsTouch)return;
      const {canvas,camera:initialCamera}=held,area=frame.value,model=snapshot.value;
      if(held.pinch){
        if(cameraEnabled&&event.allTouches.length>=2)
          scheduleOnRN(updateCamera,pinchCamera(held,area.bounds,event.allTouches[0],event.allTouches[1]),canvas.width,canvas.height);
        return;
      }
      const at=event.allTouches[0];
      if(!at)return;
      const dx=at.x-held.first.x,dy=at.y-held.first.y;
      if(!held.moved&&Math.hypot(dx,dy)<=7)return;
      const pans=!held.selection&&!held.hit.piece&&(!held.hit.target||cameraControls&&initialCamera.zoom>1);
      if(held.epoch!==model.epoch&&!pans)return;
      const piece=held.selection?model.play.geometry.pieces[held.selection.artwork]:held.hit.piece;
      if(piece&&(piece.targets.length||held.selection)){
        const now=Date.now(),previous=trace.value,gap=previous?now-previous.last:0;
        if(!held.moved)gesture.value={...held,moved:true};
        trace.value={down:held.down,continued:held.continued,start:previous?.start??now,last:now,inputs:(previous?.inputs??0)+1,
          maxGap:Math.max(previous?.maxGap??0,gap),slowGaps:(previous?.slowGaps??0)+(gap>=34?1:0)};
        const next=projectPiece(canvas,at,held.grab,piece,held.touch&&!held.selection);
        const prepared=model.spriteIds.includes(piece.id);
        const position={id:piece.id,token:held.token,x:next.x,y:next.y};
        drag.value=position;
        // Let the checker start moving before drawing all of its destination
        // artwork. A tap reveals the same points as soon as the finger lifts.
        if(android&&previous&&now-previous.start>=34&&model.play.selectionRequired&&held.selected===null&&
            !pressedTargets.value.length&&model.directSources.includes(piece.id))
          pressedTargets.value=piece.targets.map(dest=>dest.id);
        if(!previous&&prepared&&!android)origin.value={...position,x:0,y:0,hidden:true};
        else if(!origin.value?.hidden)origin.value={...position,hidden:false};
        if(feedback.value?.target?.id!==next.target?.id||!previous)
          feedback.value=next.target?{target:next.target,scale:canvas.scale}:null;
        if(!previous&&(android||held.selected!==null||!model.directSources.includes(piece.id)))
          scheduleOnRN(reportLift,piece.id,held.token,held.epoch,held.selection);
      }else{
        if(!held.moved){gesture.value={...held,moved:true};feedback.value=null;}
        if(cameraEnabled&&pans)
          scheduleOnRN(updateCamera,{...initialCamera,x:initialCamera.x-dx/canvas.scaleX,y:initialCamera.y-dy/canvas.scaleY},canvas.width,canvas.height);
      }
    },
    onTouchesUp:event=>{
      'worklet';
      if(event.numberOfTouches>0)return;
      resumeContact(event.handlerTag);
      nextContact.value=null;
      const held=gesture.value,model=snapshot.value,at=event.changedTouches[0];
      if(!held?.claimsTouch){
        gesture.value=null;
        GestureStateManager.fail(event.handlerTag);
        return;
      }
      let result:BoardInputResult|undefined;
      let landed:Origin|null=null;
      if(!held.pinch&&at&&held.epoch===model.epoch&&model.active){
        const {canvas,hit,source}=held;
        const moved=held.moved||Math.hypot(at.x-held.first.x,at.y-held.first.y)>7;
        if(moved&&held.selection){
          if(at.x>=0&&at.x<=canvas.width&&at.y>=0&&at.y<=canvas.height)
            result={kind:'selection',source:held.selection,at:scenePoint(canvas,at)};
        }else if(moved&&hit.piece?.targets.length){
          const projected=at.x>=0&&at.x<=canvas.width&&at.y>=0&&at.y<=canvas.height?
            projectPiece(canvas,at,held.grab,hit.piece,held.touch,true):undefined;
          result={kind:'drop',piece:hit.piece.id,target:projected?.target?.id};
          if(projected?.target)landed={id:hit.piece.id,token:held.token,x:projected.x,y:projected.y,hidden:false};
        }else if(!moved){
          const last=boardHit(model.play.geometry,scenePoint(canvas,at),source,model.play.selectionRequired);
          result={kind:'tap',choice:tapChoice(hit,last,source),source,selected:held.selected,touch:held.touch};
        }
      }
      gesture.value=null;
      drag.value=null;
      // Keep a legal drop at the point the finger just released while the
      // isolated reducer and durable save run. Rejection restores the source.
      pendingDrop.value=landed?.token??null;
      origin.value=landed;
      if(result?.kind!=='tap'||result.choice?.kind!=='piece')pressedTargets.value=[];
      else if(android&&model.play.selectionRequired&&model.directSources.includes(result.choice.id))
        pressedTargets.value=model.play.geometry.pieces[result.choice.id].targets.map(dest=>dest.id);
      if(result?.kind==='tap'&&result.choice)glow.value=withDelay(80,withTiming(0,{duration:100}));
      else{feedback.value=null;glow.value=0;}
      scheduleOnRN(finish,held.epoch,held.token,result,trace.value,Date.now());
      GestureStateManager.deactivate(event.handlerTag);
    },
    onTouchesCancel:()=>{'worklet';nextContact.value=null;cancel();},
    onFinalize:cancel,
  });

  const wrapPiece=useCallback<NonNullable<BoardInput['wrapPiece']>>((piece,root)=>
    <MovingPiece key={piece.key} root={root} origin={origin} feedback={feedback} glow={glow}>{piece}</MovingPiece>,
    [origin,feedback,glow]);
  const held=active&&lifted?.epoch===epoch.current?lifted:null;
  const spriteOnly=android&&held&&selected===null&&directSources.includes(held.id);
  const destinations=held&&!spriteOnly?play.geometry.pieces[held.id]?.targets:undefined;
  const selectedTargets=active&&selectionRequired&&!held&&selected!==null&&directSources.includes(selected)
    ?play.geometry.pieces[selected].targets:undefined;
  return {
    selection:held?.selection,
    heldId:spriteOnly&&!selectionRequired?undefined:held?.id,
    drawsSelectedTargets:!!selectedTargets||Boolean(spriteOnly&&selectionRequired),
    // Reveal the already drawn art on contact. Once selection commits, expose
    // those same nodes as accessible buttons without mounting another SVG tree.
    // Android SVG groups skip display:none children before allocating a draw layer.
    destinationHints:hintedTargets.length?<G key="destination-hints">{hintedTargets.map(target=>{
      const shown=!!selectedTargets?.some(dest=>dest.id===target.id);
      return <DestinationHint key={target.id} id={target.id} active={active} shown={shown} targets={pressedTargets}>
        {props.renderDestination(target,shown)}
      </DestinationHint>;
    })}</G>:null,
    wrapCanvas:canvas=><GestureDetector gesture={manual}>{canvas}</GestureDetector>,
    wrapPiece,
    // Route physical touches through the manual gesture exactly once. SVG
    // accessibility nodes remain available beneath the transparent surface.
    feedback:<View collapsable={false} style={[StyleSheet.absoluteFill,{direction:'ltr'}]} pointerEvents="box-only"
      accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Svg width="100%" height="100%" preserveAspectRatio={fill?"none":undefined} style={{direction:'ltr'}} viewBox={`${view.x} ${view.y} ${view.width} ${view.height}`}>
        {destinations&&<G>{scene.targets?.filter(target=>target.preview?.length&&destinations.some(d=>d.id===target.id)).map(target=>
          <DragPreview key={target.id} id={target.id} feedback={feedback}>{props.renderPreview(target)}</DragPreview>)}</G>}
        <TouchFeedback feedback={feedback} glow={glow}/>
        {held&&!spriteIds.includes(held.id)&&<HeldArtwork token={held.token} drag={drag} origin={origin}>{props.renderHeld(held.id)}</HeldArtwork>}
      </Svg>
      {sprites.filter(sprite=>!android||held?.id===sprite.id).map(sprite=><DragSprite key={sprite.id} sprite={sprite} canvas={projection}
        drag={drag} origin={origin} token={android?held?.token:undefined}>
        {props.renderHeld(sprite.id)}
      </DragSprite>)}
    </View>,
  };
}
