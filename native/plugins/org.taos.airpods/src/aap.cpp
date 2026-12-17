// SPDX-License-Identifier: GPL-3.0-or-later
// The AirPods accessory protocol (AAP): packet builders and parsers.
//
// Derived from LibrePods (https://github.com/librepods-org/librepods): linux/airpods_packets.h,
// linux/BasicControlCommand.hpp, linux/battery.hpp, linux/eardetection.hpp, linux/enums.h and
// docs/AAP Definitions.md. Copyright (C) 2025 LibrePods contributors.
// Changes for taOS: see aap.h. Copyright (C) 2026 the taOS authors.
//
// This file is free software: you can redistribute it and/or modify it under the terms of the
// GNU General Public License as published by the Free Software Foundation, either version 3 of
// the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY.
// taOS as a whole is distributed under the GNU Affero General Public License version 3 or later,
// as GPL-3.0 section 13 permits. See this plugin's NOTICE and native/THIRD-PARTY.md.
#include "aap.h"

#include <QHash>

namespace Aap {
namespace {
QByteArray hex(const char *h) { return QByteArray::fromHex(h); }

// Every setting goes through one "control command": 04 00 04 00 09 00 <id> <value> 00 00 00.
const QByteArray kControl = hex("040004000900");
QByteArray control(quint8 id, quint8 value) {
    QByteArray p = kControl;
    p.append(char(id));
    p.append(char(value));
    p.append(3, '\0');
    return p;
}
constexpr quint8 kIdNoise = 0x0D, kIdConversation = 0x28;

const QByteArray kBattery = hex("040004000400");
const QByteArray kEar = hex("040004000600");
const QByteArray kMetadata = hex("040004001d");
const QByteArray kHandshakeAck = hex("01000400");
const QByteArray kFeaturesAck = hex("040004002b00");
const QByteArray kConversationLevel = hex("040004004b00020001");

int u8(const QByteArray &d, int i) { return quint8(d.at(i)); }

bool parseBattery(const QByteArray &d, Battery &b) {
    // 04 00 04 00 04 00 <count> (<component> 01 <level> <status> 01) * count
    if (d.size() < 7) return false;
    const int count = u8(d, 6);
    if (count < 1 || count > 4 || d.size() != 7 + 5 * count) return false;
    Battery out = b;
    QList<quint8> pods;
    for (int i = 0; i < count; ++i) {
        const int o = 7 + 5 * i;
        const quint8 comp = quint8(u8(d, o));
        const int level = u8(d, o + 2), status = u8(d, o + 3);
        if (u8(d, o + 1) != 0x01 || u8(d, o + 4) != 0x01) return false;
        if (level > 100) return false;
        Cell *c = comp == Left ? &out.left : comp == Right ? &out.right : comp == Case ? &out.caseCell
                : comp == Headset ? &out.headset : nullptr;
        if (!c) return false;
        if (status == 0x04) *c = Cell();               // not connected: unknown, not 0
        else *c = Cell{level, status == 0x01};         // 01 charging, 02 on battery (00 unknown status)
        if (comp == Left || comp == Right || comp == Headset) pods << comp;
    }
    if (!pods.isEmpty()) out.primary = pods.at(0);
    if (pods.size() >= 2) out.secondary = pods.at(1);
    b = out;
    return true;
}

Ear earFrom(int v) {
    switch (v) {
    case 0x00: return Ear::InEar;
    case 0x01: return Ear::Out;
    case 0x02: return Ear::InCase;
    }
    return Ear::Unknown;
}
}  // namespace

QString modeName(NoiseMode m) {
    switch (m) {
    case NoiseMode::Off: return QStringLiteral("off");
    case NoiseMode::Anc: return QStringLiteral("anc");
    case NoiseMode::Transparency: return QStringLiteral("transparency");
    case NoiseMode::Adaptive: return QStringLiteral("adaptive");
    case NoiseMode::Unknown: break;
    }
    return {};
}

NoiseMode modeFromName(const QString &name) {
    const QString n = name.trimmed().toLower();
    if (n == QLatin1String("off")) return NoiseMode::Off;
    if (n == QLatin1String("anc") || n == QLatin1String("noise-cancellation")) return NoiseMode::Anc;
    if (n == QLatin1String("transparency")) return NoiseMode::Transparency;
    if (n == QLatin1String("adaptive")) return NoiseMode::Adaptive;
    return NoiseMode::Unknown;
}

QString earName(Ear e) {
    switch (e) {
    case Ear::InEar: return QStringLiteral("in-ear");
    case Ear::Out: return QStringLiteral("out");
    case Ear::InCase: return QStringLiteral("case");
    case Ear::Unknown: break;
    }
    return QStringLiteral("unknown");
}

Model modelFor(const QString &number) {
    // name, noise control, adaptive, conversational awareness, headset
    struct Row { const char *name; bool nc, adaptive, conv, headset; };
    static const QHash<QString, Row> rows = {
        {QStringLiteral("A1523"), {"AirPods", false, false, false, false}},
        {QStringLiteral("A1722"), {"AirPods", false, false, false, false}},
        {QStringLiteral("A2032"), {"AirPods 2", false, false, false, false}},
        {QStringLiteral("A2031"), {"AirPods 2", false, false, false, false}},
        {QStringLiteral("A2565"), {"AirPods 3", false, false, false, false}},
        {QStringLiteral("A2564"), {"AirPods 3", false, false, false, false}},
        {QStringLiteral("A3053"), {"AirPods 4", false, false, false, false}},
        {QStringLiteral("A3050"), {"AirPods 4", false, false, false, false}},
        {QStringLiteral("A3054"), {"AirPods 4", false, false, false, false}},
        {QStringLiteral("A3056"), {"AirPods 4", true, true, true, false}},
        {QStringLiteral("A3055"), {"AirPods 4", true, true, true, false}},
        {QStringLiteral("A3057"), {"AirPods 4", true, true, true, false}},
        {QStringLiteral("A2084"), {"AirPods Pro", true, false, false, false}},
        {QStringLiteral("A2083"), {"AirPods Pro", true, false, false, false}},
        {QStringLiteral("A2931"), {"AirPods Pro 2", true, true, true, false}},
        {QStringLiteral("A2699"), {"AirPods Pro 2", true, true, true, false}},
        {QStringLiteral("A2698"), {"AirPods Pro 2", true, true, true, false}},
        {QStringLiteral("A3047"), {"AirPods Pro 2", true, true, true, false}},
        {QStringLiteral("A3048"), {"AirPods Pro 2", true, true, true, false}},
        {QStringLiteral("A3049"), {"AirPods Pro 2", true, true, true, false}},
        {QStringLiteral("A2096"), {"AirPods Max", true, false, false, true}},
        {QStringLiteral("A3184"), {"AirPods Max", true, false, false, true}},
    };
    Model m;
    m.number = number;
    const auto it = rows.constFind(number.trimmed());
    if (it == rows.cend()) {
        m.name = QStringLiteral("AirPods");
        return m;
    }
    m.known = true;
    m.name = QString::fromLatin1(it->name);
    m.noiseControl = it->nc;
    m.adaptive = it->adaptive;
    m.conversation = it->conv;
    m.headset = it->headset;
    return m;
}

QByteArray handshake() { return hex("00000400010002000000000000000000"); }
// LibrePods' Linux code sends d7 here; its docs show ff. The code is what was run against real AirPods.
QByteArray setFeatures() { return hex("040004004d00d700000000000000"); }
QByteArray requestNotifications() { return hex("040004000f00ffffffffff"); }

QByteArray noiseMode(NoiseMode m) {
    if (m == NoiseMode::Unknown) return {};
    return control(kIdNoise, quint8(m));
}

QByteArray conversationalAwareness(bool on) { return control(kIdConversation, on ? 0x01 : 0x02); }

QByteArray rename(const QString &name, QString *error) {
    const QByteArray bytes = name.trimmed().toUtf8();
    if (bytes.isEmpty() || bytes.size() > 32) {
        if (error) *error = bytes.isEmpty() ? QStringLiteral("The name is empty.") : QStringLiteral("The name is too long (32 bytes at most).");
        return {};
    }
    QByteArray p = hex("040004001a0001");
    p.append(char(bytes.size()));
    p.append('\0');
    p.append(bytes);
    return p;
}

Packet parse(const QByteArray &d, const Battery &previous) {
    Packet p;
    if (d.startsWith(kHandshakeAck)) { p.kind = Kind::HandshakeAck; return p; }
    if (d.startsWith(kFeaturesAck)) { p.kind = Kind::FeaturesAck; return p; }
    if (d.startsWith(kBattery)) {
        p.battery = previous;
        if (parseBattery(d, p.battery)) p.kind = Kind::Battery;
        return p;
    }
    if (d.size() == 8 && d.startsWith(kEar)) {
        p.kind = Kind::Ear;
        p.ear = {earFrom(u8(d, 6)), earFrom(u8(d, 7))};
        return p;
    }
    if (d.size() == 10 && d.startsWith(kConversationLevel)) {
        p.kind = Kind::ConversationLevel;
        p.conversationLevel = u8(d, 9);
        return p;
    }
    if (d.size() >= 8 && d.startsWith(kControl)) {
        const int id = u8(d, 6), v = u8(d, 7);
        if (id == kIdNoise && d.size() == 11 && v >= 1 && v <= 4) {
            p.kind = Kind::NoiseMode;
            p.mode = NoiseMode(v);
        } else if (id == kIdConversation && (v == 0x01 || v == 0x02)) {
            p.kind = Kind::ConversationState;
            p.conversation = v == 0x01;
        }
        return p;
    }
    if (d.startsWith(kMetadata)) {
        // 5 header bytes, 6 more, then NUL-terminated strings: name, model number, manufacturer,
        // then serial numbers and versions, which are not read.
        int pos = kMetadata.size() + 6;
        if (d.size() < pos) return p;
        // Device-chosen text: control characters go, and at most 64 characters are kept.
        auto next = [&]() {
            const int start = pos;
            while (pos < d.size() && d.at(pos) != '\0') ++pos;
            QString s = QString::fromUtf8(d.mid(start, pos - start));
            if (pos < d.size()) ++pos;
            for (QChar &c : s) if (c.category() == QChar::Other_Control || c.category() == QChar::Other_Format) c = QLatin1Char(' ');
            return s.simplified().left(64);
        };
        p.meta.name = next();
        p.meta.modelNumber = next();
        p.meta.manufacturer = next();
        p.kind = Kind::Metadata;
        return p;
    }
    return p;
}

}  // namespace Aap
