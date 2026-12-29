// SPDX-License-Identifier: AGPL-3.0-or-later
// The dock's warning when a plan's window is nearly used up, and the note when it is back. It goes out the way the
// pill timer's does (org.freedesktop.Notifications, so Do Not Disturb and the pill apply).
//
// One warning per window: a window is (tool, bucket, kind, reset), and the reset may move by up to 300 s as the
// controller merges readings. It is remembered in a small file, so a restart of the dock does not repeat it, and only
// once the notification was accepted. Nothing is sent while the dock is locked, and no warning comes from a figure
// older than kOldAfterS. It is back when the reset the warning named has passed, or a fresh reading of the same window
// has more left again; a plan that merely vanished says nothing.
#pragma once
#include <QDBusConnection>
#include <QList>
#include <QObject>
#include <QSet>
#include <QString>

#include "ailimits.h"

class DockMetrics;

class LimitsWarner : public QObject {
    Q_OBJECT
public:
    static constexpr qint64 kSameResetS = 300;   // the controller's own tolerance
    static constexpr qint64 kLateS = 86400;      // a "back" note a day late is dropped instead

    LimitsWarner(DockMetrics *metrics, const QDBusConnection &bus, const QString &path, QObject *parent = nullptr);
    static QString defaultPath();

private:
    struct Warned {
        QString tool, bucket, name;
        bool week = false;
        qint64 resetsAt = 0;
    };
    void check();
    void load();
    void save() const;
    void send(const Warned &w, const QString &summary, const QString &body, bool back);
    static QString keyOf(const Warned &w);

    DockMetrics *m_metrics;
    QDBusConnection m_bus;
    QString m_path;
    QList<Warned> m_warned;
    QSet<QString> m_sending;   // no second notification while one is on its way
};
