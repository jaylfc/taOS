// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The status icons of the bar: the StatusNotifier watcher and host (org.kde.StatusNotifierWatcher). The bar
// and the command read this object. An item whose program leaves the bus is gone at once. Nothing is shown or
// pressed while the desktop is locked.
#include <QDBusConnection>
#include <QDBusVirtualObject>
#include <QHash>
#include <QList>
#include <QStringList>
#include <QVariant>
#include <functional>

class DBusMenuClient;
class QDBusServiceWatcher;
class SniItem;

class StatusIcons : public QDBusVirtualObject {
    Q_OBJECT
    // [{id, name, description, icon, attention, hasMenu, itemIsMenu}] in the person's order
    Q_PROPERTY(QVariantList items READ items NOTIFY changed)
public:
    explicit StatusIcons(const QDBusConnection &bus, QObject *parent = nullptr);
    ~StatusIcons() override;
    // Own the watcher name (true) or free it and forget every item.
    void setActive(bool active);
    bool active() const { return m_active; }
    void setOrder(const QStringList &order);
    void setLockProbe(std::function<bool()> locked) { m_locked = std::move(locked); refresh(); }
    QVariantList items() const;
    // The picture of an item, for the image provider.
    QImage icon(const QString &id) const;

    Q_INVOKABLE void activate(const QString &id, int x = 0, int y = 0);
    Q_INVOKABLE void secondaryActivate(const QString &id, int x = 0, int y = 0);
    Q_INVOKABLE void contextMenu(const QString &id, int x = 0, int y = 0);
    // Reads the item's menu; rowsChanged says when rows() has it.
    Q_INVOKABLE void openMenu(const QString &id);
    Q_INVOKABLE QVariantList rows(const QString &id) const;
    Q_INVOKABLE bool press(const QString &id, const QString &row);

    QString introspect(const QString &) const override;
    bool handleMessage(const QDBusMessage &m, const QDBusConnection &) override;

public slots:
    void refresh();

signals:
    void changed();
    void rowsChanged();
    void gone(const QString &id);

private:
    struct Entry {
        QString key, id;
        SniItem *item = nullptr;
        DBusMenuClient *menu = nullptr;
        int revision = 0;
    };
    void add(const QString &sender, const QString &argument);
    void drop(const QString &service);
    const Entry *entry(const QString &id) const;
    QVariantMap watcherProperties() const;

    QDBusConnection m_bus;
    QDBusServiceWatcher *m_watch = nullptr;
    QList<Entry> m_entries;
    QStringList m_order;
    std::function<bool()> m_locked = [] { return true; };
    bool m_active = false;
};
