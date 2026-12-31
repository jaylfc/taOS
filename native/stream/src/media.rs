// SPDX-License-Identifier: AGPL-3.0-or-later
//! The media path: raw frames from the capture child, H.264 on the selected
//! encoder, Opus from the session's PipeWire, WebRTC through GStreamer's
//! `webrtcbin`. Signalling is not here: `Media` only produces an offer, takes
//! an answer and ICE candidates, and reports events; the authenticated channel
//! carries them (`session.rs`).
//!
//! Built only with `--features media`; without it `start` says so.

use crate::encoder::Choice;
use std::net::IpAddr;
use std::sync::mpsc::Sender;

/// What a running pipeline tells the session.
#[derive(Debug)]
pub enum Event {
    Offer(String),
    Ice { mline: u32, cand: String },
    State(String),
    Error(String),
}

#[derive(Clone, Debug)]
pub struct Params {
    pub width: u32,
    pub height: u32,
    pub fps: u32,
    pub output: String,
    pub capture_bin: String,
    /// `taos_cast::tied::OWN`; a test names the real binary here.
    pub own_bin: String,
    pub choice: Choice,
    pub audio: bool,
    pub lan_ip: IpAddr,
    /// The peer policy: an SDP answer is checked against it.
    pub policy: taos_input::netpolicy::Policy,
}

#[cfg(feature = "media")]
pub use real::*;
#[cfg(not(feature = "media"))]
pub use stub::*;

#[cfg(not(feature = "media"))]
mod stub {
    use super::*;
    pub struct Media;
    pub const ENABLED: bool = false;
    impl Media {
        pub fn start(
            _p: &Params,
            _tx: Sender<Event>,
            _track: &dyn Fn(u32) -> Result<(), String>,
        ) -> Result<Media, String> {
            Err(
                "this taos-stream was built without the media path (cargo build --features media)"
                    .into(),
            )
        }
        pub fn capture_pid(&self) -> u32 {
            0
        }
        pub fn answer(&self, _sdp: &str) -> Result<(), String> {
            Ok(())
        }
        pub fn ice(&self, _mline: u32, _cand: &str) {}
        pub fn stop(self) {}
    }
    pub fn probe_adapter(
        _a: &crate::encoder::Adapter,
        _all_nodes: &[String],
    ) -> Vec<crate::encoder::Kind> {
        vec![]
    }
    pub fn configure(_allow_reserved: bool) {}
    pub fn software_available() -> bool {
        true // nominal: nothing is encoded without the media feature
    }
    pub fn audio_available() -> bool {
        false
    }
}

#[cfg(feature = "media")]
mod real {
    use super::*;
    use crate::capture;
    use crate::encoder::{Adapter, Kind};
    use crate::signal;
    use gstreamer as gst;
    use gstreamer::prelude::*;
    use gstreamer_app as gst_app;
    use gstreamer_sdp as gst_sdp;
    use gstreamer_webrtc as gst_webrtc;
    use std::io::{BufReader, Read};
    use std::process::{Child, Stdio};
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{Arc, Once};
    use std::thread::JoinHandle;
    use taos_cast::tied;

    pub const ENABLED: bool = true;

    static ALLOW_RESERVED: AtomicBool = AtomicBool::new(false);

    /// Call once before anything else: whether the owner opted in to NVIDIA
    /// and reserved GPUs. Without it the NVIDIA encoder plugins are removed
    /// from the registry after GStreamer starts, so `nvh264enc` cannot be
    /// made by name either. (Starting GStreamer itself may still enumerate
    /// render nodes while it loads or rescans plugins, see the README.)
    pub fn configure(allow_reserved: bool) {
        ALLOW_RESERVED.store(allow_reserved, Ordering::SeqCst);
    }

    /// Plugins that drive NVIDIA GPUs (and so are never used without the opt-in).
    pub const RESERVED_PLUGINS: &[&str] = &["nvcodec", "nvcomp", "nvdswrapper"];

    /// Remove plugins from the registry by name; returns how many were there.
    pub fn remove_plugins(names: &[&str]) -> usize {
        let reg = gst::Registry::get();
        let mut n = 0;
        for name in names {
            if let Some(pl) = reg.find_plugin(name) {
                reg.remove_plugin(&pl);
                n += 1;
            }
        }
        n
    }

    fn init() -> Result<(), String> {
        static ONCE: Once = Once::new();
        let mut err = None;
        ONCE.call_once(|| {
            if let Err(e) = gst::init() {
                err = Some(e.to_string());
            } else if !ALLOW_RESERVED.load(Ordering::SeqCst) {
                remove_plugins(RESERVED_PLUGINS);
            }
        });
        match err {
            Some(e) => Err(format!("GStreamer: {e}")),
            None => Ok(()),
        }
    }

    pub fn software_available() -> bool {
        init().is_ok() && gst::ElementFactory::find("x264enc").is_some()
    }

    /// Is there a PipeWire session to take the audio from?
    pub fn audio_available() -> bool {
        if init().is_err() || gst::ElementFactory::find("pipewiresrc").is_none() {
            return false;
        }
        let remote = std::env::var("PIPEWIRE_REMOTE").unwrap_or_else(|_| "pipewire-0".into());
        if remote.starts_with('/') {
            return std::path::Path::new(&remote).exists();
        }
        std::env::var("XDG_RUNTIME_DIR")
            .map(|d| std::path::Path::new(&d).join(remote).exists())
            .unwrap_or(false)
    }

    /// The H.264 encoders `a` really offers. VA-API elements for the first
    /// device are `vah264lpenc`/`vah264enc`; for further devices GStreamer names
    /// them `va<node>h264lpenc`. The element's own `device-path` says which GPU
    /// it is bound to. Only called for adapters the encoder rules allow.
    pub fn probe_adapter(a: &Adapter, all_nodes: &[String]) -> Vec<Kind> {
        if init().is_err() {
            return vec![];
        }
        let mut out = vec![];
        for (kind, suffix) in [(Kind::VaLowPower, "h264lpenc"), (Kind::Va, "h264enc")] {
            if va_element_for(&a.render_node, all_nodes, suffix).is_some() {
                out.push(kind);
            }
        }
        if a.vendor == crate::encoder::Vendor::Nvidia
            && gst::ElementFactory::find("nvh264enc").is_some()
        {
            out.push(Kind::Nvenc);
        }
        out
    }

    /// The VA-API element for exactly this render node. Only factories that
    /// can belong to `node` are even instantiated (making one opens its
    /// device), see `encoder::va_factory_candidates`.
    fn va_element_for(node: &str, all_nodes: &[String], suffix: &str) -> Option<String> {
        let reg = gst::Registry::get();
        let features: Vec<String> = reg
            .features_by_plugin("va")
            .iter()
            .map(|f| f.name().to_string())
            .collect();
        for name in crate::encoder::va_factory_candidates(&features, node, all_nodes, suffix) {
            if let Ok(el) = gst::ElementFactory::make(&name).build() {
                if el.find_property("device-path").is_some()
                    && el.property::<Option<String>>("device-path").as_deref() == Some(node)
                {
                    return Some(name);
                }
            }
        }
        None
    }

    fn set_if_present(el: &gst::Element, key: &str, val: &str) {
        if el.find_property(key).is_some() {
            el.set_property_from_str(key, val);
        }
    }

    fn make(factory: &str, name: &str) -> Result<gst::Element, String> {
        gst::ElementFactory::make(factory)
            .name(name)
            .build()
            .map_err(|e| format!("GStreamer element {factory} is not available: {e}"))
    }

    fn caps_filter(name: &str, caps: &str) -> Result<gst::Element, String> {
        let c: gst::Caps = caps.parse().map_err(|e| format!("caps {caps}: {e}"))?;
        gst::ElementFactory::make("capsfilter")
            .name(name)
            .property("caps", &c)
            .build()
            .map_err(|e| e.to_string())
    }

    pub struct Media {
        pipeline: gst::Pipeline,
        webrtc: gst::Element,
        child: CaptureChild,
        stop: Arc<AtomicBool>,
        threads: Vec<JoinHandle<()>>,
        policy: taos_input::netpolicy::Policy,
    }

    /// The capture child. Dropping it kills and reaps it, so a failure, an
    /// early return or a panic anywhere after the spawn cannot leave
    /// `wf-recorder` running.
    pub struct CaptureChild {
        child: Child,
    }

    impl CaptureChild {
        /// Tied to the calling thread (`taos_cast::tied`): the session thread
        /// owns the `Media` and with it this child. `own` is `tied::OWN`.
        pub fn spawn(own: &str, bin: &str, args: &[String]) -> Result<CaptureChild, String> {
            let child = tied::command(own, bin)?
                .args(args)
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn()
                .map_err(|e| format!("start {bin}: {e}"))?;
            Ok(CaptureChild { child })
        }
        pub fn pid(&self) -> u32 {
            self.child.id()
        }
        pub fn take_stdout(&mut self) -> Option<std::process::ChildStdout> {
            self.child.stdout.take()
        }
    }

    impl Drop for CaptureChild {
        fn drop(&mut self) {
            let _ = self.child.kill();
            let _ = self.child.wait();
        }
    }

    /// Sets a pipeline to NULL when dropped, unless forgotten once the
    /// `Media` that owns it exists.
    struct PipelineGuard(gst::Pipeline);
    impl Drop for PipelineGuard {
        fn drop(&mut self) {
            let _ = self.0.set_state(gst::State::Null);
        }
    }

    impl Media {
        pub fn capture_pid(&self) -> u32 {
            self.child.pid()
        }

        /// Build the pipeline, set it playing, and only then spawn the capture
        /// child (so nothing fallible happens while a child exists); the offer
        /// arrives as an event. `track` records the child's pid in the restore
        /// record the moment it exists; if it fails the child is killed again.
        pub fn start(
            p: &Params,
            tx: Sender<Event>,
            track: &dyn Fn(u32) -> Result<(), String>,
        ) -> Result<Media, String> {
            init()?;
            let (pipeline, webrtc, appsrc) = build(p)?;
            let guard = PipelineGuard(pipeline.clone());
            // Offer and candidates.
            {
                let tx2 = tx.clone();
                let venc = pipeline.by_name("venc").ok_or("no video encoder")?;
                // Negotiation is needed once per transceiver as the pads are
                // added; one offer carries all of them and nothing is
                // renegotiated later, so only the first need is answered.
                let offered = Arc::new(AtomicBool::new(false));
                webrtc.connect("on-negotiation-needed", false, move |values| {
                    if offered.swap(true, Ordering::SeqCst) {
                        return None;
                    }
                    let wb = values[0].get::<gst::Element>().ok()?;
                    let tx3 = tx2.clone();
                    let enc = venc.clone();
                    let wb2 = wb.clone();
                    let promise = gst::Promise::with_change_func(move |reply| {
                        let offer = reply.ok().flatten().and_then(|s| {
                            s.get::<gst_webrtc::WebRTCSessionDescription>("offer").ok()
                        });
                        let Some(offer) = offer else {
                            let _ = tx3.send(Event::Error("no offer was created".into()));
                            return;
                        };
                        wb2.emit_by_name::<()>(
                            "set-local-description",
                            &[&offer, &None::<gst::Promise>],
                        );
                        match offer.sdp().as_text() {
                            Ok(t) => {
                                let checked = encoder_level(&enc)
                                    .and_then(|l| signal::check_offer_level(&t, &l));
                                let _ = tx3.send(match checked {
                                    Ok(()) => Event::Offer(t),
                                    Err(e) => Event::Error(e),
                                });
                            }
                            Err(e) => {
                                let _ = tx3.send(Event::Error(e.to_string()));
                            }
                        }
                    });
                    wb.emit_by_name::<()>("create-offer", &[&None::<gst::Structure>, &promise]);
                    None
                });
                let tx2 = tx.clone();
                let lan = p.lan_ip;
                webrtc.connect("on-ice-candidate", false, move |values| {
                    let mline = values[1].get::<u32>().ok()?;
                    let cand = values[2].get::<String>().ok()?;
                    // Only a host candidate on the LAN address is ever advertised.
                    if signal::local_candidate_ok(&cand, lan) {
                        let _ = tx2.send(Event::Ice { mline, cand });
                    }
                    None
                });
                let tx2 = tx.clone();
                webrtc.connect_notify(Some("ice-connection-state"), move |wb, _| {
                    let s =
                        wb.property::<gst_webrtc::WebRTCICEConnectionState>("ice-connection-state");
                    let _ = tx2.send(Event::State(format!("ice:{s:?}").to_lowercase()));
                });
            }
            pipeline
                .set_state(gst::State::Playing)
                .map_err(|e| format!("cannot start the pipeline: {e}"))?;
            let mut child =
                CaptureChild::spawn(&p.own_bin, &p.capture_bin, &capture::args(&p.output, p.fps))?;
            track(child.pid())?; // on error `child` is dropped, which kills it
            let stdout = child.take_stdout().ok_or("capture stdout")?;
            let stop = Arc::new(AtomicBool::new(false));
            let mut threads = vec![];

            // Raw frames from the capture child into the pipeline.
            {
                let stop = stop.clone();
                let tx = tx.clone();
                let frame = capture::frame_bytes(p.width, p.height);
                let (w, h) = (p.width, p.height);
                threads.push(std::thread::spawn(move || {
                    let mut r = BufReader::with_capacity(frame, stdout);
                    if capture::skip_banner(&mut r).is_err() {
                        return;
                    }
                    loop {
                        let mut buf = vec![0u8; frame];
                        if r.read_exact(&mut buf).is_err() {
                            if !stop.load(Ordering::SeqCst) {
                                let _ = tx.send(Event::Error("the capture ended".into()));
                            }
                            return;
                        }
                        if stop.load(Ordering::SeqCst)
                            || appsrc
                                .push_buffer(gst::Buffer::from_mut_slice(capture::repack_i420(
                                    buf, w, h,
                                )))
                                .is_err()
                        {
                            return;
                        }
                    }
                }));
            }
            // Pipeline errors.
            {
                let stop = stop.clone();
                let tx = tx.clone();
                let bus = pipeline.bus().ok_or("pipeline has no bus")?;
                threads.push(std::thread::spawn(move || {
                    while !stop.load(Ordering::SeqCst) {
                        if let Some(m) = bus.timed_pop_filtered(
                            gst::ClockTime::from_mseconds(250),
                            &[gst::MessageType::Error, gst::MessageType::Element],
                        ) {
                            if let gst::MessageView::Element(el) = m.view() {
                                if let Some(st) = el.structure().filter(|st| st.name() == "level") {
                                    if std::env::var_os("TAOS_STREAM_LOG_LEVELS").is_some() {
                                        eprintln!("audio level: {st}");
                                    }
                                }
                                continue;
                            }
                            if let gst::MessageView::Error(e) = m.view() {
                                let _ = tx.send(Event::Error(format!(
                                    "{} ({})",
                                    e.error(),
                                    e.debug().map(|d| d.to_string()).unwrap_or_default()
                                )));
                            }
                            return;
                        }
                    }
                }));
            }
            std::mem::forget(guard);
            Ok(Media {
                pipeline,
                webrtc,
                child,
                stop,
                threads,
                policy: p.policy.clone(),
            })
        }

        pub fn answer(&self, sdp: &str) -> Result<(), String> {
            // Candidates come only through the checked `ice` path; a connection
            // address outside the policy refuses the answer.
            let (sdp, dropped) = signal::sanitize_answer(sdp, &self.policy)?;
            for c in dropped {
                eprintln!("dropped candidate in the answer: {c}");
            }
            let msg = gst_sdp::SDPMessage::parse_buffer(sdp.as_bytes())
                .map_err(|_| "the answer is not valid SDP".to_string())?;
            let desc =
                gst_webrtc::WebRTCSessionDescription::new(gst_webrtc::WebRTCSDPType::Answer, msg);
            self.webrtc
                .emit_by_name::<()>("set-remote-description", &[&desc, &None::<gst::Promise>]);
            Ok(())
        }

        pub fn ice(&self, mline: u32, cand: &str) {
            self.webrtc
                .emit_by_name::<()>("add-ice-candidate", &[&mline, &cand.to_string()]);
        }

        /// Stop everything this attach started, the capture child included.
        pub fn stop(mut self) {
            self.stop.store(true, Ordering::SeqCst);
            let _ = self.pipeline.set_state(gst::State::Null);
            drop(self.child); // kills and reaps it, which also ends the reader thread
            for t in self.threads.drain(..) {
                let _ = t.join();
            }
        }
    }

    #[allow(clippy::type_complexity)]
    fn build(p: &Params) -> Result<(gst::Pipeline, gst::Element, gst_app::AppSrc), String> {
        let pipeline = gst::Pipeline::new();
        let webrtc = gst::ElementFactory::make("webrtcbin")
            .name("wb")
            .build()
            .map_err(|e| format!("webrtcbin is not available: {e}"))?;
        webrtc.set_property_from_str("bundle-policy", "max-bundle");
        // No STUN, no TURN: the home network needs neither, and nothing is
        // sent to a third party.
        webrtc.set_property("latency", 0u32);
        pin_ice(&webrtc, p.lan_ip)?;
        pipeline.add(&webrtc).map_err(|e| e.to_string())?;

        // ---- video ----
        let caps = format!(
            "video/x-raw,format=I420,width={},height={},framerate={}/1",
            p.width, p.height, p.fps
        );
        let appsrc = gst_app::AppSrc::builder()
            .name("vsrc")
            .caps(&caps.parse::<gst::Caps>().map_err(|e| e.to_string())?)
            .is_live(true)
            .format(gst::Format::Time)
            .do_timestamp(true)
            .block(true)
            .max_bytes(4 * capture::gst_frame_bytes(p.width, p.height) as u64)
            .build();
        let q = make("queue", "vq")?;
        q.set_property("max-size-buffers", 3u32);
        q.set_property_from_str("leaky", "downstream");
        let conv = make("videoconvert", "vconv")?;
        let kbps = capture::bitrate_kbps(p.width, p.height, p.fps);
        let mut chain: Vec<gst::Element> = vec![appsrc.clone().upcast(), q, conv];
        make_encoder(p, kbps, &mut chain)?;
        let parse = make("h264parse", "vparse")?;
        parse.set_property("config-interval", -1i32);
        let pay = make("rtph264pay", "vpay")?;
        pay.set_property("config-interval", -1i32);
        pay.set_property("pt", 96u32);
        pay.set_property_from_str("aggregate-mode", "zero-latency");
        let rtpcaps = caps_filter(
            "vrtpcaps",
            "application/x-rtp,media=video,encoding-name=H264,payload=96,clock-rate=90000,packetization-mode=(string)1",
        )?;
        chain.extend([parse, pay.clone(), rtpcaps.clone()]);
        pipeline.add_many(chain.iter()).map_err(|e| e.to_string())?;
        gst::Element::link_many(chain.iter()).map_err(|e| format!("link video: {e}"))?;
        let vpad = webrtc
            .request_pad_simple("sink_%u")
            .ok_or("webrtcbin has no video pad")?;
        rtpcaps
            .static_pad("src")
            .ok_or("no src pad")?
            .link(&vpad)
            .map_err(|e| format!("link video to webrtcbin: {e:?}"))?;
        send_only(&vpad);

        // ---- audio ----
        if p.audio {
            let src = make("pipewiresrc", "asrc")?;
            // The default sink's monitor: what the session is playing.
            src.set_property_from_str("stream-properties", "props,stream.capture.sink=true");
            // An idle PipeWire sink delivers no buffers at all, and a receiver
            // that sees RTP stop conceals the gap (loud, unpredictable audio).
            // A live silent source mixed in keeps a steady 20 ms stream.
            let silence = make("audiotestsrc", "asilence")?;
            silence.set_property("is-live", true);
            silence.set_property_from_str("wave", "silence");
            silence.set_property("samplesperbuffer", 960i32);
            let mixer = make("audiomixer", "amix")?;
            set_if_present(&mixer, "output-buffer-duration", "20000000");
            let fmt = "audio/x-raw,format=S16LE,rate=48000,channels=2,layout=interleaved";
            let live = [
                src,
                make("audioconvert", "aconv")?,
                make("audioresample", "ares")?,
                caps_filter("acaps", fmt)?,
            ];
            let idle = [silence, caps_filter("acaps2", fmt)?];
            let lvl = make("level", "alevel")?;
            lvl.set_property("post-messages", true);
            lvl.set_property("interval", 1_000_000_000u64);
            let tail = [
                lvl,
                make("opusenc", "aenc")?,
                make("rtpopuspay", "apay")?,
                caps_filter(
                    "artpcaps",
                    "application/x-rtp,media=audio,encoding-name=OPUS,payload=111,clock-rate=48000",
                )?,
            ];
            set_if_present(&tail[1], "bitrate", "64000");
            set_if_present(&tail[1], "frame-size", "20");
            set_if_present(&tail[1], "audio-type", "restricted-lowdelay");
            tail[2].set_property("pt", 111u32);
            pipeline.add(&mixer).map_err(|e| e.to_string())?;
            pipeline
                .add_many(live.iter().chain(idle.iter()).chain(tail.iter()))
                .map_err(|e| e.to_string())?;
            gst::Element::link_many(live.iter()).map_err(|e| format!("link audio: {e}"))?;
            gst::Element::link_many(idle.iter()).map_err(|e| format!("link silence: {e}"))?;
            live[3]
                .link(&mixer)
                .map_err(|e| format!("link audio to mixer: {e}"))?;
            idle[1]
                .link(&mixer)
                .map_err(|e| format!("link silence to mixer: {e}"))?;
            mixer
                .link(&tail[0])
                .map_err(|e| format!("link mixer: {e}"))?;
            gst::Element::link_many(tail.iter()).map_err(|e| format!("link audio tail: {e}"))?;
            let apad = webrtc
                .request_pad_simple("sink_%u")
                .ok_or("webrtcbin has no audio pad")?;
            tail[3]
                .static_pad("src")
                .ok_or("no src pad")?
                .link(&apad)
                .map_err(|e| format!("link audio to webrtcbin: {e:?}"))?;
            send_only(&apad);
        }
        Ok((pipeline, webrtc, appsrc))
    }

    /// Confine the ICE agent to the one LAN address the engine serves on:
    /// libnice then gathers and binds only there (not on loopback, a tailnet,
    /// docker or any other interface), no UPnP discovery goes out (SSDP on
    /// UDP 1900), and ICE-TCP is off (nothing here needs it: the browser
    /// connects over UDP). Fails closed: if the pin cannot be applied the
    /// attach is refused rather than starting with every interface open.
    pub fn pin_ice(webrtc: &gst::Element, ip: IpAddr) -> Result<(), String> {
        let ice = webrtc.property::<gst::glib::Object>("ice-agent");
        ice.set_property("ice-tcp", false);
        let agent = ice.property::<gst::glib::Object>("agent");
        agent.set_property("upnp", false);
        let added = ice.emit_by_name::<bool>("add-local-ip-address", &[&ip.to_string()]);
        if !added {
            return Err(format!("could not restrict ICE to {ip}"));
        }
        Ok(())
    }

    /// The H.264 level the encoder negotiated. It follows from the picture size
    /// and rate; pinning one makes VA-API refuse every size that needs another.
    fn encoder_level(enc: &gst::Element) -> Result<String, String> {
        enc.static_pad("src")
            .and_then(|p| p.current_caps())
            .and_then(|c| c.structure(0)?.get::<String>("level").ok())
            .ok_or_else(|| "the encoder has not reported its H.264 level".to_string())
    }

    fn send_only(pad: &gst::Pad) {
        let tr = pad.property::<gst_webrtc::WebRTCRTPTransceiver>("transceiver");
        tr.set_property(
            "direction",
            gst_webrtc::WebRTCRTPTransceiverDirection::Sendonly,
        );
    }

    /// The encoder for the choice, plus whatever converts into its input.
    /// Short GOP, no B-frames, constrained baseline, in every case.
    fn make_encoder(p: &Params, kbps: u32, chain: &mut Vec<gst::Element>) -> Result<(), String> {
        let gop = p.fps.to_string();
        let kb = kbps.to_string();
        match p.choice.kind {
            Kind::Software => {
                let e = make("x264enc", "venc")?;
                set_if_present(&e, "tune", "zerolatency");
                set_if_present(&e, "speed-preset", "ultrafast");
                set_if_present(&e, "bitrate", &kb);
                set_if_present(&e, "key-int-max", &gop);
                set_if_present(&e, "bframes", "0");
                set_if_present(&e, "byte-stream", "true");
                chain.push(e);
                chain.push(caps_filter(
                    "venccaps",
                    "video/x-h264,profile=constrained-baseline,stream-format=byte-stream",
                )?);
            }
            Kind::VaLowPower | Kind::Va => {
                let node = p
                    .choice
                    .adapter
                    .as_deref()
                    .ok_or("VA-API choice without an adapter")?;
                let suffix = if p.choice.kind == Kind::VaLowPower {
                    "h264lpenc"
                } else {
                    "h264enc"
                };
                let all: Vec<String> =
                    crate::encoder::list_adapters(&crate::encoder::default_sysfs())
                        .into_iter()
                        .map(|a| a.render_node)
                        .collect();
                let name = va_element_for(node, &all, suffix)
                    .ok_or_else(|| format!("no {suffix} element for {node}"))?;
                let e = make(&name, "venc")?;
                set_if_present(&e, "bitrate", &kb);
                set_if_present(&e, "key-int-max", &gop);
                set_if_present(&e, "b-frames", "0");
                set_if_present(&e, "ref-frames", "1");
                // Low power H.264 without the HuC firmware offers constant
                // QP only (spike finding), so do not ask for CBR.
                set_if_present(&e, "rate-control", "cqp");
                chain.push(make("vapostproc", "vpost")?);
                chain.push(caps_filter(
                    "vacaps",
                    "video/x-raw(memory:VAMemory),format=NV12",
                )?);
                chain.push(e);
                chain.push(caps_filter(
                    "venccaps",
                    "video/x-h264,profile=constrained-baseline,stream-format=byte-stream",
                )?);
            }
            Kind::Nvenc => {
                let e = make("nvh264enc", "venc")?;
                set_if_present(&e, "bitrate", &kb);
                set_if_present(&e, "gop-size", &gop);
                set_if_present(&e, "bframes", "0");
                set_if_present(&e, "zerolatency", "true");
                chain.push(e);
                chain.push(caps_filter(
                    "venccaps",
                    "video/x-h264,stream-format=byte-stream",
                )?);
            }
        }
        Ok(())
    }
}
