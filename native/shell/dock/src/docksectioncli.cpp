// SPDX-License-Identifier: AGPL-3.0-or-later
// `taos-dock sections` and `taos-dock section ...`: the agent path to every edit of the Customise screen.
#include "dockcli.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

#include "dockconfig.h"
#include "docksections.h"

namespace DockCli {

bool isSectionCommand(const QString &w) { return w == QLatin1String("sections") || w == QLatin1String("section"); }

// Every section: the ones in the dock in their order, then the ones that can be added.
static QStringList all(const DockConfig &c) {
    QStringList ids = DockSections::order(c);
    for (const QString &id : DockSections::knownIds())
        if (!ids.contains(id)) ids << id;
    return ids;
}

int runSections(const QStringList &a, const QString &path, QString *out, QString *err) {
    DockConfig c;
    DockConfigFile::read(path, &c);   // missing file: defaults
    auto fail = [&](const QString &m) { *err += QStringLiteral("taos-dock: ") + m + QLatin1Char('\n'); return 1; };
    if (a.value(0) == QLatin1String("sections")) {
        QJsonArray list;
        for (const QString &id : all(c)) {
            const bool on = DockSections::contains(c, id);
            if (a.value(1) == QLatin1String("--json"))
                list << QJsonObject{{QStringLiteral("id"), id}, {QStringLiteral("label"), DockSections::label(id)},
                                    {QStringLiteral("show"), on}, {QStringLiteral("removable"), DockSections::removable(id)}};
            else
                *out += QStringLiteral("%1\t%2\t%3\n").arg(id, on ? QStringLiteral("on") : QStringLiteral("off"), DockSections::label(id));
        }
        if (a.value(1) == QLatin1String("--json"))
            *out += QString::fromUtf8(QJsonDocument(QJsonObject{{QStringLiteral("sections"), list}}).toJson(QJsonDocument::Compact)) + QLatin1Char('\n');
        return 0;
    }
    const QString verb = a.value(1), id = a.value(2);
    const QString usage = QStringLiteral("usage: taos-dock section add <id> [position] | remove <id> | move <id> <position> | reset | undo");
    QString e;
    bool ok = false, num = true;
    const int pos = a.size() == 4 ? a.at(3).toInt(&num) : -1;
    if (!num) return fail(QStringLiteral("a position is a number"));
    if (verb == QLatin1String("add") && (a.size() == 3 || a.size() == 4)) ok = DockSections::add(&c, id, pos, &e);
    else if (verb == QLatin1String("remove") && a.size() == 3) ok = DockSections::remove(&c, id, &e);
    else if (verb == QLatin1String("move") && a.size() == 4) ok = DockSections::move(&c, id, pos, &e);
    else if (verb == QLatin1String("reset") && a.size() == 2) ok = DockSections::resetFile(&c, path, &e);
    else if (verb == QLatin1String("undo") && a.size() == 2) ok = DockSections::undoFile(&c, path, &e);
    else return fail(usage);
    if (!ok) return fail(e);
    if (!DockConfigFile::write(path, c, &e)) return fail(QStringLiteral("cannot write %1: %2").arg(path, e));
    if (verb == QLatin1String("undo")) DockSections::forgetUndo(path);
    return 0;
}

}  // namespace DockCli
