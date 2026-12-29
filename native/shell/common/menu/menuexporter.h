// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The menus of a taOS app window, served as com.canonical.dbusmenu and registered with the bar. While the bar
// shows them, shownInBar is true and the window hides its own menu; when the bar goes away, or is told not to
// show menus, it turns false again by itself. Only the bar (the owner of the registrar name) can press a row.
//
// menus: [{id, text, items: [{id, text, shortcut, enabled, reason, check, checked, items}, {separator: true}]}]
#include <QDBusObjectPath>
#include <QDBusConnection>
#include <QDBusVirtualObject>
#include <QHash>
#include <QVariant>

class MenuExporter : public QDBusVirtualObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList menus READ menus WRITE setMenus NOTIFY menusChanged)
    Q_PROPERTY(bool shownInBar READ shownInBar NOTIFY shownInBarChanged)
public:
    explicit MenuExporter(const QDBusConnection &bus, QObject *parent = nullptr);
    ~MenuExporter() override;
    QVariantList menus() const { return m_menus; }
    void setMenus(const QVariantList &menus);
    bool shownInBar() const { return m_shown; }
    QString path() const { return m_path; }
    // F10 or a tapped Alt in the window: the bar goes to its first menu.
    Q_INVOKABLE void focusBar();
    // Watches the window for F10 and a tapped Alt and says menuKey. It never eats a key, so Alt combinations
    // stay the app's.
    Q_INVOKABLE void watchKeys(QObject *window);
    bool eventFilter(QObject *watched, QEvent *event) override;

    QString introspect(const QString &) const override;
    bool handleMessage(const QDBusMessage &m, const QDBusConnection &) override;

private slots:
    // The bar draws (or no longer draws) the menu at `path`.
    void barShows(const QDBusObjectPath &path, bool drawn);

signals:
    void menusChanged();
    void shownInBarChanged();
    void triggered(const QString &id);
    void menuKey();

private:
    void announce();
    void withdraw();  // takes back this menu only
    void setShown(bool shown);
    int numberFor(const QString &id);

    QDBusConnection m_bus;
    QString m_path;
    QVariantList m_menus;
    QHash<QString, int> m_numbers;  // row id -> dbusmenu id, stable over rebuilds
    QString m_barOwner;             // unique name of the registrar's owner
    uint m_revision = 1;
    bool m_shown = false;
    bool m_announced = false;
    bool m_altAlone = false;
};
