// SPDX-License-Identifier: AGPL-3.0-or-later
// The pairing dialog end to end against a fake controller: the engine, the real QML in a real window, the
// pointer, the keyboard and the accessibility tree.
//
// TAOS_PAIR_SHOTS=<dir> keeps the pictures. TAOS_TEST_REQUIRE_ZBAR=1 fails instead of skipping when the
// independent decoder (zbarimg, package zbar-tools) is not there.
#include <QAccessible>
#include <QClipboard>
#include <QGuiApplication>
#include <QJsonArray>
#include <QLoggingCategory>
#include <QProcess>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QtTest>
#include <QtQml>

#include "dialoghost.h"
#include "fakepairserver.h"
#include "pairingcontroller.h"
#include "theme.h"
#include "thememanager.h"

using namespace Taos::Pairing;

namespace {
// Fake, shaped like the real text: 64 hex, then 43 base64url characters.
const QString kScan = QStringLiteral("Zk3v9-TESTONLY_scanSecretNotARealOne0123456");
const QString kQr = QStringLiteral("taos-pair:1:") + QString(64, QLatin1Char('a')) + QLatin1Char(':') + kScan;

QStringList g_log;
void capture(QtMsgType, const QMessageLogContext &, const QString &m) { g_log << m; }
} // namespace

class TestPairing : public QObject
{
    Q_OBJECT
    Theme m_theme;
    QQmlEngine *m_engine = nullptr;
    QTemporaryDir m_dir;

    struct Desk
    {
        FakePairServer server;
        QTemporaryDir runtime;
        std::unique_ptr<PairingController> c;
        std::unique_ptr<DialogHost> host;
        int idlePollMs = 60000;
        int closedMs = 60000;
        int keyboard = 0; ///< times the dialog was handed the keyboard
    };

    static QJsonObject request(const char *id, bool pin)
    {
        QJsonObject r = FakePairServer::make(id, kQr, "scanned");
        if (pin) {
            r.insert("pair_method", "pin");
            r["state"] = "waiting";
            r["qr_text"] = QJsonValue::Null;
            r.insert("pin", "305917");
        }
        return r;
    }
    void signIn(Desk &d, const QString &token = QStringLiteral("sess-1"))
    {
        QDir(d.runtime.path()).mkpath("taos");
        const QString path = d.runtime.path() + "/taos/session";
        QFile f(path);
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
        f.write(QJsonDocument(QJsonObject{{"v", 1}, {"base_url", d.server.url()}, {"user_agent", "test-ua"},
                                          {"session", token}, {"csrf", "csrf-1"}})
                    .toJson());
    }
    void start(Desk &d, bool unlock = true, bool signedIn = true)
    {
        QVERIFY(d.server.listen());
        if (signedIn)
            signIn(d);
        PairingController::Options o;
        o.runtimeDir = d.runtime.path();
        o.retryMinMs = 50;
        o.retryMaxMs = 200;
        o.idlePollMs = d.idlePollMs;
        o.pollMs = 60000; // the tests drive the dialog by events; the poll has its own test
        o.endedMs = 60000;
        o.closedMs = d.closedMs;
        d.c = std::make_unique<PairingController>(o);
        d.host = std::make_unique<DialogHost>(d.c.get(), m_engine, nullptr,
                                              [&d](QQuickView *) { ++d.keyboard; });
        if (unlock)
            d.c->setLocked(false);
        d.c->start();
    }
    static QQuickItem *item(Desk &d, const char *name)
    {
        QQuickView *v = d.host->view();
        return v && v->rootObject() ? v->rootObject()->findChild<QQuickItem *>(QLatin1String(name)) : nullptr;
    }
    static void activate(Desk &d)
    {
        d.host->view()->requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(d.host->view()));
    }
    static void click(Desk &d, const char *name)
    {
        QQuickItem *i = item(d, name);
        QVERIFY2(i, name);
        QTest::mouseClick(d.host->view(), Qt::LeftButton, {},
                          i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint());
    }
    static QAccessibleInterface *a11y(Desk &d, const char *name)
    {
        QQuickItem *i = item(d, name);
        return i ? QAccessible::queryAccessibleInterface(i) : nullptr;
    }
    static void collect(QAccessibleInterface *i, QStringList *out)
    {
        if (!i)
            return;
        for (const auto t : {QAccessible::Name, QAccessible::Description, QAccessible::Value})
            *out << i->text(t);
        for (int n = 0; n < i->childCount(); ++n)
            collect(i->child(n), out);
    }
    static void press(Desk &d, const char *name)
    {
        QAccessibleInterface *i = a11y(d, name);
        QVERIFY(i && i->actionInterface());
        i->actionInterface()->doAction(QAccessibleActionInterface::pressAction());
    }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("XDG_CONFIG_HOME", m_dir.path().toUtf8());
        qputenv("XDG_DATA_HOME", m_dir.path().toUtf8());
        qputenv("XDG_CACHE_HOME", m_dir.path().toUtf8());
        QAccessible::setActive(true);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &m_theme);
        registerQmlTypes();
        m_engine = new QQmlEngine(this);
        useTheme("dark");
    }
    void useTheme(const QString &variant)
    {
        ThemeManager::Options o;
        o.pinnedVariant = variant;
        o.reduceMotion = true;
        ThemeManager themes(&m_theme, o);
        QString err;
        QVERIFY2(themes.start(&err), qPrintable(err));
        QCOMPARE(m_theme.variant(), variant);
    }

    void aRequestAlreadyOpenShowsAtStart()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QVERIFY(d.host->view());
        QCOMPARE(d.c->deviceName(), "Kitchen Slate");
        QCOMPARE(d.c->address(), "fd00::17");
        QVERIFY(d.c->hasQr());
        QCOMPARE(item(d, "pairName")->property("text").toString(), "Kitchen Slate");
    }
    void theEventOpensIt()
    {
        Desk d;
        start(d);
        QTRY_COMPARE(d.server.activeCalls, 1);
        QCOMPARE(d.c->view(), PairingController::Hidden);
        QVERIFY(!d.host->view());
        d.server.current = FakePairServer::make("r1", kQr);
        d.server.event("new", "r1", "notification.added"); // somebody else's event
        QTest::qWait(200);
        QCOMPARE(d.server.activeCalls, 1);
        d.server.event("new", "r1");
        QTRY_COMPARE(d.c->view(), PairingController::Open);
    }
    void signingInAfterTheBarStartedIsPickedUp()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d, true, false);
        QTest::qWait(200);
        QCOMPARE(d.server.streamCalls, 0);
        signIn(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
    }
    void onlyASmallDeviceOpensADialog()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        d.server.current["platform"] = "ios";
        start(d);
        QTRY_COMPARE(d.server.activeCalls, 1);
        QTest::qWait(150);
        QCOMPARE(d.c->view(), PairingController::Hidden);
    }
    void theKeyboardIsTakenOnlyWhenThePersonAsks()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QVERIFY(QTest::qWaitForWindowExposed(d.host->view()));
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        d.server.event("scanned", "r1");
        QTRY_VERIFY(d.c->scanned());
        QCOMPARE(d.keyboard, 0); // appearing and changing ask for nothing
        click(d, "pairTitle");
        QCOMPARE(d.keyboard, 1);
        click(d, "pairTitle");
        QCOMPARE(d.keyboard, 1);
    }
    void aPinRequestShowsThePinInPlaceOfTheCode()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        d.server.current.insert("qr_text", QJsonValue::Null);
        d.server.current.insert("pin", "305917");
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QVERIFY(!d.c->hasQr());
        QCOMPARE(d.c->pin(), "305 917");
        QTRY_VERIFY(item(d, "pairPin")->isVisible());
        QVERIFY(!item(d, "pairQr")->isVisible());
        QCOMPARE(a11y(d, "pairPin")->text(QAccessible::Name), "PIN 3 0 5 9 1 7");
        QCOMPARE(item(d, "pairInstruction")->property("text").toString(), "Type this PIN on Kitchen Slate");
        QVERIFY(!item(d, "pairApprove")->isEnabled());
        const QString shots = qEnvironmentVariable("TAOS_PAIR_SHOTS");
        QTest::qWait(150);
        if (!shots.isEmpty())
            d.host->view()->grabWindow().save(shots + "/pin-waiting.png");
        d.server.current.insert("state", "scanned");
        d.server.event("scanned", "r1");
        QTRY_VERIFY(d.c->scanned());
        QVERIFY(d.c->pin().isEmpty());
        QCOMPARE(item(d, "pairNoCode")->property("text").toString(), "PIN entered. Allow Kitchen Slate?");
        QVERIFY(item(d, "pairApprove")->isEnabled());
        QTest::qWait(150);
        if (!shots.isEmpty())
            d.host->view()->grabWindow().save(shots + "/pin-entered.png");
        d.c->approve();
        QTRY_COMPARE(d.server.decisions.size(), 1);
        QCOMPARE(d.server.decisions.first().value("approve").toBool(), true);
    }
    void onlySixDigitsAreShownAsAPinAndALockedRequestShowsWhy()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        d.server.current.insert("qr_text", QJsonValue::Null);
        d.server.current.insert("pin", "<b>1234");
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QVERIFY(d.c->pin().isEmpty());
        d.server.current.insert("pin", "305917");
        d.server.event("new", "r1");
        QTRY_COMPARE(d.c->pin(), "305 917");
        d.server.current.insert("pin", QJsonValue::Null);
        d.server.current.insert("qr_unavailable_reason", "Too many wrong codes were tried.");
        d.server.event("new", "r1"); // a lock sends none: the poll (tested on its own) brings it
        QTRY_VERIFY(d.c->pin().isEmpty());
        QCOMPARE(d.c->unavailableReason(), "Too many wrong codes were tried.");
    }
    void oneApproveIsEnoughWhenTheStoredTokenIsStale()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        d.server.boundCsrf = "bound-token";
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.c->approve();
        QTRY_COMPARE(d.c->view(), PairingController::Ended);
        QCOMPARE(d.server.decisions.size(), 2);
        QCOMPARE(d.server.decisions.last().value("csrf").toString(), "bound-token");
    }
    void signedOutTheRequestGoesFromTheScreen_data()
    {
        QTest::addColumn<bool>("fileGone");
        QTest::newRow("session file removed") << true;
        QTest::newRow("session refused") << false;
    }
    void signedOutTheRequestGoesFromTheScreen()
    {
        QFETCH(bool, fileGone);
        Desk d;
        d.idlePollMs = 200;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        if (fileGone)
            QVERIFY(QFile::remove(d.runtime.path() + "/taos/session"));
        else
            d.server.activeStatus = 401;
        d.server.event("x", "r1");
        QTRY_COMPARE(d.c->view(), PairingController::Hidden);
        QTRY_VERIFY(!d.host->view());
        QVERIFY(!d.c->hasQr() && d.c->deviceName().isEmpty());
        d.server.activeStatus = 200;
        signIn(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open); // and the idle poll is running again
    }
    void escClosesAlsoWhenTheControllerCannotBeTold()
    {
        Desk d;
        d.closedMs = 1500;
        d.idlePollMs = 200;
        d.server.current = FakePairServer::make("r1", kQr);
        d.server.dropDecision = true;
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QVERIFY(QTest::qWaitForWindowExposed(d.host->view()));
        activate(d);
        QTest::keyClick(d.host->view(), Qt::Key_Escape);
        QCOMPARE(d.c->view(), PairingController::Hidden);
        QTRY_VERIFY(!d.host->view());
        QTest::qWait(600);
        QCOMPARE(d.c->view(), PairingController::Hidden); // the controller still lists it
        QTRY_COMPARE_WITH_TIMEOUT(d.c->view(), PairingController::Open, 4000);
    }
    void aNewRequestInTheSameWindowPutsTheFocusOnDeny_data()
    {
        QTest::addColumn<QString>("from");
        QTest::addColumn<QString>("next");
        QTest::newRow("approve, next unscanned") << "pairApprove" << "waiting";
        QTest::newRow("switch, next scanned") << "pairTasks" << "scanned";
    }
    void aNewRequestInTheSameWindowPutsTheFocusOnDeny()
    {
        QFETCH(QString, from);
        QFETCH(QString, next);
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        activate(d);
        const QByteArray name = from.toLatin1();
        QTRY_VERIFY(item(d, name.constData())->isVisible());
        item(d, name.constData())->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(item(d, name.constData())->hasActiveFocus());
        d.server.current = FakePairServer::make("r2", kQr, next);
        d.server.event("new", "r2");
        QTRY_COMPARE(d.c->requestId(), "r2");
        QTRY_VERIFY(item(d, "pairDeny")->hasActiveFocus());
        d.server.current["state"] = "scanned";
        d.server.event("scanned", "r2");
        QTRY_VERIFY(d.c->scanned());
        QTest::qWait(100);
        QVERIFY(item(d, "pairDeny")->hasActiveFocus()); // it stays there
    }
    void approveIsInactiveUntilTheScan()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        activate(d);
        QVERIFY(!item(d, "pairApprove")->isEnabled());
        QVERIFY(a11y(d, "pairApprove")->state().disabled);
        click(d, "pairApprove");
        d.c->approve();
        QTest::qWait(150);
        QVERIFY(d.server.decisions.isEmpty());

        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        d.server.event("scanned", "r1");
        QTRY_VERIFY(d.c->scanned());
        QVERIFY(!d.c->hasQr());
        QCOMPARE(item(d, "pairNoCode")->property("text").toString(), "Scanned");
        QTRY_VERIFY(item(d, "pairApprove")->isEnabled());
        click(d, "pairApprove");
        QTRY_COMPARE(d.server.decisions.size(), 1);
        QCOMPARE(d.server.decisions.first().value("id").toString(), "r1");
        QCOMPARE(d.server.decisions.first().value("approve").toBool(), true);
        QCOMPARE(d.server.decisions.first().value("csrf").toString(), "csrf-1");
        QCOMPARE(d.server.decisions.first().value("cookie").toString(), "taos_session=sess-1; csrf_token=csrf-1");
        QTRY_COMPARE(d.c->view(), PairingController::Ended);
        QCOMPARE(d.c->endedTitle(), "Device approved");
    }
    void theAccessibilityTreeCanReadApproveButNotPressIt()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        activate(d);
        QAccessibleInterface *approve = a11y(d, "pairApprove");
        QVERIFY(approve);
        QCOMPARE(approve->role(), QAccessible::Button);
        QCOMPARE(approve->text(QAccessible::Name), "Approve");
        QVERIFY(!approve->state().disabled);
        press(d, "pairApprove");
        QTest::qWait(200);
        QVERIFY(d.server.decisions.isEmpty());
        // A person's keys do.
        item(d, "pairApprove")->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(d.host->view(), Qt::Key_Space);
        QTRY_COMPARE(d.server.decisions.size(), 1);
        QCOMPARE(d.server.decisions.first().value("approve").toBool(), true);
    }
    void theRightsAreOffUntilThePersonSwitchesThemOn_data()
    {
        QTest::addColumn<bool>("sessions");
        QTest::addColumn<bool>("tasks");
        QTest::addColumn<QStringList>("sent");
        QTest::newRow("none") << false << false << QStringList();
        QTest::newRow("sessions") << true << false << QStringList{"sessions:read"};
        QTest::newRow("tasks") << false << true << QStringList{"tasks:read"};
        QTest::newRow("both") << true << true << QStringList{"sessions:read", "tasks:read"};
    }
    void theRightsAreOffUntilThePersonSwitchesThemOn()
    {
        QFETCH(bool, sessions);
        QFETCH(bool, tasks);
        QFETCH(QStringList, sent);
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QVERIFY(!item(d, "pairRights")->isVisible()); // only after the scan
        d.c->setShareSessions(true);
        QVERIFY(!d.c->shareSessions());
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        d.server.event("scanned", "r1");
        QTRY_VERIFY(item(d, "pairRights")->isVisible());
        activate(d);
        QVERIFY(!d.c->shareSessions() && !d.c->shareTasks());
        QCOMPARE(a11y(d, "pairSessions")->text(QAccessible::Name), "See your coding sessions");
        QCOMPARE(a11y(d, "pairTasks")->text(QAccessible::Name), "See your tasks");
        QTRY_VERIFY(item(d, "pairDeny")->hasActiveFocus());
        if (sessions) { // by pointer
            QTest::qWait(100);
            click(d, "pairSessions");
        }
        if (tasks) { // by keyboard
            item(d, "pairTasks")->forceActiveFocus(Qt::TabFocusReason);
            QTest::keyClick(d.host->view(), Qt::Key_Space);
        }
        QCOMPARE(d.c->shareSessions(), sessions);
        QCOMPARE(d.c->shareTasks(), tasks);
        QCOMPARE(bool(a11y(d, "pairSessions")->state().checked), sessions);
        click(d, "pairApprove");
        QTRY_COMPARE(d.server.decisions.size(), 1);
        const QJsonObject body = d.server.decisions.first().value("body").toObject();
        QCOMPARE(body.value("approve").toBool(), true);
        QCOMPARE(body.contains("device_rights"), !sent.isEmpty());
        QStringList got;
        for (const auto &v : body.value("device_rights").toArray())
            got << v.toString();
        QCOMPARE(got, sent);
    }
    void theRightsCannotBeSwitchedThroughTheAccessibilityTreeAndTabGoesInOrder()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        activate(d);
        QTRY_VERIFY(item(d, "pairDeny")->hasActiveFocus());
        for (const char *name : {"pairSessions", "pairTasks"}) {
            QAccessibleActionInterface *a = a11y(d, name)->actionInterface();
            QVERIFY(a);
            a->doAction(QAccessibleActionInterface::pressAction());
            a->doAction(QAccessibleActionInterface::toggleAction());
        }
        QVERIFY(!d.c->shareSessions() && !d.c->shareTasks());
        item(d, "pairSessions")->forceActiveFocus(Qt::TabFocusReason);
        for (const char *next : {"pairTasks", "pairDeny", "pairApprove"}) {
            QTest::keyClick(d.host->view(), Qt::Key_Tab);
            QVERIFY2(item(d, next)->hasActiveFocus(), next);
        }
    }
    void aRefusedRightIsAnErrorAndIsNotDroppedSilently()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        d.server.decisionStatus = 422;
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.c->setShareTasks(true);
        d.c->approve();
        QTRY_VERIFY(d.c->message().contains("422"));
        QTest::qWait(200);
        QCOMPARE(d.server.decisions.size(), 1);
        QCOMPARE(d.c->view(), PairingController::Open);
        QVERIFY(d.c->shareTasks());
        // A new request starts with everything off again.
        d.server.current = {};
        d.server.event("ended", "r1");
        QTRY_COMPARE(d.c->view(), PairingController::Hidden);
        QVERIFY(!d.c->shareTasks());
    }
    void denyByPointerKeyAndAssistiveTech_data()
    {
        QTest::addColumn<QString>("how");
        for (const char *h : {"click", "escape", "return", "assistive"})
            QTest::newRow(h) << h;
    }
    void denyByPointerKeyAndAssistiveTech()
    {
        QFETCH(QString, how);
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        activate(d);
        QTRY_VERIFY(item(d, "pairDeny")->hasActiveFocus()); // the safe answer has the focus
        if (how == "click")
            click(d, "pairDeny");
        else if (how == "escape")
            QTest::keyClick(d.host->view(), Qt::Key_Escape);
        else if (how == "return")
            QTest::keyClick(d.host->view(), Qt::Key_Return);
        else
            press(d, "pairDeny");
        QTRY_COMPARE(d.server.decisions.size(), 1);
        QCOMPARE(d.server.decisions.first().value("approve").toBool(), false);
        // Esc closes (a minute of silence); Deny is a refusal.
        QCOMPARE(d.server.decisions.first().value("body").toObject().value("closed").toBool(), how == "escape");
        QTRY_COMPARE(d.c->view(), PairingController::Hidden);
        QTRY_VERIFY(!d.host->view());
        QVERIFY(!d.c->hasQr());
    }
    void aRefusedApprovalSaysSoAndStaysUsable()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        d.server.decisionStatus = 409;
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.c->approve();
        QTRY_VERIFY(d.c->message().contains("refused"));
        QCOMPARE(d.c->view(), PairingController::Open);
        QTRY_VERIFY(!d.c->busy());
        d.server.decisionStatus = 200;
        activate(d);
        click(d, "pairApprove");
        QTRY_COMPARE(d.c->view(), PairingController::Ended);
    }
    void aLostConnectionSaysSoStaysUsableAndSendsNothing()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QTRY_COMPARE(d.server.streamCalls, 1);
        d.server.stop();
        QTRY_VERIFY(d.c->message().contains("Cannot reach"));
        QCOMPARE(d.c->view(), PairingController::Open);
        QVERIFY(d.server.decisions.isEmpty());
        d.c->deny();
        QTRY_VERIFY(d.c->message().contains("Could not reach"));
        QCOMPARE(d.c->view(), PairingController::Open);
        // Back again: it asks anew, by itself.
        const int asked = d.server.activeCalls;
        QVERIFY(d.server.listen());
        QTRY_VERIFY(d.server.activeCalls > asked);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QTRY_VERIFY(!d.c->message().contains("Cannot reach"));
    }
    void anAnswerLostOnTheWayKeepsTheDialog()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        d.server.dropDecision = true;
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.c->deny();
        QTRY_VERIFY(d.c->message().contains("Could not reach"));
        QCOMPARE(d.c->view(), PairingController::Open);
    }
    void afterAReconnectItAsksAgain()
    {
        Desk d;
        start(d);
        QTRY_COMPARE(d.server.streamCalls, 1);
        QTRY_COMPARE(d.server.activeCalls, 1);
        d.server.current = FakePairServer::make("r1", kQr); // arrived while the stream was down
        d.server.streams.first()->abort();
        QTRY_COMPARE(d.server.streamCalls, 2);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
    }
    void anExpiredRequestSaysSo_data()
    {
        QTest::addColumn<bool>("unreachable");
        QTest::newRow("controller says none") << false;
        QTest::newRow("controller unreachable") << true;
    }
    void anExpiredRequestSaysSo()
    {
        QFETCH(bool, unreachable);
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "waiting", 1);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        if (unreachable)
            d.server.stop();
        else
            d.server.current = {};
        QTRY_COMPARE_WITH_TIMEOUT(d.c->view(), PairingController::Ended, 5000);
        QCOMPARE(d.c->endedTitle(), "Request expired");
        QVERIFY(!d.c->hasQr());
        QVERIFY(d.server.decisions.isEmpty());
    }
    void answeredElsewhereItGoesQuietly_data()
    {
        QTest::addColumn<QString>("way");
        QTest::addColumn<bool>("pin");
        for (const char *way : {"approve", "deny", "close"}) {
            QTest::newRow(way) << QString::fromLatin1(way) << false;
            QTest::newRow(QByteArray(way).append("-pin").constData()) << QString::fromLatin1(way) << true;
        }
    }
    void answeredElsewhereItGoesQuietly()
    {
        QFETCH(QString, way);
        QFETCH(bool, pin);
        Desk d;
        d.idlePollMs = 200;
        d.server.current = request("r1", pin);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.c->setShareTasks(true); // half set
        d.server.current = {};
        d.server.event(way == "approve" ? "approved" : "ended", "r1");
        QTRY_COMPARE(d.c->view(), PairingController::Hidden);
        QTRY_VERIFY(!d.host->view());
        QVERIFY(d.c->message().isEmpty() && d.c->endedTitle().isEmpty() && !d.c->shareTasks());
        QVERIFY(d.c->pin().isEmpty());
        QVERIFY(d.server.decisions.isEmpty());
        // the next one starts clean, and the poll finds it also when its event is lost
        d.server.current = FakePairServer::make("r2", kQr);
        QTRY_COMPARE(d.c->requestId(), "r2");
        QVERIFY(!d.c->scanned() && !d.c->shareTasks() && d.c->message().isEmpty());
    }
    void anAnswerThatComesTooLateClosesQuietly_data()
    {
        QTest::addColumn<int>("status");
        QTest::addColumn<bool>("approve");
        QTest::newRow("409-approve") << 409 << true;
        QTest::newRow("404-approve") << 404 << true;
        QTest::newRow("409-deny") << 409 << false;
        QTest::newRow("409-approve-pin") << 409 << true;
    }
    void anAnswerThatComesTooLateClosesQuietly()
    {
        QFETCH(int, status);
        QFETCH(bool, approve);
        Desk d;
        d.idlePollMs = 200;
        d.server.current = request("r1", QByteArray(QTest::currentDataTag()).endsWith("-pin"));
        d.server.current["state"] = "scanned"; // Approve needs the scan, or the PIN typed on the device
        d.server.decisionStatus = status;
        d.server.goneOnDecision = true;
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        approve ? d.c->approve() : d.c->deny();
        QTRY_COMPARE(d.c->view(), PairingController::Hidden);
        QVERIFY(d.c->message().isEmpty() && d.c->endedTitle().isEmpty() && d.c->pin().isEmpty());
        QCOMPARE(d.server.decisions.size(), 1);
        d.server.current = FakePairServer::make("r2", kQr);
        QTRY_COMPARE(d.c->requestId(), "r2");
    }
    void theStreamAndTheAnswerLostItAsksActiveAgain()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        d.server.dropDecision = true;
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QTRY_VERIFY(!d.server.streams.isEmpty());
        d.c->approve();
        QTRY_VERIFY(!d.c->message().isEmpty()); // it says so and stays usable
        QCOMPARE(d.c->view(), PairingController::Open);
        d.server.current = {}; // answered elsewhere while we could not hear it
        const int streams = d.server.streamCalls;
        for (const auto &socket : std::as_const(d.server.streams))
            if (socket)
                socket->abort();
        QTRY_VERIFY_WITH_TIMEOUT(d.server.streamCalls > streams, 8000);
        QTRY_COMPARE_WITH_TIMEOUT(d.c->view(), PairingController::Hidden, 8000);
    }
    void runningOutSendsNoEventAndIsNoticed()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        d.server.current["expires_at"] = QDateTime::currentDateTimeUtc().addSecs(1).toString(Qt::ISODateWithMs);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.server.current = {};
        QTRY_COMPARE_WITH_TIMEOUT(d.c->view(), PairingController::Ended, 6000);
        QCOMPARE(d.c->endedTitle(), "Request expired");
    }
    void aStuckOrUnknownStateNeverLooksLikeWaiting_data()
    {
        QTest::addColumn<QString>("state");
        QTest::addColumn<QString>("title");
        QTest::newRow("locked") << "locked" << "Too many wrong tries";
        QTest::newRow("unknown") << "later-thing" << "Cannot be answered here";
        QTest::newRow("empty") << "" << "Cannot be answered here";
    }
    void aStuckOrUnknownStateNeverLooksLikeWaiting()
    {
        QFETCH(QString, state);
        QFETCH(QString, title);
        Desk d;
        d.idlePollMs = 200;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.server.current["state"] = state; // a code still in the answer is not drawn
        d.server.event("x", "r1");
        QTRY_COMPARE(d.c->view(), PairingController::Ended);
        QCOMPARE(d.c->endedTitle(), title);
        QCOMPARE(d.c->endedText(), "Start again on the device.");
        QVERIFY(!d.c->hasQr());
        d.c->approve();
        QVERIFY(d.server.decisions.isEmpty());
        QTRY_VERIFY(item(d, "pairDone")->isVisible());
        QVERIFY(!item(d, "pairApprove")->isVisible());
        activate(d);
        QTest::qWait(100);
        click(d, "pairDone");
        QTRY_COMPARE(d.c->view(), PairingController::Hidden);
        const int asked = d.server.activeCalls;
        d.server.event("x", "r1");
        QTRY_VERIFY(d.server.activeCalls > asked);
        QTest::qWait(100);
        QCOMPARE(d.c->view(), PairingController::Hidden); // closed stays closed
        d.server.current = FakePairServer::make("r2", kQr); // no event: the poll finds it
        QTRY_COMPARE(d.c->requestId(), "r2");
    }
    void aNewerRequestReplacesTheOneShownWithApproveLockedAgain()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.c->setShareTasks(true);
        d.server.current = FakePairServer::make("r2", kQr);
        d.server.current["display_name"] = "Second";
        d.server.event("ended", "r1");
        QTRY_COMPARE(d.c->requestId(), "r2");
        QCOMPARE(d.c->view(), PairingController::Open);
        QCOMPARE(d.c->deviceName(), "Second");
        QVERIFY(!d.c->scanned());
        QVERIFY(!d.c->shareTasks());
        QCOMPARE(d.c->message(), "This is a new request. The earlier one has ended.");
        d.c->approve();
        QTest::qWait(200);
        QVERIFY(d.server.decisions.isEmpty());
    }
    void theSameDeviceAskingAgainSwapsTheCodeWithoutAWord()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.server.current = FakePairServer::make("r2", kQr); // same name, same address
        d.server.event("ended", "r1");
        QTRY_COMPARE(d.c->requestId(), "r2");
        QCOMPARE(d.c->view(), PairingController::Open);
        QVERIFY(d.c->hasQr());
        QCOMPARE(d.c->message(), QString());
    }
    void aPressAimedAtThePreviousRequestIsIgnored_data()
    {
        QTest::addColumn<QByteArray>("button");
        QTest::addColumn<bool>("sameDevice");
        for (const bool same : {false, true})
            for (const char *b : {"pairDeny", "pairApprove"})
                QTest::addRow("%s-%s", b, same ? "same-device" : "other-device") << QByteArray(b) << same;
    }
    void aPressAimedAtThePreviousRequestIsIgnored()
    {
        QFETCH(QByteArray, button);
        QFETCH(bool, sameDevice);
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        activate(d);
        d.server.current = FakePairServer::make("r2", kQr, "scanned");
        if (!sameDevice)
            d.server.current["display_name"] = "Second";
        d.server.event("ended", "r1");
        QTRY_COMPARE(d.c->requestId(), "r2");
        QTest::qWait(50); // the window has its new layout
        click(d, button.constData()); // the press the person was about to make on the previous one
        QTest::qWait(300);
        QVERIFY(d.server.decisions.isEmpty());
        QCOMPARE(d.c->view(), PairingController::Open);
        QTest::qWait(900);
        click(d, button.constData()); // and after that moment it answers as ever
        QTRY_COMPARE(d.server.decisions.size(), 1);
        QCOMPARE(d.server.decisions.first().value("id").toString(), "r2");
    }
    void whileHiddenItAsksAgainBecauseTheEndOfASilenceSendsNoEvent()
    {
        Desk d;
        d.idlePollMs = 150;
        start(d);
        QTRY_VERIFY(d.server.activeCalls > 0);
        d.server.current = FakePairServer::make("r1", kQr);
        QTRY_COMPARE_WITH_TIMEOUT(d.c->view(), PairingController::Open, 3000);
    }
    void aSecondRequestDoesNotReplaceTheFirst()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        const int asked = d.server.activeCalls;
        d.server.event("new", "r2"); // the controller keeps answering with the first
        QTRY_VERIFY(d.server.activeCalls > asked);
        QTest::qWait(100);
        QCOMPARE(d.c->requestId(), "r1");
        QCOMPARE(d.c->view(), PairingController::Open);
    }
    void nothingShowsWhileTheDesktopIsLocked()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        start(d, false);
        QTRY_COMPARE(d.server.streamCalls, 1);
        d.server.event("new", "r1");
        QTest::qWait(200);
        QCOMPARE(d.server.activeCalls, 0); // the code is not even fetched
        QCOMPARE(d.c->view(), PairingController::Hidden);
        d.c->setLocked(false);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.c->setLocked(true);
        QCOMPARE(d.c->view(), PairingController::Hidden);
        QVERIFY(!d.c->hasQr());
        QVERIFY(d.c->requestId().isEmpty());
        QTRY_VERIFY(!d.host->view());
        QTest::qWait(150);
        QVERIFY(d.server.decisions.isEmpty()); // locking is not an answer
        d.c->setLocked(false);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
    }
    void anUnavailableCodeShowsTheReason()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", QString());
        d.server.current["qr_unavailable_reason"] = "Open taOS on this computer's own screen to see the QR code.";
        start(d);
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        QVERIFY(!d.c->hasQr());
        QCOMPARE(item(d, "pairNoCode")->property("text").toString(),
                 "Open taOS on this computer's own screen to see the QR code.");
        QVERIFY(!item(d, "pairApprove")->isEnabled());
    }
    void thePollFindsAScanWhoseEventWasMissed()
    {
        Desk d;
        d.server.current = FakePairServer::make("r1", kQr);
        QVERIFY(d.server.listen());
        signIn(d);
        PairingController::Options o;
        o.runtimeDir = d.runtime.path();
        o.pollMs = 100;
        d.c = std::make_unique<PairingController>(o);
        d.host = std::make_unique<DialogHost>(d.c.get(), m_engine, nullptr);
        d.c->setLocked(false);
        d.c->start();
        QTRY_COMPARE(d.c->view(), PairingController::Open);
        d.server.current = FakePairServer::make("r1", kQr, "scanned");
        QTRY_VERIFY(d.c->scanned());
    }
    void theCodeTextGoesNowhere()
    {
        g_log.clear();
        QLoggingCategory::setFilterRules(QStringLiteral("*=true"));
        const QtMessageHandler old = qInstallMessageHandler(capture);
        QStringList seen;
        {
            Desk d;
            d.server.current = FakePairServer::make("r1", kQr);
            start(d);
            QTRY_COMPARE(d.c->view(), PairingController::Open);
            QVERIFY(QTest::qWaitForWindowExposed(d.host->view()));
            d.host->view()->grabWindow();
            collect(QAccessible::queryAccessibleInterface(d.host->view()), &seen);
            QList<QObject *> all{d.c.get()};
            all << d.host->view()->rootObject() << d.host->view()->rootObject()->findChildren<QObject *>();
            for (QObject *o : std::as_const(all))
                for (int i = 0; i < o->metaObject()->propertyCount(); ++i)
                    seen << o->metaObject()->property(i).read(o).toString();
            seen << QGuiApplication::clipboard()->text();
            d.c->deny();
            QTRY_COMPARE(d.c->view(), PairingController::Hidden);
        }
        {
            // the same for a PIN, approved this time, so that the session's own values pass by as well
            Desk d;
            d.server.current = FakePairServer::make("r2", kQr, "waiting");
            d.server.current["qr_text"] = QJsonValue::Null;
            d.server.current.insert("pin", "305917");
            start(d);
            QTRY_COMPARE(d.c->view(), PairingController::Open);
            QVERIFY(QTest::qWaitForWindowExposed(d.host->view()));
            d.host->view()->grabWindow();
            d.server.current["state"] = "scanned";
            d.server.event("scanned", "r2");
            QTRY_VERIFY(d.c->scanned());
            d.c->approve();
            QTRY_COMPARE(d.c->view(), PairingController::Ended);
        }
        qInstallMessageHandler(old);
        QLoggingCategory::setFilterRules(QString());
        QVERIFY(seen.join('\n').contains("Kitchen Slate")); // the sweep did see the dialog
        QVERIFY(!seen.join('\n').contains(kScan));
        QVERIFY(!g_log.join('\n').contains(kScan));
        for (const char *secret : {"305917", "305 917", "3 0 5 9 1 7", "sess-1", "csrf-1"})
            QVERIFY2(!g_log.join('\n').contains(QLatin1String(secret)), secret);
        QDirIterator files(m_dir.path(), QDir::Files | QDir::Hidden, QDirIterator::Subdirectories);
        while (files.hasNext()) {
            QFile f(files.next());
            QVERIFY(f.open(QIODevice::ReadOnly));
            QVERIFY2(!f.readAll().contains(kScan.toUtf8()), qPrintable(f.fileName()));
        }
    }

    /// Renders every state in both variants at this process's scale; decodes the code with another decoder.
    void rendersAndDecodes()
    {
        const double scale = qEnvironmentVariable("QT_SCALE_FACTOR", "1").toDouble();
        const QString keep = qEnvironmentVariable("TAOS_PAIR_SHOTS");
        const QString out = keep.isEmpty() ? m_dir.path() : keep;
        QDir().mkpath(out);
        const QString zbar = QStandardPaths::findExecutable("zbarimg");
        for (const QString variant : {"dark", "light"}) {
            useTheme(variant);
            for (const QString state : {"waiting", "scanned", "unavailable", "expired", "locked"}) {
                Desk d;
                d.server.current = FakePairServer::make("r1", state == "unavailable" ? QString() : kQr,
                                                        state == "scanned" ? "scanned" : "waiting",
                                                        state == "expired" ? 1 : 300);
                if (state == "locked")
                    d.server.current["state"] = state;
                if (state == "unavailable")
                    d.server.current["qr_unavailable_reason"] =
                        "Open taOS on this computer's own screen, or over a secure (https) or Tailscale "
                        "connection, to see the QR code.";
                start(d);
                QTRY_COMPARE(d.c->view(), state == "locked" ? PairingController::Ended : PairingController::Open);
                if (state == "expired") {
                    d.server.current = {};
                    QTRY_COMPARE_WITH_TIMEOUT(d.c->view(), PairingController::Ended, 5000);
                }
                activate(d);
                QTest::qWait(200);
                const QImage shot = d.host->view()->grabWindow();
                const QString png = QStringLiteral("%1/%2-%3-x%4.png").arg(out, state, variant).arg(scale);
                QVERIFY(shot.save(png));
                QCOMPARE(shot.width(), qRound(d.host->view()->width() * scale));
                if (state != "waiting")
                    continue;
                QQuickItem *qr = item(d, "pairQr");
                const QPointF at = qr->mapToScene(QPointF(0, 0));
                const QImage area = shot.copy(qRound(at.x() * scale), qRound(at.y() * scale),
                                              int(qr->width() * scale), int(qr->height() * scale));
                QSet<QRgb> colours;
                for (int y = 1; y < area.height() - 1; ++y)
                    for (int x = 1; x < area.width() - 1; ++x)
                        colours.insert(area.pixel(x, y));
                QCOMPARE(colours, (QSet<QRgb>{qRgb(0, 0, 0), qRgb(255, 255, 255)}));
                if (zbar.isEmpty()) {
                    if (qEnvironmentVariableIntValue("TAOS_TEST_REQUIRE_ZBAR"))
                        QFAIL("zbarimg is not installed");
                    qWarning("zbarimg is not installed: the picture was not decoded");
                    continue;
                }
                QProcess p;
                p.start(zbar, {"--quiet", "--raw", png});
                QVERIFY(p.waitForFinished(20000));
                QCOMPARE(QString::fromUtf8(p.readAllStandardOutput()).trimmed(), kQr);
            }
        }
        useTheme("dark");
    }
    void theCodeDecodesAtEveryScale_data()
    {
        QTest::addColumn<QString>("scale");
        for (const char *s : {"1.25", "1.5", "2"})
            QTest::newRow(s) << s;
    }
    void theCodeDecodesAtEveryScale()
    {
        if (qEnvironmentVariableIsSet("QT_SCALE_FACTOR"))
            QSKIP("this is the scaled run");
        QFETCH(QString, scale);
        QProcess p;
        QProcessEnvironment env = QProcessEnvironment::systemEnvironment();
        env.insert("QT_SCALE_FACTOR", scale);
        env.insert("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough");
        p.setProcessEnvironment(env);
        p.setProcessChannelMode(QProcess::MergedChannels);
        p.start(QCoreApplication::applicationFilePath(), {"rendersAndDecodes"});
        QVERIFY(p.waitForFinished(90000));
        QVERIFY2(p.exitCode() == 0, p.readAllStandardOutput().constData());
    }
};

QTEST_MAIN(TestPairing)
#include "test_pairing.moc"
