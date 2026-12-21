// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QNetworkAccessManager>
#include <QObject>
#include <QTimer>

// The two live readouts of the dock's zone items. Both live outside the model (it stays derived) and both report an
// unknown value as -1, which the dock shows as no badge, never as 0.

// The Downloads folder: how many visible entries it holds and the newest one. Pushed by a folder watch, no polling.
class DownloadsWatch : public QObject {
    Q_OBJECT
public:
    explicit DownloadsWatch(const QString &dir = QString(), QObject *parent = nullptr);   // empty: the XDG download folder
    int count() const { return m_count; }
    QString newest() const { return m_newest; }
    QString dir() const { return m_dir; }
    void rescan();
signals:
    void changed(int count, const QString &newest);
private:
    QString m_dir, m_newest;
    int m_count = -1;
    QFileSystemWatcher m_watch;
    QTimer m_debounce;
};

// The unread notification count of the person's controller: GET /api/notifications/count with the desktop session
// ($XDG_RUNTIME_DIR/taos/session, the file the native apps and taos-notifyd use; owner only, mode 0600, never a link).
// Asked when the dock starts and every 30 s; no session, a refusal or no answer is "unknown".
class NotifyCountSource : public QObject {
    Q_OBJECT
public:
    explicit NotifyCountSource(QObject *parent = nullptr);
    void start();
    void refresh();
    // The count in the route's answer (`data-count='N'`); -1 when the body is not that answer.
    static int parse(const QByteArray &body);
signals:
    void changed(int count);
private:
    QNetworkAccessManager m_net;
    QTimer m_timer;
    int m_count = -1;
    bool m_inflight = false;
    void set(int n) { if (n != m_count) { m_count = n; emit changed(n); } }
};
