// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusInterface>
#include <QDBusObjectPath>
#include <QObject>
#include <QSignalSpy>
#include <QStringList>
#include <QVariantMap>

// PrivateBus is defined in bar/tests/fakebus.h - we include it
#include "../../../bar/tests/fakebus.h"

// Fake StatusNotifierItem for testing
class FakeStatusNotifierItem : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString title READ title WRITE setTitle NOTIFY titleChanged)
    Q_PROPERTY(QString status READ status WRITE setStatus NOTIFY statusChanged)
    Q_PROPERTY(QString iconName READ iconName WRITE setIconName NOTIFY iconNameChanged)
    Q_PROPERTY(QString iconThemePath READ iconThemePath WRITE setIconThemePath NOTIFY iconThemePathChanged)
    Q_PROPERTY(QDBusObjectPath menu READ menu WRITE setMenu NOTIFY menuChanged)
    Q_PROPERTY(QString toolTip READ toolTip WRITE setToolTip NOTIFY toolTipChanged)
    Q_PROPERTY(QString id READ id WRITE setId)

public:
    explicit FakeStatusNotifierItem(const QDBusConnection &bus, const QString &appId, QObject *parent = nullptr)
        : QObject(parent), m_bus(bus), m_appId(appId), m_id(appId) {
        m_path = QStringLiteral("/StatusNotifierItem");
    }

    QString serviceName() const { return m_serviceName; }
    QString title() const { return m_title; }
    QString status() const { return m_status; }
    QString iconName() const { return m_iconName; }
    QString iconThemePath() const { return m_iconThemePath; }
    QDBusObjectPath menu() const { return m_menu; }
    QString toolTip() const { return m_toolTip; }
    QString id() const { return m_id; }

    void setTitle(const QString &t) { if (m_title != t) { m_title = t; emit titleChanged(t); } }
    void setStatus(const QString &s) { if (m_status != s) { m_status = s; emit statusChanged(s); } }
    void setIconName(const QString &n) { if (m_iconName != n) { m_iconName = n; emit iconNameChanged(n); } }
    void setIconThemePath(const QString &p) { if (m_iconThemePath != p) { m_iconThemePath = p; emit iconThemePathChanged(p); } }
    void setMenu(const QDBusObjectPath &m) { if (m_menu != m) { m_menu = m; emit menuChanged(m); } }
    void setToolTip(const QString &t) { if (m_toolTip != t) { m_toolTip = t; emit toolTipChanged(t); } }
    void setId(const QString &i) { if (m_id != i) { m_id = i; } }

    bool registerItem(const QString &serviceName) {
        m_serviceName = serviceName;
        if (!m_bus.registerService(serviceName)) return false;
        if (!m_bus.registerObject(m_path, this, QDBusConnection::ExportAllProperties | QDBusConnection::ExportAllSignals)) return false;

        // Call RegisterStatusNotifierItem on the watcher
        QDBusMessage call = QDBusMessage::createMethodCall(
            QStringLiteral("org.kde.StatusNotifierWatcher"),
            QStringLiteral("/StatusNotifierWatcher"),
            QStringLiteral("org.kde.StatusNotifierWatcher"),
            QStringLiteral("RegisterStatusNotifierItem")
        );
        call.setArguments({serviceName});
        QDBusMessage reply = m_bus.call(call, QDBus::Block, 1000);
        return reply.type() != QDBusMessage::ErrorMessage;
    }

    bool registerItemByPath(const QString &objectPath) {
        m_path = objectPath;
        m_serviceName = m_bus.baseService();
        if (!m_bus.registerObject(m_path, this, QDBusConnection::ExportAllProperties | QDBusConnection::ExportAllSignals)) return false;

        // Call RegisterStatusNotifierItem with object path
        QDBusMessage call = QDBusMessage::createMethodCall(
            QStringLiteral("org.kde.StatusNotifierWatcher"),
            QStringLiteral("/StatusNotifierWatcher"),
            QStringLiteral("org.kde.StatusNotifierWatcher"),
            QStringLiteral("RegisterStatusNotifierItem")
        );
        call.setArguments({QVariant::fromValue(QDBusObjectPath(objectPath))});
        QDBusMessage reply = m_bus.call(call, QDBus::Block, 1000);
        return reply.type() != QDBusMessage::ErrorMessage;
    }

    void unregister() {
        if (!m_serviceName.isEmpty()) {
            QDBusMessage call = QDBusMessage::createMethodCall(
                QStringLiteral("org.kde.StatusNotifierWatcher"),
                QStringLiteral("/StatusNotifierWatcher"),
                QStringLiteral("org.kde.StatusNotifierWatcher"),
                QStringLiteral("RegisterStatusNotifierItem") // Unregister by registering empty? Actually there's Unregister method
            );
            // For simplicity, just unregister the object
            m_bus.unregisterObject(m_path);
            m_bus.unregisterService(m_serviceName);
            m_serviceName.clear();
        }
    }

signals:
    void titleChanged(const QString &);
    void statusChanged(const QString &);
    void iconNameChanged(const QString &);
    void iconThemePathChanged(const QString &);
    void menuChanged(const QDBusObjectPath &);
    void toolTipChanged(const QString &);

private:
    QDBusConnection m_bus;
    QString m_appId;
    QString m_serviceName;
    QString m_path;
    QString m_title;
    QString m_status = QStringLiteral("Passive");
    QString m_iconName;
    QString m_iconThemePath;
    QDBusObjectPath m_menu;
    QString m_toolTip;
    QString m_id;
};

// Fake StatusNotifierWatcher for testing
class FakeSNIWatcher : public QObject {
    Q_OBJECT
    Q_PROPERTY(QStringList registeredStatusNotifierItems READ registeredItems NOTIFY registeredItemsChanged)
    Q_PROPERTY(bool isStatusNotifierHostRegistered READ isHostRegistered NOTIFY hostRegisteredChanged)
    Q_PROPERTY(int protocolVersion READ protocolVersion CONSTANT)

public:
    explicit FakeSNIWatcher(const QDBusConnection &bus, QObject *parent = nullptr)
        : QObject(parent), m_bus(bus), m_protocolVersion(0) {
        m_ready = false;
    }

    bool start() {
        if (!m_bus.registerService(QStringLiteral("org.kde.StatusNotifierWatcher"))) return false;
        if (!m_bus.registerObject(QStringLiteral("/StatusNotifierWatcher"), this,
                                   QDBusConnection::ExportAllProperties | QDBusConnection::ExportAllSignals |
                                   QDBusConnection::ExportAllSlots)) return false;

        m_ready = true;
        emit hostRegisteredChanged(true);
        return true;
    }

    bool isReady() const { return m_ready; }
    QStringList registeredItems() const { return m_registeredItems; }
    bool isHostRegistered() const { return m_hostRegistered; }
    int protocolVersion() const { return m_protocolVersion; }

    bool waitForItemRegistered(const QString &service, int timeout = 2000) {
        QElapsedTimer timer;
        timer.start();
        while (timer.elapsed() < timeout) {
            if (m_registeredItems.contains(service)) return true;
            QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        }
        return m_registeredItems.contains(service);
    }

    bool waitForItemUnregistered(const QString &service, int timeout = 2000) {
        QElapsedTimer timer;
        timer.start();
        while (timer.elapsed() < timeout) {
            if (!m_registeredItems.contains(service)) return true;
            QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
        }
        return !m_registeredItems.contains(service);
    }

public slots:
    void RegisterStatusNotifierItem(const QString &service) {
        if (!m_registeredItems.contains(service)) {
            m_registeredItems.append(service);
            emit registeredItemsChanged(m_registeredItems);
            emit itemRegistered(service);
        }
    }

    void RegisterStatusNotifierItem(const QDBusObjectPath &path) {
        QString service = path.path(); // Simplified: use path as service identifier
        if (!m_registeredItems.contains(service)) {
            m_registeredItems.append(service);
            emit registeredItemsChanged(m_registeredItems);
            emit itemRegistered(service);
        }
    }

    void RegisterStatusNotifierHost(const QString &service) {
        m_hostRegistered = true;
        emit hostRegisteredChanged(true);
        emit hostRegistered(service);
    }

signals:
    void registeredItemsChanged(const QStringList &);
    void hostRegisteredChanged(bool);
    void itemRegistered(const QString &service);
    void itemUnregistered(const QString &service);
    void hostRegistered(const QString &service);

private:
    QDBusConnection m_bus;
    QStringList m_registeredItems;
    bool m_hostRegistered = false;
    bool m_ready = false;
    int m_protocolVersion = 0;
};

(End of file - total 159 lines)