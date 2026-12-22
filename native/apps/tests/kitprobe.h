// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Loads a QML snippet against the real shared module, in a real window, and grabs it.
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QtTest>
#include <memory>

#include "taosqt/appcontext.h"
#include "taosqt/session.h"

struct KitProbe
{
    Taos::Session session;
    Taos::AppContext ctx{&session, QStringLiteral("my.taos.kit-probe")};
    QQmlEngine engine;

    KitProbe()
    {
        engine.addImportPath(QStringLiteral("qrc:/taos/qml"));
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &ctx);
    }
    std::unique_ptr<QObject> make(const QString &qml)
    {
        QQmlComponent c(&engine);
        const QString head = QStringLiteral("import QtQuick\nimport QtQuick.Window\nimport QtQuick.Layouts\nimport Taos.Apps 1.0\n");
        c.setData((head + qml).toUtf8(), QUrl(QStringLiteral("qrc:/probe.qml")));
        std::unique_ptr<QObject> o(c.create());
        if (!o)
            qWarning().noquote() << c.errorString();
        return o;
    }
    /// A shown window of the given size holding `body`.
    std::unique_ptr<QQuickWindow> window(int w, int h, const QString &body)
    {
        auto o = make(QStringLiteral("Window { width: %1; height: %2; color: \"white\"\n%3\n}").arg(w).arg(h).arg(body));
        auto *win = qobject_cast<QQuickWindow *>(o.get());
        if (!win)
            return nullptr;
        o.release();
        win->show();
        if (!QTest::qWaitForWindowExposed(win))
            qWarning("window not exposed");
        QTest::qWait(30);
        return std::unique_ptr<QQuickWindow>(win);
    }
};

/// The item with this objectName anywhere in the visual tree (a window's children are not its QObject children).
inline QQuickItem *itemNamed(QQuickItem *root, const QString &name)
{
    if (!root || root->objectName() == name)
        return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *r = itemNamed(c, name))
            return r;
    return nullptr;
}

/// The box around every pixel that differs from the top-right background pixel.
inline QRect inkRect(const QImage &img)
{
    const QRgb bg = img.pixel(img.width() - 1, img.height() - 1);
    QRect r;
    for (int y = 0; y < img.height(); ++y)
        for (int x = 0; x < img.width(); ++x)
            if (img.pixel(x, y) != bg)
                r |= QRect(x, y, 1, 1);
    return r;
}
