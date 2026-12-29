// SPDX-License-Identifier: AGPL-3.0-or-later
// qmlshot --mock: the same made-up house as the approved picture of the panels, so the two can be put side by side.
#pragma once
#include "fakeaudio.h"
#include "fakebluez.h"
#include "fakenm.h"

inline void mockNetworks(FakeNm &nm) {
    nm.addWifi(100);
    nm.addEthernet(100, true, 1000, QStringLiteral("enp6s0"));
    nm.addEthernet(30, false, 0, QStringLiteral("eno2"));
    const QString home = nm.addAp("Lighthouse", 90, true);
    nm.addAp("Lighthouse guest", 70, true);
    nm.addAp("Harbour caf\u00e9", 45, true);
    nm.objs[WIFIDEV][WL]["ActiveAccessPoint"] = opath(home);
    nm.addSaved("Lighthouse");
    nm.addSaved("Lighthouse guest");
}

inline void mockBluetooth(FakeBluez &bz) {
    bz.addDevice("01", "Headphones", true, true, -40, 80);
    bz.setKind("01", "audio-headset", {UUID_A2DP_SINK, UUID_HFP});
    bz.addDevice("02", "Mouse", true, true, -50, 55);
    bz.setKind("02", "input-mouse", {UUID_HID});
    bz.addDevice("03", "Kitchen speaker", true, false, -60);
    bz.setKind("03", "audio-card", {UUID_A2DP_SINK});
    bz.addDevice("04", "Keyboard", false, false, -55);
    bz.setKind("04", "input-keyboard", {UUID_HID});
}

inline void mockAudio(FakeAudioBackend &b) {
    using namespace Fx;
    AudioState &s = b.st;
    s.connected = true;
    AudioCard bt; bt.index = 3; bt.name = "bluez_card.AA_BB_CC_00_00_01"; bt.description = "Headphones"; bt.bus = "bluetooth"; bt.bluetooth = true;
    bt.activeProfile = "a2dp-sink";
    bt.profiles << prof("a2dp-sink", "High Fidelity Playback (A2DP Sink)", 1, 0, 40) << prof("headset-head-unit", "Headset Head Unit (HSP/HFP)", 1, 1, 30);
    s.cards << bt;
    AudioDevice pods = sink(3, "bluez_output.AA_BB_CC_00_00_01.1", "Headphones", 3); pods.bus = "bluetooth"; pods.formFactor = "headphone"; pods.volume = 63;
    AudioDevice desk = sink(1, "desk", "Desk speakers");
    AudioDevice screen = sink(2, "hdmi-screen", "Main display"); screen.formFactor = "tv";
    s.sinks << pods << desk << screen;
    s.defaultSink = pods.name;
    AudioDevice mic = source(10, "desk-mic", "Desk microphone"); mic.bus = "usb"; mic.volume = 48;
    s.sources << mic;
    s.defaultSource = mic.name;
}
