// mx_call.js — Роевой P2P-мессенджер, видеозвонки, BWT-сжатие и гео-маяк ГЛОНАСС
const MXCall = { 
  peerId: 'MX-' + Math.random().toString(36).substring(2, 8).toUpperCase(),
  geoCell: 'UFA-00',
  stats: { upBytes: 1024, downBytes: 1024, isRelay: !/Mobi|Android/i.test(navigator.userAgent) },
  keyPair: null,
  sharedKey: null,
  getTorrentRatio() {
    return +(this.stats.upBytes / Math.max(1, this.stats.downBytes)).toFixed(2);
  },
  bwtEncode(str) {
    const s = str + '\x03';
    const rot = Array.from({ length: s.length }, (_, i) => s.slice(i) + s.slice(0, i)).sort();
    return { last: rot.map(r => r[r.length - 1]).join(''), idx: rot.indexOf(s) };
  },
  bwtDecode(last, idx) {
    const table = Array(last.length).fill('');
    for (let i = 0; i < last.length; i++) {
      for (let j = 0; j < last.length; j++) table[j] = last[j] + table[j];
      table.sort();
    }
    return table[idx].replace('\x03', '');
  },
  async initCrypto() {
    this.keyPair = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveKey']);
    return await crypto.subtle.exportKey('jwk', this.keyPair.publicKey);
  },
  async deriveSecret(remoteJwk) {
    const pub = await crypto.subtle.importKey('jwk', remoteJwk, { name: 'ECDH', namedCurve: 'P-256' }, true, []);
    this.sharedKey = await crypto.subtle.deriveKey(
      { name: 'ECDH', public: pub }, this.keyPair.privateKey,
      { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']
    );
  },
  async encryptPacket(text) {
    const bwt = this.bwtEncode(text);
    const raw = new TextEncoder().encode(JSON.stringify(bwt));
    this.stats.upBytes += raw.byteLength;
    if (!this.sharedKey) return btoa(unescape(encodeURIComponent(JSON.stringify(bwt))));
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const enc = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, this.sharedKey, raw);
    return JSON.stringify({ iv: Array.from(iv), data: Array.from(new Uint8Array(enc)) });
  },
  detectGlonassCell(cb) {
    if (!navigator.geolocation) return cb(this.geoCell);
    navigator.geolocation.getCurrentPosition(pos => {
      const lat = pos.coords.latitude.toFixed(2);
      const lon = pos.coords.longitude.toFixed(2);
      this.geoCell = `GLONASS_${lat}_${lon}`;
      cb(this.geoCell);
    }, () => cb(this.geoCell), { timeout: 3000 });
  },
  async decryptPacket(payload) {
    let bwt;
    if (!this.sharedKey) {
      bwt = JSON.parse(decodeURIComponent(escape(atob(payload))));
    } else {
      const box = JSON.parse(payload);
      const dec = await crypto.subtle.decrypt(
        { name: 'AES-GCM', iv: new Uint8Array(box.iv) },
        this.sharedKey, new Uint8Array(box.data)
      );
      bwt = JSON.parse(new TextDecoder().decode(dec));
    }
    const text = this.bwtDecode(bwt.last, bwt.idx);
    this.stats.downBytes += text.length;
    return text;
  },
  pc: null,
  dataChan: null,
  localStream: null,
  signalTimer: null,
  seenSignals: new Set(),
  apiUrl: window.location.hostname.includes('github.io') ? '' : '/api/swarm_signal',
  async pushSignal(signalObj, toPeer = '') {
    if (!this.apiUrl) return;
    try {
      const r = await fetch(this.apiUrl, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ peerId: this.peerId, to: toPeer, geoCell: this.geoCell, ratio: this.getTorrentRatio(), isRelay: this.stats.isRelay, signal: signalObj })
      });
      const d = await r.json();
      if (d.inbox) for (const item of d.inbox) await this.handleSignal(item);
    } catch (e) {}
  },
  async handleSignal(item) {
    const sigKey = item.from + '_' + item.ts;
    if (this.seenSignals.has(sigKey)) return;
    this.seenSignals.add(sigKey);
    const s = item.signal;
    if (!s || !this.pc) return;
    if (s.pubKey && this.keyPair && !this.sharedKey) await this.deriveSecret(s.pubKey);
    if (s.sdp && s.sdp.type === 'offer') {
      await this.pc.setRemoteDescription(new RTCSessionDescription(s.sdp));
      const ans = await this.pc.createAnswer();
      await this.pc.setLocalDescription(ans);
      const myPub = this.keyPair ? await crypto.subtle.exportKey('jwk', this.keyPair.publicKey) : null;
      await this.pushSignal({ sdp: ans, pubKey: myPub }, item.from);
    } else if (s.sdp && s.sdp.type === 'answer') {
      await this.pc.setRemoteDescription(new RTCSessionDescription(s.sdp));
    } else if (s.ice) {
      try { await this.pc.addIceCandidate(new RTCIceCandidate(s.ice)); } catch (e) {}
    }
  },
  async startP2PSession(onMessage, onRemoteStream, iceServers = []) {
    this.pc = new RTCPeerConnection({ iceServers });
    this.pc.onicecandidate = (e) => { if (e.candidate) this.pushSignal({ ice: e.candidate }); };
    this.pc.ondatachannel = (e) => { this.dataChan = e.channel; this.bindChan(onMessage); };
    this.dataChan = this.pc.createDataChannel('mx_swarm_chat', { ordered: true });
    this.bindChan(onMessage);
    this.pc.ontrack = (e) => { if (onRemoteStream) onRemoteStream(e.streams[0]); };
    try {
      this.localStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
      this.localStream.getTracks().forEach(t => this.pc.addTrack(t, this.localStream));
    } catch (e) {}
    const offer = await this.pc.createOffer();
    await this.pc.setLocalDescription(offer);
    const myPub = this.keyPair ? await crypto.subtle.exportKey('jwk', this.keyPair.publicKey) : null;
    await this.pushSignal({ sdp: offer, pubKey: myPub });
    clearInterval(this.signalTimer);
    this.signalTimer = setInterval(() => this.pushSignal(null), 2000);
    return { offer, stream: this.localStream, ratio: this.getTorrentRatio(), isRelay: this.stats.isRelay };
  },
  bindChan(onMessage) {
    if (!this.dataChan) return;
    this.dataChan.onmessage = async (e) => { const msg = await this.decryptPacket(e.data); if (onMessage) onMessage(msg); };
  },
  async sendSwarmMessage(text) {
    const pkt = await this.encryptPacket(text);
    if (this.dataChan && this.dataChan.readyState === 'open') this.dataChan.send(pkt);
    return pkt;
  },
  closeSession() {
    clearInterval(this.signalTimer);
    if (this.localStream) this.localStream.getTracks().forEach(t => t.stop());
    if (this.pc) this.pc.close();
    this.pc = null; this.localStream = null;
  }
};



