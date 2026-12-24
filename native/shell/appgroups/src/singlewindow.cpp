// SPDX-License-Identifier: AGPL-3.0-or-later
#include "singlewindow.h"

#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>

using namespace Qt::StringLiterals;

namespace TaosAppGroups {

bool isSingleWindow(const Manifest &m)
{
    if (m.singleWindow)
        return true;
    QFile f(u":/appgroups/catalog/"_s + m.id + u".json"_s);
    return f.open(QIODevice::ReadOnly)
        && QJsonDocument::fromJson(f.readAll()).object().value(u"window"_s).toObject().value(u"single"_s).toBool();
}

void markSingleWindowLauncher(const QString &path)
{
    QFile in(path);
    if (!in.open(QIODevice::ReadOnly))
        return;
    QByteArray text = in.readAll();
    in.close();
    if (text.isEmpty() || text.contains("\nSingleMainWindow="))
        return;
    if (!text.endsWith('\n'))
        text += '\n';
    text += "SingleMainWindow=true\n";
    QSaveFile out(path);
    if (!out.open(QIODevice::WriteOnly) || out.write(text) != text.size() || !out.commit())
        qWarning("cannot update the launcher entry %s", qPrintable(path));
}

} // namespace TaosAppGroups
