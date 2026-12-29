// SPDX-License-Identifier: AGPL-3.0-or-later
#include "menurows.h"

#include "appinfo.h"
#include "menumodel.h"

namespace menurows {
namespace {

constexpr int kMaxRowChars = 96;

QVariantList walk(const MenuModel &model, int parentId, int depth, int *total) {
    QVariantList out;
    bool separator = false;
    const QList<MenuModel::Item> items = model.rows(parentId);
    for (const MenuModel::Item &item : items) {
        if (!item.visible || *total >= MenuCaps::MaxTotalRows) continue;
        if (item.isSeparator) {
            separator = !out.isEmpty();
            continue;
        }
        const QString text = appinfo::plain(item.label, kMaxRowChars);
        if (text.isEmpty()) continue;
        if (separator) out.append(QVariantMap{{QStringLiteral("separator"), true}});
        separator = false;
        ++*total;
        QVariantMap row{{QStringLiteral("id"), QStringLiteral("m:%1").arg(item.id)},
                        {QStringLiteral("text"), text},
                        {QStringLiteral("enabled"), item.enabled},
                        {QStringLiteral("check"), item.toggleType == QLatin1String("none") ? QString() : item.toggleType},
                        {QStringLiteral("checked"), item.toggleState == 1},
                        {QStringLiteral("icon"), item.iconName.contains(QLatin1Char('/')) ? QString() : item.iconName},
                        {QStringLiteral("shortcut"), appinfo::plain(item.shortcut.value(0), 32)
                             .replace(QStringLiteral("Control"), QStringLiteral("Ctrl"))}};
        if (!item.enabled) row.insert(QStringLiteral("reason"), appinfo::plain(item.accessibleDesc, kMaxRowChars));
        if (item.hasSubmenu && depth < MenuCaps::MaxMenuDepth && item.id != parentId) {
            row.insert(QStringLiteral("submenu"), true);
            row.insert(QStringLiteral("rows"), walk(model, item.id, depth + 1, total));
        }
        out.append(row);
    }
    return out;
}

}  // namespace

QVariantList below(const MenuModel &model, int parentId) {
    int total = 0;
    return walk(model, parentId, 1, &total);
}

bool pressable(const QVariantList &rows, const QString &id) {
    for (const QVariant &v : rows) {
        const QVariantMap r = v.toMap();
        if (r.value(QStringLiteral("submenu")).toBool()) {
            if (r.value(QStringLiteral("enabled")).toBool() && pressable(r.value(QStringLiteral("rows")).toList(), id))
                return true;
        } else if (r.value(QStringLiteral("id")).toString() == id) {
            return r.value(QStringLiteral("enabled")).toBool();
        }
    }
    return false;
}

}  // namespace menurows
