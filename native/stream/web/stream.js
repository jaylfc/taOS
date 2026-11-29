// SPDX-License-Identifier: AGPL-3.0-or-later
// Minimal taOS stream test client: pairs with taos-input's PAKE and device
// key (crypto.js, served unchanged), opens the encrypted channel, takes the
// WebRTC offer, shows the video and reports what it decoded.
(function () {
  "use strict";
  var app = document.getElementById("app");
  var video = document.getElementById("video");
  var el = function (id) { return document.getElementById(id); };
  var pc = null, conn = null, creds = null, memCreds = null, pingTimer = null;
  var stats = { videoFrames: 0, decoded: 0, audioEnergy: 0, audioRms: 0, state: "connecting", hello: null, sdp: "", error: "", ice: "" };
  window.__stream = stats; // read by the pipeline checks

  function view(n) { app.setAttribute("data-view", n); }
  function setStatus(s) { stats.state = s; el("status").textContent = s; }

  // ---- the device key lives in this origin's IndexedDB (no WebCrypto on plain HTTP) ----
  function idb() {
    return new Promise(function (res, rej) {
      try {
        var r = indexedDB.open("taos-stream", 1);
        r.onupgradeneeded = function () { r.result.createObjectStore("kv"); };
        r.onsuccess = function () { res(r.result); };
        r.onerror = function () { rej(r.error); };
      } catch (e) { rej(e); }
    });
  }
  function kv(mode, fn) {
    return idb().then(function (db) {
      return new Promise(function (res, rej) {
        var tx = db.transaction("kv", mode), out = fn(tx.objectStore("kv"));
        tx.oncomplete = function () { res(out && out.result); };
        tx.onerror = function () { rej(tx.error); };
      });
    });
  }

  // ---- WebRTC ----
  function startPeer() {
    pc = new RTCPeerConnection({ iceServers: [], bundlePolicy: "max-bundle" });
    pc.onicecandidate = function (ev) {
      if (ev.candidate) { conn.send({ t: "ice", mline: ev.candidate.sdpMLineIndex || 0, cand: ev.candidate.candidate }); }
    };
    pc.ontrack = function (ev) {
      var stream = ev.streams[0] || new MediaStream([ev.track]);
      if (ev.track.kind === "video") { video.srcObject = stream; var p = video.play(); if (p && p.catch) { p.catch(function () {}); } }
      // One consumer only: the Web Audio graph below. A second consumer of the
      // same remote track (an <audio> element) steals frames from the receiver.
      if (ev.track.kind === "audio") { stats.audioStream = stream; }
    };
    pc.oniceconnectionstatechange = function () { stats.ice = pc.iceConnectionState; setStatus("ice " + pc.iceConnectionState); };
  }

  function onMessage(m) {
    if (m.t === "hello") { stats.hello = m; setStatus("attaching"); view("watch"); conn.send({ t: "attach" }); }
    else if (m.t === "offer") {
      stats.offers = (stats.offers || 0) + 1;
      if (pc) { return; } // one negotiation per attach
      stats.sdp = m.sdp; startPeer();
      pc.setRemoteDescription({ type: "offer", sdp: m.sdp })
        .then(function () { return pc.createAnswer(); })
        .then(function (a) { return pc.setLocalDescription(a).then(function () { conn.send({ t: "answer", sdp: a.sdp }); }); })
        .catch(function (e) { stats.error = String(e); setStatus("error"); });
    }
    else if (m.t === "ice") { if (pc) { pc.addIceCandidate({ candidate: m.cand, sdpMLineIndex: m.mline }).catch(function () {}); } }
    else if (m.t === "error") { stats.error = m.msg; setStatus("error: " + m.msg); }
    else if (m.t === "state") { stats.engineState = m.state; }
  }

  function connect() {
    setStatus("connecting");
    conn = TaosCrypto.connect((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws", creds, WebSocket, {
      onmessage: onMessage,
      onclose: function (why) { stats.closed = why; setStatus("closed: " + why); clearInterval(pingTimer); }
    });
    clearInterval(pingTimer);
    pingTimer = setInterval(function () { if (conn && conn.isOpen()) { conn.send({ t: "ping", n: Date.now() }); } }, 5000);
  }

  // ---- what was decoded ----
  var ac = null, analyser = null, buf = null;
  function audioSetup() {
    if (ac || !stats.audioStream) { return; }
    var AC = window.AudioContext || window.webkitAudioContext;
    ac = new AC();
    var src = ac.createMediaStreamSource(stats.audioStream);
    analyser = ac.createAnalyser(); analyser.fftSize = 2048; buf = new Float32Array(analyser.fftSize);
    src.connect(analyser);
    analyser.connect(ac.destination); // heard through the one graph
    if (ac.resume) { ac.resume(); }
  }
  el("sound").addEventListener("click", function () { audioSetup(); });
  function sample() {
    var q = video.getVideoPlaybackQuality ? video.getVideoPlaybackQuality() : null;
    stats.videoFrames = q ? q.totalVideoFrames : 0;
    el("frames").textContent = stats.videoFrames;
    if (analyser) {
      analyser.getFloatTimeDomainData(buf);
      var s = 0; for (var i = 0; i < buf.length; i++) { s += buf[i] * buf[i]; }
      stats.audioRms = Math.sqrt(s / buf.length);
      el("rms").textContent = stats.audioRms.toFixed(3);
    }
    if (pc && pc.getStats) {
      pc.getStats().then(function (r) {
        r.forEach(function (s) {
          if (s.type === "inbound-rtp" && s.kind === "video") { stats.decoded = s.framesDecoded || 0; }
          if (s.type === "inbound-rtp" && s.kind === "audio") {
            stats.audioEnergy = s.totalAudioEnergy || 0;
            stats.audioRtp = { packets: s.packetsReceived, lost: s.packetsLost, concealed: s.concealedSamples, samples: s.totalSamplesReceived, jitter: s.jitter };
          }
        });
      }).catch(function () {});
    }
  }
  setInterval(sample, 250);

  el("leave").addEventListener("click", function () { if (conn) { conn.send({ t: "detach" }); conn.close(); } if (pc) { pc.close(); } setStatus("disconnected"); });

  // ---- pairing ----
  function pairError(m) { el("pair-error").textContent = m || ""; }
  el("pair-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var code = el("code").value.replace(/\D/g, "");
    if (code.length !== 6) { pairError("Enter the six digit code."); return; }
    pairError("");
    var name = el("name").value.trim() || "Phone";
    TaosCrypto.pair(function (path, body) {
      return fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
        .then(function (r) { return r.json().catch(function () { return { ok: false, error: "unexpected answer" }; }); })
        .then(function (j) { if (!j || !j.ok) { throw new Error((j && j.error) || "Could not pair."); } return j; });
    }, code, name).then(function (c) {
      creds = c;
      return kv("readwrite", function (s) { return s.put(c, "creds"); }).catch(function () { memCreds = c; });
    }).then(function () { connect(); })
      .catch(function (e) { pairError(e && e.message ? e.message : "Could not pair."); });
  });

  kv("readonly", function (s) { return s.get("creds"); }).catch(function () { return memCreds; }).then(function (c) {
    if (c) { creds = c; connect(); } else { setStatus("unpaired"); view("pair"); }
  });
})();
