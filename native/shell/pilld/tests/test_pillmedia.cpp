// SPDX-License-Identifier: AGPL-3.0-or-later
// Music (MPRIS) and the timer in taos-pilld, on a private bus with scripted players.
#include <QDBusPendingCall>
#include <QDBusPendingReply>
#include <QDBusReply>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTemporaryDir>
#include <QtTest>

#include <memory>

#include "fakeplayer.h"
#include "mprissource.h"
#include "pillservice.h"
#include "pillstore.h"
#include "pilltimer.h"

using namespace Taos::Pilld;
using namespace Qt::StringLiterals;

namespace {
struct Bus {
    QProcess proc;
    QString address;
    bool start() {
        proc.start(QStringLiteral(TAOS_DBUS_DAEMON), {u"--session"_s, u"--nofork"_s, u"--print-address=1"_s});
        if (!proc.waitForStarted(5000) || !proc.waitForReadyRead(5000)) return false;
        address = QString::fromUtf8(proc.readLine()).trimmed();
        return !address.isEmpty();
    }
    ~Bus() {
        proc.terminate();
        proc.waitForFinished(3000);
    }
};

class FakeNotifications : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.freedesktop.Notifications")
public:
    QStringList summaries;
    QList<quint32> closed;
public slots:
    quint32 Notify(const QString &, quint32, const QString &, const QString &summary, const QString &,
                   const QStringList &, const QVariantMap &, int) {
        summaries << summary;
        return 900 + summaries.size();
    }
    void CloseNotification(quint32 id) { closed << id; }
};

QList<QJsonObject> itemsOf(const PillStore &s, const QString &kind) {
    QList<QJsonObject> out;
    for (const QJsonValue &v : QJsonDocument::fromJson(s.toJson().toUtf8()).array())
        if (v.toObject().value(u"kind"_s).toString() == kind) out << v.toObject();
    return out;
}
QJsonObject first(const PillStore &s, const QString &kind) { return itemsOf(s, kind).value(0); }
}  // namespace

class PillMediaTest : public QObject {
    Q_OBJECT
    Bus m_bus;
    int m_n = 0;

    QDBusConnection connection(const QString &what) {
        return QDBusConnection::connectToBus(m_bus.address, what + QString::number(++m_n));
    }

private slots:
    void initTestCase() { QVERIFY2(m_bus.start(), "dbus-daemon"); }

    void a_player_shows_in_the_pill() {
        std::unique_ptr<FakePlayer> early(FakePlayer::full(m_bus.address, u"early"_s));
        QVERIFY(early->appear());
        PillStore store;
        store.setLocked(false);
        MprisSource mpris(&store);
        mpris.start(connection(u"pilld"_s));
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 1, 3000);  // already running
        const QJsonObject o = first(store, u"media"_s);
        QCOMPARE(o.value(u"title"_s).toString(), u"Low Tide"_s);
        QCOMPARE(o.value(u"artist"_s).toString(), u"Harbour Lights"_s);
        QVERIFY(o.value(u"playing"_s).toBool());
        QVERIFY(o.value(u"canNext"_s).toBool() && o.value(u"canPrevious"_s).toBool());
        QVERIFY(o.value(u"canSeek"_s).toBool() && o.value(u"canPlayPause"_s).toBool());
        QCOMPARE(o.value(u"lengthMs"_s).toInteger(), 200000);
        QTRY_COMPARE_WITH_TIMEOUT(first(store, u"media"_s).value(u"positionMs"_s).toInteger(), 78000, 3000);

        std::unique_ptr<FakePlayer> late(FakePlayer::lacking(m_bus.address, u"late"_s));
        QVERIFY(late->appear());  // starts later
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 2, 3000);
        const QJsonObject l = first(store, u"media"_s);
        QCOMPARE(l.value(u"title"_s).toString(), u"Night Radio"_s);
        QVERIFY(!l.value(u"canNext"_s).toBool() && !l.value(u"canSeek"_s).toBool());
    }

    void a_player_that_quits_leaves_the_pill() {
        PillStore store;
        store.setLocked(false);
        MprisSource mpris(&store);
        mpris.start(connection(u"pilld"_s));
        std::unique_ptr<FakePlayer> p(FakePlayer::full(m_bus.address, u"goer"_s));
        QVERIFY(p->appear());
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 1, 3000);
        p->quit();
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 0, 3000);
    }

    void two_players_playing_wins() {
        PillStore store;
        store.setLocked(false);
        MprisSource mpris(&store);
        mpris.start(connection(u"pilld"_s));
        std::unique_ptr<FakePlayer> a(FakePlayer::full(m_bus.address, u"a"_s));
        QVERIFY(a->appear());
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 1, 3000);
        std::unique_ptr<FakePlayer> b(FakePlayer::lacking(m_bus.address, u"b"_s));
        b->status = u"Paused"_s;
        QVERIFY(b->appear());
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 2, 3000);
        // The newer player is paused: the playing one stays in front.
        QCOMPARE(first(store, u"media"_s).value(u"title"_s).toString(), u"Low Tide"_s);
        a->setStatus(u"Paused"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!first(store, u"media"_s).value(u"playing"_s).toBool(), 3000);
        QCOMPARE(first(store, u"media"_s).value(u"title"_s).toString(), u"Low Tide"_s);  // newest change
        b->setStatus(u"Playing"_s);
        QTRY_COMPARE_WITH_TIMEOUT(first(store, u"media"_s).value(u"title"_s).toString(), u"Night Radio"_s, 3000);
        // Announcing the same thing again is not a change.
        int emitted = 0;
        connect(&store, &PillStore::changed, this, [&emitted] { ++emitted; });
        b->changed();
        QTest::qWait(150);
        QCOMPARE(emitted, 0);
    }

    void locked_shows_no_title() {
        PillStore store;
        store.setLocked(false);
        MprisSource mpris(&store);
        mpris.start(connection(u"pilld"_s));
        std::unique_ptr<FakePlayer> p(FakePlayer::full(m_bus.address, u"secretplayer"_s));
        p->desktopEntry = u"secretplayer"_s;
        p->artUrl = u"data:image/png;base64,iVBORw0KGgo="_s;
        QVERIFY(p->appear());
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 1, 3000);
        store.setLocked(true);
        const QString json = store.toJson();
        for (const QString &secret : {u"Low Tide"_s, u"Harbour"_s, u"secretplayer"_s, u"data:image"_s})
            QVERIFY2(!json.contains(secret), qPrintable(json));
        QStringList keys = first(store, u"media"_s).keys();
        keys.sort();
        QCOMPARE(keys, (QStringList{u"canControl"_s, u"canNext"_s, u"canPlayPause"_s, u"canPrevious"_s,
                                    u"id"_s, u"kind"_s, u"playing"_s, u"priority"_s}));
    }

    void controls_only_from_a_registered_face() {
        PillStore store;
        store.setLocked(false);
        MprisSource mpris(&store);
        mpris.start(connection(u"pilld"_s));
        PillTimer timer(&store, QString());
        PillService svc(&store);
        svc.setSources(&mpris, &timer);
        svc.setTrustedDirs({QCoreApplication::applicationDirPath()});
        QVERIFY(svc.attach(connection(u"svc"_s)));
        std::unique_ptr<FakePlayer> p(FakePlayer::full(m_bus.address, u"c"_s));
        QVERIFY(p->appear());
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 1, 3000);
        const QString id = first(store, u"media"_s).value(u"id"_s).toString();

        QDBusConnection face = connection(u"face"_s), stranger = connection(u"stranger"_s);
        auto call = [](QDBusConnection &bus, const QString &method, const QVariantList &args) {
            QDBusMessage m = QDBusMessage::createMethodCall(
                QLatin1String(kServiceName), QLatin1String(kObjectPath), QLatin1String(kInterface), method);
            m.setArguments(args);
            QDBusPendingCall c = bus.asyncCall(m);
            (void)QTest::qWaitFor([&c] { return c.isFinished(); }, 3000);
            return c.isError() ? c.error().name() : QString();
        };
        const QString denied = u"org.freedesktop.DBus.Error.AccessDenied"_s;
        QCOMPARE(call(stranger, u"MediaControl"_s, {id, u"next"_s}), denied);
        QCOMPARE(call(stranger, u"MediaSeek"_s, {id, qlonglong(1000)}), denied);
        QCOMPARE(call(stranger, u"RefreshMedia"_s, {id}), denied);
        QCOMPARE(call(stranger, u"StartTimer"_s, {300, u"timer"_s}), denied);
        QCOMPARE(call(stranger, u"PauseTimer"_s, {}), denied);
        QCOMPARE(call(stranger, u"ResumeTimer"_s, {}), denied);
        QCOMPARE(call(stranger, u"CancelTimer"_s, {}), denied);
        QCOMPARE(call(stranger, u"IsLocked"_s, {}), denied);
        QTest::qWait(80);
        QVERIFY(p->calls.isEmpty());
        QVERIFY(itemsOf(store, u"timer"_s).isEmpty());

        QCOMPARE(call(face, u"RegisterFace"_s, {}), QString());
        QCOMPARE(call(face, u"MediaControl"_s, {id, u"next"_s}), QString());
        QTRY_COMPARE_WITH_TIMEOUT(p->calls, QStringList{u"Next"_s}, 3000);
        QCOMPARE(call(face, u"MediaControl"_s, {id, u"previous"_s}), QString());
        QCOMPARE(call(face, u"MediaSeek"_s, {id, qlonglong(5000)}), QString());
        QCOMPARE(call(face, u"MediaControl"_s, {id, u"playpause"_s}), QString());
        QTRY_COMPARE_WITH_TIMEOUT(p->calls.size(), 4, 3000);
        QCOMPARE(p->calls.mid(1), (QStringList{u"Previous"_s, u"SetPosition 5000000"_s, u"PlayPause"_s}));

        // Locked: play, pause and skip stay; seeking and the timer do not.
        store.setLocked(true);
        p->calls.clear();
        QCOMPARE(call(face, u"MediaControl"_s, {id, u"playpause"_s}), QString());
        call(face, u"MediaSeek"_s, {id, qlonglong(9000)});
        call(face, u"StartTimer"_s, {300, u"timer"_s});
        QTRY_COMPARE_WITH_TIMEOUT(p->calls, QStringList{u"PlayPause"_s}, 3000);
        store.setLocked(false);
        QVERIFY(itemsOf(store, u"timer"_s).isEmpty());

        // A player that cannot skip is not told to, whatever a face asks.
        std::unique_ptr<FakePlayer> q(FakePlayer::lacking(m_bus.address, u"d"_s));
        QVERIFY(q->appear());
        QTRY_COMPARE_WITH_TIMEOUT(itemsOf(store, u"media"_s).size(), 2, 3000);
        QString qid;
        for (const QJsonObject &o : itemsOf(store, u"media"_s))
            if (o.value(u"title"_s).toString() == u"Night Radio"_s) qid = o.value(u"id"_s).toString();
        call(face, u"MediaControl"_s, {qid, u"next"_s});
        call(face, u"MediaSeek"_s, {qid, qlonglong(1000)});
        QTest::qWait(80);
        QVERIFY(q->calls.isEmpty());
    }

    void timer_survives_restart() {
        QDBusConnection nbus = connection(u"notifications"_s);
        FakeNotifications server;
        QVERIFY(nbus.registerObject(u"/org/freedesktop/Notifications"_s, &server, QDBusConnection::ExportAllSlots));
        QVERIFY(nbus.registerService(u"org.freedesktop.Notifications"_s));
        QTemporaryDir tmp;
        const QString path = tmp.path() + u"/state/pill-timer.json"_s;
        qint64 now = 1000000;
        QDBusConnection bus = connection(u"pilld"_s);

        {
            PillStore store;
            store.setLocked(false);
            PillTimer t(&store, path);
            t.setClock([&now] { return now; });
            t.start(bus);
            QVERIFY(t.startTimer(300, u"timer"_s));
            QCOMPARE(first(store, u"timer"_s).value(u"remainingMs"_s).toInteger(), 300000);
        }
        QCOMPARE(QFile(path).permissions() & (QFile::ReadGroup | QFile::ReadOther), QFile::Permissions());
        now += 100000;
        {
            PillStore store;
            store.setLocked(false);
            PillTimer t(&store, path);
            t.setClock([&now] { return now; });
            t.start(bus);
            QCOMPARE(first(store, u"timer"_s).value(u"remainingMs"_s).toInteger(), 200000);
            QVERIFY(t.pause());
        }
        now += 3600000;  // paused time does not run
        {
            PillStore store;
            store.setLocked(false);
            PillTimer t(&store, path);
            t.setClock([&now] { return now; });
            t.start(bus);
            QVERIFY(first(store, u"timer"_s).value(u"paused"_s).toBool());
            QCOMPARE(first(store, u"timer"_s).value(u"remainingMs"_s).toInteger(), 200000);
            QVERIFY(t.resume());
        }
        now += 250000;  // the end passes while pilld is down
        for (int i = 0; i < 2; ++i) {
            PillStore store;
            store.setLocked(false);
            PillTimer t(&store, path);
            t.setClock([&now] { return now; });
            t.start(bus);
            QVERIFY(first(store, u"timer_end"_s).value(u"ended"_s).toBool());
            QTRY_COMPARE_WITH_TIMEOUT(server.summaries.size(), 1, 3000);
            QTest::qWait(150);
            QCOMPARE(server.summaries.size(), 1);
        }
        {
            PillStore store;
            store.setLocked(false);
            PillTimer t(&store, path);
            t.setClock([&now] { return now; });
            t.start(bus);
            QVERIFY(t.cancel());
            QTRY_COMPARE_WITH_TIMEOUT(server.closed, QList<quint32>{901}, 3000);
            QVERIFY(itemsOf(store, u"timer_end"_s).isEmpty());
        }
        PillStore store;
        store.setLocked(false);
        PillTimer t(&store, path);
        t.start(bus);
        QVERIFY(store.orderedItems().isEmpty());
        nbus.unregisterService(u"org.freedesktop.Notifications"_s);
    }
};

QTEST_GUILESS_MAIN(PillMediaTest)
#include "test_pillmedia.moc"
