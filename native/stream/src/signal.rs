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

#[cfg(test)]
mod tests {
    use super::*;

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
}
