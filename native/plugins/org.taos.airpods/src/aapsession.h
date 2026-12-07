// SPDX-License-Identifier: GPL-3.0-or-later
// One AAP conversation with a pair of AirPods: the start-up sequence, the notifications and the
// settings this desktop can change.
//
// The start-up sequence (handshake, set features, request notifications, ask again when no battery
// report came) follows LibrePods (https://github.com/librepods-org/librepods), linux/main.cpp.
// Copyright (C) 2025 LibrePods contributors. Changes for taOS (timeouts when an acknowledgement
// never comes, a mode change that is pending until the AirPods confirm it, no logging of packets):
// Copyright (C) 2026 the taOS authors.
//
// This file is free software: you can redistribute it and/or modify it under the terms of the
// GNU General Public License as published by the Free Software Foundation, either version 3 of
// the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY.
// taOS as a whole is distributed under the GNU Affero General Public License version 3 or later,
// as GPL-3.0 section 13 permits. See this plugin's NOTICE and native/THIRD-PARTY.md.
#pragma once
#include <QObject>
#include <QTimer>

#include "aap.h"
#include "aaptransport.h"

class AapSession : public QObject {
    Q_OBJECT
public:
    enum class Phase { Idle, Connecting, Starting, Ready, Failed };
    struct Timeouts {
        int handshake = 2000;    // no handshake acknowledgement: go on anyway
        int features = 1500;     // no features acknowledgement (only seen on some models): go on anyway
        int renotify = 2000;     // no battery report after asking: ask once more
        int confirm = 3000;      // a mode change the AirPods did not confirm
    };

    // Takes ownership of the transport.
    explicit AapSession(AapTransport *transport, QObject *parent = nullptr);
    void setTimeouts(const Timeouts &t) { m_t = t; }

    void start(const QString &address);
    void stop();

    Phase phase() const { return m_phase; }
    const Aap::Battery &battery() const { return m_battery; }
    Aap::NoiseMode mode() const { return m_mode; }
    Aap::NoiseMode pendingMode() const { return m_pending; }
    Aap::EarState ear() const { return m_ear; }
    int conversation() const { return m_conversation; }  // -1 unknown, 0 off, 1 on
    const Aap::Metadata &metadata() const { return m_meta; }
    Aap::Model model() const { return Aap::modelFor(m_meta.modelNumber); }
    QString error() const { return m_error; }

    // False (and error() says why) when the request cannot be sent.
    bool setNoiseMode(Aap::NoiseMode m);
    bool setConversation(bool on);
    bool rename(const QString &name);

signals:
    void changed();
    void earChanged(Aap::EarState before, Aap::EarState now);

private:
    void onConnected();
    void onPacket(const QByteArray &data);
    void onFailed(const QString &why);
    void sendFeatures();
    void sendNotifications();
    void markReady();
    bool send(const QByteArray &p);
    void setError(const QString &e);

    AapTransport *m_tr;
    Timeouts m_t;
    Phase m_phase = Phase::Idle;
    Aap::Battery m_battery;
    bool m_haveBattery = false;
    Aap::NoiseMode m_mode = Aap::NoiseMode::Unknown, m_pending = Aap::NoiseMode::Unknown;
    Aap::EarState m_ear;
    int m_conversation = -1;
    Aap::Metadata m_meta;
    QString m_error;
    bool m_sentFeatures = false, m_sentNotifications = false;
    QTimer m_handshakeTimer, m_featuresTimer, m_renotifyTimer, m_confirmTimer;
};
