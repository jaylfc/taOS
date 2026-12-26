// SPDX-License-Identifier: AGPL-3.0-or-later
#include "canvasmodel.h"

#include <QJsonArray>
#include <QJsonValue>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

CanvasModel::CanvasModel(QObject *parent)
    : Taos::JsonListModel({u"id"_s, u"kind"_s, u"label"_s, u"author"_s}, QStringLiteral("id"), parent)
{
}

void CanvasModel::setElements(const QVariantList &elements)
{
    QJsonArray rows;
    for (const QVariant &v : elements) {
        if (v.userType() == QMetaType::QVariantMap)
            rows << QJsonValue::fromVariant(v.toMap()).toObject();
    }
    setRows(rows);
}

} // namespace Taos::ProjectsApp
