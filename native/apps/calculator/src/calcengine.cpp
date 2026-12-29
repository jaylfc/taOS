// SPDX-License-Identifier: AGPL-3.0-or-later
#include "calcengine.h"

#include <QCoreApplication>
#include <QQmlEngine>

namespace Taos::Apps {

// Not written yet: the keys do nothing.
void CalcEngine::press(const QString &) {}
void CalcEngine::run(const QString &) {}
void CalcEngine::paste(const QString &) {}
void CalcEngine::pasteClipboard() {}
void CalcEngine::copy() {}
void CalcEngine::copyText(const QString &) {}
void CalcEngine::useHistory(int) {}
void CalcEngine::removeHistory(int) {}
void CalcEngine::clearHistory() {}

static void registerCalculatorQmlTypes()
{
    qmlRegisterType<CalcEngine>("Taos.Data", 1, 0, "CalcEngine");
}
Q_COREAPP_STARTUP_FUNCTION(registerCalculatorQmlTypes)

} // namespace Taos::Apps
