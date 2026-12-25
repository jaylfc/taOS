// SPDX-License-Identifier: AGPL-3.0-or-later
#include "motion.h"
#include <QSettings>
#include <QStandardPaths>

namespace Scene {

bool reducedMotion(const QString &kdeglobals) {
    if (qEnvironmentVariableIsSet("TAOS_REDUCE_MOTION")) return true;
    QString path = kdeglobals;
    if (path.isEmpty())
        path = QStandardPaths::locate(QStandardPaths::GenericConfigLocation, QStringLiteral("kdeglobals"));
    if (path.isEmpty()) return false;
    const QSettings settings(path, QSettings::IniFormat);
    bool ok = false;
    const double factor = settings.value(QStringLiteral("KDE/AnimationDurationFactor")).toDouble(&ok);
    return ok && factor <= 0;
}

}
