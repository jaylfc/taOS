// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QAccessible>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QGuiApplication>
#include <QKeyEvent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QScreen>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtQml>

#include "barmanager.h"
#include "dockcontroller.h"
#include "dockmanager.h"
#include "dockpresence.h"
#include "fakebus.h"
#include "iconprovider.h"
#include "pillclient.h"
#include "pillservice.h"
#include "pillstore.h"
#include "theme.h"
#include "thememanager.h"
#include "toastcontroller.h"
#include "toastmanager.h"
#include "toastmodel.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

namespace {
class StubNet : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString kind READ kind CONSTANT)
    Q_PROPERTY(int strength READ strength CONSTANT)
public:
    QString kind() const { return u"wired"_s; }
    int strength() const { return 100; }
};
class StubAudio : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool hasOutput READ hasOutput CONSTANT)
    Q_PROPERTY(bool muted READ muted CONSTANT)
    Q_PROPERTY(int percent READ percent CONSTANT)
    Q_PROPERTY(qreal level READ level CONSTANT)
public:
    bool hasOutput() const { return true; }
    bool muted() const { return false; }
    int percent() const { return 63; }
    qreal level() const { return 0.63; }
};
class StubBt : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool available READ available CONSTANT)
    Q_PROPERTY(bool powered READ powered CONSTANT)
public:
    bool available() const { return true; }
    bool powered() const { return true; }
};
class FakeNotifyd : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "my.taos.Notifyd.Presenter1")
public:
    quint32 lastId = 0;
    QString lastAction;
public slots:
    void InvokeAction(quint32 id, const QString &key) {
        lastId = id;
        lastAction = key;
    }
    void Dismiss(quint32 id, quint32) { lastId = id; }
};
QQuickItem *findVisual(QQuickItem *root, const QString &name) {
    if (!root) return nullptr;
    if (root->objectName() == name) return root;
    for (QQuickItem *c : root->childItems()) {
        if (QQuickItem *found = findVisual(c, name)) return found;
    }
    return nullptr;
}
}  // namespace

class DockPillTest : public QObject {
    Q_OBJECT
private slots:
    void statesRestartLockTruncationGuardsAndInputRegion() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());

        PrivateBus pbus;
        QVERIFY2(pbus.start(), "dbus-daemon");
        QDBusConnection srvBus = pbus.connect(u"pill-srv"_s);
        QDBusConnection cliBus = pbus.connect(u"pill-cli"_s);
        QDBusConnection nBus = pbus.connect(u"notifyd-srv"_s);
        QVERIFY(srvBus.isConnected() && cliBus.isConnected() && nBus.isConnected());

        FakeNotifyd fakeNotifyd;
        QVERIFY(nBus.registerObject(u"/my/taos/Notifyd"_s, &fakeNotifyd, QDBusConnection::ExportAllSlots));
        QVERIFY(nBus.registerService(u"org.freedesktop.Notifications"_s));

        Taos::Pilld::PillStore store;
        store.setLocked(false);
        auto svc = std::make_unique<Taos::Pilld::PillService>(&store);
        svc->setTrustedDirs({QCoreApplication::applicationDirPath(), u"/usr/bin"_s, u"/bin"_s});
        QVERIFY(svc->attach(srvBus));

        Theme theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.reduceMotion = true;
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        ThemeManager themes(&theme, to);
        QVERIFY(themes.start());

        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;
        DockController dock(o);
        dock.setOutputSize(QSize(1280, 720));
        dock.setThemeStyle(u"pills"_s, false);

        PillClient pill(cliBus);
        quint32 openedCardId = 0;
        pill.setOpenCardHandler([&](quint32 id, const QString &) { openedCardId = id; });
        dock.attachPill(&pill);
        QSignalSpy announceSpy(&pill, &PillClient::announcementChanged);
        pill.start();
        QTRY_VERIFY_WITH_TIMEOUT(pill.connected(), 3000);

        StubNet net;
        StubAudio audio;
        StubBt bt;
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock.settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", &pill);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Network", &net);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Audio", &audio);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Bluetooth", &bt);

        QQmlEngine engine;
        engine.addImageProvider(u"dockicon"_s, new DockIconProvider(&theme));
        QQuickView view(&engine, nullptr);
        view.setResizeMode(QQuickView::SizeRootObjectToView);
        view.resize(dock.layout().surface);
        view.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
        QVERIFY2(view.errors().isEmpty(), qPrintable(view.errors().isEmpty() ? QString() : view.errors().first().toString()));
        view.show();
        QTest::qWait(40);

        // 1. Rest state: min 150 wide, "Nothing needs you", pill AFTER status.
        QCOMPARE(pill.kind(), u"rest"_s);
        QVERIFY(!dock.pillExpanded());
        QVERIFY(dock.layout().pillRect.width() >= 150);
        const int statusRow = dock.model()->rowForKey(u"system:status"_s);
        const int pillRow = dock.model()->rowForKey(u"system:pill"_s);
        QVERIFY(statusRow >= 0 && pillRow > statusRow);
        auto *pillSlot = findVisual(view.rootObject(), u"dock-item:system:pill"_s);
        QVERIFY(pillSlot != nullptr);
        auto *restLbl = findVisual(pillSlot, u"pillRestLabel"_s);
        QVERIFY(restLbl && restLbl->isVisible());
        // The focused thing is the dock's slot, not the words inside it: a screen reader hears them there, and its
        // press does what a press on the pill does.
        {
            QStringList run;
            dock.setLauncherForTests([&](const QString &p, const QStringList &a) { run << (QStringList{p} + a).join(u' '); });
            pill.setWaiting(3);
            QAccessibleInterface *slot = QAccessible::queryAccessibleInterface(pillSlot);
            QVERIFY(slot && slot->actionInterface());
            QVERIFY2(slot->text(QAccessible::Name).endsWith(u"3 decisions waiting"_s), qPrintable(slot->text(QAccessible::Name)));
            slot->actionInterface()->doAction(QAccessibleActionInterface::pressAction());
            QTRY_COMPARE_WITH_TIMEOUT(run.size(), 1, 1000);
            QVERIFY2(run.first().contains(u"decisions"_s), qPrintable(run.first()));
        }
        pill.setWaiting(0);
        QCOMPARE(restLbl->property("text").toString(), u"Nothing needs you"_s);

        // 2. Volume state from pilld.
        svc->pushVolume(63, false);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"volume"_s, 3000);
        QCOMPARE(pill.percent(), 63);
        auto *lvlText = findVisual(pillSlot, u"pillLevelText"_s);
        QVERIFY(lvlText && lvlText->isVisible());
        QCOMPARE(lvlText->property("text").toString(), u"63 %"_s);

        // 3. Brightness state from pilld.
        pill.dismiss(pill.itemId());
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"rest"_s, 3000);
        svc->pushBrightness(73);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"brightness"_s, 3000);
        QCOMPARE(pill.percent(), 73);

        // 4. Long notification title is cut and NEVER pushes the row off the 1280 px screen.
        pill.dismiss(pill.itemId());
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"rest"_s, 3000);
        const QString veryLongTitle = QString(300, QLatin1Char('W'));
        svc->pushNotification(11, u"Messages"_s, veryLongTitle, u"Body text"_s, {}, false);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"notification"_s, 3000);
        QVERIFY2(dock.layout().surface.width() <= 1280,
                 qPrintable(QStringLiteral("dock surface width %1 exceeded 1280").arg(dock.layout().surface.width())));

        // 5. Agent question: expands to >= 60 px high, inputRegion is two rectangles (does not widen hit area
        // above the apps island), announced ONCE, swap guard blocks immediate click (< 400 ms), auto-repeat
        // Enter answers nothing, and answering after 420 ms forwards to notifyd.
        svc->pushNotification(42, u"Agents"_s, u"Mira asks"_s, u"May I delete the 14 old test files?"_s,
                              {u"no"_s, u"No"_s, u"yes"_s, u"Yes, delete"_s}, true);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"question"_s, 3000);
        view.resize(dock.layout().surface);
        QTest::qWait(20);
        QVERIFY(dock.pillExpanded());
        QVERIFY(dock.layout().pillRect.height() >= 60);
        QCOMPARE(announceSpy.count(), 1);
        // Two-rectangle inputRegion: point 12 px above apps island is OUTSIDE, point 12 px above pill strip is INSIDE.
        const Layout &lay = dock.layout();
        const QRegion inReg = lay.inputRegion();
        QVERIFY(!inReg.contains(QPoint(lay.strip.x() + 10, lay.strip.y() - 12)));
        QVERIFY(inReg.contains(QPoint(lay.strip.x() + lay.pillRect.center().x(), lay.strip.y() - 12)));

        // Click right after swap (< 400 ms guard) answers NOTHING.
        pill.invokeAction(42, u"yes"_s);
        QTest::qWait(50);
        QCOMPARE(fakeNotifyd.lastId, quint32(0));

        // Re-pushing same question does not re-announce.
        svc->pushNotification(42, u"Agents"_s, u"Mira asks"_s, u"May I delete the 14 old test files?"_s,
                              {u"no"_s, u"No"_s, u"yes"_s, u"Yes, delete"_s}, true);
        QTest::qWait(50);
        QCOMPARE(announceSpy.count(), 1);

        // Wait past 400 ms swap guard, then verify auto-repeat Enter answers NOTHING.
        QTest::qWait(360);
        dock.grabKeyboard();
        view.rootObject()->setProperty("focusIndex", pillRow);
        QKeyEvent repEv(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier, {}, true /* isAutoRepeat */);
        QCoreApplication::sendEvent(&view, &repEv);
        QTest::qWait(40);
        QCOMPARE(fakeNotifyd.lastId, quint32(0));
        dock.releaseKeyboard();

        // Identical re-push after guard elapsed must NOT restart the guard -> answer goes through immediately.
        svc->pushNotification(42, u"Agents"_s, u"Mira asks"_s, u"May I delete the 14 old test files?"_s,
                              {u"no"_s, u"No"_s, u"yes"_s, u"Yes, delete"_s}, true);
        QTest::qWait(30);
        auto *yesBtn = findVisual(pillSlot, u"pillAction:yes"_s);
        QVERIFY(yesBtn && yesBtn->isVisible());
        pill.invokeAction(42, u"yes"_s);
        QTRY_COMPARE_WITH_TIMEOUT(fakeNotifyd.lastId, quint32(42), 3000);
        QCOMPARE(fakeNotifyd.lastAction, u"yes"_s);

        // Same notifyId replaced with DIFFERENT body restarts the 400 ms guard -> immediate answer sends NOTHING.
        fakeNotifyd.lastId = 0;
        fakeNotifyd.lastAction.clear();
        svc->pushNotification(42, u"Agents"_s, u"Mira asks"_s, u"Actually delete the entire home folder?"_s,
                              {u"no"_s, u"No"_s, u"yes"_s, u"Yes, delete"_s}, true);
        QTRY_COMPARE_WITH_TIMEOUT(pill.body(), u"Actually delete the entire home folder?"_s, 3000);
        pill.invokeAction(42, u"yes"_s);
        QTest::qWait(60);
        QCOMPARE(fakeNotifyd.lastId, quint32(0));

        // 6. Truncated question body (including wide CJK action labels): answer buttons are HIDDEN, only "Open" is shown,
        // and REALLY clicking the Open button invokes openCard.
        fakeNotifyd.lastId = 0;
        openedCardId = 0;
        const QString wideBody = u"May I delete all fourteen archived backup snapshots from last month before running the upgrade?"_s;
        svc->pushNotification(43, u"Agents"_s, u"Mira asks"_s, wideBody,
                              {u"no"_s, u"いいえ、キャンセルする"_s, u"yes"_s, u"はい、すべて削除する"_s}, true);
        QTRY_COMPARE_WITH_TIMEOUT(pill.notifyId(), quint32(43), 3000);
        view.resize(dock.layout().surface);
        QTest::qWait(40);
        auto *openBtn = findVisual(pillSlot, u"pillOpenButton"_s);
        QVERIFY(openBtn && openBtn->isVisible());
        auto *truncYes = findVisual(pillSlot, u"pillAction:yes"_s);
        QVERIFY(!truncYes || !truncYes->isVisible());
        const QPoint openPt = openBtn->mapToScene(QPointF(openBtn->width() / 2.0, openBtn->height() / 2.0)).toPoint();
        QTest::mouseClick(&view, Qt::LeftButton, Qt::NoModifier, openPt);
        QTRY_COMPARE_WITH_TIMEOUT(openedCardId, quint32(43), 3000);

        // 7. Reply-only question (no actions): shows "Open", clicking opens card.
        openedCardId = 0;
        svc->pushNotification(44, u"Messages"_s, u"Alex"_s, u"Quick reply?"_s, {}, true);
        QTRY_COMPARE_WITH_TIMEOUT(pill.notifyId(), quint32(44), 3000);
        QTest::qWait(30);
        QVERIFY(openBtn && openBtn->isVisible());
        const QPoint openPt2 = openBtn->mapToScene(QPointF(openBtn->width() / 2.0, openBtn->height() / 2.0)).toPoint();
        QTest::mouseClick(&view, Qt::LeftButton, Qt::NoModifier, openPt2);
        QTRY_COMPARE_WITH_TIMEOUT(openedCardId, quint32(44), 3000);

        // 8. Lock mode: private question is hidden, volume still shows.
        store.setLocked(true);
        svc->pushVolume(50, false);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"volume"_s, 3000);
        QVERIFY(pill.locked());
        QVERIFY(pill.title().isEmpty());
        store.setLocked(false);

        // 9. Restart of taos-pilld: PillClient drops to rest, then automatically re-registers when pilld returns.
        svc.reset();
        srvBus.unregisterService(u"my.taos.Pilld"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!pill.connected(), 3000);
        QCOMPARE(pill.kind(), u"rest"_s);

        Taos::Pilld::PillStore store2;
        store2.setLocked(false);
        auto svc2 = std::make_unique<Taos::Pilld::PillService>(&store2);
        svc2->setTrustedDirs({QCoreApplication::applicationDirPath(), u"/usr/bin"_s, u"/bin"_s});
        QVERIFY(svc2->attach(srvBus));
        QTRY_VERIFY_WITH_TIMEOUT(pill.connected(), 3000);
        svc2->pushVolume(88, false);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"volume"_s, 3000);
        QCOMPARE(pill.percent(), 88);
    }

    void pillPresenceConditionsAndToastOsdSuppression() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        QScreen *primary = QGuiApplication::primaryScreen();
        QVERIFY(primary != nullptr);
        const QString outKey = DockPresence::outputKey(primary->name());

        // Verify DockManager::showsPillIsland() gates for cases 2a-2e:
        Theme theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        ThemeManager themes(&theme, to);
        QVERIFY(themes.start());

        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.engine = u"sway"_s;
        o.swaySocket = tmp.path() + u"/none"_s;
        DockController dock(o);

        PrivateBus pbus;
        QVERIFY2(pbus.start(), "dbus-daemon");
        QDBusConnection srvBus = pbus.connect(u"gate-pill-srv"_s);
        QDBusConnection cliBus = pbus.connect(u"gate-pill-cli"_s);
        QDBusConnection dockBus = pbus.connect(u"dp-srv"_s);
        QDBusConnection clientBus = pbus.connect(u"dp-cli"_s);
        QVERIFY(srvBus.isConnected() && cliBus.isConnected() && dockBus.isConnected() && clientBus.isConnected());

        PillClient pill(cliBus);
        QQmlEngine dummyEngine;
        DockManager dockMgr(&dock, &dummyEngine, &theme, &pill);

        // 2a. taos-pilld not running -> showsPillIsland() is FALSE.
        QVERIFY(!dockMgr.showsPillIsland());

        // Connect taos-pilld -> now showsPillIsland() is TRUE.
        Taos::Pilld::PillStore store;
        store.setLocked(false);
        Taos::Pilld::PillService pillSvc(&store);
        pillSvc.setTrustedDirs({QCoreApplication::applicationDirPath(), u"/usr/bin"_s, u"/bin"_s});
        QVERIFY(pillSvc.attach(srvBus));
        pill.start();
        QTRY_VERIFY_WITH_TIMEOUT(pill.connected(), 3000);
        QVERIFY(dockMgr.showsPillIsland());

        // 2b. Person removed "pill" from dock -> showsPillIsland() is FALSE.
        {
            DockConfig c = dock.settings()->config();
            DockZones::removeItem(&c.zones, u"system"_s, u"pill"_s, nullptr);
            c.zonesSet = true;
            QVERIFY(dock.settings()->replace(c));
            QVERIFY(!dockMgr.showsPillIsland());
            DockZones::addItem(&c.zones, u"system"_s, u"pill"_s, -1, nullptr);
            QVERIFY(dock.settings()->replace(c));
            QVERIFY(dockMgr.showsPillIsland());
        }

        // 2c. Side dock (vertical) -> showsPillIsland() is FALSE.
        QVERIFY(dock.settings()->set(u"position"_s, u"left"_s));
        QVERIFY(!dockMgr.showsPillIsland());
        QVERIFY(dock.settings()->set(u"position"_s, u"bottom"_s));
        QVERIFY(dockMgr.showsPillIsland());

        // 2d. Autohide while hidden -> showsPillIsland() is FALSE.
        QVERIFY(dock.settings()->set(u"autohide"_s, u"true"_s));
        dock.hideNow();
        QVERIFY(!dock.revealed());
        QVERIFY(!dockMgr.showsPillIsland());
        QVERIFY(dock.settings()->set(u"autohide"_s, u"false"_s));
        QVERIFY(dockMgr.showsPillIsland());

        // Now verify ToastManager + BarManager::showOsd follow PillOutputs ONLY (not ActiveOutputs):
        DockPresenceServer presenceSrv(dockBus);
        QVERIFY(presenceSrv.start());
        // Status island present (ActiveOutputs = {outKey}), but NO pill (PillOutputs = {}):
        // Toasts and OSD MUST still show!
        presenceSrv.setActiveOutputs({outKey});
        presenceSrv.setPillOutputs({});

        DockPresenceClient presenceCli(clientBus, 50);
        presenceCli.start();
        QTRY_VERIFY_WITH_TIMEOUT(presenceCli.presentOn(outKey), 3000);
        QVERIFY(!presenceCli.pillPresentOn(outKey));

        ToastSettings tSettings(tmp.path() + u"/notifications.json"_s, false);
        ToastModel tModel(&tSettings);
        ToastController tCtl(&tModel, &tSettings);
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Toasts", &tCtl);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        QQmlEngine toastEngine;
        ToastManager toastMgr(&tCtl, &tSettings, &toastEngine, &presenceCli);
        toastMgr.start();
        QCOMPARE(toastMgr.views().size(), 1);

        BarManager::Options bo;
        bo.theme = &theme;
        bo.osdUrl = QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/Osd.qml")).toString();
        bo.dockPresence = &presenceCli;
        bo.pilldBusName = u"none-pilld"_s;
        BarManager barMgr(bo);
        barMgr.showOsd(u"volume"_s, 60, false);
        QTRY_VERIFY_WITH_TIMEOUT(barMgr.osdVisible(), 3000);

        // Publish PillOutputs = {outKey} -> ToastManager hides view, and new BarManager OSD is suppressed.
        presenceSrv.setPillOutputs({outKey});
        QTRY_VERIFY_WITH_TIMEOUT(presenceCli.pillPresentOn(outKey), 3000);
        QTRY_COMPARE_WITH_TIMEOUT(toastMgr.views().size(), 0, 3000);
        BarManager barMgr2(bo);
        barMgr2.showOsd(u"volume"_s, 60, false);
        QTest::qWait(40);
        QVERIFY(!barMgr2.osdVisible());

        // Unknown notifyId: openCard sets NO override -> views() stays 0.
        toastMgr.openCard(999, outKey);
        QCOMPARE(toastMgr.views().size(), 0);

        // Two notifications of the same app (fd:101 older, fd:102 newer): Open on the older one shows fd:101
        // at row 0, and closing fd:101 while fd:102 is still held restores suppression immediately.
        Toast t1;
        t1.key = u"fd:101"_s; t1.source = u"fd"_s; t1.app = u"Messages"_s; t1.appKey = u"messages"_s;
        t1.summary = u"Older"_s; t1.body = u"First message"_s;
        Toast t2;
        t2.key = u"fd:102"_s; t2.source = u"fd"_s; t2.app = u"Messages"_s; t2.appKey = u"messages"_s;
        t2.summary = u"Newer"_s; t2.body = u"Second message"_s;
        QCOMPARE(tModel.add(t1), Verdict::Show);
        QCOMPARE(tModel.add(t2), Verdict::Show);
        QCOMPARE(tModel.data(tModel.index(0), ToastModel::KeyRole).toString(), u"fd:102"_s);

        toastMgr.openCard(101, outKey);
        QCOMPARE(toastMgr.views().size(), 1);
        QCOMPARE(tModel.data(tModel.index(0), ToastModel::KeyRole).toString(), u"fd:101"_s);

        // Close fd:101 while fd:102 remains held -> suppression resumes immediately (views() == 0).
        tModel.remove(u"fd:101"_s);
        QVERIFY(tModel.contains(u"fd:102"_s));
        QCOMPARE(toastMgr.views().size(), 0);

        // Opening card B on a second output while card A is still held on outKey:
        // pinCard emits pinnedCardClosed(A), so ToastManager clears outKey's override and restores suppression on outKey.
        Toast t3;
        t3.key = u"fd:103"_s; t3.source = u"fd"_s; t3.app = u"Mail"_s; t3.appKey = u"mail"_s;
        t3.summary = u"Second screen card"_s; t3.body = u"Hello"_s;
        QCOMPARE(tModel.add(t3), Verdict::Show);
        QSignalSpy closedSpy(&tModel, &ToastModel::pinnedCardClosed);
        toastMgr.openCard(102, outKey);
        QCOMPARE(toastMgr.views().size(), 1);
        QString pinnedB;
        QVERIFY(tModel.pinCard(103, &pinnedB));
        QCOMPARE(pinnedB, u"fd:103"_s);
        QCOMPARE(closedSpy.count(), 1);
        QCOMPARE(closedSpy.first().first().toString(), u"fd:102"_s);
        // outKey was re-suppressed immediately even though fd:102 is still held in the model.
        QVERIFY(tModel.contains(u"fd:102"_s));
        QCOMPARE(toastMgr.views().size(), 0);
        tModel.remove(u"fd:103"_s);
        tModel.remove(u"fd:102"_s);

        // Real 2a end-to-end path: DockManager with its own DockPresenceServer + DockPresenceClient,
        // pill connected and AT REST -> stop taos-pilld -> pillOutputs becomes empty!
        presenceSrv.stop();
        QDBusConnection dmBus = pbus.connect(u"dm-pres-srv"_s);
        QDBusConnection dmCliBus = pbus.connect(u"dm-pres-cli"_s);
        QVERIFY(dmBus.isConnected() && dmCliBus.isConnected());
        StubNet dmNet;
        StubAudio dmAudio;
        StubBt dmBt;
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock.settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Pill", &pill);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Network", &dmNet);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Audio", &dmAudio);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Bluetooth", &dmBt);
        QQmlEngine dmEngine;
        dmEngine.addImageProvider(u"dockicon"_s, new DockIconProvider(&theme));
        DockManager realMgr(&dock, &dmEngine, &theme, &pill);
        realMgr.setPresenceBus(dmBus);
        realMgr.start();
        DockPresenceClient realCli(dmCliBus, 0);
        realCli.start();
        QCOMPARE(pill.kind(), u"rest"_s);
        QTRY_VERIFY_WITH_TIMEOUT(realCli.pillPresentOn(outKey), 3000);
        // Kill taos-pilld while pill is AT REST -> PillClient emits changed() -> DockManager clears PillOutputs!
        srvBus.unregisterService(u"my.taos.Pilld"_s);
        QTRY_VERIFY_WITH_TIMEOUT(!pill.connected(), 3000);
        QTRY_VERIFY_WITH_TIMEOUT(realCli.pillOutputs().isEmpty(), 3000);
    }
};

QTEST_MAIN(DockPillTest)
#include "test_dockpill.moc"
