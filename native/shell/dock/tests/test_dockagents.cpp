// SPDX-License-Identifier: AGPL-3.0-or-later
// The agents island and its panel on the drawn dock, against the Agents app's fake controller.
#include <QAccessible>
#include <QIcon>
#include <QJsonArray>
#include <QPainter>

#include "contrast.h"
#include "dockagents_rig.h"

using namespace Qt::StringLiterals;

class DockAgents : public QObject, AgentsRig {
    Q_OBJECT
    void shots();   // dockagents_shots.inc, only with TAOS_DOCK_AGENTS_SHOTS

    QStringList lineOrder() const {
        QList<QPair<qreal, QString>> at;
        for (const char *n : {"researcher", "courier", "scribe", "builder", "analyst"})
            if (QQuickItem *i = in(u"agentLine:"_s + QLatin1String(n))) at << qMakePair(i->mapToScene(QPointF()).y(), QString::fromLatin1(n));
        std::sort(at.begin(), at.end());
        QStringList out;
        for (const auto &p : std::as_const(at)) out << p.second;
        return out;
    }
    QStringList buttons(const QString &agent) const {
        QStringList out;
        for (const char *a : {"pause", "resume", "stop", "start", "restart", "message", "open"})
            if (in(u"agentAction:"_s + agent + u':' + QLatin1String(a))) out << QString::fromLatin1(a);
        return out;
    }
    void key(Qt::Key k, Qt::KeyboardModifiers m = Qt::NoModifier) { QTest::keyClick(overlay(), k, m); QTest::qWait(20); }

private slots:
    void initTestCase() {
        QAccessible::setActive(true);
        if (qEnvironmentVariableIsSet("TAOS_DOCK_AGENTS_SHOTS")) {   // the real app icons, in the pictures only
            QIcon::setThemeSearchPaths({QStringLiteral(TAOS_DOCK_ICONS)});
            QIcon::setThemeName(u"hicolor"_s);
        }
        QVERIFY(build());
        QTRY_VERIFY(dockView());
        QVERIFY(QTest::qWaitForWindowExposed(dockView()));
    }
    void cleanupTestCase() { destroy(); }
    void init() { reset(); }

    void islandTurnsAmberWhileOneWaits() {
        QTRY_VERIFY(inDock(u"metricAgentsWaiting"_s));
        QCOMPARE(inDock(u"metricAgentsLabel"_s)->property("text").toString(), u"waiting"_s);
        QCOMPARE(inDock(u"metricAgentsCount"_s)->property("text").toString(), u"1"_s);
        QVERIFY(spoken(inDock(u"dock-item:metrics:agents"_s)).contains(u"1 waiting for you"_s));
        QJsonObject moods = usualMoods();
        moods["courier"] = u"idle"_s;
        fake.config({{"moods", moods}});
        metrics->pollController();
        QTRY_VERIFY(!inDock(u"metricAgentsWaiting"_s));
        QCOMPARE(inDock(u"metricAgentsLabel"_s)->property("text").toString(), u"working"_s);
    }
    void clickOpensThePanelNotTheApp() {
        clickIsland();
        QTRY_VERIFY(panelOpen());
        QVERIFY2(spawned.isEmpty(), qPrintable(spawned.join(u';')));
        click(u"agentsOpenApp"_s);
        QTRY_VERIFY(!panelOpen());
        QCOMPARE(spawned.size(), 1);
        QVERIFY(spawned.first().contains(u"taos-agents"_s));
    }
    void theOneWaitingIsFirstAndEveryStateIsInWords() {
        openPanel();
        QCOMPARE(lineOrder(), (QStringList{u"courier"_s, u"analyst"_s, u"builder"_s, u"researcher"_s, u"scribe"_s}));
        QVERIFY(text(u"agentState:courier"_s).startsWith(u"Waiting for your answer"_s));
        QTRY_COMPARE(text(u"agentState:researcher"_s), u"Working \u00b7 Asked the model"_s);
        QCOMPARE(text(u"agentState:scribe"_s), u"Paused"_s);
        QCOMPARE(text(u"agentState:builder"_s), u"Stopped"_s);
        QCOMPARE(text(u"agentState:analyst"_s), u"Error"_s);
        QCOMPARE(text(u"agentName:researcher"_s), u"Researcher"_s);
        QVERIFY(spoken(in(u"agentLine:courier"_s)).contains(u"Courier, Waiting for your answer"_s));
    }
    void onlyTheActionsThatFitTheState() {
        openPanel();
        QCOMPARE(buttons(u"researcher"_s), (QStringList{u"pause"_s, u"stop"_s, u"message"_s, u"open"_s}));
        QCOMPARE(buttons(u"scribe"_s), (QStringList{u"resume"_s, u"message"_s, u"open"_s}));
        QCOMPARE(buttons(u"builder"_s), (QStringList{u"start"_s, u"message"_s, u"open"_s}));
        QCOMPARE(buttons(u"analyst"_s), (QStringList{u"start"_s, u"message"_s, u"open"_s}));
        QCOMPARE(spoken(in(u"agentAction:researcher:pause"_s)), u"Pause Researcher"_s);
    }
    void eachPressSendsExactlyOneRequest_data() {
        QTest::addColumn<QString>("agent");
        QTest::addColumn<QString>("action");
        QTest::newRow("pause") << u"researcher"_s << u"pause"_s;
        QTest::newRow("resume") << u"scribe"_s << u"resume"_s;
        QTest::newRow("start") << u"builder"_s << u"start"_s;
    }
    void eachPressSendsExactlyOneRequest() {
        QFETCH(QString, agent);
        QFETCH(QString, action);
        fake.config({{"agent_delay_ms", 700}});
        openPanel();
        const QString button = u"agentAction:"_s + agent + u':' + action;
        click(button);
        QTRY_VERIFY_WITH_TIMEOUT(in(button) && !in(button)->isEnabled(), 400);   // while it runs
        click(button);                                                              // a second press
        QTest::qWait(1100);
        QCOMPARE(fake.posts(), QStringList{u"/api/agents/"_s + agent + u'/' + action});
    }
    void aRefusalIsSaidOnItsLine() {
        fake.config({{"outcome", QJsonObject{{"researcher/pause", QJsonObject{{"status", 403}, {"body", QJsonObject{{"detail", "forbidden"}}}}}}}});
        openPanel();
        click(u"agentAction:researcher:pause"_s);
        QTRY_VERIFY(text(u"agentError:researcher"_s).contains(u"not allowed to pause"_s));
        QVERIFY(!in(u"agentError:courier"_s));
        QCOMPARE(fake.posts().size(), 1);
    }
    void stopAsksFirstAndNamesTheAgent() {
        openPanel();
        click(u"agentAction:researcher:stop"_s);
        QTRY_VERIFY(text(u"agentConfirm:researcher"_s).contains(u"Stop Researcher?"_s));
        QTest::qWait(300);
        QVERIFY(fake.posts().isEmpty());
        click(u"agentAction:researcher:cancel"_s);
        QTRY_VERIFY(!in(u"agentConfirm:researcher"_s));
        QVERIFY(fake.posts().isEmpty());
        click(u"agentAction:researcher:stop"_s);
        click(u"agentAction:researcher:confirm"_s);
        QTRY_COMPARE(fake.posts(), QStringList{u"/api/agents/researcher/stop"_s});
    }
    void messageAndOpenStartTheAppsForThatAgent() {
        openPanel();
        click(u"agentAction:courier:message"_s);
        QTRY_VERIFY(!panelOpen());
        QCOMPARE(spawned, QStringList{u"taos-messages --agent courier"_s});
        openPanel();
        click(u"agentAction:courier:open"_s);
        QTRY_VERIFY(!panelOpen());
        QCOMPARE(spawned.last(), u"taos-agents --agent courier"_s);
        QVERIFY(fake.posts().isEmpty());
    }
    void anAnswerAfterClosingChangesNothing() {
        fake.config({{"agent_delay_ms", 700}, {"outcome", QJsonObject{{"researcher/pause", QJsonObject{{"status", 403}}}}}});
        openPanel();
        click(u"agentAction:researcher:pause"_s);
        QTest::qWait(150);
        QSignalSpy refused(panel, &AgentsPanel::refused);
        dock->closeMenu();
        QTRY_COMPARE(panel->status(), u"closed"_s);
        metrics->setVisible(false);   // the island's own poll is not what is measured
        const auto shown = qScopeGuard([this] { metrics->setVisible(true); });
        const int before = fake.requests();
        qWarning("CLOSED");
        QSignalSpy changed(panel, &AgentsPanel::changed);
        QTest::qWait(1500);
        QCOMPARE(refused.size(), 0);
        QCOMPARE(changed.size(), 0);
        QVERIFY(panel->rows().isEmpty());
        QCOMPARE(fake.requests() - before, 1);   // the count's own request: nothing else was asked
        QCOMPARE(fake.posts().size(), 1);
    }
    void lockedShowsNothingAndReadsNothing() {
        openPanel();
        saver->set(true, service);
        QTRY_VERIFY(!panelOpen());
        QTRY_COMPARE(panel->status(), u"closed"_s);
        QVERIFY(panel->rows().isEmpty());
        QTRY_VERIFY(metrics->locked());
        QVERIFY(metrics->agentMoods().isEmpty());
        QTest::qWait(200);
        const int before = fake.requests();
        QVERIFY(dock->activateKey(u"metrics:agents"_s));
        QTest::qWait(600);
        QVERIFY(!overlay());
        QCOMPARE(fake.requests() - before, 1);   // the count's own request
    }
    void aFullScreenWindowHidesIt() {
        openPanel();
        WindowInfo w;
        w.id = 9;
        w.appId = u"chromium"_s;
        w.title = u"Film"_s;
        w.focused = true;
        w.fullscreen = true;
        w.workspace = u"1"_s;
        writeWindows({w});
        dock->engine()->refresh();
        QTRY_VERIFY(!panelOpen());
        QVERIFY(panel->rows().isEmpty());
        dock->activateKey(u"metrics:agents"_s);
        QTest::qWait(150);
        QVERIFY(!overlay());
    }
    void eachStateSaysSoInASentence() {
        fake.config({{"delay_ms", 900}, {"delay_path", "/api/agents"}});
        clickIsland();
        QTRY_COMPARE(panel->status(), u"loading"_s);
        QTRY_VERIFY(text(u"agentsNotice"_s).contains(u"Loading"_s));
        QTRY_COMPARE(panel->status(), u"ready"_s);
        fake.config({{"delay_ms", 0}, {"agents", "empty"}, {"moods", QJsonObject()}});
        dock->closeMenu();
        QTRY_COMPARE(panel->status(), u"closed"_s);
        metrics->pollController();
        QTRY_VERIFY(!inDock(u"dock-item:metrics:agents"_s));
        QVERIFY(dock->activateKey(u"metrics:agents"_s));   // the command path still opens it
        QTRY_COMPARE(panel->status(), u"empty"_s);
        QVERIFY(text(u"agentsNotice"_s).contains(u"no agents yet"_s));
        dock->closeMenu();
        QTRY_COMPARE(panel->status(), u"closed"_s);
        QVERIFY(QFile::remove(session()));
        QVERIFY(dock->activateKey(u"metrics:agents"_s));
        QTRY_COMPARE(panel->status(), u"signedout"_s);
        QVERIFY(text(u"agentsNotice"_s).contains(u"not signed in"_s));
    }
    void anUnreachableControllerIsNotAnEmptyList() {
        QFile f(session());
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QByteArray good = f.readAll();
        f.close();
        QByteArray dead = good;
        dead.replace(QByteArray::number(fake.port), "1");   // nothing listens there
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(dead);
        f.close();
        QVERIFY(dock->activateKey(u"metrics:agents"_s));
        QTRY_COMPARE_WITH_TIMEOUT(panel->status(), u"unreachable"_s, 15000);
        QVERIFY(text(u"agentsNotice"_s).contains(u"cannot be reached"_s));
        QVERIFY(in(u"agentsRetry"_s));
        dock->closeMenu();
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(good);
    }
    void theKeyboardGoesFromTheDockThroughThePanel() {
        dock->grabKeyboard();
        const int row = dock->model()->rowForKey(u"metrics:agents"_s);
        QVERIFY(row >= 0);
        QQuickItem *root = dockView()->rootObject();
        root->setProperty("focusIndex", row);
        QTest::keyClick(dockView(), Qt::Key_Return);
        QTRY_VERIFY(panelOpen());
        QTRY_COMPARE(panel->status(), u"ready"_s);
        QTest::qWait(AgentsPanel::kSettleMs + 80);
        key(Qt::Key_Down);   // the first line: courier
        QTRY_VERIFY(in(u"agentAction:courier:pause"_s)->hasActiveFocus());
        key(Qt::Key_Right);
        QTRY_VERIFY(in(u"agentAction:courier:stop"_s)->hasActiveFocus());
        key(Qt::Key_Return);   // asks, with the cursor on Cancel
        QTRY_VERIFY(in(u"agentAction:courier:cancel"_s));
        QTRY_VERIFY(in(u"agentAction:courier:cancel"_s)->hasActiveFocus());
        key(Qt::Key_Escape);
        QTRY_VERIFY(!in(u"agentConfirm:courier"_s));
        QVERIFY(panelOpen() && fake.posts().isEmpty());
        key(Qt::Key_Menu);
        QTRY_VERIFY(in(u"agentsMenu"_s));
        key(Qt::Key_Return);   // the first entry: pause
        QTRY_COMPARE(fake.posts(), QStringList{u"/api/agents/courier/pause"_s});
        key(Qt::Key_Escape);
        QTRY_VERIFY(!panelOpen());
    }
    void rightClickOnALineOffersTheSameActions() {
        openPanel();
        QTest::mouseClick(overlay(), Qt::RightButton, Qt::NoModifier, middle(in(u"agentName:scribe"_s)));
        QTRY_VERIFY(in(u"agentsMenu"_s));
        QCOMPARE(spoken(in(u"agentsMenu:resume"_s)), u"Resume Scribe"_s);
        QVERIFY(!in(u"agentsMenu:pause"_s));
        click(u"agentsMenu:resume"_s);
        QTRY_COMPARE(fake.posts(), QStringList{u"/api/agents/scribe/resume"_s});
    }
    void pressAndHoldOnALineOpensTheSameMenu() {
        openPanel();
        const QPoint at = middle(in(u"agentName:scribe"_s));
        QTest::mousePress(overlay(), Qt::LeftButton, Qt::NoModifier, at);
        QTest::mouseRelease(overlay(), Qt::LeftButton, Qt::NoModifier, at);
        QTest::qWait(100);
        QVERIFY(!in(u"agentsMenu"_s));   // a short press is none
        QTest::mousePress(overlay(), Qt::LeftButton, Qt::NoModifier, at);
        QTRY_VERIFY_WITH_TIMEOUT(in(u"agentsMenu:resume"_s), 3000);
        QTest::mouseRelease(overlay(), Qt::LeftButton, Qt::NoModifier, at);
        QTest::qWait(100);
        QVERIFY(in(u"agentsMenu:resume"_s) && fake.posts().isEmpty());
    }
    void anUnknownLockStateCountsAsLocked();   // the next six in dockagents_more.inc
    void anAgentOnlyTheIslandKnowsHasNoPauseOrStop();
    void aStepStaysBetweenTwoPolls();
    void theMarkAndTheStopAnswerAreReadable_data();
    void theMarkAndTheStopAnswerAreReadable();
    void aSideDockShowsHowManyWait();
    void inTaskbarModeTheCommandOpensTheApp();
    void itStaysOnTheScreenOnEveryEdgeAndSize();   // these two in dockagents_shots.inc, with the pictures
    void manyAgentsScroll();
    void takePictures() { shots(); }
};

#include "dockagents_shots.inc"
#include "dockagents_more.inc"

TAOS_DOCK_AGENTS_MAIN(DockAgents)
#include "test_dockagents.moc"
