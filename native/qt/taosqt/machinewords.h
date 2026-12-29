// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QCoreApplication>
#include <QString>
#include <QStringList>
#include <QVariantMap>

/// The rules for naming a machine, with no client behind them, so that a shell
/// part that does not link taosqt follows the same ones as the apps.
/// `here` is the answer of GET /api/cluster/this-computer (empty: not known) and
/// `controller` its "controller" object.
namespace Taos::MachineWords {

inline QString text(const QVariantMap &row, const char *key) { return row.value(QLatin1String(key)).toString(); }
inline QString controllerWord() { return QCoreApplication::translate("Taos::Machines", "Controller"); }

inline bool isController(const QVariantMap &row)
{
    const QVariant said = row.value(QStringLiteral("is_controller"));
    if (said.typeId() == QMetaType::Bool)
        return said.toBool();
    // A paired worker may itself be called "local" or "controller", so a name decides only when the row says
    // nothing else: not for a newer controller's "not known", a worker's platform or an agent's own flag.
    if (row.contains(QStringLiteral("is_controller")))
        return false;
    if (row.contains(QStringLiteral("local")))
        return row.value(QStringLiteral("local")).toBool();
    const QString platform = text(row, "platform");
    if (!platform.isEmpty())
        return platform == QLatin1String("local");
    static const QStringList keys{QStringLiteral("local"), QStringLiteral("controller")};
    return keys.contains(text(row, "name"));
}

inline bool isHere(const QVariantMap &row, const QVariantMap &here, const QVariantMap &controller)
{
    const QString mine = text(here, "device_id");
    if (mine.isEmpty())
        return false;
    QString id = text(row, "device_id");
    // A null id matches nothing: only a row with neither field (an older shape) borrows the controller's.
    if (!row.contains(QStringLiteral("device_id")) && !row.contains(QStringLiteral("is_controller")) && isController(row))
        id = text(controller, "device_id");
    return id == mine;
}

/// The machine's name. Never "local"; "Controller" when the controller's is not sent.
inline QString name(const QVariantMap &row, const QVariantMap &controller)
{
    const QString sent = text(row, "device_name");
    if (!sent.isEmpty())
        return sent;
    if (!isController(row))
        return text(row, "name");
    const QString known = text(controller, "device_name");
    return known.isEmpty() ? controllerWord() : known;
}

/// name(), with "Controller" beside it where it holds.
inline QString titled(const QVariantMap &row, const QVariantMap &controller)
{
    QString out = name(row, controller);
    if (isController(row) && out != controllerWord())
        out += QStringLiteral(", ") + controllerWord();
    return out;
}

} // namespace Taos::MachineWords
