// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCoreApplication>

#include "taskengine.h"

namespace {
void registerTaskAppTypes()
{
    Taos::TaskApp::TaskEngine::registerTypes();
}
Q_COREAPP_STARTUP_FUNCTION(registerTaskAppTypes)
} // namespace
