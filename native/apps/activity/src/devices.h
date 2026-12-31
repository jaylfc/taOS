// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QVariantList>
#include <QVariantMap>

namespace Taos::Activity {

class Devices : public QObject
{
    Q_OBJECT
public:
    explicit Devices(QObject *parent = nullptr) : QObject(parent) {}

    Q_INVOKABLE static QVariantMap convert(const QVariantMap &device);
};

} // namespace Taos::Activity
