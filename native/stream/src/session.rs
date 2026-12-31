// SPDX-License-Identifier: AGPL-3.0-or-later
//! The authenticated face: taos-input's LAN front (peer policy, Host and
//! Origin checks, pairing endpoints, signed handshake) with this engine's
//! page, and the signalling session that runs after the handshake.

use crate::engine::Engine;
use crate::media::{self, Event, Media};
use crate::signal::{self, ClientMsg, ServerMsg};
use std::sync::atomic::Ordering;
use std::sync::mpsc;
use std::sync::Arc;
use std::time::{Duration, Instant};
use taos_input::auth::{Auth, Device};
use taos_input::netpolicy::Policy;
use taos_input::secure::{Channel, Identity};
use taos_input::server::{send_json, App, Ws};
use tungstenite::Message;

const INDEX_HTML: &str = include_str!("../web/index.html");
const STREAM_JS: &str = include_str!("../web/stream.js");
const STREAM_CSS: &str = include_str!("../web/stream.css");
// The device keys, the pairing exchange and the encrypted channel are
// taos-input's page code, served unchanged.
const CRYPTO_JS: &str = include_str!("../../input/web/crypto.js");
const NOBLE_JS: &str = include_str!("../../input/web/vendor/noble.js");

const IDLE_LIMIT: Duration = Duration::from_secs(20);
const PROTO: u32 = 1;
/// Signalling is a handful of messages; more than this a second is a flood
/// (taos-input caps its input stream the same way, at a higher rate).
const MAX_MSGS_PER_SEC: u32 = 200;

impl App for Engine {
    fn policy(&self) -> &Policy {
        &self.policy
    }
    fn hosts(&self) -> &[String] {
        &self.hosts
    }
    fn auth(&self) -> &Auth {
        &self.auth
    }
    fn identity(&self) -> &Identity {
        &self.identity
    }
    fn stopping(&self) -> bool {
        Engine::stopping(self)
    }
    fn asset(&self, path: &str) -> Option<(&'static str, Vec<u8>)> {
        let (t, b): (&'static str, &str) = match path {
            "/" | "/index.html" => ("text/html; charset=utf-8", INDEX_HTML),
            "/stream.js" => ("text/javascript; charset=utf-8", STREAM_JS),
            "/stream.css" => ("text/css; charset=utf-8", STREAM_CSS),
            "/crypto.js" => ("text/javascript; charset=utf-8", CRYPTO_JS),
            "/vendor/noble.js" => ("text/javascript; charset=utf-8", NOBLE_JS),
            _ => return None,
        };
        Some((t, b.as_bytes().to_vec()))
    }
    fn session(self: &Arc<Self>, ws: &mut Ws, dev: Device, chan: Channel) {
        run(self, ws, dev, chan)
    }
}

fn run(engine: &Arc<Engine>, ws: &mut Ws, dev: Device, mut chan: Channel) {
    let kick = engine.claim(&dev.id);
    engine.auth.touch(&dev.id);
    let s = &engine.set;
    let hello = ServerMsg::Hello {
        proto: PROTO,
        name: dev.name.clone(),
        size: format!("{}x{}", s.width, s.height),
        fps: s.fps,
        encoder: s.choice.reason.clone(),
        audio: s.audio,
        media: media::ENABLED,
    };
    let mut ok = send_json(ws, &mut chan, &hello);
    let (tx, rx) = mpsc::channel::<Event>();
    let mut media: Option<Media> = None;
    let mut capture_pid = 0u32;
    let mut last_rx = Instant::now();
    let mut last_check = Instant::now();
    let mut window = (Instant::now(), 0u32);
    while ok {
        if kick.load(Ordering::SeqCst) || engine.stopping() {
            break;
        }
        if last_check.elapsed() > Duration::from_secs(1) {
            last_check = Instant::now();
            if !engine.auth.exists(&dev.id) {
                break; // revoked while connected
            }
        }
        if last_rx.elapsed() > IDLE_LIMIT {
            break;
        }
        while let Ok(ev) = rx.try_recv() {
            let m = match ev {
                Event::Offer(sdp) => ServerMsg::Offer { sdp },
                Event::Ice { mline, cand } => ServerMsg::Ice { mline, cand },
                Event::State(state) => ServerMsg::State { state },
                Event::Error(msg) => ServerMsg::Error { msg },
            };
            let fatal = matches!(m, ServerMsg::Error { .. });
            ok = ok && send_json(ws, &mut chan, &m);
            if fatal {
                stop_media(engine, &kick, &mut media, &mut capture_pid);
            }
        }
        match ws.read() {
            Ok(Message::Binary(b)) => {
                // A frame that does not authenticate, or is not the next one
                // in order, ends the session.
                let Ok(plain) = chan.open(&b) else { break };
                last_rx = Instant::now();
                if window.0.elapsed() > Duration::from_secs(1) {
                    window = (Instant::now(), 0);
                }
                window.1 += 1;
                if window.1 > MAX_MSGS_PER_SEC {
                    break;
                }
                let Ok(m) = serde_json::from_slice::<ClientMsg>(&plain) else {
                    ok = send_json(
                        ws,
                        &mut chan,
                        &ServerMsg::Error {
                            msg: "unknown message".into(),
                        },
                    );
                    continue;
                };
                match m {
                    ClientMsg::Ping { n } => ok = send_json(ws, &mut chan, &ServerMsg::Pong { n }),
                    ClientMsg::Attach => {
                        if media.is_some() {
                            ok = send_json(
                                ws,
                                &mut chan,
                                &ServerMsg::Error {
                                    msg: "already attached".into(),
                                },
                            );
                            continue;
                        }
                        let p = media::Params {
                            width: s.width,
                            height: s.height,
                            fps: s.fps,
                            output: s.output.clone(),
                            capture_bin: s.capture_bin.clone(),
                            own_bin: taos_cast::tied::OWN.into(),
                            choice: s.choice.clone(),
                            audio: s.audio,
                            lan_ip: s.lan_ip,
                            policy: engine.policy.clone(),
                        };
                        let track = |pid: u32| engine.track("capture", pid);
                        match Media::start(&p, tx.clone(), &track) {
                            Ok(m) => {
                                capture_pid = m.capture_pid();
                                engine.set_attached(&kick, true);
                                media = Some(m);
                            }
                            Err(e) => {
                                ok = send_json(ws, &mut chan, &ServerMsg::Error { msg: e });
                            }
                        }
                    }
                    ClientMsg::Answer { sdp } => {
                        if let Some(m) = &media {
                            if let Err(e) = m.answer(&sdp) {
                                ok = send_json(ws, &mut chan, &ServerMsg::Error { msg: e });
                            }
                        }
                    }
                    ClientMsg::Ice { mline, cand } => {
                        if let Some(m) = &media {
                            if signal::remote_candidate_ok(&cand, &engine.policy) {
                                m.ice(mline, &cand);
                            }
                        }
                    }
                    ClientMsg::Detach => stop_media(engine, &kick, &mut media, &mut capture_pid),
                }
            }
            Ok(Message::Close(_)) | Ok(Message::Text(_)) => break,
            Ok(_) => {}
            Err(tungstenite::Error::Io(e))
                if matches!(
                    e.kind(),
                    std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut
                ) => {}
            Err(_) => break,
        }
    }
    // However this ended, nothing this viewer started keeps running.
    stop_media(engine, &kick, &mut media, &mut capture_pid);
    engine.release(&kick);
}

fn stop_media(
    engine: &Arc<Engine>,
    kick: &Arc<std::sync::atomic::AtomicBool>,
    media: &mut Option<Media>,
    capture_pid: &mut u32,
) {
    if let Some(m) = media.take() {
        m.stop();
    }
    if *capture_pid != 0 {
        engine.untrack(*capture_pid);
        *capture_pid = 0;
    }
    engine.set_attached(kick, false);
}
