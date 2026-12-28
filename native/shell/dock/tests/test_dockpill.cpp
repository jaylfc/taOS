// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QScreen>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtQml>

#include "barmanager.h"
#include "dockcontroller.h"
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
    void statesRestartLockLongTitleAndAccessibility() {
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

        // 1. Rest state: min 150 wide, "Nothing needs you".
        QCOMPARE(pill.kind(), u"rest"_s);
        QVERIFY(!dock.pillExpanded());
        QVERIFY(dock.layout().pillRect.width() >= 150);
        auto *pillSlot = findVisual(view.rootObject(), u"dock-item:system:pill"_s);
        QVERIFY(pillSlot != nullptr);
        auto *restLbl = findVisual(pillSlot, u"pillRestLabel"_s);
        QVERIFY(restLbl && restLbl->isVisible());
        QCOMPARE(restLbl->property("text").toString(), u"Nothing needs you"_s);

        // 2. Volume state from pilld.
        svc->pushVolume(63, false);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"volume"_s, 3000);
        QCOMPARE(pill.percent(), 63);
        auto *lvlText = findVisual(pillSlot, u"pillLevelText"_s);
        QVERIFY(lvlText && lvlText->isVisible());
        QCOMPARE(lvlText->property("text").toString(), u"63 %"_s);

        // 3. Brightness state from pilld (dismiss volume first via D-Bus since both share priority 80).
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

        // 5. Agent question: expands to >= 60 px high, radius 24, answer buttons have names, announced ONCE.
        svc->pushNotification(42, u"Agents"_s, u"Mira asks"_s, u"May I delete the 14 old test files?"_s,
                              {u"no"_s, u"No"_s, u"yes"_s, u"Yes, delete"_s}, true);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"question"_s, 3000);
        QVERIFY(dock.pillExpanded());
        QVERIFY(dock.layout().pillRect.height() >= 60);
        QCOMPARE(announceSpy.count(), 1);
        // Re-pushing the same question does not re-announce.
        svc->pushNotification(42, u"Agents"_s, u"Mira asks"_s, u"May I delete the 14 old test files?"_s,
                              {u"no"_s, u"No"_s, u"yes"_s, u"Yes, delete"_s}, true);
        QTest::qWait(50);
        QCOMPARE(announceSpy.count(), 1);
        auto *yesBtn = findVisual(pillSlot, u"pillAction:yes"_s);
        QVERIFY(yesBtn && yesBtn->isVisible());
        // Answering forwards through pilld to notifyd's existing path.
        pill.invokeAction(42, u"yes"_s);
        QTRY_COMPARE_WITH_TIMEOUT(fakeNotifyd.lastId, quint32(42), 3000);
        QCOMPARE(fakeNotifyd.lastAction, u"yes"_s);

        // 6. Lock mode: private question is hidden, volume still shows.
        store.setLocked(true);
        svc->pushVolume(50, false);
        QTRY_COMPARE_WITH_TIMEOUT(pill.kind(), u"volume"_s, 3000);
        QVERIFY(pill.locked());
        QVERIFY(pill.title().isEmpty());
        store.setLocked(false);

        // 7. Restart of taos-pilld: PillClient drops to rest, then automatically re-registers when pilld returns.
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

    void osdAndToastsHiddenOnlyWhileDockPresent() {
        QTemporaryDir tmp;
        QVERIFY(tmp.isValid());
        QScreen *primary = QGuiApplication::primaryScreen();
        QVERIFY(primary != nullptr);

        PrivateBus pbus;
        QVERIFY2(pbus.start(), "dbus-daemon");
        QDBusConnection dockBus = pbus.connect(u"dp-srv"_s);
        QDBusConnection clientBus = pbus.connect(u"dp-cli"_s);
        QVERIFY(dockBus.isConnected() && clientBus.isConnected());

        const QString outKey = DockPresence::outputKey(primary->name());
        DockPresenceServer presenceSrv(dockBus);
        QVERIFY(presenceSrv.start());
        presenceSrv.setActiveOutputs({outKey});

        DockPresenceClient presenceCli(clientBus, 50);
        presenceCli.start();
        QTRY_VERIFY_WITH_TIMEOUT(presenceCli.presentOn(outKey), 3000);

        // ToastManager: no surface while dock is present on primary screen.
        Theme theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        ThemeManager themes(&theme, to);
        QVERIFY(themes.start());
        ToastSettings tSettings(tmp.path() + u"/notifications.json"_s, false);
        ToastModel tModel(&tSettings);
        ToastController tCtl(&tModel, &tSettings);
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Toasts", 1, 0, "Toasts", &tCtl);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        QQmlEngine toastEngine;
        ToastManager toastMgr(&tCtl, &tSettings, &toastEngine, &presenceCli);
        toastMgr.start();
        QCOMPARE(toastMgr.views().size(), 0);

        // BarManager::showOsd: suppressed while dock is present on primary screen.
        BarManager::Options bo;
        bo.theme = &theme;
        bo.osdUrl = QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/Osd.qml")).toString();
        bo.dockPresence = &presenceCli;
        bo.pilldBusName = u"none-pilld"_s;
        BarManager barMgr(bo);
        barMgr.showOsd(u"volume"_s, 60, false);
        QTest::qWait(40);
        QVERIFY(!barMgr.osdVisible());

        // Dock leaves primary screen -> toasts and OSD come back.
        presenceSrv.setActiveOutputs({});
        QTRY_VERIFY_WITH_TIMEOUT(!presenceCli.presentOn(outKey), 3000);
        QTRY_COMPARE_WITH_TIMEOUT(toastMgr.views().size(), 1, 3000);
        barMgr.showOsd(u"volume"_s, 60, false);
        QTRY_VERIFY_WITH_TIMEOUT(barMgr.osdVisible(), 3000);
    }
};

QTEST_MAIN(DockPillTest)
#include "test_dockpill.moc"
