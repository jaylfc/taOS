// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Graphics cards and memory: the pure rules behind the page. Which cards a subject (an app, engine, model or app
// group) may use, its memory cap, the controller payload, the taos-appgroups arguments and the plain sentence that
// says what a choice does. QtCore only; nothing here knows a card model, a vendor or an engine name: every name
// comes from the controller's /api/gpu/devices reading or from the subject itself.
#include <QJsonObject>
#include <QList>
#include <QString>
#include <QStringList>
#include <QVariantMap>

namespace TaosSettings::GpuPlacement {

// One card as GET /api/gpu/devices reports it (tinyagentos/gpu_broker/api_views.py devices_view).
struct Card {
    QString uuid;
    int index = -1;
    QString name;
    qint64 totalMb = -1;   // -1: unknown
    qint64 usedMb = -1;
    bool memoryKnown = false;
    bool connected = true;
};

// The whole reading. probeAvailable false means the controller could not read its cards: that is "unknown",
// never "no cards".
struct Devices {
    bool probeAvailable = false;
    QList<Card> cards;
};

// What the person chose. anyCard is the default; gpus holds card uuids (or index tokens from older rows).
// ramLimitMib <= 0 is no cap; for an app in an app group -1 is nothing set (its group's default holds) and kNoLimit is
// "no limit" chosen on purpose.
constexpr int kNoLimit = -2;
struct Choice {
    bool anyCard = true;
    QStringList gpus;
    int ramLimitMib = -1;
};

// Subject kinds. The first three are the controller's placement kinds (gpu_placement.KINDS).
inline const QString kApp = QStringLiteral("app");
inline const QString kEngine = QStringLiteral("engine");
inline const QString kModel = QStringLiteral("model");
inline const QString kAppGroup = QStringLiteral("appgroup");
// An app installed in an app group on this computer: its cards and memory are set per app through taos-appgroups
// (src/gpugroupapp.*). "appgroup:<name>" is only a deep link to the apps of one group.
inline const QString kGroupApp = QStringLiteral("groupapp");

Devices parseDevices(const QJsonObject &doc);
// A stored placement row ({kind, id, gpus: "any" | [..], ram_limit_mib}).
Choice parsePlacement(const QJsonObject &row);
// Stored tokens named by the card they mean: an index ("0", as taosctl and older rows write it) becomes that card's
// uuid, so the page ticks and unticks it like any other. A token no known card answers to is kept as it is (a card
// that is not connected); with no readable cards every token is kept.
QStringList canonicalGpus(const QStringList &tokens, const Devices &d);

// PUT /api/gpu/placement/{kind}/{id}: the route and its body. Only the fields the controller stores today
// (gpus, ram_limit_mib); a RAM cap is sent for a model only, because only a model's cap is enforced.
QString apiPath(const QString &kind, const QString &id);
QJsonObject apiPayload(const QString &kind, const Choice &c);

// Which subjects can carry a memory cap that is actually enforced today.
bool ramCapApplies(const QString &kind);

// The name people see for a card: the reported name, with its position when two cards share a name.
QString cardLabel(const Card &card, const QList<Card> &all);
// 8192 -> "8 GB", 6656 -> "6.5 GB".
QString sizeGb(qint64 mib);
// "12 GB, 3.1 GB in use" or "Memory use unknown".
QString memoryLine(const Card &card);
// For QML: {uuid, label, memoryLine, totalGb, usedFraction (-1 unknown), memoryKnown, connected}.
QVariantMap cardView(const Card &card, const QList<Card> &all);

// The plain sentence for a choice: "<name> will use the <card> only." etc.
QString effectSentence(const QString &subjectName, const QString &kind, const Choice &c, const Devices &d);
// What "Reset to any card" does to what is stored now (the cards, and a memory limit if one is set).
QString resetSentence(const QString &subjectName, const QString &kind, const Choice &current, const Devices &d);
// What applying does to things already running, in plain words (shown before anything is changed).
QString restartNote(const QString &subjectName, const QString &kind);
// A short summary for a subject row: "Any card", "<card>", "<card> and <card>".
QString shortSummary(const Choice &c, const Devices &d);

} // namespace TaosSettings::GpuPlacement
