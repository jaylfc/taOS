// SPDX-License-Identifier: AGPL-3.0-or-later
// The presenter interface (what taos-toasts talks to) against a PRIVATE bus: the test starts its own
// dbus-daemon on a socket inside its temp directory and refuses to connect anywhere else.
// Three parties: the daemon (Service), an app that raises notifications, and the presenter.
#include <QDBusConnection>
#include <QDBusMessage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "presenter.h"
#include "service.h"

using namespace Taos::Notifyd;
using namespace Qt::StringLiterals;

static const QString kFdName = u"org.freedesktop.Notifications"_s;
static const QString kFdPath = u"/org/freedesktop/Notifications"_s;
static const QString kPPath = u"/my/taos/Notifyd"_s;
static const QString kPIface = u"my.taos.Notifyd.Presenter1"_s;

// Records the signals one connection receives.
class Listener : public QObject
{
    Q_OBJECT
public:
    QList<QVariantList> got;
    QStringList names;
    void listen(QDBusConnection &c, const QString &path, const QString &iface, const QStringList &sigs)
    {
        for (const QString &s : sigs) {
            const char *slot = s == u"Show"_s ? SLOT(onS(QString)) : s == u"Hide"_s ? SLOT(onU2(uint, uint))
                             : s == u"ActionInvoked"_s ? SLOT(onAction(uint, QString))
                             : s == u"NotificationReplied"_s ? SLOT(onReplied(uint, QString))
                                                             : SLOT(onClosed(uint, uint));
            QVERIFY(c.connect(kFdName, path, iface, s, this, slot));
        }
    }
    int count(const QString &n) const { return int(names.count(n)); }
    QVariantList last(const QString &n) const
    {
        for (int i = names.size() - 1; i >= 0; --i)
            if (names[i] == n)
                return got[i];
        return {};
    }
public Q_SLOTS:
    void onS(const QString &j) { names << u"Show"_s; got << QVariantList{j}; }
    void onU2(uint a, uint b) { names << u"Hide"_s; got << QVariantList{a, b}; }
    void onAction(uint a, const QString &k) { names << u"ActionInvoked"_s; got << QVariantList{a, k}; }
    void onReplied(uint a, const QString &t) { names << u"NotificationReplied"_s; got << QVariantList{a, t}; }
    void onClosed(uint a, uint b) { names << u"NotificationClosed"_s; got << QVariantList{a, b}; }
};

class TestPresenter : public QObject
{
    Q_OBJECT
    QTemporaryDir m_dir;
    QProcess m_daemon;
    QString m_addr;
    int m_conn = 0;

    QDBusConnection connect()
    {
        Q_ASSERT(m_addr.startsWith(u"unix:path="_s + m_dir.path())); // only ever the socket this test made
        return QDBusConnection::connectToBus(m_addr, u"p%1"_s.arg(++m_conn));
    }
    static QDBusMessage fd(QDBusConnection &c, const QString &method, const QVariantList &args = {})
    {
        QDBusMessage m = QDBusMessage::createMethodCall(kFdName, kFdPath, kFdName, method);
        m.setArguments(args);
        return c.call(m, QDBus::BlockWithGui, 5000);
    }
    static QDBusMessage pr(QDBusConnection &c, const QString &method, const QVariantList &args = {})
    {
        QDBusMessage m = QDBusMessage::createMethodCall(kFdName, kPPath, kPIface, method);
        m.setArguments(args);
        return c.call(m, QDBus::BlockWithGui, 5000);
    }
    static uint notify(QDBusConnection &c, const QString &app, uint replaces, const QString &summary,
                       const QStringList &actions = {}, const QVariantMap &hints = {}, int expire = -1)
    {
        const QDBusMessage r = fd(c, u"Notify"_s, {app, replaces, u"mail-unread"_s, summary, u"body text"_s, actions, hints, expire});
        return r.type() == QDBusMessage::ReplyMessage ? r.arguments().first().toUInt() : 0;
    }
    static QJsonObject showJson(const Listener &l)
    {
        const QVariantList a = l.last(u"Show"_s);
        return a.isEmpty() ? QJsonObject() : QJsonDocument::fromJson(a.first().toString().toUtf8()).object();
    }
    struct Rig
    {
        QTemporaryDir dir;
        WriteAheadBuffer buf;
        Forwarder fwd;
        Service svc;
        static WriteAheadBuffer::Options bo(const QString &d) { WriteAheadBuffer::Options o; o.dir = d + u"/buf"_s; return o; }
        static Forwarder::Options fo(const QString &d) { Forwarder::Options f; f.runtimeDir = d + u"/none"_s; return f; }
        Rig() : buf(bo(dir.path())), fwd(&buf, fo(dir.path())), svc(&buf, &fwd, DropList()) { buf.open(nullptr); }
    };
    // The daemon, an app and a registered presenter, each with a listener.
    struct Three
    {
        QDBusConnection srv, app, pres;
        Listener appL, presL;
    };
    void three(Rig &r, Three &t)
    {
        QVERIFY(r.svc.start(t.srv, nullptr));
        t.appL.listen(t.app, kFdPath, kFdName, {u"ActionInvoked"_s, u"NotificationClosed"_s, u"NotificationReplied"_s});
        t.presL.listen(t.pres, kPPath, kPIface, {u"Show"_s, u"Hide"_s});
        const QDBusMessage reg = pr(t.pres, u"Register"_s);
        QCOMPARE(reg.type(), QDBusMessage::ReplyMessage);
    }

private Q_SLOTS:
    void initTestCase()
    {
        const QString sock = m_dir.path() + u"/bus.sock"_s;
        m_addr = u"unix:path="_s + sock;
        m_daemon.setProgram(u"dbus-daemon"_s);
        m_daemon.setArguments({u"--session"_s, u"--nofork"_s, u"--address="_s + m_addr});
        m_daemon.start();
        QVERIFY2(m_daemon.waitForStarted(5000), "dbus-daemon not found");
        QTRY_VERIFY_WITH_TIMEOUT(QFile::exists(sock), 5000);
    }
    void cleanup()
    {
        for (int i = 1; i <= m_conn; ++i)
            QDBusConnection::disconnectFromBus(u"p%1"_s.arg(i));
    }
    void cleanupTestCase()
    {
        m_daemon.terminate();
        m_daemon.waitForFinished(3000);
    }

    void presenter_json_carries_what_a_toast_needs()
    {
        Notification n = fromNotify(u"Mail"_s, 7, u"n1"_s, QString(), u"mail-unread"_s, u"Hi"_s, u"there"_s,
                                    {u"default"_s, u""_s, u"open"_s, u"Open"_s, u"inline-reply"_s, u"Reply"_s},
                                    {{u"urgency"_s, QVariant::fromValue(uchar(2))}, {u"desktop-entry"_s, u"org.example.Mail"_s},
                                     {u"resident"_s, true}, {u"x-kde-reply-placeholder-text"_s, u"Write back"_s}},
                                    0, 100);
        const QJsonObject j = presenterJson(n, {{u"resident"_s, true}, {u"x-kde-reply-placeholder-text"_s, u"Write back"_s}});
        QCOMPARE(j[u"id"_s].toInteger(), 7);
        QCOMPARE(j[u"app"_s].toString(), u"Mail"_s);
        QCOMPARE(j[u"app_key"_s].toString(), u"org.example.mail"_s);
        QCOMPARE(j[u"icon"_s].toString(), u"mail-unread"_s);
        QCOMPARE(j[u"urgency"_s].toString(), u"critical"_s);
        QCOMPARE(j[u"expire_ms"_s].toInt(), 0);
        QVERIFY(j[u"resident"_s].toBool());
        QVERIFY(j[u"inline_reply"_s].toBool());
        QCOMPARE(j[u"reply_placeholder"_s].toString(), u"Write back"_s);
        QVERIFY(j[u"has_default"_s].toBool());
        // buttons: neither "default" (the click on the toast) nor "inline-reply" (the reply field) is a button
        const QJsonArray a = j[u"actions"_s].toArray();
        QCOMPARE(a.size(), 1);
        QCOMPARE(a[0].toObject()[u"key"_s].toString(), u"open"_s);
        QCOMPARE(a[0].toObject()[u"label"_s].toString(), u"Open"_s);
    }

    void notify_with_actions_is_shown_and_the_action_goes_back_to_the_app()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint id = notify(t.app, u"Mail"_s, 0, u"New mail"_s, {u"open"_s, u"Open"_s, u"later"_s, u"Later"_s});
        QVERIFY(id > 0);
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        const QJsonObject j = showJson(t.presL);
        QCOMPARE(j[u"id"_s].toInteger(), qint64(id));
        QCOMPARE(j[u"summary"_s].toString(), u"New mail"_s);
        QCOMPARE(j[u"actions"_s].toArray().size(), 2);
        QCOMPARE(r.buf.count(), 1); // still kept for the history

        QCOMPARE(pr(t.pres, u"InvokeAction"_s, {id, u"open"_s}).type(), QDBusMessage::ReplyMessage);
        QTRY_COMPARE(t.appL.count(u"ActionInvoked"_s), 1);
        QCOMPARE(t.appL.last(u"ActionInvoked"_s), (QVariantList{id, u"open"_s}));
        QTRY_COMPARE(t.appL.count(u"NotificationClosed"_s), 1);
        QCOMPARE(t.appL.last(u"NotificationClosed"_s), (QVariantList{id, 2u})); // dismissed by the person
        QTRY_COMPARE(t.presL.count(u"Hide"_s), 1);
        QCOMPARE(r.svc.hub()->liveCount(), 0);
    }

    void a_resident_notification_stays_after_an_action()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint id = notify(t.app, u"Player"_s, 0, u"Song"_s, {u"next"_s, u"Next"_s}, {{u"resident"_s, true}});
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        pr(t.pres, u"InvokeAction"_s, {id, u"next"_s});
        QTRY_COMPARE(t.appL.count(u"ActionInvoked"_s), 1);
        QTest::qWait(100);
        QCOMPARE(t.appL.count(u"NotificationClosed"_s), 0);
        QCOMPARE(r.svc.hub()->liveCount(), 1);
    }

    void an_unknown_action_key_is_refused()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint id = notify(t.app, u"Mail"_s, 0, u"x"_s, {u"open"_s, u"Open"_s});
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        QCOMPARE(pr(t.pres, u"InvokeAction"_s, {id, u"rm -rf"_s}).type(), QDBusMessage::ErrorMessage);
        QTest::qWait(100);
        QCOMPARE(t.appL.count(u"ActionInvoked"_s), 0);
    }

    void inline_reply_reaches_the_app()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint id = notify(t.app, u"Chat"_s, 0, u"Ana: lunch?"_s, {u"inline-reply"_s, u"Reply"_s},
                               {{u"x-kde-reply-placeholder-text"_s, u"Reply to Ana"_s}});
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        QVERIFY(showJson(t.presL)[u"inline_reply"_s].toBool());
        QCOMPARE(pr(t.pres, u"Reply"_s, {id, u"yes, 1pm"_s}).type(), QDBusMessage::ReplyMessage);
        QTRY_COMPARE(t.appL.count(u"NotificationReplied"_s), 1);
        QCOMPARE(t.appL.last(u"NotificationReplied"_s), (QVariantList{id, u"yes, 1pm"_s}));
        QTRY_COMPARE(t.appL.count(u"NotificationClosed"_s), 1);
        // a notification that offered no reply cannot be replied to
        const uint plain = notify(t.app, u"Chat"_s, 0, u"no reply"_s);
        QTRY_COMPARE(t.presL.count(u"Show"_s), 2);
        QCOMPARE(pr(t.pres, u"Reply"_s, {plain, u"x"_s}).type(), QDBusMessage::ErrorMessage);
    }

    void expiry_and_dismissal_report_their_reason()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint a = notify(t.app, u"A"_s, 0, u"one"_s);
        const uint b = notify(t.app, u"A"_s, 0, u"two"_s);
        QTRY_COMPARE(t.presL.count(u"Show"_s), 2);
        pr(t.pres, u"Dismiss"_s, {a, 1u});
        pr(t.pres, u"Dismiss"_s, {b, 2u});
        QTRY_COMPARE(t.appL.count(u"NotificationClosed"_s), 2);
        QCOMPARE(t.appL.got[t.appL.names.indexOf(u"NotificationClosed"_s)], (QVariantList{a, 1u}));
        QCOMPARE(t.appL.last(u"NotificationClosed"_s), (QVariantList{b, 2u}));
        QCOMPARE(pr(t.pres, u"Dismiss"_s, {a, 9u}).type(), QDBusMessage::ErrorMessage); // only 1 or 2
    }

    void close_notification_hides_the_toast()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint id = notify(t.app, u"A"_s, 0, u"x"_s);
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        fd(t.app, u"CloseNotification"_s, {id});
        QTRY_COMPARE(t.presL.count(u"Hide"_s), 1);
        QCOMPARE(t.presL.last(u"Hide"_s), (QVariantList{id, 3u}));
        QCOMPARE(r.svc.hub()->liveCount(), 0);
    }

    void an_app_cannot_close_what_is_not_its_own()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        QDBusConnection other = connect();
        const uint id = notify(t.app, u"A"_s, 0, u"mine"_s);
        r.svc.hub()->showExternal(0x40000001u, {{u"id"_s, qint64(0x40000001u)}, {u"summary"_s, u"Decision needed"_s}});
        QTRY_COMPARE(t.presL.count(u"Show"_s), 2);
        fd(other, u"CloseNotification"_s, {id});
        fd(other, u"CloseNotification"_s, {0x40000001u});
        fd(t.app, u"CloseNotification"_s, {0x40000001u});
        QTest::qWait(200);
        QCOMPARE(t.presL.count(u"Hide"_s), 0);
        QCOMPARE(r.svc.hub()->liveCount(), 2);
        fd(t.app, u"CloseNotification"_s, {id}); // its own: closed
        QTRY_COMPARE(t.presL.count(u"Hide"_s), 1);
        QCOMPARE(t.presL.last(u"Hide"_s), (QVariantList{id, 3u}));
    }

    void a_controller_items_answers_go_to_the_feed_until_it_closes_it()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        PresenterHub *hub = r.svc.hub();
        QSignalSpy actions(hub, &PresenterHub::externalAction), replies(hub, &PresenterHub::externalReply);
        const uint id = 0x40000002u;
        const QJsonObject json{{u"id"_s, qint64(id)}, {u"summary"_s, u"Decision needed"_s}, {u"has_default"_s, true},
                               {u"inline_reply"_s, true},
                               {u"actions"_s, QJsonArray{QJsonObject{{u"key"_s, u"approve"_s}, {u"label"_s, u"Approve"_s}}}}};
        hub->showExternal(id, json);
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        QCOMPARE(pr(t.pres, u"InvokeAction"_s, {id, u"approve"_s}).type(), QDBusMessage::ReplyMessage);
        QCOMPARE(pr(t.pres, u"Reply"_s, {id, u"ok"_s}).type(), QDBusMessage::ReplyMessage);
        QCOMPARE(pr(t.pres, u"InvokeAction"_s, {id, u"nope"_s}).type(), QDBusMessage::ErrorMessage);
        QTRY_COMPARE(actions.size(), 1);
        QCOMPARE(actions.first(), (QVariantList{id, u"approve"_s}));
        QTRY_COMPARE(replies.size(), 1);
        QTest::qWait(200);
        QCOMPARE(t.presL.count(u"Hide"_s), 0);                     // waits for the controller's answer
        QCOMPARE(t.appL.count(u"ActionInvoked"_s), 0);              // no app hears it
        QCOMPARE(t.appL.count(u"NotificationClosed"_s), 0);
        hub->showExternal(id, json);                                // refused: shown again, same id
        QTRY_COMPARE(t.presL.count(u"Show"_s), 2);
        QCOMPARE(hub->liveCount(), 1);
        hub->closeExternal(id, 2);                                  // taken: closed
        QTRY_COMPARE(t.presL.count(u"Hide"_s), 1);
        QCOMPARE(t.presL.last(u"Hide"_s), (QVariantList{id, 2u}));
        QCOMPARE(t.appL.count(u"NotificationClosed"_s), 0);
    }

    void replace_updates_the_same_toast()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint id = notify(t.app, u"dl"_s, 0, u"10%"_s);
        QCOMPARE(notify(t.app, u"dl"_s, id, u"90%"_s), id);
        QTRY_COMPARE(t.presL.count(u"Show"_s), 2);
        const QJsonObject j = showJson(t.presL);
        QCOMPARE(j[u"id"_s].toInteger(), qint64(id));
        QCOMPARE(j[u"summary"_s].toString(), u"90%"_s);
        QCOMPARE(r.svc.hub()->liveCount(), 1);
    }

    void urgency_and_timeout_are_passed_on()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        notify(t.app, u"bat"_s, 0, u"Battery low"_s, {}, {{u"urgency"_s, QVariant::fromValue(uchar(2))}}, 0);
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        QCOMPARE(showJson(t.presL)[u"urgency"_s].toString(), u"critical"_s);
        QCOMPARE(showJson(t.presL)[u"expire_ms"_s].toInt(), 0);
        notify(t.app, u"x"_s, 0, u"quick"_s, {}, {{u"urgency"_s, QVariant::fromValue(uchar(0))}}, 3000);
        QTRY_COMPARE(t.presL.count(u"Show"_s), 2);
        QCOMPARE(showJson(t.presL)[u"urgency"_s].toString(), u"low"_s);
        QCOMPARE(showJson(t.presL)[u"expire_ms"_s].toInt(), 3000);
    }

    void a_transient_one_is_shown_but_not_kept()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint id = notify(t.app, u"vol"_s, 0, u"Volume 40%"_s, {}, {{u"transient"_s, true}});
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        QVERIFY(showJson(t.presL)[u"transient"_s].toBool());
        QCOMPARE(r.buf.count(), 0);
        // and its owner can still replace it
        QCOMPARE(notify(t.app, u"vol"_s, id, u"Volume 50%"_s, {}, {{u"transient"_s, true}}), id);
    }

    void only_the_presenter_may_answer()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        const uint id = notify(t.app, u"Mail"_s, 0, u"x"_s, {u"open"_s, u"Open"_s});
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);
        QDBusConnection other = connect();
        QCOMPARE(pr(other, u"InvokeAction"_s, {id, u"open"_s}).type(), QDBusMessage::ErrorMessage);
        QCOMPARE(pr(t.app, u"Dismiss"_s, {id, 2u}).type(), QDBusMessage::ErrorMessage);
        QTest::qWait(100);
        QCOMPARE(t.appL.count(u"ActionInvoked"_s), 0);
        QCOMPARE(t.appL.count(u"NotificationClosed"_s), 0);
    }

    void a_second_client_cannot_take_over_a_live_presenter()
    {
        Rig r;
        Three t{connect(), connect(), connect(), {}, {}};
        three(r, t);
        QDBusConnection other = connect();
        QCOMPARE(pr(other, u"Register"_s).type(), QDBusMessage::ErrorMessage);   // refused while the presenter is there
        const uint id = notify(t.app, u"Mail"_s, 0, u"x"_s, {u"open"_s, u"Open"_s});
        QTRY_COMPARE(t.presL.count(u"Show"_s), 1);                                 // still goes to the real presenter
        QCOMPARE(pr(other, u"InvokeAction"_s, {id, u"open"_s}).type(), QDBusMessage::ErrorMessage);
        QTest::qWait(100);
        QCOMPARE(t.appL.count(u"ActionInvoked"_s), 0);
        const QString gone = t.pres.name();
        t.pres = QDBusConnection(QString());                                      // drop our reference, then close it:
        QDBusConnection::disconnectFromBus(gone);                                  // the toast surface goes away
        QTRY_COMPARE(pr(other, u"Register"_s).type(), QDBusMessage::ReplyMessage);  // now a new one may register
    }

    void capabilities_follow_the_presenter()
    {
        Rig r;
        QDBusConnection srv = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        QDBusConnection app = connect();
        QCOMPARE(fd(app, u"GetCapabilities"_s).arguments().first().toStringList(), QStringList{u"body"_s});
        {
            QDBusConnection pres = connect();
            QCOMPARE(pr(pres, u"Register"_s).type(), QDBusMessage::ReplyMessage);
            const QStringList caps = fd(app, u"GetCapabilities"_s).arguments().first().toStringList();
            for (const QString &c : {u"body"_s, u"actions"_s, u"icon-static"_s, u"inline-reply"_s})
                QVERIFY2(caps.contains(c), qPrintable(c));
            QDBusConnection::disconnectFromBus(pres.name()); // the toast surface goes away
        }
        QTRY_COMPARE(fd(app, u"GetCapabilities"_s).arguments().first().toStringList(), QStringList{u"body"_s});
        QVERIFY(!r.svc.hub()->hasPresenter());
    }

    void a_restarted_presenter_gets_the_live_set_back()
    {
        Rig r;
        QDBusConnection srv = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        QDBusConnection app = connect();
        const uint a = notify(app, u"A"_s, 0, u"one"_s);   // raised while no toast surface runs
        notify(app, u"B"_s, 0, u"two"_s, {}, {{u"urgency"_s, QVariant::fromValue(uchar(2))}});
        QDBusConnection pres = connect();
        const QDBusMessage reg = pr(pres, u"Register"_s);
        QCOMPARE(reg.type(), QDBusMessage::ReplyMessage);
        const QJsonArray live = QJsonDocument::fromJson(reg.arguments().first().toString().toUtf8()).array();
        QCOMPARE(live.size(), 2);
        QCOMPARE(live[0].toObject()[u"id"_s].toInteger(), qint64(a)); // oldest first
        QCOMPARE(live[1].toObject()[u"urgency"_s].toString(), u"critical"_s);
    }

    void introspection_lists_the_reply_signal()
    {
        Rig r;
        QDBusConnection srv = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        QDBusConnection cli = connect();
        QDBusMessage m = QDBusMessage::createMethodCall(kFdName, kFdPath, u"org.freedesktop.DBus.Introspectable"_s, u"Introspect"_s);
        QVERIFY(cli.call(m, QDBus::BlockWithGui, 5000).arguments().first().toString().contains(u"\"NotificationReplied\""_s));
    }
};

QTEST_MAIN(TestPresenter)
#include "test_presenter.moc"
