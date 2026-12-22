// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtQml>
#include "taosqt/qmlregister.h"
#include "engine.h"

namespace Taos::Calendar {

static void registerTypes() {
    qmlRegisterType<CalendarEngine>("Taos.Calendar", 1, 0, "CalendarEngine");
}

} // namespace Taos::Calendar

// The TAOS_REGISTER_QML_TYPES macro expands to a function that the
// generated main.cpp calls before creating the QQmlApplicationEngine.
TAOS_REGISTER_QML_TYPES(Taos::Calendar::registerTypes)
