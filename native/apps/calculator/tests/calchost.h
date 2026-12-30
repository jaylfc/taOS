// SPDX-License-Identifier: AGPL-3.0-or-later
// The real Main.qml, signed out (no controller anywhere), and what the tests read from it.
#pragma once
#include "apphost.h"

struct CalcHost {
    std::unique_ptr<AppHost> host;
    QQuickWindow *win = nullptr;

    bool open(int w, int h)
    {
        win = nullptr;
        host.reset(new AppHost(QUrl(QStringLiteral("http://127.0.0.1:1")), QStringLiteral("nobody"),
                               QStringLiteral("nothing"), QStringLiteral("my.taos.calculator")));
        win = host->load(QStringLiteral("qrc:/my.taos.calculator/Main.qml"));
        if (!win)
            return false;
        win->resize(w, h);
        win->requestActivate();
        return waitFor([&] { return win->width() == w && win->height() == h; }) && (QTest::qWait(120), true);
    }
    QQuickItem *item(const QString &name) const
    {
        return findItem(win->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    QString text(const QString &name) const
    {
        auto *i = item(name);
        return i ? i->property("text").toString() : QStringLiteral("<not shown>");
    }
    QRectF rect(const QString &name) const
    {
        auto *i = item(name);
        return i ? i->mapRectToScene(QRectF(0, 0, i->width(), i->height())) : QRectF();
    }
    void type(const QString &text) const
    {
        for (const QChar c : text)
            QTest::keyClick(win, c.toLatin1());
    }
    bool click(const QString &name, Qt::MouseButton button = Qt::LeftButton) const
    {
        if (!waitFor([&] { return !rect(name).isEmpty(); }, 3000))
            return false;
        QTest::mouseClick(win, button, {}, rect(name).center().toPoint());
        QTest::qWait(10);
        return true;
    }
};
