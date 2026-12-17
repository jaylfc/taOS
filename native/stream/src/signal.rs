// SPDX-License-Identifier: AGPL-3.0-or-later
//! Signalling messages. They travel inside taos-input's encrypted, signed
//! channel (the JSON inside the 0x10 frames), never in the clear and never
//! before the device has authenticated.

use serde::{Deserialize, Serialize};
use std::net::IpAddr;
use taos_input::netpolicy::Policy;

#[derive(Debug, Deserialize, PartialEq)]
#[serde(tag = "t", rename_all = "lowercase")]
pub enum ClientMsg {
    /// Start the media pipeline and get an offer.
    Attach,
    Answer {
        sdp: String,
    },
    Ice {
        mline: u32,
        cand: String,
    },
    Detach,
    Ping {
        #[serde(default)]
        n: u64,
    },
}

#[derive(Debug, Serialize, PartialEq)]
#[serde(tag = "t", rename_all = "lowercase")]
pub enum ServerMsg {
    Hello {
        proto: u32,
        name: String,
        size: String,
        fps: u32,
        encoder: String,
        audio: bool,
        media: bool,
    },
    Offer {
        sdp: String,
    },
    Ice {
        mline: u32,
        cand: String,
    },
    State {
        state: String,
    },
    Error {
        msg: String,
    },
    Pong {
        n: u64,
    },
}

/// The address field of an ICE candidate line (`candidate:1 1 UDP 2015 10.0.0.5 5000 typ host`).
pub fn candidate_ip(cand: &str) -> Option<IpAddr> {
    let c = cand.trim().strip_prefix("a=").unwrap_or(cand.trim());
    let c = c.strip_prefix("candidate:")?;
    c.split_whitespace().nth(4)?.parse().ok()
}

/// A candidate we may hand to the browser: a host candidate on the one LAN
/// address the engine serves on. Nothing else is advertised.
pub fn local_candidate_ok(cand: &str, lan: IpAddr) -> bool {
    candidate_ip(cand) == Some(lan) && cand.contains(" typ host")
}

/// A candidate we may use from the browser: an IP literal inside the allowed
/// networks. Names (mDNS) are dropped: the connection then comes from the
/// peer-reflexive address of the browser's own checks.
pub fn remote_candidate_ok(cand: &str, policy: &Policy) -> bool {
    candidate_ip(cand).is_some_and(|ip| policy.allows_peer(ip))
}

/// The browser's SDP answer may carry candidate lines and connection
/// addresses of its own. Candidates must come only through the checked `ice`
/// message path, so every `a=candidate` line is removed (and returned, to be
/// logged), and a `c=` or `a=rtcp` address that is neither the unspecified
/// address nor inside the allowed networks refuses the answer.
pub fn sanitize_answer(sdp: &str, policy: &Policy) -> Result<(String, Vec<String>), String> {
    let ok_addr = |a: &str| -> bool {
        match a.trim().parse::<IpAddr>() {
            Ok(ip) => ip.is_unspecified() || policy.allows_peer(ip),
            Err(_) => false,
        }
    };
    let mut out = String::with_capacity(sdp.len());
    let mut dropped = vec![];
    for line in sdp.split_inclusive('\n') {
        let l = line.trim_end_matches(['\r', '\n']);
        if l.starts_with("a=candidate:") {
            dropped.push(l.to_string());
            continue;
        }
        if let Some(c) = l.strip_prefix("c=") {
            // c=IN IP4 <address>[/ttl]
            let addr = c
                .split_whitespace()
                .nth(2)
                .and_then(|a| a.split('/').next());
            if !addr.is_some_and(ok_addr) {
                return Err(format!(
                    "the answer's connection address is not allowed: {l}"
                ));
            }
        }
        if let Some(r) = l.strip_prefix("a=rtcp:") {
            // a=rtcp:<port> IN IP4 <address>
            let mut it = r.split_whitespace();
            if let (Some(_), Some(_), Some(_), Some(addr)) =
                (it.next(), it.next(), it.next(), it.next())
            {
                if !ok_addr(addr) {
                    return Err(format!("the answer's rtcp address is not allowed: {l}"));
                }
            }
        }
        out.push_str(line);
    }
    Ok((out, dropped))
}

/// `(profile-level-id, packetization-mode)` of the first H264 payload in an SDP.
pub fn h264_params(sdp: &str) -> Option<(String, String)> {
    let mut pt = None;
    for l in sdp.lines().map(str::trim) {
        if let Some(r) = l.strip_prefix("a=rtpmap:") {
            if r.contains("H264/90000") && pt.is_none() {
                pt = r.split_whitespace().next().map(String::from);
            }
        }
    }
    let pt = pt?;
    let want = format!("a=fmtp:{pt} ");
    let line = sdp.lines().map(str::trim).find(|l| l.starts_with(&want))?;
    let get = |k: &str| {
        line[want.len()..]
            .split(';')
            .find_map(|kv| kv.trim().strip_prefix(&format!("{k}=")).map(String::from))
    };
    Some((get("profile-level-id")?, get("packetization-mode")?))
}

/// The H.264 `level_idc` for a GStreamer caps level ("3", "3.1", "5").
pub fn level_idc(level: &str) -> Option<u8> {
    if level == "1b" {
        return Some(11); // baseline profiles signal 1b as level_idc 11 plus constraint_set3
    }
    let (major, minor) = level.split_once('.').unwrap_or((level, "0"));
    let (major, minor): (u8, u8) = (major.parse().ok()?, minor.parse().ok()?);
    if !(1..=6).contains(&major) || minor > 3 {
        return None;
    }
    Some(major * 10 + minor)
}

/// Refuse an offer whose H.264 level is not the one the encoder negotiated:
/// a receiver sizes its decoder from what the offer says.
pub fn check_offer_level(sdp: &str, encoder_level: &str) -> Result<(), String> {
    let want = level_idc(encoder_level)
        .ok_or_else(|| format!("the encoder reports an unknown H.264 level {encoder_level:?}"))?;
    let (id, _) = h264_params(sdp).ok_or("the offer has no H.264 profile-level-id")?;
    let got = id
        .get(4..6)
        .and_then(|h| u8::from_str_radix(h, 16).ok())
        .filter(|_| id.len() == 6)
        .ok_or_else(|| format!("the offer's profile-level-id {id:?} is malformed"))?;
    if got != want {
        return Err(format!(
            "the offer says H.264 level_idc {got}, the encoder produces {want}"
        ));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn offer(id: &str) -> String {
        format!(
            "m=video 9 UDP/TLS/RTP/SAVPF 96\r\na=rtpmap:96 H264/90000\r\na=fmtp:96 packetization-mode=1;profile-level-id={id}\r\n"
        )
    }

    #[test]
    fn level_names_map_to_level_idc() {
        // 3 and 5 are what an Intel iGPU really produced at 390x844 and 1170x2532.
        for (l, idc) in [
            ("3", 30),
            ("3.1", 31),
            ("4", 40),
            ("5", 50),
            ("5.1", 51),
            ("1b", 11),
        ] {
            assert_eq!(level_idc(l), Some(idc), "{l}");
        }
        for bad in ["", "x", "3.", "7", "3.9", "300", "-3"] {
            assert_eq!(level_idc(bad), None, "{bad:?}");
        }
    }

    #[test]
    fn an_offer_must_state_the_encoders_own_level() {
        assert!(check_offer_level(&offer("42c01e"), "3").is_ok());
        assert!(check_offer_level(&offer("42c032"), "5").is_ok());
        assert!(
            check_offer_level(&offer("42c01f"), "5").is_err(),
            "3.1 for a level 5 stream"
        );
        assert!(check_offer_level(&offer("42c01f"), "3").is_err());
        for bad in ["42c0", "42c0zz", "42c032ff", ""] {
            assert!(check_offer_level(&offer(bad), "5").is_err(), "{bad:?}");
        }
        assert!(check_offer_level("v=0\r\n", "5").is_err());
        assert!(check_offer_level(&offer("42c032"), "nonsense").is_err());
    }

    #[test]
    fn client_messages_parse_and_unknown_ones_do_not() {
        assert_eq!(
            serde_json::from_str::<ClientMsg>(r#"{"t":"attach"}"#).unwrap(),
            ClientMsg::Attach
        );
        assert_eq!(
            serde_json::from_str::<ClientMsg>(r#"{"t":"ice","mline":0,"cand":"x"}"#).unwrap(),
            ClientMsg::Ice {
                mline: 0,
                cand: "x".into()
            }
        );
        assert!(serde_json::from_str::<ClientMsg>(r#"{"t":"shell","cmd":"id"}"#).is_err());
        assert!(serde_json::from_str::<ClientMsg>(r#"{"t":"answer"}"#).is_err());
    }

    #[test]
    fn candidates_are_filtered_to_the_lan_address_and_policy() {
        let lan: IpAddr = "192.168.1.5".parse().unwrap();
        let host = "candidate:1 1 UDP 2015363327 192.168.1.5 5000 typ host";
        assert!(local_candidate_ok(host, lan));
        assert!(!local_candidate_ok(
            "candidate:1 1 UDP 1 10.9.9.9 5000 typ host",
            lan
        ));
        assert!(!local_candidate_ok(
            "candidate:1 1 UDP 1 192.168.1.5 5000 typ srflx raddr 0.0.0.0 rport 0",
            lan
        ));
        let p = Policy::lan();
        assert!(remote_candidate_ok(
            "candidate:1 1 UDP 1 192.168.1.9 6000 typ host",
            &p
        ));
        assert!(!remote_candidate_ok(
            "candidate:1 1 UDP 1 8.8.8.8 6000 typ host",
            &p
        ));
        assert!(!remote_candidate_ok(
            "candidate:1 1 UDP 1 abcd.local 6000 typ host",
            &p
        ));
        assert!(!remote_candidate_ok("garbage", &p));
    }

    #[test]
    fn h264_parameters_come_from_the_sdp() {
        let sdp = "m=video 9 UDP/TLS/RTP/SAVPF 96\r\na=rtpmap:96 H264/90000\r\na=fmtp:96 packetization-mode=1;profile-level-id=42c01f;level-asymmetry-allowed=1\r\n";
        assert_eq!(h264_params(sdp), Some(("42c01f".into(), "1".into())));
        assert_eq!(
            h264_params("m=audio 9 RTP 111\r\na=rtpmap:111 opus/48000/2\r\n"),
            None
        );
    }

    fn answer(extra: &str, conn: &str) -> String {
        format!(
            "v=0\r\no=- 1 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\nc=IN IP4 {conn}\r\na=rtcp:9 IN IP4 {conn}\r\na=mid:0\r\n{extra}a=recvonly\r\n"
        )
    }

    #[test]
    fn an_answer_cannot_smuggle_candidates_past_the_policy() {
        let p = Policy::lan();
        let evil = "a=candidate:1 1 UDP 2122 8.8.8.8 9000 typ host\r\na=candidate:2 1 UDP 2122 192.168.1.9 9001 typ host\r\na=end-of-candidates\r\n";
        let (clean, dropped) = sanitize_answer(&answer(evil, "0.0.0.0"), &p).unwrap();
        assert!(!clean.contains("a=candidate"), "{clean}");
        assert_eq!(
            dropped.len(),
            2,
            "both are dropped, even the private one: {dropped:?}"
        );
        assert!(dropped[0].contains("8.8.8.8"));
        assert!(
            clean.contains("a=mid:0") && clean.contains("a=recvonly"),
            "the rest is kept"
        );
    }

    #[test]
    fn an_answer_with_a_public_connection_address_is_refused() {
        let p = Policy::lan();
        assert!(sanitize_answer(&answer("", "8.8.8.8"), &p).is_err());
        assert!(sanitize_answer(&answer("", "0.0.0.0"), &p).is_ok());
        assert!(sanitize_answer(&answer("", "192.168.1.9"), &p).is_ok());
        let v6 = "v=0\r\nm=video 9 X 96\r\nc=IN IP6 2001:db8::1\r\n";
        assert!(sanitize_answer(v6, &p).is_err());
        let rtcp = "v=0\r\nm=video 9 X 96\r\nc=IN IP4 0.0.0.0\r\na=rtcp:9 IN IP4 1.2.3.4\r\n";
        assert!(sanitize_answer(rtcp, &p).is_err());
    }
}
