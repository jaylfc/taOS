// SPDX-License-Identifier: AGPL-3.0-or-later
// The AI limits panel on the drawn dock: the island or `taos-dock activate metrics:limits`, the real panel over a fake
// controller, a fake lock screen and a clock the test controls.
#include <QIcon>
#include <QPainter>
#include <QThread>
#include <QtTest>

#include <memory>

#include "dockagents_rig.h"
#include "dockipc.h"
#include "limitsfake.h"

using namespace Qt::StringLiterals;
using namespace LimitsFake;

class DockAiLimitsPanelTest : public QObject {
    Q_OBJECT
    AgentsRig rig;
    QTemporaryDir dir;
    Controller srv;
    qint64 clock = now();

    bool panelOpen() const { return rig.overlay() && rig.overlay()->source().fileName() == u"LimitsPanel.qml"_s; }
    QQuickItem *in(const QString &name) const {
        return panelOpen() ? AgentsRig::findName(rig.overlay()->rootObject(), name) : nullptr;
    }
    QString text(const QString &name) const { return in(name) ? in(name)->property("text").toString() : u"<none>"_s; }
    QQuickItem *island() const { return rig.inDock(u"dock-item:metrics:limits"_s); }
    void clickIsland() {
        QTRY_VERIFY(island());
        QTest::mouseClick(rig.dockView(), Qt::LeftButton, Qt::NoModifier, AgentsRig::middle(island()));
    }
    void command() { rig.dock->handleCommand(u"activate metrics:limits"_s); }
    void load(const QByteArray &body, int status = 200) {
        srv.body = body;
        srv.status = status;
        QTRY_VERIFY(!rig.metrics->limitsRequestInFlight());   // one already on its way would swallow this poll
        const int before = srv.limitsAsked();
        rig.metrics->pollController();
        QTRY_VERIFY(srv.limitsAsked() > before && !rig.metrics->limitsRequestInFlight());
    }
    // Claude: 5 hours tight and running out, the week calm. Codex: a week figure that is three hours old.
    QByteArray two() const {
        return answer({plan(u"Claude"_s, {window(u"5h"_s, 38, clock + 3 * 3600), window(u"week"_s, 71, friday())}, clock - 120),
                       plan(u"Codex"_s, {window(u"week"_s, 5, friday())}, clock - 3 * 3600)});
    }

private slots:
    void initTestCase() {
        QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedKingdom));
        QAccessible::setActive(true);
        if (qEnvironmentVariableIsSet("TAOS_DOCK_LIMITS_SHOTS")) {   // the real app icons, in the pictures only
            QIcon::setThemeSearchPaths({QStringLiteral(TAOS_DOCK_ICONS)});
            QIcon::setThemeName(u"hicolor"_s);
        }
        QVERIFY(rig.build());
        QVERIFY(srv.start(dir.path()));
        rig.metrics->setRuntimeDir(dir.path());
        rig.metrics->setClock([this] { return clock; });
    }
    void cleanupTestCase() { rig.destroy(); }
    void init() {
        rig.dock->closeMenu();
        rig.saver->set(false, rig.service);
        rig.writeWindows({});
        rig.dock->engine()->refresh();
        QTRY_VERIFY(!rig.metrics->locked());
        clock = now();
        load(two());
        QTRY_VERIFY(island());
    }

    void theIslandOpensItAndASecondPressClosesIt() {
        clickIsland();
        QTRY_VERIFY(panelOpen());
        QTRY_COMPARE(rig.limits->status(), u"ready"_s);
        // the panel covers the screen, so a second press on the island lands on it
        QTest::mouseClick(rig.overlay(), Qt::LeftButton, Qt::NoModifier,
                          QPoint(rig.overlay()->width() / 2, rig.overlay()->height() - 4));
        QTRY_VERIFY(!panelOpen());
        QCOMPARE(rig.limits->status(), u"closed"_s);
    }
    void escapeClosesIt() {
        command();
        QTRY_VERIFY(panelOpen());
        rig.overlay()->requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(rig.overlay()));
        QTRY_VERIFY(AgentsRig::findName(rig.overlay()->rootObject(), u"dockLimits"_s)->hasActiveFocus());
        QTest::keyClick(rig.overlay(), Qt::Key_Escape);
        QTRY_VERIFY(!panelOpen());
    }
    void aClickOutsideClosesIt() {
        command();
        QTRY_VERIFY(panelOpen());
        QTest::mouseClick(rig.overlay(), Qt::LeftButton, Qt::NoModifier, QPoint(5, 5));
        QTRY_VERIFY(!panelOpen());
    }
    void theCommandASecondTimeClosesIt() {
        command();
        QTRY_VERIFY(panelOpen());
        command();
        QTRY_VERIFY(!panelOpen());
    }
    void eachPlanWithItsWindowsPaceAndAge() {
        command();
        QTRY_VERIFY(in(u"limitsPlan:claude-main"_s));
        QCOMPARE(text(u"limitsName:claude-main"_s), u"Claude"_s);
        QCOMPARE(text(u"limitsLeft:claude-main"_s), u"38 % left"_s);
        QCOMPARE(text(u"limitsReset:claude-main"_s), u"resets in 3 hours"_s);
        // 62 % used in the 1 h 58 min up to the figure: 38 % more lasts about 72 minutes from then
        QCOMPARE(text(u"limitsStatus:claude-main"_s), u"Runs out about 13:10"_s);
        QCOMPARE(text(u"limitsAge:claude-main"_s), u"seen 2 minutes ago"_s);
        QCOMPARE(text(u"limitsWindow:claude-main:week"_s), u"Week: 71 % left, resets Friday 12:25"_s);
        QCOMPARE(text(u"limitsWindow:claude-main:5h"_s), u"5 hours: 38 % left, resets in 3 hours"_s);
        QCOMPARE(in(u"limitsBar:claude-main:5h"_s)->property("even").toInt(), 60);
        QCOMPARE(text(u"limitsStatus:codex-main"_s), u"Old figure"_s);
        QCOMPARE(text(u"limitsAge:codex-main"_s), u"seen 3 hours ago"_s);
        QCOMPARE(in(u"limitsBar:codex-main:week"_s)->property("level").toString(), u"old"_s);
        QVERIFY(AgentsRig::spoken(in(u"limitsPlan:codex-main"_s)).contains(u"Codex, 5 % left"_s));
        QVERIFY(AgentsRig::spoken(in(u"limitsPlan:codex-main"_s)).contains(u"seen 3 hours ago"_s));
    }
    void littleDataSaysNoGuess() {
        load(answer({plan(u"Claude"_s, {window(u"5h"_s, 96, clock + 4 * 3600)}, clock)}));
        command();
        QTRY_COMPARE(text(u"limitsAge:claude-main"_s), u"seen just now"_s);
        QCOMPARE(text(u"limitsStatus:claude-main"_s), u"<none>"_s);   // no guess: nothing said
    }
    void eachStateHasItsSentence_data() {
        QTest::addColumn<int>("status");
        QTest::addColumn<QByteArray>("body");
        QTest::addColumn<QString>("says");
        QTest::newRow("off") << 200 << QByteArray("{\"on\":false,\"plans\":[]}") << u"AI limits are switched off on your controller."_s;
        QTest::newRow("empty") << 200 << answer({}) << u"AI limits are on, but no plan has a current figure yet."_s;
        QTest::newRow("signed out") << 401 << QByteArray() << u"You are not signed in, so your AI limits cannot be read."_s;
        QTest::newRow("forbidden") << 403 << QByteArray() << u"You are not allowed to see AI limits on this controller."_s;
        QTest::newRow("older controller") << 404 << QByteArray() << u"This controller does not report AI limits yet."_s;
        QTest::newRow("error") << 500 << QByteArray() << u"Your AI limits could not be read."_s;
    }
    void eachStateHasItsSentence() {
        QFETCH(int, status);
        QFETCH(QByteArray, body);
        QFETCH(QString, says);
        load(body, status);
        command();   // the island is away in these states: the command opens the panel all the same
        QTRY_COMPARE(text(u"limitsNotice"_s), says);
    }
    void loadingAndUnreachableHaveTheirSentences() {
        srv.hold = true;
        DockMetrics fresh(rig.bus.connect(u"limits-fresh"_s));
        LimitsPanel panel(rig.dock, &fresh, rig.bus.connect(u"limits-fresh-panel"_s));
        QTRY_VERIFY(panel.canOpen());
        panel.opened();
        QCOMPARE(panel.status(), u"loading"_s);
        QCOMPARE(panel.notice(), u"Reading your AI limits."_s);
        panel.closed();
        srv.hold = false;
        srv.held.clear();
        const quint16 port = srv.server.serverPort();
        srv.server.close();
        rig.metrics->pollController();
        QTRY_COMPARE_WITH_TIMEOUT(rig.metrics->limitsState(), u"unreachable"_s, 6000);
        command();
        QTRY_COMPARE(text(u"limitsNotice"_s), u"The controller cannot be reached, so your AI limits cannot be read."_s);
        QVERIFY(in(u"limitsRetry"_s));
        QVERIFY(srv.server.listen(QHostAddress::LocalHost, port));
    }
    void lockedShowsAndReadsNothing() {
        command();
        QTRY_VERIFY(panelOpen());
        rig.saver->set(true, rig.service);
        QTRY_VERIFY(!panelOpen() && rig.metrics->locked());
        QTRY_VERIFY(!rig.metrics->limitsRequestInFlight());
        const int asked = srv.limitsAsked();
        QVERIFY(rig.limits->plans().isEmpty());
        command();
        rig.metrics->pollController();
        QTest::qWait(100);
        QVERIFY(!panelOpen());
        QCOMPARE(srv.limitsAsked(), asked);
        bool ok = true;
        const QString said = rig.limits->report(false, &ok);
        QVERIFY(!ok);
        QVERIFY2(!said.contains(u"Claude"_s), qPrintable(said));
    }
    void theCommandReadsTheSameFigures() {
        bool ok = false;
        const QString out = rig.limits->report(false, &ok);
        QVERIFY(ok);
        QVERIFY2(out.contains(u"Claude: 38 % left, resets in 3 hours. Runs out about 13:10"_s), qPrintable(out));
        QVERIFY2(out.contains(u"  Week: 71 % left, resets Friday 12:25"_s), qPrintable(out));
        const QJsonObject o = QJsonDocument::fromJson(rig.limits->report(true).toUtf8()).object();
        QCOMPARE(o.value(u"state"_s).toString(), u"ready"_s);
        QCOMPARE(o.value(u"plans"_s).toArray().size(), 2);
        QCOMPARE(o.value(u"plans"_s).toArray().first().toObject().value(u"windows"_s).toArray().size(), 2);
    }
    // Row 14: numbers or names in place of the rings, on a bottom dock; a side dock keeps the rings.
    void theIslandCanShowNumbersOrNames() {
        const auto island_ = [&](const QString &name) { return island() ? AgentsRig::findName(island(), name) : nullptr; };
        const auto width = [&] { return island() ? island()->width() : 0; };
        QVERIFY(island_(u"metricLimitsOuter"_s));
        const qreal rings = width();
        QVERIFY(rig.dock->settings()->set(u"limitsStyle"_s, u"numbers"_s));
        QTRY_VERIFY(island_(u"metricLimitsText:0"_s));
        QCOMPARE(island_(u"metricLimitsText:0"_s)->property("text").toString(), u"38 %"_s);
        QCOMPARE(island_(u"metricLimitsText:1"_s)->property("text").toString(), u"5 %"_s);
        QVERIFY(!island_(u"metricLimitsOuter"_s));
        QTRY_VERIFY(width() > rings);
        const qreal numbers = width();
        QVERIFY(rig.dock->settings()->set(u"limitsStyle"_s, u"names"_s));
        QTRY_COMPARE(island_(u"metricLimitsText:0"_s)->property("text").toString(), u"Claude 38 %"_s);
        QTRY_VERIFY(width() > numbers);
        QVERIFY(rig.dock->settings()->set(u"position"_s, u"left"_s));
        QTRY_VERIFY(island_(u"metricLimitsOuter"_s));
        QVERIFY(!island_(u"metricLimitsText:0"_s));
        QVERIFY(rig.dock->settings()->set(u"position"_s, u"bottom"_s));
        QVERIFY(rig.dock->settings()->set(u"limitsStyle"_s, u"rings"_s));
        QTRY_COMPARE(width(), rings);
    }
    void staysOnTheScreenOnEveryEdgeAndSize() {
        for (const QByteArray pos : {"bottom", "left", "right"})
            for (const int size : {24, 28, 48}) {
                rig.setConfigFile("\"position\":\"" + pos + "\",\"size\":" + QByteArray::number(size));
                rig.dock->settings()->reload();
                QTest::qWait(150);
                command();
                QTRY_VERIFY(in(u"glassPanel"_s));
                QQuickItem *glass = in(u"glassPanel"_s);
                const QRectF r = glass->mapRectToScene(QRectF(0, 0, glass->width(), glass->height()));
                const QSize screen = QGuiApplication::primaryScreen()->size();
                const QByteArray what = pos + " " + QByteArray::number(size);
                QVERIFY2(QRectF(QPointF(), screen).contains(r), what.constData());
                QVERIFY2(!r.intersects(rig.dock->layout().strip.translated(rig.dock->layout().surfacePos(screen))), what.constData());
                command();
                QTRY_VERIFY(!panelOpen());
            }
        rig.setConfigFile({});
        rig.dock->settings()->reload();
    }
    void shots();
    // `taos-dock limits`: the question over the dock's socket, answered by the panel's engine.
    void theSocketAnswersTheCommand() {
        const QString path = dir.filePath(u"dock.sock"_s);
        DockIpc ipc;
        QVERIFY(ipc.listen(path));
        ipc.setAnswer([this](const QString &line, bool *ok) { return rig.limits->report(line.endsWith(u"--json"_s), ok); });
        bool sent = false;
        QString reply, error;
        const auto ask = [&](const QString &line) {
            reply.clear();
            error.clear();
            std::unique_ptr<QThread> t(QThread::create([&] { sent = DockIpc::send(line, &error, path, &reply); }));
            t->start();
            (void)QTest::qWaitFor([&] { return t->isFinished(); }, 5000);
            t->wait();
        };
        ask(u"limits"_s);
        QVERIFY2(sent, qPrintable(error));
        QVERIFY2(reply.contains(u"Codex: 5 % left"_s), qPrintable(reply));
        ask(u"limits --json"_s);
        QVERIFY(sent && reply.startsWith(u"{\"notice\""_s));
        rig.saver->set(true, rig.service);
        QTRY_VERIFY(rig.metrics->locked());
        QTRY_VERIFY(!rig.limits->canOpen());
        ask(u"limits"_s);
        QVERIFY(!sent);
        QVERIFY(reply.isEmpty());
        QVERIFY2(error.startsWith(u"Nothing is shown while the screen is locked"_s), qPrintable(error));
    }
};

#include "dockailimits_shots.inc"

TAOS_DOCK_AGENTS_MAIN(DockAiLimitsPanelTest)
#include "test_dockailimitspanel.moc"
