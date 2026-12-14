import type {DraftItem} from '../platform/chat-share-types';

export type ChatCameraProps = {
  onClose:()=>void;
  onPhoto:(photo:Omit<DraftItem,'id'>)=>void;
};

export function ChatCamera(_props:ChatCameraProps){return null;}
