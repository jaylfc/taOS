// SPDX-License-Identifier: AGPL-3.0-or-later
// The drawn dock and its panel, with made-up windows: what test_dockpreviews.cpp and its limits test stand on.
#pragma once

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

struct PreviewRig {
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
    // The bus with its lock screen and KWin, the dock and the panel. `appDir`: other desktop files than the fixtures.
    void start(const QString &appDir = QString()) {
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
        o.appDirs = {appDir.isEmpty() ? QStringLiteral(TAOS_DOCK_FIXTURES "/applications") : appDir};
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
    void stop() { delete surface; delete view; delete engine; delete previews; delete dock; delete themes; delete theme; }
    void reset() {
        previews->dismiss();
        leaveDock();
        dock->releaseKeyboard();
        saver->set(false, service);
        shot->refuse = false;
        shot->delayMs = 0;
        shot->cut = 0;
        setConfig("\"previewDelay\":120");
        setWindows(usual());
        QTest::qWait(80);
        shot->asked.clear();
        QFile::remove(tmp.path() + QStringLiteral("/calls.log"));
    }
};
