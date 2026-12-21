export const MATCH_CONTROLS_WIDTH=80, MATCH_CONTROLS_HEIGHT=44;
export const DOCKED_REPORT_BUTTON_WIDTH=40;
export const MATCH_DOCK_HEIGHT=46, MATCH_DOCK_CLEARANCE=MATCH_DOCK_HEIGHT+4;
export type BugPoint={x:number;y:number};
type Insets={top:number;right:number;bottom:number;left:number};

export function matchControlsSize(width:number,insets:Insets) {
  return {width:Math.min(MATCH_CONTROLS_WIDTH,Math.max(0,width-insets.left-insets.right-10)),
    height:MATCH_CONTROLS_HEIGHT};
}

export function splitMatchRemote(safeWidth:number) {
  return safeWidth < 640;
}

export function matchDockSize(width:number,insets:Insets,hasRemote=false) {
  const safeWidth=width-insets.left-insets.right;
  return {width:Math.max(0,safeWidth-10),height:MATCH_DOCK_HEIGHT*(hasRemote&&splitMatchRemote(safeWidth)?2:1)};
}

export function matchDockButtonWidth(width:number,slots:number) {
  return Math.max(0,Math.min(44,Math.floor((width-90)/Math.max(1,slots))));
}

/** Anchor the control at the top-left of the visible viewport and its safe area. */
export function bugControlOrigin(width:number,height:number,insets:Insets,size:{width:number;height:number},origin:BugPoint={x:0,y:0}):BugPoint {
  return {
    x:origin.x+Math.min(insets.left+5,Math.max(0,width-size.width)),
    y:origin.y+Math.min(insets.top+2,Math.max(0,height-size.height)),
  };
}

/** How far the full-screen pair can move from its safe top-left anchor. */
export function fullscreenTravel(width:number,height:number,insets:Insets):BugPoint {
  const size=matchControlsSize(width,insets);
  const anchor=bugControlOrigin(width,height,insets,size);
  return {
    x:Math.max(0,width-insets.right-5-size.width-anchor.x),
    y:Math.max(0,height-insets.bottom-2-size.height-anchor.y),
  };
}

export function clampOffset(offset:BugPoint,travel:BugPoint):BugPoint {
  'worklet';
  return {x:Math.max(0,Math.min(offset.x,travel.x)),y:Math.max(0,Math.min(offset.y,travel.y))};
}
