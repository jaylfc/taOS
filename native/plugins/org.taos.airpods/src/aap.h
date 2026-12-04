// SPDX-License-Identifier: GPL-3.0-or-later
// The AirPods accessory protocol (AAP): packet builders and parsers.
//
// Derived from LibrePods (https://github.com/librepods-org/librepods): linux/airpods_packets.h,
// linux/BasicControlCommand.hpp, linux/battery.hpp, linux/eardetection.hpp, linux/enums.h and
// docs/AAP Definitions.md. Copyright (C) 2025 LibrePods contributors.
// Changes for taOS: plain value types instead of QObjects, unknown kept apart from zero, no
// logging, serial numbers and pairing keys are never parsed or kept. Copyright (C) 2026 the taOS authors.
//
// This file is free software: you can redistribute it and/or modify it under the terms of the
// GNU General Public License as published by the Free Software Foundation, either version 3 of
// the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY.
// taOS as a whole is distributed under the GNU Affero General Public License version 3 or later,
// as GPL-3.0 section 13 permits. See this plugin's NOTICE and native/THIRD-PARTY.md.
#pragma once
#include <QByteArray>
#include <QString>
#include <QStringList>

namespace Aap {

// AAP runs over L2CAP on this PSM; BlueZ lists this service UUID on every AirPods device.
constexpr quint16 kPsm = 0x1001;
inline QString serviceUuid() { return QStringLiteral("74ec2172-0bad-4d01-8f77-997b2be0722a"); }

// Wire values of the noise control setting.
enum class NoiseMode : quint8 { Unknown = 0, Off = 1, Anc = 2, Transparency = 3, Adaptive = 4 };
QString modeName(NoiseMode m);               // "off", "anc", "transparency", "adaptive", "" (unknown)
NoiseMode modeFromName(const QString &name); // accepts the names above (and "noise-cancellation")

// One battery: level is -1 when the part does not report one (not 0).
struct Cell {
    int level = -1;
    bool charging = false;
    bool operator==(const Cell &o) const { return level == o.level && charging == o.charging; }
};
enum Component : quint8 { Headset = 0x01, Right = 0x02, Left = 0x04, Case = 0x08 };
struct Battery {
    Cell left, right, caseCell, headset;
    // The pod listed first is the primary one (the one whose microphone is in use); ear
    // detection reports primary and secondary, so this is how they map to left and right.
    quint8 primary = 0, secondary = 0;  // Component, 0 unknown
};

enum class Ear { Unknown, InEar, Out, InCase };
QString earName(Ear e);  // "in-ear", "out", "case", "unknown"
struct EarState {
    Ear primary = Ear::Unknown, secondary = Ear::Unknown;
};

// What the metadata packet says. Serial numbers follow in the packet; they are not read.
struct Metadata {
    QString name, modelNumber, manufacturer;
};

// What a model can do. Model numbers from Apple's identification page, as LibrePods lists them.
struct Model {
    QString number, name;
    bool noiseControl = false;   // Off, noise cancellation, transparency
    bool adaptive = false;       // the Adaptive mode
    bool conversation = false;   // conversational awareness
    bool headset = false;        // one battery (AirPods Max)
    bool known = false;
};
Model modelFor(const QString &modelNumber);

// ---- to the AirPods ------------------------------------------------------
QByteArray handshake();
QByteArray setFeatures();             // turns on conversational awareness during playback and adaptive
QByteArray requestNotifications();
QByteArray noiseMode(NoiseMode m);    // empty for Unknown
QByteArray conversationalAwareness(bool on);
// Empty (and `error` set) when the name is empty or longer than 32 bytes of UTF-8.
QByteArray rename(const QString &name, QString *error = nullptr);

// ---- from the AirPods ----------------------------------------------------
enum class Kind { Unknown, HandshakeAck, FeaturesAck, Battery, NoiseMode, Ear, ConversationState, ConversationLevel, Metadata };
struct Packet {
    Kind kind = Kind::Unknown;
    Battery battery;      // Kind::Battery: merged onto the battery passed in
    NoiseMode mode = NoiseMode::Unknown;
    EarState ear;
    bool conversation = false;  // Kind::ConversationState
    int conversationLevel = 0;  // Kind::ConversationLevel: 1..9, low while the wearer speaks
    Metadata meta;
};
// `previous` is the last known battery state; a battery packet only lists some parts.
Packet parse(const QByteArray &data, const Battery &previous = Battery());

}  // namespace Aap
