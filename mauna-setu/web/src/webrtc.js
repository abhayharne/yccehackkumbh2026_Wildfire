// One patient initiates every negotiation. The doctor only answers.
export function call({room, token, code, security, role, stream, status, remote, message, structured, ping, channels, fail}) {
  const socket = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/signal');
  let pc, videoSender, paused = false, ended = false;
  const links = {};
  const signal = packet => socket.send(JSON.stringify(packet));

  function report() {
    if (ended || !pc) return;
    const media = pc.getTransceivers();
    const secure = media.length && media.every(t =>
      t.sender.transport?.state === 'connected' && t.receiver.transport?.state === 'connected');
    const data = pc.sctp?.transport?.state === 'connected' &&
      ['msg','kp'].every(k => links[k]?.readyState === 'open');
    security('Both invitations verified · ' +
      (socket.url.startsWith('wss:') ? 'WSS' : 'Local WS') +
      ' · Media ' + (secure ? 'DTLS-SRTP' : 'pending') +
      ' · Chat and signs ' + (data ? 'DTLS' : 'pending'));
  }
  const timer = setInterval(report, 500);

  function register(channel) {
    const {label} = channel;
    if (!['kp', 'msg', 'ping'].includes(label) || links[label]) return channel.close();
    links[label] = channel;
    if (label === 'kp') channel.binaryType = 'arraybuffer';
    if (label === 'msg') channel.binaryType = 'arraybuffer';
    if (label === 'ping') channel.onmessage = e => {
      if (channel === links.ping && typeof e.data === 'string' && e.data.length <= 512) ping(e.data);
    };
    if (label === 'msg') channel.onmessage = e => {
      if (channel !== links.msg) return;
      // Structured packets arrive as bytes and are validated by protocol.js. Text is plain chat.
      if (e.data instanceof ArrayBuffer) {
        if (e.data.byteLength <= 4096) structured(e.data);
        return;
      }
      if (typeof e.data === 'string' && e.data.length <= 1000) message(e.data);
    };
    channel.onopen = channel.onclose = () => {
      if (links[label] === channel) channels(links);
    };
    channels(links);
  }

  function reset() {
    const previous = pc;
    pc = videoSender = null;
    for (const key of Object.keys(links)) delete links[key];
    previous?.close();
    channels(links);
    remote(null);
  }

  function connect() {
    reset();
    status('Connecting');
    const peer = pc = new RTCPeerConnection({iceServers: []});
    const incoming = new MediaStream();
    for (const track of stream.getTracks()) {
      if (track.kind === 'video' && paused) {
        videoSender = peer.addTransceiver('video',{direction:'sendrecv',streams:[stream]}).sender;
      } else {
        const sender = peer.addTrack(track,stream);
        if (track.kind==='video') videoSender = sender;
      }
    }
    peer.ontrack = e => {
      if (pc !== peer) return;
      incoming.addTrack(e.track);
      remote(incoming);
    };
    peer.onicecandidate = e => {
      if (e.candidate && pc === peer && socket.readyState === WebSocket.OPEN)
        signal({type:'ice-candidate', candidate:e.candidate});
    };
    peer.onconnectionstatechange = () => {
      if (pc !== peer) return;
      switch (peer.connectionState) {
        case 'connected': status('Connected'); break;
        case 'disconnected': status('Reconnecting'); break;
        case 'failed': fail('Call failed. Check that both devices can reach each other on Wi-Fi.'); break;
      }
    };
    if (role === 'patient') {
      register(peer.createDataChannel('kp', {ordered:false, maxRetransmits:0}));
      register(peer.createDataChannel('msg', {ordered:true}));
      register(peer.createDataChannel('ping', {ordered:true}));
    } else {
      peer.ondatachannel = e => { if (pc === peer) register(e.channel); };
    }
    return peer;
  }

  socket.onopen = () => signal({type:'join', role, room, token, code});
  // Serialize SDP and ICE work so an early candidate waits for setRemoteDescription.
  let pending = Promise.resolve();
  socket.onmessage = event => {
    pending = pending.then(async () => {
      if (ended) return;
      const packet = JSON.parse(event.data);
      switch (packet.type) {
        case 'error': return fail(packet.message);
        case 'left': reset(); status('Peer left · Waiting'); return;
        case 'waiting': security('Your invitation verified · Waiting for peer'); status('Waiting'); return;
        case 'ready': {
          const peer = connect();
          if (role === 'patient') {
            await peer.setLocalDescription(await peer.createOffer());
            if (pc === peer) signal({type:'offer', description:peer.localDescription});
          }
          break;
        }
        case 'offer':
          await pc.setRemoteDescription(packet.description);
          await pc.setLocalDescription(await pc.createAnswer());
          if (pc) signal({type:'answer', description:pc.localDescription});
          break;
        case 'answer': await pc.setRemoteDescription(packet.description); break;
        case 'ice-candidate': if (pc) await pc.addIceCandidate(packet.candidate); break;
      }
    }).catch(() => { if (!ended) fail('Connection setup failed. Leave and join again.'); });
  };
  socket.onclose = () => { if (!ended) fail('Consultation closed. Request a fresh invitation.'); };
  return {
    async pauseVideo(value) {
      if (!videoSender) throw Error('No peer');
      await videoSender.replaceTrack(value ? null : stream.getVideoTracks()[0]);
      paused = value;
    },
    send(text) {
      if (links.msg?.readyState !== 'open' || links.msg.bufferedAmount > 65536) return false;
      links.msg.send(text);
      return true;
    },
    sendPing(text) {
      if (links.ping?.readyState !== 'open') return false;
      links.ping.send(text);
      return true;
    },
    close() {
      ended = true;
      clearInterval(timer);
      security('Closed');
      reset();
      socket.close();
    }
  };
}
