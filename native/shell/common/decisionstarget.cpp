// SPDX-License-Identifier: AGPL-3.0-or-later
#include "decisionstarget.h"

namespace taos {

bool decisionsTarget(const QString &source, const QJsonObject &data, QVariantMap *props) {
    if (source == QLatin1String("decisions")) {
        const QString id = data.value(QLatin1String("decision_id")).toString();
        if (props && !id.isEmpty()) props->insert(QStringLiteral("item"), id);
        return true;
    }
    // A pairing request's row names the request, not its Decision (and the id is not told to every reader of it).
    if (source == QLatin1String("pair_requests")) {
        if (props) props->insert(QStringLiteral("kind"), QStringLiteral("device_pairing"));
        return true;
    }
    return source == QLatin1String("auth_requests");    // scope requests are answered on their notification itself
}

QStringList decisionsArgs(const QVariantMap &props) {
    QStringList out;
    for (const QString &k : {QStringLiteral("item"), QStringLiteral("kind")})
        if (const QString v = props.value(k).toString(); !v.isEmpty()) out << QStringLiteral("--%1=%2").arg(k, v);
    return out;
}

}  // namespace taos
