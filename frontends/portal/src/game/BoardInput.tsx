import type {ReactElement, ReactNode} from 'react';
import type {BoardCamera, BoardRect} from './boardInputGeometry';
import type {SelectionSource} from './dragSelection';
import type {GameSpec, Point, Scene, Target} from './types';

export type BoardInputResult =
  | {kind:'tap';choice?:{kind:'target'|'piece';id:string};source:string|null;selected:string|null;touch:boolean}
  | {kind:'drop';piece:string;target?:string}
  | {kind:'selection';source:SelectionSource;at:Point}
  | {kind:'clear'};

export type BoardInputProps = {
  spec:GameSpec;
  scene:Scene;
  order:ReadonlyMap<string,number>;
  revision:number;
  presentedRevision:number;
  moveCount?:number;
  lastMoveWasOwn:boolean;
  active:boolean;
  selected:string|null;
  selectionRequired:boolean;
  sources?:SelectionSource[];
  width:number;
  height:number;
  fill:boolean;
  view:BoardRect;
  bounds:BoardRect;
  camera:BoardCamera;
  cameraEnabled:boolean;
  onResult:(result:BoardInputResult)=>void|Promise<boolean|void>;
  onCamera:(camera:BoardCamera)=>void;
  renderHeld:(id:string)=>ReactNode;
  renderPreview:(target:Target)=>ReactNode;
  renderDestination:(target:Target,accessible:boolean)=>ReactNode;
};

export type BoardInput = {
  heldId?:string;
  selection?:SelectionSource;
  wrapCanvas?:(canvas:ReactElement)=>ReactElement;
  wrapPiece?:(piece:ReactElement,root:string)=>ReactElement;
  feedback?:ReactNode;
  destinationHints?:ReactNode;
  drawsSelectedTargets?:boolean;
};

export function useBoardInput(_props:BoardInputProps):BoardInput {
  return {};
}
