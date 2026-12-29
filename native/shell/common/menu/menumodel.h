// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QObject>
#include <QVariant>
#include <QVariantMap>
#include <QtDBus/QDBusArgument>
#include <QtDBus/QDBusConnection>

#include "menucaps.h"

struct MenuLayoutItem {
    int id = 0;
    QVariantMap properties;
    QList<MenuLayoutItem> children;
};
Q_DECLARE_METATYPE(MenuLayoutItem)

QDBusArgument &operator<<(QDBusArgument &a, const MenuLayoutItem &item);
const QDBusArgument &operator>>(const QDBusArgument &a, MenuLayoutItem &item);

void registerDBusMenuTypes();

class MenuModel : public QObject {
    Q_OBJECT
public:
    struct Item {
        int id = 0;
        QString label;
        QString accessKey;
        bool enabled = true;
        bool visible = true;
        bool isSeparator = false;
        QString toggleType = QStringLiteral("none");
        int toggleState = 0;
        bool hasSubmenu = false;
        QString iconName;
        QByteArray iconData;
        QStringList shortcut;
        QString accessibleDesc;
        QString taosRole;
    };
    using Row = Item;
    using Entry = Item;
    using MenuItem = Item;
    using MenuRow = Item;

    explicit MenuModel(QObject *parent = nullptr);

    uint revision() const { return m_revision; }
    void setRevision(uint r) { m_revision = r; emit revisionChanged(r); }

    bool applyLayout(const MenuLayoutItem &layout, uint revision);
    bool applyLayout(int parentId, const MenuLayoutItem &layout, uint revision);
    bool updateLayout(const MenuLayoutItem &layout, uint revision) { return applyLayout(layout, revision); }
    bool updateLayout(int parentId, const MenuLayoutItem &layout, uint revision) { return applyLayout(parentId, layout, revision); }

    void clear();

    QList<Item> rows(int parentId = 0) const;
    int rowCount(int parentId = 0) const;
    int totalRowCount() const;
    Item row(int parentId, int index) const;
    Item itemAt(int index) const { return row(0, index); }
    Item findById(int id) const;
    bool contains(int id) const;

    void applyProperties(int id, const QVariantMap &props);
    static Item fromProperties(int id, const QVariantMap &props);
    static void parseAccessKey(const QString &raw, QString *label, QString *accessKey);

signals:
    void revisionChanged(uint revision);
    void rowsChanged(int parentId);

private:
    QHash<int, QList<Item>> m_rows;
    uint m_revision = 0;

    static Item parseItem(const MenuLayoutItem &node);
    void dropBelow(int parentId);
    void store(int parentId, const QList<MenuLayoutItem> &children, int depth, int *total);
};
