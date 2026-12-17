// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <sys/socket.h>
#include <unistd.h>

#include "aapsession.h"
#include "fakeaap.h"

using namespace Aap;

class TestAapSession : public QObject {
    Q_OBJECT
    FakeAapTransport *pods_ = nullptr;
    std::unique_ptr<AapSession> s;

    void make() {
        pods_ = new FakeAapTransport;
        s.reset(new AapSession(pods_));
        AapSession::Timeouts t;
        t.handshake = 150; t.features = 150; t.renotify = 200; t.confirm = 200;
        s->setTimeouts(t);
    }
private slots:
    void cleanup() { s.reset(); pods_ = nullptr; }

    void startUpSequenceInOrder() {
        make();
        s->start(QStringLiteral("00:11:22:33:44:55"));
        QCOMPARE(s->phase(), AapSession::Phase::Connecting);
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
        QCOMPARE(pods_->openedAddress, QStringLiteral("00:11:22:33:44:55"));
        QVERIFY(pods_->written.size() >= 3);
        QCOMPARE(pods_->written.at(0), handshake());
        QCOMPARE(pods_->written.at(1), setFeatures());
        QCOMPARE(pods_->written.at(2), requestNotifications());
        QTRY_COMPARE(s->battery().left.level, 80);
        QCOMPARE(s->battery().right.level, 75);
        QCOMPARE(s->battery().right.charging, true);
        QCOMPARE(s->battery().caseCell.level, 45);
        QTRY_COMPARE(s->mode(), NoiseMode::Transparency);
        QTRY_COMPARE(s->conversation(), 1);
        QCOMPARE(s->ear().primary, Ear::InEar);
    }
    // LibrePods only goes on after the features acknowledgement, seen on AirPods Pro 2 only.
    void noFeaturesAckStillAsksForNotifications() {
        make();
        pods_->ackFeatures = false;
        s->start(QStringLiteral("00:11:22:33:44:55"));
        QTRY_COMPARE(pods_->count(requestNotifications()), 1);
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
    }
    void noHandshakeAckStillGoesOn() {
        make();
        pods_->autoAnswer = false;
        s->start(QStringLiteral("00:11:22:33:44:55"));
        QTRY_COMPARE(pods_->count(setFeatures()), 1);
        QTRY_COMPARE(pods_->count(requestNotifications()), 1);
        // No battery report came: ask once more, not forever.
        QTRY_COMPARE(pods_->count(requestNotifications()), 2);
        QTest::qWait(500);
        QCOMPARE(pods_->count(requestNotifications()), 2);
        QCOMPARE(s->battery().left.level, -1);  // unknown, not 0
    }
    void modeChangeIsPendingUntilConfirmed() {
        make();
        s->start(QStringLiteral("a"));
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
        pods_->inject(fakeMetadata("A3048"));
        QTRY_VERIFY(s->model().adaptive);
        pods_->echoModes = false;
        QVERIFY(s->setNoiseMode(NoiseMode::Anc));
        QCOMPARE(pods_->written.last(), noiseMode(NoiseMode::Anc));
        QCOMPARE(s->pendingMode(), NoiseMode::Anc);
        QCOMPARE(s->mode(), NoiseMode::Transparency);  // not claimed before the AirPods say so
        pods_->inject(noiseMode(NoiseMode::Anc));
        QCOMPARE(s->mode(), NoiseMode::Anc);
        QCOMPARE(s->pendingMode(), NoiseMode::Unknown);
        QVERIFY(s->error().isEmpty());
    }
    void unconfirmedModeChangeSaysSo() {
        make();
        s->start(QStringLiteral("a"));
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
        pods_->inject(fakeMetadata("A3048"));
        pods_->echoModes = false;
        QVERIFY(s->setNoiseMode(NoiseMode::Off));
        QTRY_VERIFY(!s->error().isEmpty());
        QCOMPARE(s->pendingMode(), NoiseMode::Unknown);
        QCOMPARE(s->mode(), NoiseMode::Transparency);
    }
    void adaptiveRefusedByTheAirPodsIsReported() {
        make();
        pods_->answerAdaptiveWith = 2;
        s->start(QStringLiteral("a"));
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
        pods_->inject(fakeMetadata("A3048"));
        QVERIFY(s->setNoiseMode(NoiseMode::Adaptive));
        QTRY_COMPARE(s->mode(), NoiseMode::Anc);
        QVERIFY(!s->error().isEmpty());
    }
    void unsupportedModeIsRefusedWithoutSending() {
        make();
        s->start(QStringLiteral("a"));
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
        pods_->inject(fakeMetadata("A2084"));  // AirPods Pro: no Adaptive
        const int before = pods_->written.size();
        QVERIFY(!s->setNoiseMode(NoiseMode::Adaptive));
        QCOMPARE(pods_->written.size(), before);
        QVERIFY(!s->error().isEmpty());
        pods_->inject(fakeMetadata("A2032"));  // AirPods 2: no noise control at all
        QVERIFY(!s->setNoiseMode(NoiseMode::Anc));
        QVERIFY(!s->setConversation(true));
    }
    void conversationAndRename() {
        make();
        s->start(QStringLiteral("a"));
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
        pods_->inject(fakeMetadata("A3048"));
        QVERIFY(s->setConversation(false));
        QCOMPARE(pods_->written.last(), conversationalAwareness(false));
        QCOMPARE(s->conversation(), 0);
        QVERIFY(s->rename(QStringLiteral("Desk Pods")));
        QCOMPARE(pods_->written.last(), Aap::rename(QStringLiteral("Desk Pods")));
        QCOMPARE(s->metadata().name, QStringLiteral("Desk Pods"));
        QVERIFY(!s->rename(QString(40, QLatin1Char('n'))));
    }
    void earChangesAreSignalled() {
        make();
        s->start(QStringLiteral("a"));
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
        QTRY_COMPARE(s->ear().primary, Ear::InEar);
        QSignalSpy spy(s.get(), &AapSession::earChanged);
        pods_->inject(hexBytes("04 00 04 00 06 00 01 00"));
        QCOMPARE(spy.count(), 1);
        QCOMPARE(s->ear().primary, Ear::Out);
        pods_->inject(hexBytes("04 00 04 00 06 00 01 00"));  // same again: nothing new
        QCOMPARE(spy.count(), 1);
    }
    void openFailureAndDrop() {
        make();
        pods_->failOpen = true;
        s->start(QStringLiteral("a"));
        QTRY_COMPARE(s->phase(), AapSession::Phase::Failed);
        QVERIFY(!s->error().isEmpty());
        QVERIFY(!s->setNoiseMode(NoiseMode::Off));

        make();
        s->start(QStringLiteral("a"));
        QTRY_COMPARE(s->phase(), AapSession::Phase::Ready);
        pods_->drop();
        QCOMPARE(s->phase(), AapSession::Phase::Failed);
        QCOMPARE(s->battery().left.level, -1);  // nothing kept from a link that is gone
    }
    // The real transport: packets keep their boundaries over a SEQPACKET socket and it never blocks.
    void seqPacketTransport() {
        int sv[2];
        QCOMPARE(::socketpair(AF_UNIX, SOCK_SEQPACKET, 0, sv), 0);
        SeqPacketTransport t;
        t.adopt(sv[0]);
        QSignalSpy got(&t, &AapTransport::packet);
        const QByteArray a = hexBytes("04 00 04 00 06 00 00 01"), b = hexBytes("01 00 04 00");
        QCOMPARE(::write(sv[1], a.constData(), a.size()), ssize_t(a.size()));
        QCOMPARE(::write(sv[1], b.constData(), b.size()), ssize_t(b.size()));
        QTRY_COMPARE(got.count(), 2);
        QCOMPARE(got.at(0).at(0).toByteArray(), a);
        QCOMPARE(got.at(1).at(0).toByteArray(), b);
        QVERIFY(t.write(handshake()));
        char buf[64];
        QCOMPARE(::read(sv[1], buf, sizeof buf), ssize_t(16));
        QSignalSpy gone(&t, &AapTransport::failed);
        ::close(sv[1]);
        QTRY_COMPARE(gone.count(), 1);
    }
    void bdaddrIsLittleEndian() {
        quint8 b[6];
        QVERIFY(L2capTransport::toBdaddr(QStringLiteral("01:23:45:67:89:AB"), b));
        QCOMPARE(b[0], quint8(0xAB));
        QCOMPARE(b[5], quint8(0x01));
        QVERIFY(!L2capTransport::toBdaddr(QStringLiteral("01:23:45:67:89"), b));
        QVERIFY(!L2capTransport::toBdaddr(QStringLiteral("zz:23:45:67:89:AB"), b));
    }
};
QTEST_MAIN(TestAapSession)
#include "test_aapsession.moc"
