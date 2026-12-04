// SPDX-License-Identifier: AGPL-3.0-or-later
// The AirPods protocol, byte for byte. Packets are the examples in LibrePods' docs/AAP Definitions.md
// and its parsers; the metadata packet is made up here (the documented example carries real serial
// numbers, so it is not copied). No packet here holds a real device identifier.
#include <QtTest>

#include "aap.h"

using namespace Aap;

static QByteArray hex(const char *h) { return QByteArray::fromHex(QByteArray(h).replace(' ', "")); }

class TestAap : public QObject {
    Q_OBJECT
private slots:
    void handshakeAndSetupBytes() {
        QCOMPARE(handshake(), hex("00 00 04 00 01 00 02 00 00 00 00 00 00 00 00 00"));
        QCOMPARE(setFeatures(), hex("04 00 04 00 4d 00 d7 00 00 00 00 00 00 00"));
        QCOMPARE(requestNotifications(), hex("04 00 04 00 0f 00 ff ff ff ff ff"));
    }
    void noiseModeBytes() {
        QCOMPARE(noiseMode(NoiseMode::Off), hex("04 00 04 00 09 00 0d 01 00 00 00"));
        QCOMPARE(noiseMode(NoiseMode::Anc), hex("04 00 04 00 09 00 0d 02 00 00 00"));
        QCOMPARE(noiseMode(NoiseMode::Transparency), hex("04 00 04 00 09 00 0d 03 00 00 00"));
        QCOMPARE(noiseMode(NoiseMode::Adaptive), hex("04 00 04 00 09 00 0d 04 00 00 00"));
        QVERIFY(noiseMode(NoiseMode::Unknown).isEmpty());
    }
    void modeNames() {
        QCOMPARE(modeName(NoiseMode::Anc), QStringLiteral("anc"));
        QCOMPARE(modeFromName(QStringLiteral("transparency")), NoiseMode::Transparency);
        QCOMPARE(modeFromName(QStringLiteral("noise-cancellation")), NoiseMode::Anc);
        QCOMPARE(modeFromName(QStringLiteral("loud")), NoiseMode::Unknown);
    }
    void conversationBytes() {
        QCOMPARE(conversationalAwareness(true), hex("04 00 04 00 09 00 28 01 00 00 00"));
        QCOMPARE(conversationalAwareness(false), hex("04 00 04 00 09 00 28 02 00 00 00"));
    }
    void renameBytes() {
        QCOMPARE(rename(QStringLiteral("Pods")), hex("04 00 04 00 1a 00 01 04 00") + QByteArray("Pods"));
        QString err;
        QVERIFY(rename(QString(33, QLatin1Char('x')), &err).isEmpty());
        QVERIFY(!err.isEmpty());
        QVERIFY(rename(QString(), &err).isEmpty());
        // 32 bytes of UTF-8 is the limit, not 32 characters
        QVERIFY(rename(QString(11, QChar(0x00e9)) + QStringLiteral("abcdefghijk"), &err).isEmpty());
    }

    // The documented AirPods Pro 2 packet: right 100% on battery, left 99% charging, case 17%.
    void batteryFromDocs() {
        const Packet p = parse(hex("04 00 04 00 04 00 03 02 01 64 02 01 04 01 63 01 01 08 01 11 02 01"));
        QCOMPARE(p.kind, Kind::Battery);
        QCOMPARE(p.battery.right.level, 100);
        QCOMPARE(p.battery.right.charging, false);
        QCOMPARE(p.battery.left.level, 99);
        QCOMPARE(p.battery.left.charging, true);
        QCOMPARE(p.battery.caseCell.level, 17);
        QCOMPARE(p.battery.caseCell.charging, false);
        QCOMPARE(p.battery.headset.level, -1);
        QCOMPARE(p.battery.primary, quint8(Right));
        QCOMPARE(p.battery.secondary, quint8(Left));
    }
    // A part that is not connected (case closed) is unknown, never 0 percent.
    void batteryDisconnectedIsUnknown() {
        Battery before;
        before.caseCell = {55, false};
        const Packet p = parse(hex("04 00 04 00 04 00 03 04 01 50 02 01 02 01 4b 02 01 08 01 00 04 01"), before);
        QCOMPARE(p.kind, Kind::Battery);
        QCOMPARE(p.battery.left.level, 80);
        QCOMPARE(p.battery.right.level, 75);
        QCOMPARE(p.battery.caseCell.level, -1);
        QCOMPARE(p.battery.primary, quint8(Left));
    }
    void batteryKeepsPartsNotListed() {
        Battery before;
        before.caseCell = {40, true};
        const Packet p = parse(hex("04 00 04 00 04 00 01 04 01 32 02 01"), before);
        QCOMPARE(p.kind, Kind::Battery);
        QCOMPARE(p.battery.left.level, 50);
        QCOMPARE(p.battery.caseCell.level, 40);
        QCOMPARE(p.battery.caseCell.charging, true);
    }
    void batteryHeadset() {
        const Packet p = parse(hex("04 00 04 00 04 00 01 01 01 3c 01 01"));
        QCOMPARE(p.kind, Kind::Battery);
        QCOMPARE(p.battery.headset.level, 60);
        QCOMPARE(p.battery.headset.charging, true);
    }
    void batteryMalformedIsIgnored() {
        QCOMPARE(parse(hex("04 00 04 00 04 00 03 02 01 64 02")).kind, Kind::Unknown);            // short
        QCOMPARE(parse(hex("04 00 04 00 04 00 01 02 07 64 02 01")).kind, Kind::Unknown);         // bad spacer
        QCOMPARE(parse(hex("04 00 04 00 04 00 01 02 01 c8 02 01")).kind, Kind::Unknown);         // 200 percent
    }
    void noiseModeNotification() {
        QCOMPARE(parse(hex("04 00 04 00 09 00 0d 02 00 00 00")).mode, NoiseMode::Anc);
        QCOMPARE(parse(hex("04 00 04 00 09 00 0d 04 00 00 00")).kind, Kind::NoiseMode);
        QCOMPARE(parse(hex("04 00 04 00 09 00 0d 04 00 00 00")).mode, NoiseMode::Adaptive);
        QCOMPARE(parse(hex("04 00 04 00 09 00 0d 09 00 00 00")).kind, Kind::Unknown);
    }
    void earDetection() {
        Packet p = parse(hex("04 00 04 00 06 00 00 01"));
        QCOMPARE(p.kind, Kind::Ear);
        QCOMPARE(p.ear.primary, Ear::InEar);
        QCOMPARE(p.ear.secondary, Ear::Out);
        p = parse(hex("04 00 04 00 06 00 02 02"));
        QCOMPARE(p.ear.primary, Ear::InCase);
        QCOMPARE(p.ear.secondary, Ear::InCase);
        QCOMPARE(earName(Ear::Out), QStringLiteral("out"));
    }
    void conversationState() {
        QCOMPARE(parse(hex("04 00 04 00 09 00 28 01 00 00 00")).kind, Kind::ConversationState);
        QCOMPARE(parse(hex("04 00 04 00 09 00 28 01 00 00 00")).conversation, true);
        QCOMPARE(parse(hex("04 00 04 00 09 00 28 02 00 00 00")).conversation, false);
        const Packet lvl = parse(hex("04 00 04 00 4b 00 02 00 01 03"));
        QCOMPARE(lvl.kind, Kind::ConversationLevel);
        QCOMPARE(lvl.conversationLevel, 3);
    }
    void acks() {
        QCOMPARE(parse(hex("01 00 04 00 00 00 00 00")).kind, Kind::HandshakeAck);
        QCOMPARE(parse(hex("04 00 04 00 2b 00 01 02")).kind, Kind::FeaturesAck);
    }
    void metadataKeepsNoSerials() {
        QByteArray m = hex("04 00 04 00 1d 00 02 d5 00 04 00");
        for (const char *s : {"Test Pods", "A3048", "Apple Inc.", "SERIAL0TEST", "1.0", "1.0"}) { m.append(s); m.append('\0'); }
        const Packet p = parse(m);
        QCOMPARE(p.kind, Kind::Metadata);
        QCOMPARE(p.meta.name, QStringLiteral("Test Pods"));
        QCOMPARE(p.meta.modelNumber, QStringLiteral("A3048"));
        QCOMPARE(p.meta.manufacturer, QStringLiteral("Apple Inc."));
    }
    void unknownAndEmpty() {
        QCOMPARE(parse(QByteArray()).kind, Kind::Unknown);
        QCOMPARE(parse(hex("04 00 04 00 77 00 01")).kind, Kind::Unknown);
    }
    void models() {
        const Model pro = modelFor(QStringLiteral("A2084"));
        QVERIFY(pro.known);
        QCOMPARE(pro.name, QStringLiteral("AirPods Pro"));
        QVERIFY(pro.noiseControl);
        QVERIFY(!pro.adaptive);
        QVERIFY(!pro.conversation);
        const Model pro2 = modelFor(QStringLiteral("A3048"));
        QCOMPARE(pro2.name, QStringLiteral("AirPods Pro 2"));
        QVERIFY(pro2.adaptive && pro2.conversation && pro2.noiseControl);
        const Model two = modelFor(QStringLiteral("A2032"));
        QCOMPARE(two.name, QStringLiteral("AirPods 2"));
        QVERIFY(!two.noiseControl);
        const Model max = modelFor(QStringLiteral("A2096"));
        QVERIFY(max.headset && max.noiseControl && !max.adaptive);
        const Model four = modelFor(QStringLiteral("A3056"));
        QVERIFY(four.noiseControl && four.adaptive && four.conversation);
        const Model unknown = modelFor(QStringLiteral("A9999"));
        QVERIFY(!unknown.known);
        QCOMPARE(unknown.name, QStringLiteral("AirPods"));
    }
};
QTEST_MAIN(TestAap)
#include "test_aap.moc"
