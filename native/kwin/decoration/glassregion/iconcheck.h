// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

#include <QObject>
#include <QVariant>
#include <QtQml/qqmlregistration.h>

// Whether an icon really draws something. A QIcon that names a missing theme icon, or an SVG file without Qt's SVG
// plugin, is not null, and Kirigami.Icon calls it valid while its spot stays empty.
class IconCheck : public QObject {
    Q_OBJECT
    QML_ELEMENT

public:
    using QObject::QObject;

    Q_INVOKABLE static bool draws(const QVariant &icon);
};
