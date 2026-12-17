// SPDX-License-Identifier: GPL-3.0-or-later
// One AAP conversation with a pair of AirPods. Start-up sequence after LibrePods
// (https://github.com/librepods-org/librepods), linux/main.cpp. Copyright (C) 2025 LibrePods
// contributors. Changes for taOS: see aapsession.h. Copyright (C) 2026 the taOS authors.
//
// This file is free software: you can redistribute it and/or modify it under the terms of the
// GNU General Public License as published by the Free Software Foundation, either version 3 of
// the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY.
// taOS as a whole is distributed under the GNU Affero General Public License version 3 or later,
// as GPL-3.0 section 13 permits. See this plugin's NOTICE and native/THIRD-PARTY.md.
#include "aapsession.h"

using namespace Aap;

AapSession::AapSession(AapTransport *t, QObject *parent) : QObject(parent), m_tr(t) {
    m_tr->setParent(this);
    for (QTimer *tm : {&m_handshakeTimer, &m_featuresTimer, &m_renotifyTimer, &m_confirmTimer}) tm->setSingleShot(true);
    connect(m_tr, &AapTransport::connected, this, &AapSession::onConnected);
    connect(m_tr, &AapTransport::packet, this, &AapSession::onPacket);
    connect(m_tr, &AapTransport::failed, this, &AapSession::onFailed);
    // No acknowledgement of the handshake (or of the features packet, which only some models
    // send): carry on with the next step rather than wait for ever.
    connect(&m_handshakeTimer, &QTimer::timeout, this, &AapSession::sendFeatures);
    connect(&m_featuresTimer, &QTimer::timeout, this, &AapSession::sendNotifications);
    connect(&m_renotifyTimer, &QTimer::timeout, this, [this] {
        if (!m_haveBattery && m_phase != Phase::Failed) send(requestNotifications());
    });
    connect(&m_confirmTimer, &QTimer::timeout, this, [this] {
        if (m_pending == NoiseMode::Unknown) return;
        m_pending = NoiseMode::Unknown;
        setError(tr("The AirPods did not confirm the change."));
        emit changed();
    });
}

void AapSession::start(const QString &address) {
    m_phase = Phase::Connecting;
    m_error.clear();
    emit changed();
    m_tr->open(address);
}

void AapSession::stop() {
    for (QTimer *tm : {&m_handshakeTimer, &m_featuresTimer, &m_renotifyTimer, &m_confirmTimer}) tm->stop();
    m_tr->close();
    m_phase = Phase::Idle;
    emit changed();
}

void AapSession::onConnected() {
    m_phase = Phase::Starting;
    m_sentFeatures = m_sentNotifications = false;
    emit changed();
    send(handshake());
    m_handshakeTimer.start(m_t.handshake);
}

void AapSession::sendFeatures() {
    m_handshakeTimer.stop();
    if (m_sentFeatures) return;
    m_sentFeatures = true;
    send(setFeatures());
    m_featuresTimer.start(m_t.features);
}

void AapSession::sendNotifications() {
    m_featuresTimer.stop();
    if (m_sentNotifications) return;
    m_sentNotifications = true;
    send(requestNotifications());
    m_renotifyTimer.start(m_t.renotify);
}

void AapSession::markReady() {
    if (m_phase == Phase::Starting) m_phase = Phase::Ready;
}

void AapSession::onPacket(const QByteArray &data) {
    const Packet p = parse(data, m_battery);
    switch (p.kind) {
    case Kind::HandshakeAck: sendFeatures(); return;
    case Kind::FeaturesAck: sendNotifications(); return;
    case Kind::Battery:
        m_battery = p.battery;
        m_haveBattery = true;
        m_renotifyTimer.stop();
        break;
    case Kind::NoiseMode:
        if (m_pending != NoiseMode::Unknown) {
            m_confirmTimer.stop();
            if (p.mode != m_pending)
                setError(tr("The AirPods stayed in %1.").arg(modeName(p.mode)));
            m_pending = NoiseMode::Unknown;
        }
        m_mode = p.mode;
        break;
    case Kind::Ear: {
        const EarState before = m_ear;
        m_ear = p.ear;
        markReady();
        emit changed();
        if (before.primary != m_ear.primary || before.secondary != m_ear.secondary) emit earChanged(before, m_ear);
        return;
    }
    case Kind::ConversationState: m_conversation = p.conversation ? 1 : 0; break;
    case Kind::Metadata: m_meta = p.meta; break;
    case Kind::ConversationLevel:  // the wearer is speaking: the AirPods lower the sound themselves
    case Kind::Unknown:
        return;
    }
    markReady();
    emit changed();
}

void AapSession::onFailed(const QString &why) {
    for (QTimer *tm : {&m_handshakeTimer, &m_featuresTimer, &m_renotifyTimer, &m_confirmTimer}) tm->stop();
    m_phase = Phase::Failed;
    m_battery = Battery();
    m_haveBattery = false;
    m_mode = m_pending = NoiseMode::Unknown;
    m_ear = EarState();
    m_conversation = -1;
    m_error = why;
    emit changed();
}

bool AapSession::send(const QByteArray &p) {
    if (m_tr->write(p)) return true;
    setError(tr("The AirPods are not connected."));
    return false;
}

void AapSession::setError(const QString &e) {
    m_error = e;
    emit changed();
}

bool AapSession::setNoiseMode(NoiseMode m) {
    if (m_phase != Phase::Ready && m_phase != Phase::Starting) { setError(tr("The AirPods are not connected.")); return false; }
    const Model model = this->model();
    if (m == NoiseMode::Unknown) { setError(tr("Unknown noise control mode.")); return false; }
    if (model.known && !model.noiseControl) { setError(tr("%1 have no noise control.").arg(model.name)); return false; }
    if (m == NoiseMode::Adaptive && !model.adaptive) {
        setError(tr("%1 have no Adaptive mode.").arg(model.known ? model.name : tr("These AirPods")));
        return false;
    }
    if (!send(noiseMode(m))) return false;
    m_error.clear();
    m_pending = m;
    m_confirmTimer.start(m_t.confirm);
    emit changed();
    return true;
}

bool AapSession::setConversation(bool on) {
    if (m_phase != Phase::Ready && m_phase != Phase::Starting) { setError(tr("The AirPods are not connected.")); return false; }
    const Model model = this->model();
    if (!model.conversation && !(m_conversation >= 0 && !model.known)) {
        setError(tr("%1 have no conversation awareness.").arg(model.known ? model.name : tr("These AirPods")));
        return false;
    }
    if (!send(conversationalAwareness(on))) return false;
    // The AirPods do not echo this one: the state is what was sent.
    m_conversation = on ? 1 : 0;
    m_error.clear();
    emit changed();
    return true;
}

bool AapSession::rename(const QString &name) {
    if (m_phase != Phase::Ready && m_phase != Phase::Starting) { setError(tr("The AirPods are not connected.")); return false; }
    QString err;
    const QByteArray p = Aap::rename(name, &err);
    if (p.isEmpty()) { setError(err); return false; }
    if (!send(p)) return false;
    m_meta.name = name.trimmed();
    m_error.clear();
    emit changed();
    return true;
}
