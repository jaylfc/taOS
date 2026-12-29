// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The window list of the session, as the window bridge publishes it (org.taos.KWinBridge: Get and Changed).
// Every call is asynchronous. No bridge means "unknown", which is not the same as "no window".
#include <QDBusConnection>
#include <QList>
#include <QObject>
#include <optional>

struct TrackedWindow {
    QString uuid, appId, resClass, location, output;
    qint64 pid = 0;
    bool focused = false, dialog = false, isPrivate = false;
};

class WindowTracker : public QObject {
    Q_OBJECT
public:
    explicit WindowTracker(const QDBusConnection &bus, QObject *parent = nullptr);
    void start();
    bool known() const { return m_known; }
    const QList<TrackedWindow> &windows() const { return m_windows; }
    std::optional<TrackedWindow> focused() const;
    // A bridge verb ("focus", "close", "minimise") on one window.
    void verb(const QString &name, const QString &uuid);
    static QList<TrackedWindow> parse(const QByteArray &json, bool *ok);

signals:
    void changed();

private slots:
    void refresh();
    void onOwnerChanged(const QString &name, const QString &oldOwner, const QString &newOwner);

private:
    void forget();
    QDBusConnection m_bus;
    QList<TrackedWindow> m_windows;
    bool m_known = false;
    quint64 m_asked = 0;
};
