// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockfile.h"

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>

#include "docksections.h"
#include "dockzones.h"

namespace DockFile {

void keepUnknown(const QString &path, QJsonObject *next) {
    static const QStringList kOwn = {
        QStringLiteral("position"), QStringLiteral("attached"), QStringLiteral("autohide"), QStringLiteral("size"),
        QStringLiteral("magnify"), QStringLiteral("hideInTiling"), QStringLiteral("previews"), QStringLiteral("previewDelay"),
        QStringLiteral("pinned"), QStringLiteral("outputs"),
        QStringLiteral("gap"), QStringLiteral("zones"), QStringLiteral("statusMigrated"), QStringLiteral("appsFirstMigrated"),
        QStringLiteral("pillMigrated"), QStringLiteral("zoneStyle"), QStringLiteral("hiddenMetrics"), QStringLiteral("sections")};
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) return;
    const QJsonObject old = QJsonDocument::fromJson(f.readAll()).object();
    for (auto it = old.begin(); it != old.end(); ++it)
        if (!kOwn.contains(it.key())) next->insert(it.key(), it.value());

    QJsonArray hidden = next->value(QStringLiteral("hiddenMetrics")).toArray();
    for (const QJsonValue &v : old.value(QStringLiteral("hiddenMetrics")).toArray())
        if (!DockSections::isMetric(v.toString()) && !hidden.contains(v)) hidden << v;
    if (!hidden.isEmpty()) next->insert(QStringLiteral("hiddenMetrics"), hidden);

    if (!next->contains(QStringLiteral("zones"))) return;
    QJsonArray zones = next->value(QStringLiteral("zones")).toArray();
    for (const QJsonValue &oz : old.value(QStringLiteral("zones")).toArray()) {
        const QString id = oz.toObject().value(QStringLiteral("id")).toString();
        for (int i = 0; i < zones.size(); ++i) {
            QJsonObject z = zones[i].toObject();
            if (z.value(QStringLiteral("id")).toString() != id) continue;
            QJsonArray items = z.value(QStringLiteral("items")).toArray();
            const QStringList known = DockZones::itemIdsOf(id);
            for (const QJsonValue &it : oz.toObject().value(QStringLiteral("items")).toArray())
                if (!known.contains(it.toString()) && !items.contains(it)) items << it;
            if (!items.isEmpty()) z.insert(QStringLiteral("items"), items);
            zones[i] = z;
        }
    }
    next->insert(QStringLiteral("zones"), zones);
}

}  // namespace DockFile
