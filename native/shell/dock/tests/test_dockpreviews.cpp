// SPDX-License-Identifier: AGPL-3.0-or-later
// Window previews on the drawn dock: Dock.qml and the panel's own surface under the pointer and the keys, a fake
// `taos-window` recording what reaches the engine, and on a private bus a lock screen and KWin's ScreenShot2 with
// made-up windows. No real window is ever looked at.
#include <QAccessible>
#include <QDir>
#include <QFile>
#include <QIcon>
#include <QPainter>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>
#include <sys/resource.h>

#include "dockcontroller.h"
#include "dockpreviews_fakes.h"
#include "fakescreensaver.h"
#include "iconprovider.h"
#include "theme.h"
#include "thememanager.h"
#include "windowpreviews.h"
#include "windowpreviews_surface.h"

static QString shotApps(const QString &dir);

class DockPreviews : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    PrivateBus bus;
    std::unique_ptr<FakeScreenSaver> saver;
    std::unique_ptr<FakeShot> shot;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    DockController *dock = nullptr;
    QQmlEngine *engine = nullptr;
    QQuickView *view = nullptr;
    WindowPreviews *previews = nullptr;
    PreviewSurface *surface = nullptr;
    QDBusConnection service = QDBusConnection(QString());

    static WindowInfo win(int id, const char *app, const QString &title, bool focused = false, bool min = false) {
        WindowInfo w; w.id = id; w.appId = QString::fromLatin1(app); w.title = title; w.focused = focused; w.minimised = min;
        w.workspace = QStringLiteral("1"); w.floating = true; w.handle = QStringLiteral("{uuid-%1}").arg(id); return w;
    }
    QVector<WindowInfo> usual() {
        return {win(1, "foot", QStringLiteral("notes")), win(2, "foot", QStringLiteral("build log")),
                win(3, "foot", QStringLiteral("shell"), false, true), win(4, "chromium", QStringLiteral("Weather"), true)};
    }
    void writeWindows(const QVector<WindowInfo> &w) {
        QFile f(tmp.path() + QStringLiteral("/windows.json"));
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(WindowJson::toJson(w));
    }
    void setWindows(const QVector<WindowInfo> &w) {
        writeWindows(w);
        dock->engine()->refresh();
        QTRY_COMPARE(dock->model()->windows().size(), w.size());
        QTRY_VERIFY(!w.size() || dock->model()->windows().first().title == w.first().title);
        QTest::qWait(40);
    }
    QStringList calls() {
        QFile f(tmp.path() + QStringLiteral("/calls.log"));
        if (!f.open(QIODevice::ReadOnly)) return {};
        return QString::fromUtf8(f.readAll()).split(QLatin1Char('\n'), Qt::SkipEmptyParts);
    }
    void setConfig(const QByteArray &extra) {
        QFile f(tmp.path() + QStringLiteral("/dock.json"));
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write("{\"pinned\":[\"foot\",\"chromium\",\"my.taos.files\"]" + (extra.isEmpty() ? QByteArray() : "," + extra) + "}");
        f.close();
        dock->settings()->reload();
        QTest::qWait(60);
    }
    static QQuickItem *findName(QQuickItem *i, const QString &name) {
        if (!i) return nullptr;
        if (i->objectName() == name && i->isVisible()) return i;
        for (QQuickItem *c : i->childItems()) if (QQuickItem *f = findName(c, name)) return f;
        return nullptr;
    }
    int rowOf(const QString &app) {
        const auto &items = dock->model()->items();
        for (int i = 0; i < items.size(); ++i) if (items[i].desktopId == app) return i;
        return -1;
    }
    QQuickItem *icon(const QString &app) {
        const int row = rowOf(app);
        return row < 0 ? nullptr : findName(view->rootObject(), QStringLiteral("dock-item:") + dock->model()->items()[row].key);
    }
    static QPoint middle(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
    void over(const QString &app) {
        QQuickItem *i = icon(app);
        QVERIFY2(i, qPrintable(app));
        QTest::mouseMove(view, middle(i) - QPoint(2, 0));
        QTest::mouseMove(view, middle(i));
    }
    void leaveDock() { QEvent e(QEvent::Leave); QCoreApplication::sendEvent(view, &e); }
    QQuickView *panel() const { return surface->view(); }
    QQuickItem *inPanel(const QString &name) { return panel() ? findName(panel()->rootObject(), name) : nullptr; }
    void onPanel(const QString &name) {
        QTRY_VERIFY2(inPanel(name), qPrintable(name));
        const QPoint p = middle(inPanel(name));
        QTest::mouseMove(panel(), p - QPoint(1, 1));
        QTest::mouseMove(panel(), p);
    }
    void clickPanel(const QString &name, Qt::MouseButton b = Qt::LeftButton) {
        onPanel(name);
        QTRY_VERIFY(inPanel(name));
        QTest::mouseClick(panel(), b, Qt::NoModifier, middle(inPanel(name)));
    }
    void openOn(const QString &app) {
        over(app);
        QTRY_VERIFY(previews->isOpen());
        QTRY_VERIFY(panel());
        QTest::qWait(30);
    }
    void reset() {
        previews->dismiss();
        leaveDock();
        dock->releaseKeyboard();
        saver->set(false, service);
        shot->refuse = false;
        shot->delayMs = 0;
        setConfig("\"previewDelay\":120");
        setWindows(usual());
        QTest::qWait(80);
        shot->asked.clear();
        QFile::remove(tmp.path() + QStringLiteral("/calls.log"));
    }

private slots:
    void initTestCase() {
        QVERIFY2(bus.start(), "dbus-daemon");
        service = bus.connect(QStringLiteral("previews-service"));
        saver = std::make_unique<FakeScreenSaver>();
        QVERIFY(service.registerService(QStringLiteral("org.freedesktop.ScreenSaver")));
        QVERIFY(service.registerObject(QStringLiteral("/org/freedesktop/ScreenSaver"), saver.get(), QDBusConnection::ExportAllSlots | QDBusConnection::ExportAllSignals));
        shot = std::make_unique<FakeShot>();
        QVERIFY(shot->serve(service));
        const QString t = tmp.path();
        QFile s(t + QStringLiteral("/taos-window"));
        QVERIFY(s.open(QIODevice::WriteOnly));
        s.write("#!/bin/sh\n[ \"$1\" = list ] && { cat " + t.toLocal8Bit() + "/windows.json; exit 0; }\n[ \"$1\" = subscribe ] && exec sleep 600\n"
                "[ \"$1\" = spaces ] && { echo '[]'; exit 0; }\necho \"$@\" >> " + t.toLocal8Bit() + "/calls.log\n");
        s.close();
        s.setPermissions(QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.appearancePath = t + QStringLiteral("/appearance.json");
        to.pinnedVariant = qEnvironmentVariable("TAOS_THEME_VARIANT");
        themes = new ThemeManager(theme, to);
        QVERIFY(themes->start());
        DockController::Options o;
        o.configPath = t + QStringLiteral("/dock.json");
        o.modePath = t + QStringLiteral("/desktop.json");
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        if (qEnvironmentVariableIsSet("TAOS_PREVIEW_SHOTS")) o.appDirs = {shotApps(t)};
        o.watch = false;
        o.engine = QStringLiteral("cli");
        o.cliProgram = t + QStringLiteral("/taos-window");
        writeWindows({});
        dock = new DockController(o);
        previews = new WindowPreviews(dock, bus.connect(QStringLiteral("previews-client")));
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Previews", previews);
        engine = new QQmlEngine;
        engine->addImageProvider(QStringLiteral("dockicon"), new DockIconProvider(theme));
        engine->addImageProvider(QStringLiteral("dockpreview"), new PreviewImages(previews->store()));
        surface = new PreviewSurface(previews, dock, engine, theme);
        view = new QQuickView(engine, nullptr);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
        QVERIFY2(view->status() == QQuickView::Ready, qPrintable(view->errors().value(0).toString()));
        dock->start();
        view->resize(dock->layout().surface);
        view->show();
        QVERIFY(QTest::qWaitForWindowExposed(view));
        setConfig("\"previewDelay\":120");
        setWindows(usual());
        view->resize(dock->layout().surface);
    }
    void cleanupTestCase() { delete surface; delete view; delete engine; delete previews; delete dock; delete themes; delete theme; }
    void init() { reset(); }
    void pictures();   // dockpreviews_shots.inc, only with TAOS_PREVIEW_SHOTS
    void cost();       // the dock's own side with ten 1920x1080 windows, only with TAOS_PREVIEW_COST

    void idleDockAsksForNoPicture() {
        QTest::qWait(700);
        QVERIFY(!panel());
        QCOMPARE(shot->asked.size(), 0);
    }
    void restingOpensOnePanelAfterTheDelay() {
        QSignalSpy tip(dock, &DockController::tipRequested);
        setConfig("\"previewDelay\":400");
        over(QStringLiteral("foot"));
        QTest::qWait(200);
        QVERIFY2(!previews->isOpen(), "opened before the delay");
        QTRY_VERIFY_WITH_TIMEOUT(previews->isOpen(), 1500);
        QTRY_VERIFY(panel());
        for (int id : {1, 2, 3}) QTRY_VERIFY(inPanel(QStringLiteral("dock-preview:%1").arg(id)));
        QVERIFY(!inPanel(QStringLiteral("dock-preview:4")));
        QTest::qWait(400);
        QCOMPARE(tip.count(), 0);   // the panel stands in for the tooltip
    }
    void anAppWithoutWindowsKeepsItsTip() {
        QSignalSpy tip(dock, &DockController::tipRequested);
        over(QStringLiteral("my.taos.files"));
        QTRY_COMPARE_WITH_TIMEOUT(tip.count(), 1, 1500);
        QVERIFY(!previews->isOpen());
    }
    void theNextAppChangesThePanelAtOnce() {
        setConfig("\"previewDelay\":600");
        openOn(QStringLiteral("foot"));
        over(QStringLiteral("chromium"));
        QTest::qWait(30);
        QVERIFY(previews->isOpen());
        QVERIFY2(inPanel(QStringLiteral("dock-preview:4")), "not the next app's window at once");
        QVERIFY(!inPanel(QStringLiteral("dock-preview:1")));
    }
    void theWayToThePanelKeepsItAndLeavingBothClosesIt() {
        openOn(QStringLiteral("foot"));
        leaveDock();
        QTest::qWait(150);
        QVERIFY2(previews->isOpen(), "closed on the way");
        onPanel(QStringLiteral("dock-preview:1"));
        QTest::qWait(600);
        QVERIFY2(previews->isOpen(), "closed under the pointer");
        QEvent e(QEvent::Leave);
        QCoreApplication::sendEvent(panel(), &e);
        QVERIFY2(previews->isOpen(), "closed without a grace");
        QTRY_VERIFY_WITH_TIMEOUT(!previews->isOpen(), 1500);
        QVERIFY(!panel());
    }
    void thePanelReachesTheDockAndStaysOnTheScreen() {
        openOn(QStringLiteral("foot"));
        const QSize screen = view->screen()->size();
        const QRect g = surface->geometry();
        QVERIFY(QRect(QPoint(0, 0), screen).contains(g));
        QCOMPARE(g.bottom() + 1, dock->layout().surfacePos(screen).y() + dock->layout().strip.y());
    }
    void manyWindowsStayOnTheScreen() {
        QVector<WindowInfo> many;
        for (int i = 1; i <= 24; ++i) many << win(i, "foot", QStringLiteral("window %1").arg(i));
        setWindows(many);
        openOn(QStringLiteral("foot"));
        QVERIFY(QRect(QPoint(0, 0), view->screen()->size()).contains(surface->geometry()));
        dock->handleCommand(QStringLiteral("focus"));
    }
    void aLongTitleIsCutButReadInFull() {
        const QString title = QStringLiteral("A very long title ").repeated(12);
        setWindows({win(1, "foot", title)});
        openOn(QStringLiteral("foot"));
        QTRY_VERIFY(inPanel(QStringLiteral("dock-preview:1")));
        QQuickItem *t = inPanel(QStringLiteral("dock-preview-title:1"));
        QVERIFY(t && t->property("truncated").toBool());
        QAccessibleInterface *a = QAccessible::queryAccessibleInterface(inPanel(QStringLiteral("dock-preview:1")));
        QVERIFY(a && a->text(QAccessible::Name).contains(title.trimmed()));
    }
    void aClickBringsTheWindowForwardAlsoAMinimisedOne() {
        openOn(QStringLiteral("foot"));
        clickPanel(QStringLiteral("dock-preview:3"));
        QTRY_COMPARE(calls(), QStringList{QStringLiteral("focus 3")});
        QVERIFY(!previews->isOpen());
    }
    void closeEndsOnlyThatWindowAndTheLastClosesThePanel() {
        openOn(QStringLiteral("foot"));
        onPanel(QStringLiteral("dock-preview:2"));
        clickPanel(QStringLiteral("dock-preview-close:2"));
        QTRY_COMPARE(calls(), QStringList{QStringLiteral("close 2")});
        setWindows({win(1, "foot", QStringLiteral("notes")), win(3, "foot", QStringLiteral("shell"), false, true)});
        QVERIFY(previews->isOpen());
        QTRY_VERIFY(!inPanel(QStringLiteral("dock-preview:2")));
        QVERIFY(inPanel(QStringLiteral("dock-preview:1")));
        clickPanel(QStringLiteral("dock-preview:1"), Qt::MiddleButton);
        QTRY_COMPARE(calls().last(), QStringLiteral("close 1"));
        setWindows({});
        QTRY_VERIFY(!previews->isOpen());
    }
    void picturesComeFromKWinAndOnlyWhileOpen() {
        openOn(QStringLiteral("foot"));
        QTRY_COMPARE(previews->pictures().size(), 3);   // the minimised one too
        QCOMPARE(previews->store()->size(), 3);
        QTRY_VERIFY(inPanel(QStringLiteral("dock-preview-picture:1")));
        QVERIFY(shot->asked.contains(QStringLiteral("{uuid-1}")));
        previews->dismiss();
        QCOMPARE(previews->store()->size(), 0);
        QVERIFY(previews->pictures().isEmpty());
        const int n = shot->asked.size();
        QTest::qWait(WindowPreviews::kRefreshMs + 300);
        QCOMPARE(shot->asked.size(), n);
    }
    void noPictureSourceGivesTheIcon() {
        shot->refuse = true;
        openOn(QStringLiteral("foot"));
        QTest::qWait(300);
        QVERIFY(previews->pictures().isEmpty());
        QCOMPARE(shot->asked.size(), 1);   // refused once is refused: not asked again for every window
        QVERIFY(inPanel(QStringLiteral("dock-preview-icon:1")));
        QVERIFY(inPanel(QStringLiteral("dock-preview-icon:3")));
    }
    void aWindowThatAsksNotToBeCapturedShowsItsIcon() {
        QVector<WindowInfo> w = usual();
        w[1].noCapture = true;
        w[1].title = QStringLiteral("private");
        setWindows(w);
        openOn(QStringLiteral("foot"));
        QTRY_COMPARE(previews->pictures().size(), 2);
        QTest::qWait(200);
        QVERIFY(!shot->asked.contains(QStringLiteral("{uuid-2}")));
        QVERIFY(inPanel(QStringLiteral("dock-preview-icon:2")));
    }
    void aLatePictureIsDropped() {
        shot->delayMs = 400;
        openOn(QStringLiteral("foot"));
        QTRY_VERIFY(shot->asked.size() > 0);
        previews->dismiss();
        QTest::qWait(700);
        QCOMPARE(previews->store()->size(), 0);
    }
    void aLockedScreenShowsNothingAndDropsEveryPicture() {
        openOn(QStringLiteral("foot"));
        QTRY_COMPARE(previews->pictures().size(), 3);
        saver->set(true, service);
        QTRY_VERIFY(!previews->isOpen());
        QCOMPARE(previews->store()->size(), 0);
        QVERIFY(!panel());
        leaveDock();
        shot->asked.clear();
        over(QStringLiteral("foot"));
        QTest::qWait(500);
        QVERIFY(!previews->isOpen());
        QCOMPARE(shot->asked.size(), 0);
    }
    void aFullScreenWindowAMenuOrADragShowsNoPanel() {
        QVector<WindowInfo> w = usual();
        w[3].fullscreen = true;
        setWindows(w);
        over(QStringLiteral("foot"));
        QTest::qWait(500);
        QVERIFY2(!previews->isOpen(), "over a full screen window");
        setWindows(usual());
        leaveDock();
        openOn(QStringLiteral("foot"));
        dock->openMenu(rowOf(QStringLiteral("foot")), 10, 10);
        QVERIFY2(!previews->isOpen(), "beside a menu");
        dock->closeMenu();
        leaveDock();
        QQuickItem *i = icon(QStringLiteral("foot"));
        QTest::mousePress(view, Qt::LeftButton, Qt::NoModifier, middle(i));
        QTest::mouseMove(view, middle(i) + QPoint(30, 0));
        QTest::qWait(500);
        QVERIFY2(!previews->isOpen(), "while an icon is dragged");
        QTest::mouseRelease(view, Qt::LeftButton, Qt::NoModifier, middle(i) + QPoint(30, 0));
    }
    void anAutoHidingDockStaysWhileThePanelIsOpen() {
        setConfig("\"previewDelay\":120,\"autohide\":true");
        dock->reveal();
        QTest::qWait(300);
        openOn(QStringLiteral("foot"));
        leaveDock();
        dock->hideNow();
        onPanel(QStringLiteral("dock-preview:1"));
        QTest::qWait(900);
        QVERIFY2(dock->revealed(), "the dock hid under an open panel");
        previews->dismiss();
        QTRY_VERIFY_WITH_TIMEOUT(!dock->revealed(), 2500);
    }
    void theKeyboardOpensWalksChoosesClosesAndGoesBack() {
        dock->handleCommand(QStringLiteral("focus"));
        const int row = rowOf(QStringLiteral("foot"));
        view->rootObject()->setProperty("focusIndex", row);
        QTest::keyClick(view, Qt::Key_Up);
        QTRY_VERIFY(previews->isOpen() && panel());
        QVERIFY(previews->keyboard());
        QCOMPARE(previews->current(), 0);
        QTest::keyClick(view, Qt::Key_Right);
        QCOMPARE(previews->current(), 1);
        QCOMPARE(view->rootObject()->property("focusIndex").toInt(), row);   // the dock's cursor does not move
        QTest::keyClick(view, Qt::Key_Delete);
        QTRY_COMPARE(calls(), QStringList{QStringLiteral("close 2")});
        QTest::keyClick(view, Qt::Key_Escape);
        QVERIFY(!previews->isOpen());
        QVERIFY2(dock->keyboardActive(), "Escape left the dock too");
        QCOMPARE(view->rootObject()->property("focusIndex").toInt(), row);
        QTest::keyClick(view, Qt::Key_Up);
        QTRY_VERIFY(previews->isOpen());
        QTest::keyClick(view, Qt::Key_Return);
        QTRY_COMPARE(calls().last(), QStringLiteral("focus 1"));
        QVERIFY(!previews->isOpen());
        QVERIFY(!dock->keyboardActive());
    }
    void switchedOffOrBroken() {
        setConfig("\"previews\":false,\"previewDelay\":120");
        over(QStringLiteral("foot"));
        QTest::qWait(500);
        QVERIFY(!previews->isOpen());
        leaveDock();
        setConfig("\"previews\":\"maybe\",\"previewDelay\":\"soon\"");
        QVERIFY(dock->settings()->previews());
        QCOMPARE(dock->settings()->previewDelay(), 450);
        over(QStringLiteral("foot"));
        QTRY_VERIFY_WITH_TIMEOUT(previews->isOpen(), 1500);
    }
};

#include "dockpreviews_shots.inc"

int main(int argc, char **argv) {
    if (!qEnvironmentVariable("QT_QPA_PLATFORM").startsWith(QLatin1String("offscreen"))) qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    if (qEnvironmentVariableIsSet("TAOS_PREVIEW_SHOTS")) {
        QIcon::setThemeSearchPaths({QStringLiteral(TAOS_DOCK_ICONS)});
        QIcon::setThemeName(QStringLiteral("hicolor"));
    }
    DockPreviews t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_dockpreviews.moc"
