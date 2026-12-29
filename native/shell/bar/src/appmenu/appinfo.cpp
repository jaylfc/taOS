// SPDX-License-Identifier: AGPL-3.0-or-later
#include "appinfo.h"

#include <QFile>
#include <QHash>
#include <QStandardPaths>

namespace appinfo {
namespace {

QString entryFor(const QString &id) {
    if (id.isEmpty() || id.size() > 200 || id.contains(QLatin1Char('/')) || id.startsWith(QLatin1Char('.'))) return {};
    return QStandardPaths::locate(QStandardPaths::ApplicationsLocation, id + QStringLiteral(".desktop"));
}

// group -> key -> value, untranslated keys only.
QHash<QString, QHash<QString, QString>> read(const QString &path) {
    QHash<QString, QHash<QString, QString>> out;
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly) || f.size() > 256 * 1024) return out;
    QString group;
    const QStringList lines = QString::fromUtf8(f.readAll()).split(QLatin1Char('\n'));
    for (const QString &raw : lines) {
        const QString line = raw.trimmed();
        if (line.startsWith(QLatin1Char('['))) {
            group = line.mid(1, line.size() - 2);
            continue;
        }
        const int eq = line.indexOf(QLatin1Char('='));
        if (eq > 0 && !line.startsWith(QLatin1Char('#')))
            out[group].insert(line.left(eq).trimmed(), line.mid(eq + 1).trimmed());
    }
    return out;
}

}  // namespace

QString plain(const QString &s, int max) {
    QString out;
    for (const QChar c : s) {
        if (c.category() == QChar::Other_Control || c.category() == QChar::Other_Format) continue;
        out.append(c);
        if (out.size() >= max) break;
    }
    return out.trimmed();
}

AppInfo lookup(const QString &appId, const QString &resClass) {
    AppInfo info;
    for (const QString &id : {appId, resClass, resClass.toLower()}) {
        info.file = entryFor(id);
        if (!info.file.isEmpty()) break;
    }
    if (!info.file.isEmpty()) {
        const auto groups = read(info.file);
        const auto main = groups.value(QStringLiteral("Desktop Entry"));
        info.name = plain(main.value(QStringLiteral("Name")));
        const QStringList actions = main.value(QStringLiteral("Actions")).split(QLatin1Char(';'), Qt::SkipEmptyParts);
        for (const QString &a : actions) {
            const QString exec = groups.value(QStringLiteral("Desktop Action ") + a).value(QStringLiteral("Exec"));
            const QString key = a.toLower();
            if (key == QLatin1String("about")) info.aboutExec = exec;
            else if (key == QLatin1String("settings") || key == QLatin1String("preferences")) info.settingsExec = exec;
        }
    }
    if (info.name.isEmpty()) {
        const QString id = appId.isEmpty() ? resClass : appId;
        QString last = plain(id.section(QLatin1Char('/'), -1).section(QLatin1Char('.'), -1));
        if (!last.isEmpty()) last[0] = last[0].toUpper();
        info.name = last;
    }
    return info;
}

}  // namespace appinfo
