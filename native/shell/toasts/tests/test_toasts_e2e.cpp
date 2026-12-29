// SPDX-License-Identifier: AGPL-3.0-or-later
// End to end on a PRIVATE bus (the test's own dbus-daemon, never a session bus): the real taos-notifyd service
// code, the real toast link and model, and an app that raises notifications the way libnotify does.
//   Notify with actions -> a toast with buttons -> the person presses one -> ActionInvoked reaches the app.
//   Do Not Disturb and a muted app: no toast, but the notification is in the history buffer.
#include <QDBusConnection>
#include <QDBusMessage>
#include <QProcess>
#include <QTemporaryDir>
#include <QtTest>

#include "notifydlink.h"
#include "service.h"
#include "toastmodel.h"
#include "toastsettings.h"

using namespace Taos::Notifyd;
using namespace Qt::StringLiterals;

static const QString kFdName = u"org.freedesktop.Notifications"_s;
static const QString kFdPath = u"/org/freedesktop/Notifications"_s;

class AppSide : public QObject
{
    Q_OBJECT
public:
    QList<QVariantList> actions, closed, replies;
public Q_SLOTS:
    void onAction(uint id, const QString &k) { actions << QVariantList{id, k}; }
    void onClosed(uint id, uint r) { closed << QVariantList{id, r}; }
    void onReplied(uint id, const QString &t) { replies << QVariantList{id, t}; }
};

class TestToastsE2E : public QObject
{
    Q_OBJECT
    QTemporaryDir m_dir;
    QProcess m_daemon;
    QString m_addr;
    int m_conn = 0;

    QDBusConnection connect()
    {
        Q_ASSERT(m_addr.startsWith(u"unix:path="_s + m_dir.path())); // only ever the socket this test made
        return QDBusConnection::connectToBus(m_addr, u"e%1"_s.arg(++m_conn));
    }
    static uint notify(QDBusConnection &c, const QString &app, const QString &summary, const QStringList &actions = {},
                       const QVariantMap &hints = {}, uint replaces = 0)
    {
        QDBusMessage m = QDBusMessage::createMethodCall(kFdName, kFdPath, kFdName, u"Notify"_s);
        m.setArguments({app, replaces, QString(), summary, u"body"_s, actions, hints, -1});
        const QDBusMessage r = c.call(m, QDBus::BlockWithGui, 5000);
        return r.type() == QDBusMessage::ReplyMessage ? r.arguments().first().toUInt() : 0;
    }
    static void listen(QDBusConnection &c, AppSide *a)
    {
        QVERIFY(c.connect(kFdName, kFdPath, kFdName, u"ActionInvoked"_s, a, SLOT(onAction(uint, QString))));
        QVERIFY(c.connect(kFdName, kFdPath, kFdName, u"NotificationClosed"_s, a, SLOT(onClosed(uint, uint))));
        QVERIFY(c.connect(kFdName, kFdPath, kFdName, u"NotificationReplied"_s, a, SLOT(onReplied(uint, QString))));
    }
    struct Rig
    {
        QTemporaryDir dir;
        WriteAheadBuffer buf;
        Forwarder fwd;
        Service svc;
        ToastSettings settings;
        ToastModel model;
        static WriteAheadBuffer::Options bo(const QString &d) { WriteAheadBuffer::Options o; o.dir = d + u"/buf"_s; return o; }
        static Forwarder::Options fo(const QString &d) { Forwarder::Options f; f.runtimeDir = d + u"/none"_s; return f; }
        Rig()
            : buf(bo(dir.path())), fwd(&buf, fo(dir.path())), svc(&buf, &fwd, DropList()),
              settings(dir.path() + u"/notifications.json"_s, false), model(&settings)
        {
            buf.open(nullptr);
        }
    };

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
            QDBusConnection::disconnectFromBus(u"e%1"_s.arg(i));
    }
    void cleanupTestCase()
    {
        m_daemon.terminate();
        m_daemon.waitForFinished(3000);
    }

    void notify_with_actions_becomes_a_toast_and_the_button_reaches_the_app()
    {
        Rig r;
        QDBusConnection srv = connect(), app = connect(), toasts = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        NotifydLink link(toasts, &r.model);
        link.start();
        QTRY_VERIFY(link.registered());
        AppSide a;
        listen(app, &a);
        const uint id = notify(app, u"Mail"_s, u"New mail"_s, {u"open"_s, u"Open"_s, u"archive"_s, u"Archive"_s});
        QTRY_COMPARE(r.model.rowCount(), 1);
        const QVariantList buttons = r.model.data(r.model.index(0), ToastModel::ActionsRole).toList();
        QCOMPARE(buttons.size(), 2);
        QCOMPARE(buttons[1].toMap()[u"label"_s].toString(), u"Archive"_s);
        const QString key = r.model.data(r.model.index(0), ToastModel::KeyRole).toString();
        r.model.invoke(key, u"archive"_s); // what the button does
        QTRY_COMPARE(a.actions.size(), 1);
        QCOMPARE(a.actions[0], (QVariantList{id, u"archive"_s}));
        QTRY_COMPARE(a.closed.size(), 1);
        QCOMPARE(a.closed[0], (QVariantList{id, 2u}));
        QTRY_COMPARE(r.model.rowCount(), 0);
    }

    void do_not_disturb_suppresses_but_the_history_keeps_it()
    {
        Rig r;
        QDBusConnection srv = connect(), app = connect(), toasts = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        NotifydLink link(toasts, &r.model);
        link.start();
        QTRY_VERIFY(link.registered());
        QVERIFY(r.settings.set(u"dnd"_s, true));
        QVERIFY(notify(app, u"Mail"_s, u"quiet please"_s) > 0);
        QTRY_COMPARE(r.model.suppressedCount(), 1);
        QCOMPARE(r.model.rowCount(), 0);
        QCOMPARE(r.buf.count(), 1); // on its way to the Notifications history
        QCOMPARE(r.buf.pending().first().record[u"summary"_s].toString(), u"quiet please"_s);
    }

    void a_muted_app_is_kept_but_not_shown()
    {
        Rig r;
        QDBusConnection srv = connect(), app = connect(), toasts = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        NotifydLink link(toasts, &r.model);
        link.start();
        QTRY_VERIFY(link.registered());
        QVERIFY(r.settings.setMuted(u"slack"_s, true));
        notify(app, u"Slack"_s, u"ping"_s);
        notify(app, u"Mail"_s, u"mail"_s);
        QTRY_COMPARE(r.model.rowCount(), 1);
        QCOMPARE(r.model.data(r.model.index(0), ToastModel::AppRole).toString(), u"Mail"_s);
        QCOMPARE(r.model.suppressedCount(), 1);
        QCOMPARE(r.buf.count(), 2);
    }

    void an_inline_reply_reaches_the_app()
    {
        Rig r;
        QDBusConnection srv = connect(), app = connect(), toasts = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        NotifydLink link(toasts, &r.model);
        link.start();
        QTRY_VERIFY(link.registered());
        AppSide a;
        listen(app, &a);
        const uint id = notify(app, u"Chat"_s, u"Ana: lunch?"_s, {u"inline-reply"_s, u"Reply"_s});
        QTRY_COMPARE(r.model.rowCount(), 1);
        QVERIFY(r.model.data(r.model.index(0), ToastModel::InlineReplyRole).toBool());
        r.model.reply(r.model.data(r.model.index(0), ToastModel::KeyRole).toString(), u"1pm"_s);
        QTRY_COMPARE(a.replies.size(), 1);
        QCOMPARE(a.replies[0], (QVariantList{id, u"1pm"_s}));
    }

    void an_expired_toast_closes_with_reason_one_and_an_app_close_removes_the_toast()
    {
        Rig r;
        qint64 now = 1000;
        r.model.setClock([&now] { return now; });
        QDBusConnection srv = connect(), app = connect(), toasts = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        NotifydLink link(toasts, &r.model);
        link.start();
        QTRY_VERIFY(link.registered());
        AppSide a;
        listen(app, &a);
        const uint first = notify(app, u"A"_s, u"goes by itself"_s);
        QTRY_COMPARE(r.model.rowCount(), 1);
        now += 60 * 1000;
        r.model.tick(now);
        QTRY_COMPARE(a.closed.size(), 1);
        QCOMPARE(a.closed[0], (QVariantList{first, 1u}));
        const uint second = notify(app, u"B"_s, u"closed by the app"_s);
        QTRY_COMPARE(r.model.rowCount(), 1);
        QDBusMessage m = QDBusMessage::createMethodCall(kFdName, kFdPath, kFdName, u"CloseNotification"_s);
        m.setArguments({second});
        app.call(m, QDBus::BlockWithGui, 5000);
        QTRY_COMPARE(r.model.rowCount(), 0);
    }

    void the_toast_surface_can_start_before_notifyd()
    {
        Rig r;
        QDBusConnection toasts = connect();
        NotifydLink link(toasts, &r.model);
        link.start(); // nobody owns the name yet
        QVERIFY(!link.registered());
        QDBusConnection srv = connect(), app = connect();
        QVERIFY(r.svc.start(srv, nullptr));
        QTRY_VERIFY(link.registered());
        notify(app, u"A"_s, u"late start"_s);
        QTRY_COMPARE(r.model.rowCount(), 1);
    }
};

QTEST_MAIN(TestToastsE2E)
#include "test_toasts_e2e.moc"
