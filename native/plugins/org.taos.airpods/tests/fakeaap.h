// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// A pair of AirPods in memory: records what the session writes and answers like the real ones
// (as LibrePods' docs and code describe them). No radio, no device identifiers.
#include <QPointer>
#include <QTimer>

#include "aaptransport.h"

inline QByteArray hexBytes(const char *h) { return QByteArray::fromHex(QByteArray(h).replace(' ', "")); }

class FakeAapTransport : public AapTransport {
    Q_OBJECT
public:
    QList<QByteArray> written;
    QString openedAddress;
    bool failOpen = false;
    bool autoAnswer = true;       // acknowledge the start-up packets and echo mode changes
    bool ackFeatures = true;      // some models never acknowledge the features packet
    bool echoModes = true;
    int answerAdaptiveWith = 0;   // non-zero: answer an Adaptive request with this mode (feature not enabled)
    bool open_ = false;

    using AapTransport::AapTransport;
    void open(const QString &address) override {
        openedAddress = address;
        QTimer::singleShot(0, this, [this] {
            if (failOpen) { emit failed(QStringLiteral("Host is down")); return; }
            open_ = true;
            emit connected();
        });
    }
    bool write(const QByteArray &p) override {
        if (!open_) return false;
        written << p;
        if (!autoAnswer) return true;
        if (p == hexBytes("00 00 04 00 01 00 02 00 00 00 00 00 00 00 00 00"))
            later(hexBytes("01 00 04 00 00 00 00 00"));
        else if (p.startsWith(hexBytes("04 00 04 00 4d 00")) && ackFeatures)
            later(hexBytes("04 00 04 00 2b 00 01 02"));
        else if (p.startsWith(hexBytes("04 00 04 00 0f 00"))) {
            later(hexBytes("04 00 04 00 04 00 03 04 01 50 02 01 02 01 4b 01 01 08 01 2d 02 01"));
            later(hexBytes("04 00 04 00 09 00 0d 03 00 00 00"));
            later(hexBytes("04 00 04 00 06 00 00 00"));
            later(hexBytes("04 00 04 00 09 00 28 01 00 00 00"));
        } else if (p.startsWith(hexBytes("04 00 04 00 09 00 0d")) && echoModes) {
            QByteArray echo = p;
            if (answerAdaptiveWith && quint8(p.at(7)) == 4) echo[7] = char(answerAdaptiveWith);
            later(echo);
        }
        return true;
    }
    void close() override { open_ = false; }
    void later(const QByteArray &p) {
        QTimer::singleShot(1, this, [this, p] { if (open_) emit packet(p); });
    }
    void inject(const QByteArray &p) { emit packet(p); }
    void drop() { open_ = false; emit failed(QStringLiteral("Connection reset by peer")); }
    int count(const QByteArray &prefix) const {
        int n = 0;
        for (const QByteArray &w : written) if (w.startsWith(prefix)) ++n;
        return n;
    }
};

// Metadata for a made-up pair of AirPods Pro 2 (USB-C).
inline QByteArray fakeMetadata(const char *model = "A3048", const char *name = "Test Pods") {
    QByteArray m = hexBytes("04 00 04 00 1d 00 02 d5 00 04 00");
    for (const char *s : {name, model, "Apple Inc.", "SERIAL0TEST"}) { m.append(s); m.append('\0'); }
    return m;
}
