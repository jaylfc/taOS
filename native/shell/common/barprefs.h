// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the person chose for the top bar's menus and status icons: ~/.config/taos/bar.json. The bar follows the
// file live; Settings and `taos-bar prefs` write it through this class.
#include <QFileSystemWatcher>
#include <QObject>
#include <QStringList>

class BarPrefs : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool globalMenu READ globalMenu WRITE setGlobalMenu NOTIFY changed)
    Q_PROPERTY(bool statusIcons READ statusIcons WRITE setStatusIcons NOTIFY changed)
    Q_PROPERTY(QStringList statusOrder READ statusOrder WRITE setStatusOrder NOTIFY changed)
public:
    // `path` empty: $XDG_CONFIG_HOME/taos/bar.json.
    explicit BarPrefs(const QString &path = QString(), QObject *parent = nullptr);
    bool globalMenu() const { return m_menu; }
    bool statusIcons() const { return m_icons; }
    QStringList statusOrder() const { return m_order; }
    void setGlobalMenu(bool on);
    void setStatusIcons(bool on);
    void setStatusOrder(const QStringList &order);
    // Moves one icon one place earlier (-1) or later (+1) among `shown`, and keeps that order.
    Q_INVOKABLE void move(const QStringList &shown, const QString &id, int delta);

signals:
    void changed();

private:
    void load();
    void save(const QString &key, const QJsonValue &value);
    void watch();

    QString m_path;
    QFileSystemWatcher m_watcher;
    bool m_menu = true, m_icons = true;
    QStringList m_order;
};
