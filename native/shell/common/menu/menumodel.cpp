// SPDX-License-Identifier: AGPL-3.0-or-later
#include "menumodel.h"

#include <QDBusMetaType>
#include <QDBusVariant>

static void writeItem(QDBusArgument &a, const MenuLayoutItem &item);

static void writeItem(QDBusArgument &a, const MenuLayoutItem &item) {
    a.beginStructure();
    a << item.id;
    a << item.properties;
    a.beginArray(qMetaTypeId<QDBusVariant>());
    for (const auto &c : item.children) {
        a << QDBusVariant(QVariant::fromValue(c));
    }
    a.endArray();
    a.endStructure();
}

QDBusArgument &operator<<(QDBusArgument &a, const MenuLayoutItem &item) {
    writeItem(a, item);
    return a;
}

const QDBusArgument &operator>>(const QDBusArgument &a, MenuLayoutItem &item) {
    a.beginStructure();
    a >> item.id;
    a >> item.properties;
    a.beginArray();
    while (!a.atEnd()) {
        QVariant v;
        a >> v;
        const QDBusArgument &childArg = v.value<QDBusArgument>();
        if (childArg.currentSignature() != QLatin1String("(ia{sv}av)")) continue;
        MenuLayoutItem ch;
        childArg >> ch;
        if (item.children.size() < MenuCaps::MaxRowsPerMenu) item.children << ch;
    }
    a.endArray();
    a.endStructure();
    return a;
}

void registerDBusMenuTypes() {
    qDBusRegisterMetaType<MenuLayoutItem>();
}

MenuModel::MenuModel(QObject *parent) : QObject(parent) {
    registerDBusMenuTypes();
}

void MenuModel::parseAccessKey(const QString &raw, QString *label, QString *accessKey) {
    QString text;
    QString key;
    int i = 0;
    while (i < raw.size()) {
        if (raw.at(i) == QLatin1Char('_')) {
            if (i + 1 < raw.size() && raw.at(i + 1) == QLatin1Char('_')) {
                text.append(QLatin1Char('_'));
                i += 2;
                continue;
            }
            if (i + 1 < raw.size()) {
                key = raw.at(i + 1);
                text.append(raw.at(i + 1));
                i += 2;
                continue;
            }
            text.append(QLatin1Char('_'));
            ++i;
            continue;
        }
        text.append(raw.at(i));
        ++i;
    }
    if (label) *label = text;
    if (accessKey) *accessKey = key;
}

MenuModel::Item MenuModel::fromProperties(int id, const QVariantMap &props) {
    return parseItem(MenuLayoutItem{id, props, {}});
}

MenuModel::Item MenuModel::parseItem(const MenuLayoutItem &node) {
    Item it;
    it.id = node.id;
    const QVariantMap &p = node.properties;
    QString rawLabel = p.value(QStringLiteral("label")).toString();
    parseAccessKey(rawLabel, &it.label, &it.accessKey);
    it.enabled = p.contains(QStringLiteral("enabled")) ? p.value(QStringLiteral("enabled")).toBool() : true;
    it.visible = p.contains(QStringLiteral("visible")) ? p.value(QStringLiteral("visible")).toBool() : true;
    QString type = p.value(QStringLiteral("type")).toString();
    it.isSeparator = (type == QLatin1String("separator"));
    QString tt = p.value(QStringLiteral("toggle-type")).toString();
    if (tt == QLatin1String("checkmark") || tt == QLatin1String("radio")) it.toggleType = tt;
    else it.toggleType = QStringLiteral("none");
    if (p.contains(QStringLiteral("toggle-state"))) it.toggleState = p.value(QStringLiteral("toggle-state")).toInt();
    it.hasSubmenu = (p.value(QStringLiteral("children-display")).toString() == QLatin1String("submenu"));
    it.iconName = p.value(QStringLiteral("icon-name")).toString();
    QByteArray iconData = p.value(QStringLiteral("icon-data")).toByteArray();
    if (MenuCaps::validIconData(iconData)) it.iconData = iconData;
    else if (!iconData.isEmpty()) {
        // maybe validated pixmap bytes handled by caller; store only if png
        it.iconData.clear();
    }
    // shortcut: accept QStringList or list of strings/structs
    QVariant sc = p.value(QStringLiteral("shortcut"));
    if (sc.typeId() == QMetaType::QStringList) it.shortcut = sc.toStringList();
    else if (sc.metaType() == QMetaType::fromType<QDBusArgument>()) {
        // The real wire type is "aas": one list of keys per chord.
        const QDBusArgument arg = sc.value<QDBusArgument>();
        if (arg.currentSignature() == QLatin1String("aas")) {
            QList<QStringList> chords;
            arg >> chords;
            for (const QStringList &keys : std::as_const(chords))
                if (it.shortcut.size() < 4) it.shortcut.append(MenuCaps::sanitizeShortcut(keys.join(QLatin1Char('+'))));
        }
    } else if (sc.canConvert<QVariantList>()) {
        QVariantList vl = sc.toList();
        for (const QVariant &v : vl) {
            if (v.typeId() == QMetaType::QString) it.shortcut.append(v.toString());
            else if (v.canConvert<QVariantList>()) {
                QStringList parts;
                for (const QVariant &x : v.toList()) parts.append(x.toString());
                it.shortcut.append(parts.join(QLatin1Char('+')));
            } else {
                it.shortcut.append(v.toString());
            }
        }
    }
    it.accessibleDesc = p.value(QStringLiteral("accessible-desc")).toString();
    if (it.accessibleDesc.isEmpty()) it.accessibleDesc = p.value(QStringLiteral("accessible-descr")).toString();
    it.taosRole = p.value(QStringLiteral("x-taos-role")).toString();
    // sanitise strings
    it.label = MenuCaps::sanitizeLabel(it.label);
    it.iconName = MenuCaps::sanitizeLabel(it.iconName);
    it.accessibleDesc = MenuCaps::sanitizeAccessibleDesc(it.accessibleDesc);
    it.taosRole = MenuCaps::sanitizeLabel(it.taosRole);
    return it;
}

bool MenuModel::applyLayout(const MenuLayoutItem &layout, uint revision) {
    return applyLayout(layout.id == 0 ? 0 : layout.id, layout, revision);
}

bool MenuModel::applyLayout(int parentId, const MenuLayoutItem &layout, uint revision) {
    if (revision < m_revision) return false;
    m_revision = revision;
    dropBelow(parentId);
    m_rows.remove(parentId);
    int total = totalRowCount();
    store(parentId, layout.children, 1, &total);
    emit revisionChanged(m_revision);
    emit rowsChanged(parentId);
    return true;
}

// The rows of a menu that is being replaced take their submenus with them.
void MenuModel::dropBelow(int parentId) {
    const QList<Item> old = m_rows.value(parentId);
    for (const Item &row : old) {
        if (row.id == parentId || !m_rows.contains(row.id)) continue;
        dropBelow(row.id);
        m_rows.remove(row.id);
    }
}

// Keeps a whole answered tree, inside the limits: rows per menu, rows in all, depth.
void MenuModel::store(int parentId, const QList<MenuLayoutItem> &children, int depth, int *total) {
    QList<Item> rows;
    for (const auto &c : children) {
        if (rows.size() >= MenuCaps::MaxRowsPerMenu || *total >= MenuCaps::MaxTotalRows) break;
        rows.append(parseItem(c));
        ++*total;
    }
    m_rows[parentId] = rows;
    if (depth >= MenuCaps::MaxMenuDepth) return;
    for (const auto &c : children)
        if (!c.children.isEmpty() && c.id != 0 && !m_rows.contains(c.id)) store(c.id, c.children, depth + 1, total);
}

void MenuModel::clear() {
    m_rows.clear();
    m_revision = 0;
}

QList<MenuModel::Item> MenuModel::rows(int parentId) const {
    return m_rows.value(parentId);
}

int MenuModel::rowCount(int parentId) const {
    return m_rows.value(parentId).size();
}

int MenuModel::totalRowCount() const {
    int n = 0;
    for (auto it = m_rows.cbegin(); it != m_rows.cend(); ++it) n += it.value().size();
    return n;
}

MenuModel::Item MenuModel::row(int parentId, int index) const {
    const auto &r = m_rows.value(parentId);
    if (index < 0 || index >= r.size()) return Item{};
    return r.at(index);
}

MenuModel::Item MenuModel::findById(int id) const {
    for (auto it = m_rows.cbegin(); it != m_rows.cend(); ++it) {
        for (const auto &r : it.value()) if (r.id == id) return r;
    }
    return Item{};
}

bool MenuModel::contains(int id) const {
    return findById(id).id == id && id != 0;
}

void MenuModel::applyProperties(int id, const QVariantMap &props) {
    for (auto it = m_rows.begin(); it != m_rows.end(); ++it) {
        for (int i = 0; i < it.value().size(); ++i) {
            if (it.value().at(i).id == id) {
                Item updated = parseItem(MenuLayoutItem{id, props, {}});
                // merge: keep existing fields when not provided? We'll overwrite provided
                Item &cur = it.value()[i];
                if (props.contains(QStringLiteral("label"))) cur.label = updated.label, cur.accessKey = updated.accessKey;
                if (props.contains(QStringLiteral("enabled"))) cur.enabled = updated.enabled;
                if (props.contains(QStringLiteral("visible"))) cur.visible = updated.visible;
                if (props.contains(QStringLiteral("type"))) cur.isSeparator = updated.isSeparator;
                if (props.contains(QStringLiteral("toggle-type"))) cur.toggleType = updated.toggleType;
                if (props.contains(QStringLiteral("toggle-state"))) cur.toggleState = updated.toggleState;
                if (props.contains(QStringLiteral("children-display"))) cur.hasSubmenu = updated.hasSubmenu;
                if (props.contains(QStringLiteral("icon-name"))) cur.iconName = updated.iconName;
                if (props.contains(QStringLiteral("icon-data"))) cur.iconData = updated.iconData;
                if (props.contains(QStringLiteral("shortcut"))) cur.shortcut = updated.shortcut;
                if (props.contains(QStringLiteral("accessible-desc"))) cur.accessibleDesc = updated.accessibleDesc;
                if (props.contains(QStringLiteral("x-taos-role"))) cur.taosRole = updated.taosRole;
            }
        }
    }
}
