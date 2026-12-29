// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the person chose for the top bar's menus and status icons: ~/.config/taos/bar.json. The bar follows the
// file live; Settings and `taos-bar prefs` write it through this class.
#include <QFileSystemWatcher>
#include <QJsonObject>
#include <QObject>
#include <QStringList>
#include <QVariant>

class BarPrefs : public QObject {
    Q_OBJECT
    Q_PROPERTY(bool globalMenu READ globalMenu WRITE setGlobalMenu NOTIFY changed)
    Q_PROPERTY(bool statusIcons READ statusIcons WRITE setStatusIcons NOTIFY changed)
    Q_PROPERTY(bool foreignMenus READ foreignMenus WRITE setForeignMenus NOTIFY changed)
    Q_PROPERTY(QVariantMap statusNames READ statusNames NOTIFY changed)
    Q_PROPERTY(QStringList statusOrder READ statusOrder WRITE setStatusOrder NOTIFY changed)
public:
    // `path` empty: $XDG_CONFIG_HOME/taos/bar.json.
    explicit BarPrefs(const QString &path = QString(), QObject *parent = nullptr);
    bool globalMenu() const { return m_menu; }
    bool statusIcons() const { return m_icons; }
    // Menus of programs that are not taOS apps. Off unless chosen: newer Qt programs would lose theirs.
    bool foreignMenus() const { return m_foreign; }
    // id -> the program's name, for the list in Settings.
    QVariantMap statusNames() const { return m_names; }
    void setForeignMenus(bool on);
    // The icons running now, id -> name. New ones go to the end of the order; when it is full, the oldest one
    // that is not running is forgotten.
    Q_INVOKABLE void remember(const QVariantMap &running);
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
    void save(const QJsonObject &values);
    void watch();

    QString m_path;
    QFileSystemWatcher m_watcher;
    bool m_menu = true, m_icons = true, m_foreign = false;
    QVariantMap m_names;
    QStringList m_order;
};
