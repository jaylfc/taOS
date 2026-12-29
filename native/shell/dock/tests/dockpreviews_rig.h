// SPDX-License-Identifier: AGPL-3.0-or-later
// The drawn dock and its panel, with made-up windows: what test_dockpreviews.cpp stands on.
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
};
