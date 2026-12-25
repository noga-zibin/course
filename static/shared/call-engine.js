// @ts-check

/** @typedef {import('./call-engine-types').CallEngine} CallEngine */
/** @typedef {import('./call-engine-types').CallOptions} CallOptions */
/** @typedef {import('./call-engine-types').CallSession} CallSession */
/** @typedef {import('./call-engine-types').ConnectionStatus} ConnectionStatus */
/** @typedef {import('./call-engine-types').MediaFailure} MediaFailure */
/** @typedef {import('./call-engine-types').SignalKind} SignalKind */
/** @typedef {{pc: RTCPeerConnection, started: number, relayed: boolean}} Peer */

/* The browser and the system WebView use the same WebRTC signaling protocol. */
(function (
  /** @type {typeof globalThis & {BuildPlayCall?: CallEngine}} */ root,
  /** @type {() => CallEngine} */ factory,
) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BuildPlayCall = factory();
})(globalThis, function () {
  /** @param {RTCPeerConnection} pc */
  const connected = pc => ['connected','completed'].includes(pc.iceConnectionState);
  /**
   * @param {unknown} name
   * @param {boolean} video
   * @returns {[MediaFailure, string]}
   */
  function mediaFailure(name, video) {
    const devices = video ? 'camera and microphone' : 'microphone';
    switch (name) {
      case 'NotAllowedError':
      case 'SecurityError':
        return ['media_permission', `Allow ${devices} access in your browser or device settings, then try the call again.`];
      case 'NotFoundError':
      case 'OverconstrainedError':
        return ['media_device_missing', `Connect or enable your ${devices}, then try the call again.`];
      case 'NotReadableError':
      case 'AbortError':
        return ['media_device_unavailable', `Could not start your ${devices}. Close other apps that might be using your media devices, then try the call again.`];
      case 'NotSupportedError':
        return ['media_unsupported', `This browser could not use your ${devices}. Try the call in another browser or on another device.`];
      default:
        return ['media_capture_failed', `Could not start your ${devices}. Check your devices and permissions, then try the call again.`];
    }
  }

  /** @param {CallOptions} options @returns {CallSession} */
  function start({me, video, request, changed, ended, onConnectionStatus, muted=false, cameraEnabled=video}) {
    /** @type {Map<string, Peer>} */
    const peers = new Map();
    /** @type {Map<string, MediaStream>} */
    const streams = new Map();
    /** @type {Map<string, RTCIceCandidateInit[]>} */
    const waiting = new Map();
    /** @type {MediaStream | undefined} */
    let local;
    /** @type {ReturnType<typeof setTimeout> | undefined} */
    let timer;
    /** @type {number | null} */
    let connectingSince = null;
    /** @type {ConnectionStatus | undefined} */
    let lastStatus;
    let stopped = false, sequence = 0, hadPeer = false;
    function reportConnection() {
      if (!onConnectionStatus || stopped) return;
      // Remote tracks can be delivered before ICE has found a working path.
      /** @type {ConnectionStatus} */
      let status;
      if (!peers.size || Array.from(peers.values()).some(({pc}) => connected(pc))) {
        connectingSince = null;
        status = peers.size ? 'connected' : 'waiting';
      } else {
        const now = Date.now();
        connectingSince ??= now;
        status = now - connectingSince >= 20000 ? 'stalled' : 'connecting';
      }
      if (status !== lastStatus) {
        lastStatus = status;
        onConnectionStatus(status);
      }
    }
    /**
     * @param {string} peer
     * @param {SignalKind} kind
     * @param {RTCSessionDescription | RTCIceCandidateInit | null} data
     */
    const send = (peer, kind, data) => request('POST', '', {peer, kind, data:JSON.stringify(data)});
    function publish() { if (!stopped) changed(Object.fromEntries(streams)); }
    function close() {
      if (stopped) return;
      stopped = true;
      clearTimeout(timer);
      for (const {pc} of peers.values()) pc.close();
      local?.getTracks().forEach(t => t.stop());
      void request('DELETE', '').catch(() => {});
    }
    async function run() {
      /** @type {MediaStream} */
      let captured;
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new DOMException('', 'NotSupportedError');
        local = captured = await navigator.mediaDevices.getUserMedia({audio:true, video});
      } catch (error) {
        const [reason, message] = mediaFailure(error && typeof error === 'object' && 'name' in error ? error.name : undefined, video);
        fail({message}, reason);
        return;
      }
      if (stopped) { local.getTracks().forEach(t => t.stop()); return; }
      local.getAudioTracks().forEach(track => track.enabled = !muted);
      local.getVideoTracks().forEach(track => track.enabled = cameraEnabled);
      streams.set(me, local); publish();
      const {iceServers} = await request('POST', '/join');
      if (stopped) { await request('DELETE',''); return; }
      /** @param {string} id */
      function peerFor(id) {
        const existing = peers.get(id);
        if (existing) return existing.pc;
        const pc = new RTCPeerConnection({iceServers:iceServers.slice(0,1)});
        peers.set(id, {pc, started:Date.now(), relayed:false});
        captured.getTracks().forEach(track => pc.addTrack(track, captured));
        pc.ontrack = event => { if (event.streams[0]) { streams.set(id, event.streams[0]); publish(); } };
        pc.onicecandidate = e => {
          if (!stopped && e.candidate) void send(id,'candidate',e.candidate.toJSON()).catch(() => {});
        };
        return pc;
      }
      async function poll() {
        const page = await request('GET', `?after=${sequence}`);
        if (stopped) return;
        const others = page.peers.filter(id => id !== me);
        if (hadPeer && !others.length) { close(); ended('Call ended'); return; }
        if (others.length) hadPeer = true;
        for (const id of others) {
          if (peers.has(id)) continue;
          const pc=peerFor(id);
          if (me < id) {
            await pc.setLocalDescription(await pc.createOffer());
            await send(id, 'offer', pc.localDescription);
          }
        }
        for (const [id, state] of peers) {
          const pc=state.pc;
          if (!others.includes(id)) {
            pc.close(); peers.delete(id); waiting.delete(id); streams.delete(id); publish();
          } else if (me < id && !state.relayed && iceServers.length > 1 && pc.signalingState === 'stable'
              && !connected(pc) && Date.now()-state.started >= 7500) {
            state.relayed=true;
            pc.setConfiguration({iceServers});
            await pc.setLocalDescription(await pc.createOffer({iceRestart:true}));
            await send(id,'offer',pc.localDescription);
          }
        }
        for (const event of page.events) {
          sequence=event.seq;
          if (!others.includes(event.peer)) continue;
          const pc=peerFor(event.peer);
          if (event.kind === 'candidate') {
            /** @type {RTCIceCandidateInit} */
            const data = JSON.parse(event.data);
            if (pc.remoteDescription) await pc.addIceCandidate(data);
            else waiting.set(event.peer,[...(waiting.get(event.peer)||[]),data]);
          } else {
            /** @type {RTCSessionDescriptionInit} */
            const data = JSON.parse(event.data);
            if (event.kind === 'offer' && pc.remoteDescription) pc.setConfiguration({iceServers});
            await pc.setRemoteDescription(data);
            for (const candidate of waiting.get(event.peer)||[]) await pc.addIceCandidate(candidate);
            waiting.delete(event.peer);
            if (event.kind === 'offer') {
              await pc.setLocalDescription(await pc.createAnswer());
              await send(event.peer,'answer',pc.localDescription);
            }
          }
        }
        reportConnection();
        if (!stopped) timer=globalThis.setTimeout(() => void poll().catch(fail), 900);
      }
      await poll();
    }
    /** @param {unknown} error @param {MediaFailure} [reason] */
    function fail(error, reason) {
      if (stopped) return;
      const message = error && typeof error === 'object' && 'message' in error ? error.message : undefined;
      close();
      ended(typeof message === 'string' && message ? message : 'Call disconnected', reason);
    }
    void run().catch(fail);
    return {close,
      mute(value) {
        muted = value;
        local?.getAudioTracks().forEach(track => track.enabled = !muted);
      },
      camera(value) {
        cameraEnabled = value;
        local?.getVideoTracks().forEach(track => track.enabled = cameraEnabled);
      },
    };
  }
  return {start};
});
