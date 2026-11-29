# taos-stream

The desktop streaming engine (slice S2a): a phone-sized virtual output of the sway session, captured on its
own, encoded as H.264 and sent with Opus audio over WebRTC to a paired browser. Whatever happens to the
engine (stop, a crash, `kill -9`), the outputs are put back.

    taos-stream start --size 390x844 [--fps 30] [--bind auto|IP] [--port 7982] [--allow-net CIDR]...
                      [--allow-reserved-gpus] [--software] [--no-audio] [--config FILE] [--json]
    taos-stream stop | status | restore | pair | devices | revoke <id>|--all      (all take --json)

`start` makes a virtual output of that size through taos-cast's own sway code, picks the encoder (below),
listens on one private LAN address, and prints the URL. `pair` mints a one-time six digit code. Open the URL
on the phone (or any browser on the home network), enter the code, and the page shows the output.

This is slice S2a only: capture, encode, WebRTC, audio, authenticated signalling, restore. It does not move
workspaces onto the output, blank or lock the physical monitor, inject touch, or adapt the bitrate (later
slices). The page is a minimal test client, not the PWA.

## Choices, and why

**GStreamer `webrtcbin`, not `webrtcsink`.** `webrtcsink` (gst-plugins-rs) is not packaged in Debian 13, and
its signaller is a separate WebSocket server speaking its own protocol, which cannot carry taos-input's
authentication. `webrtcbin` ships in `gstreamer1.0-plugins-bad`, and the signalling here is a handful of
JSON messages (`attach`, `offer`, `answer`, `ice`, `detach`) sent inside the encrypted channel that
taos-input already authenticates. The engine does one negotiation per attach.

**Capture with `wf-recorder`** (wlr-screencopy), as taos-cast does: one named output (`-o`), constant frame
rate (`-r`, so a static screen still sends frames), raw I420 on a pipe into an `appsrc`. It runs only while a
viewer is attached (no viewer, no capture, no encoder) and is a recorded child of the restore record.
Dma-buf zero-copy into the encoder is NOT done here: the frames cross the CPU. That is the M3 measurement.

**Reuse, not a second pairing.** taos-cast supplies the virtual output, the restore record, `restore`, and the
watchdog (taos-cast is now also a library, `taos_cast::{sway, state, restore, supervise}`; its binary and tests
are unchanged). taos-input supplies the peer policy (`netpolicy`), the pairing PAKE and device keys (`auth`,
`pake`, `secure`), the HTTP and WebSocket front (its `server::App` trait: Host, Origin and peer checks, the
`/api/pair/*` endpoints, the signed handshake) and the page code (`crypto.js` and `vendor/noble.js` are
served from `input/web/`, unchanged). Nothing about pairing or the handshake is copied.

## Pairing and authentication

* Listens on one explicit private LAN address; the wildcard, multicast and public addresses are refused
  before the desktop is touched. Every peer is checked against the allowed networks before a byte is read.
* The page and its scripts are public to the LAN (they hold no power). Nothing else is served without
  authentication: the WebSocket handshake is taos-input's `taos-input.v2` (device key signature, engine
  signature the phone pinned, ECDH, AES-GCM frames with counters). A client that does not pass it gets no
  reply, no offer and no capture. SDP and ICE travel only inside that channel.
* Pairing is taos-input's CPace PAKE with a six digit code that only `taos-stream pair` (a 0600 control socket
  in the person's runtime directory) can mint. Wrong guesses are counted per source address and per code.
* **Enrolment is per engine.** A browser keeps the device key in the page origin's IndexedDB, and the stream
  page is another origin (port) than taos-input's, so a phone paired for input must pair again for the
  stream. The devices live in the stream engine's own 0600 `devices.json`/`identity.key` under
  `$XDG_STATE_HOME/taos-stream`. Folding the two into one enrolment needs one origin for both (the controller
  proxy, or the S3 device-enrolment work), not a second scheme. `revoke` takes effect on the next handshake
  and drops a connected device within a second.
* ICE: no STUN, no TURN. Only host candidates on the LAN address are offered; remote candidates outside the
  allowed networks are dropped. **Known gap (measured):** GStreamer's ICE agent (libnice) offers no way to
  restrict the interfaces it opens, and nothing turns off its extras. While attached the engine holds UDP and
  TCP ports on each local interface address (loopback included) and UPnP discovery sockets on UDP 1900
  (multicast 239.255.255.250), not only the LAN address; the full list is in the output of
  `tests/browser/run.sh`. The ICE ports answer nothing without the ICE credentials and DTLS fingerprint that
  are only in the authenticated signalling, but they do exist, and the UPnP probe is traffic to the LAN that the
  owner did not ask for. The HTTP listener and the control socket are the authenticated and private ones. A
  host firewall rule scoped to the engine, or replacing `webrtcbin` with an ICE stack that takes a bound
  socket, closes this; it is the one place the "private LAN address only" rule is not fully met, and it
  should be decided at review.

## Encoder selection

Binding rule (`src/encoder.rs`, a pure function with tests over mocked adapters): encode on the GPU that
drives the session's primary output, VA-API low power H.264 first; another allowed GPU, then software x264,
only when that adapter has no suitable encoder; an NVIDIA GPU or a GPU the owner reserved for AI is never
used, and its render node is never opened or probed, unless `--allow-reserved-gpus` is given.

The primary output is the active physical sway output at the layout origin (virtual outputs never count).
Its GPU is found from sysfs (`/sys/class/drm/card*-<connector>` and `renderD*` on the same PCI device),
vendors from sysfs, not by opening `/dev`. Reserved GPUs are listed in `~/.config/taos/stream.json`
(`{"reserved_gpus": ["0000:01:00.0", "/dev/dri/renderD130"]}`, or `--config`); an unreadable config stops the
start rather than becoming an empty list.

| Situation | Encoder |
|---|---|
| Intel (or other) primary with VA-API low power | `vah264lpenc` on the primary's render node |
| Primary has only full VA-API H.264 | `vah264enc` on the primary |
| Primary has no encoder, another non-reserved non-NVIDIA GPU has one | that GPU's `vah264lpenc` or `vah264enc` |
| Primary has no encoder, a reserved or NVIDIA GPU is present, no opt-in | software `x264enc` |
| Same, with `--allow-reserved-gpus` | `nvh264enc` (or its VA-API encoder) on that GPU |
| Primary has an encoder and `--allow-reserved-gpus` is given | still the primary's encoder |
| Primary is NVIDIA or reserved, no opt-in | another allowed GPU, else software |
| No GPU (headless), or `--software` | software `x264enc` |
| No hardware and no `x264enc` | error: nothing is started |

Every case: constrained baseline, level 3.1, `packetization-mode=1`, no B-frames, keyframe every second,
`h264parse`/`rtph264pay` repeat SPS/PPS. Low power VA-API gets constant QP (the spike found CBR needs HuC
firmware the Intel iGPU in the spike did not report). The hardware paths were NOT exercised (no GPU in the test
environment): the element names, the `device-path` match for non-default VA devices and the property names
are from the GStreamer documentation and must be measured on the real machine (M3).

## Audio

`pipewiresrc` with `stream.capture.sink=true`: the monitor of the session's default sink, Opus 20 ms, 64 kbit/s.
An idle PipeWire sink delivers no buffers, which a receiver turns into loud concealment noise, so a live
silent source is mixed in to keep the stream steady. No PipeWire session: video only (`audio:false`).
`--no-audio` turns it off. `TAOS_STREAM_LOG_LEVELS=1` logs the per second level of what is sent.

## Restore

The restore record (`$XDG_RUNTIME_DIR/taos-stream/state.json`, 0600) is written before the first change. The
supervisor owns the engine and restores on SIGTERM, SIGINT, SIGHUP. A watchdog in its own session holds the
read end of a pipe from the supervisor; if the supervisor dies in any way the pipe closes and the watchdog
restores. Restore stops every recorded process (the capture child is recorded the moment it is spawned, by pid
and kernel start time), unplugs the virtual output and checks the outputs. It is idempotent
(`taos-stream restore`). The physical outputs are not disabled or changed in this slice, so "restored" means
the virtual output is gone and `get_outputs` is what it was.

## Tests

* `cargo test -p taos-stream` (no GStreamer needed): the encoder selection table, sysfs discovery, primary
  output, CLI, capture arguments, row repacking, SDP and candidate filtering.
* `TAOS_E2E=1 cargo test -p taos-stream --features media`: a private headless sway (pixman) and the real
  binary with a stub capture child: stop, SIGTERM and `kill -9` restore from several starting layouts
  (including one disabled and one moved head), `kill -9` and stop while attached leave no capture child,
  refused starts leave the desktop untouched, pairing refusals (no code, wrong code, unknown id, known id with
  a wrong key, no handshake, revoked), a paired client gets an offer whose SDP says H.264
  `packetization-mode=1` and a baseline `profile-level-id`, and an unpaired one gets nothing.
* `tests/browser/run.sh` (by hand; needs sway, wf-recorder, foot, pipewire, wireplumber, pipewire-pulse,
  gst-launch, dbus-run-session and Python with Playwright WebKit): the pipeline check. It runs the real
  `wf-recorder` capture of a 390x844 output carrying a moving terminal, a null sink with a 440 Hz tone, and
  Playwright WebKit with the iPhone 13 profile. It checks that a wrong code is refused, that the paired page
  decodes more than 30 frames in 5 s from a 390x844 picture that is not flat, that the tone arrives at the
  right RMS and that silence reads as silence. **This is a pipeline check on a Safari-equivalent engine on
  Linux, not iOS Safari.** The browser plays into its own sink, never the one being captured.

## Not verified here

VA-API and any hardware encode; iOS Safari itself (WebCodecs, installed PWA, AudioWorklet, keyboard, safe
areas, resume after backgrounding, mDNS ICE candidates); latency and bitrate on a real network; touch input;
the physical-output hand-over and lock.
