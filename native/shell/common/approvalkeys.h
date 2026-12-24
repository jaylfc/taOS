// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Which answers of a controller decision approve and which refuse, by the answer's key (never its translated label).
// One list for taos-notifyd (which styles the buttons) and taos-toasts (which draws the exact pair as a tick and a
// cross).
#include <QString>
#include <QStringList>

namespace Taos {

inline bool approvesKey(const QString &key)
{
    static const QStringList yes = {QStringLiteral("approve"), QStringLiteral("allow"), QStringLiteral("accept"), QStringLiteral("yes")};
    return yes.contains(key.toLower());
}

inline bool refusesKey(const QString &key)
{
    static const QStringList no = {QStringLiteral("deny"), QStringLiteral("reject"), QStringLiteral("decline"), QStringLiteral("block"),
                                   QStringLiteral("no")};
    return no.contains(key.toLower());
}

} // namespace Taos
