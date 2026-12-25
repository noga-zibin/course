export type ConnectionStatus = 'waiting' | 'connecting' | 'connected' | 'stalled';
export type MediaFailure =
  | 'media_permission'
  | 'media_device_missing'
  | 'media_device_unavailable'
  | 'media_unsupported'
  | 'media_capture_failed';

export type SignalKind = 'offer' | 'answer' | 'candidate';
export type Signal = {peer: string; kind: SignalKind; data: string};
export type JoinResult = {peers: string[]; iceServers: RTCIceServer[]};
export type PollResult = {peers: string[]; events: (Signal & {seq: number})[]};

interface SignalingRequest {
  (method: 'POST', suffix: '/join'): Promise<JoinResult>;
  (method: 'GET', suffix: `?after=${number}`): Promise<PollResult>;
  (method: 'POST', suffix: '', body: Signal): Promise<unknown>;
  (method: 'DELETE', suffix: ''): Promise<unknown>;
}

export type CallOptions = {
  me: string;
  video: boolean;
  request: SignalingRequest;
  changed: (streams: Record<string, MediaStream>) => void;
  ended: (message: string, reason?: MediaFailure) => void;
  onConnectionStatus?: (status: ConnectionStatus) => void;
  muted?: boolean;
  cameraEnabled?: boolean;
};

export type CallSession = {
  close: () => void;
  mute: (muted: boolean) => void;
  camera: (enabled: boolean) => void;
};

export type CallEngine = {start: (options: CallOptions) => CallSession};
