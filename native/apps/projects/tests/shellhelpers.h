// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the tab shell test uses to drive the window and the fake controller.
#include "apphost.h"

using namespace Qt::StringLiterals;

inline QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(u"127.0.0.1"_s, port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all;
}
inline QJsonObject jsonOf(const QByteArray &raw) { return QJsonDocument::fromJson(raw.mid(raw.indexOf("\r\n\r\n") + 4)).object(); }
inline QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
inline QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
}
inline QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
inline void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }
// The first of `names` on screen once it has stopped moving: a row that was just rebuilt is laid out a frame later.
inline QQuickItem *steady(QQuickWindow *w, const QStringList &names)
{
    QQuickItem *item = nullptr;
    QPoint last(-1, -1);
    const bool ok = waitFor([&] {
        item = nullptr;
        for (const QString &n : names)
            if (!item)
                item = shown(w, n);
        if (!item)
            return false;
        const QPoint now = centre(item);
        const bool still = now == last;
        last = now;
        QTest::qWait(60);
        return still;
    });
    return ok ? item : nullptr;
}

inline const QStringList kAll{u"overview"_s, u"files"_s, u"messages"_s, u"lists"_s, u"notes"_s, u"routines"_s,
                       u"decisions"_s, u"activity"_s, u"members"_s, u"settings"_s, u"canvas"_s, u"timeline"_s};
