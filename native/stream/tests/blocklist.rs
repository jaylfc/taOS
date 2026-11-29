// SPDX-License-Identifier: AGPL-3.0-or-later
//! Its own test binary: it removes a plugin from the process-wide registry.
#![cfg(feature = "media")]

use gstreamer as gst;

#[test]
fn a_blocked_plugin_cannot_be_used_even_by_name() {
    gst::init().unwrap();
    assert!(
        gst::ElementFactory::find("x264enc").is_some(),
        "premise: x264enc is installed"
    );
    assert_eq!(
        taos_stream::media::remove_plugins(&["x264", "no-such-plugin"]),
        1
    );
    assert!(gst::ElementFactory::find("x264enc").is_none());
    assert!(gst::ElementFactory::make("x264enc").build().is_err());
}

#[test]
fn the_nvidia_plugins_are_on_the_blocklist() {
    assert!(taos_stream::media::RESERVED_PLUGINS.contains(&"nvcodec"));
}
