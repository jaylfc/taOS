// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtQml/qqml.h>
#include "widthclass.h"
#include "clusterengine.h"

using namespace Qt::StringLiterals;

static void registerClusterQmlTypes()
{
    qmlRegisterType<Taos::Apps::WidthClass>("Taos.Layout", 1, 0, "WidthClass");
    qmlRegisterType<Taos::Apps::ClusterEngine>("Taos.Cluster", 1, 0, "ClusterEngine");
}

Q_COREAPP_STARTUP_FUNCTION(registerClusterQmlTypes)
