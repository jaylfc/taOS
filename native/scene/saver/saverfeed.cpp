// SPDX-License-Identifier: AGPL-3.0-or-later
#include "saverfeed.h"
#include <QJsonDocument>
#include <QJsonObject>
#include <QVector>
#include <algorithm>

namespace saver {
namespace {
// The pulses kept for the ring: the last hour's, capped (commit 2 item 7).
constexpr double RingSeconds = 3600.0;
constexpr int RingCap = 2000;
// The offset only changes when it is off by more than this (commit 2 item 8).
constexpr double OffsetJitterSeconds = 1.0;
} // namespace

bool SaverFeed::apply(const QByteArray &answer, double pcTime, const QString &level) {
    const QJsonDocument doc = QJsonDocument::fromJson(answer);
    if (!doc.isObject()) return false;
    const QJsonObject object = doc.object();
    // The level is set together with the feed of the same answer, and never comes without its own feed.
    if (level.isEmpty()) return false;

    // The clock offset: the PC's time at the middle of the request minus the answer's `time`.
    if (object.contains("time") && object.value("time").isDouble()) {
        const double raw = pcTime - object.value("time").toDouble();
        if (!m_haveOffset || std::abs(raw - m_offset) > OffsetJitterSeconds) {
            m_offset = raw;
            m_haveOffset = true;
        }
    }

    // A new boot empties the ring.
    const QString boot = object.value("boot").toString();
    if (!boot.isEmpty() && boot != m_boot) {
        m_boot = boot;
        m_pulses = QJsonArray();
    }

    // The answer has only the pulses after `after`; merge them into the ring, dropping doubles by seq.
    QJsonArray pulses = object.value("pulses").toArray();
    for (const QJsonValue &value : pulses) {
        if (!value.isObject()) continue;
        const QJsonObject pulse = value.toObject();
        const double seq = pulse.value("seq").toDouble(-1.0);
        bool seen = false;
        for (const QJsonValue &kept : m_pulses) {
            if (kept.toObject().value("seq").toDouble(-2.0) == seq && seq >= 0.0) {
                seen = true;
                break;
            }
        }
        if (seen) continue;
        QJsonObject moved = pulse;
        if (pulse.contains("at") && pulse.value("at").isDouble())
            moved["at"] = pulse.value("at").toDouble() + m_offset;
        m_pulses.append(moved);
    }

    // Drop pulses older than the ring hour (on the PC's clock, after the offset).
    if (m_pulses.size() > RingCap) {
        // Keep the newest RingCap by seq.
        QVector<QJsonObject> sorted;
        sorted.reserve(m_pulses.size());
        for (const QJsonValue &kept : m_pulses) sorted.append(kept.toObject());
        std::stable_sort(sorted.begin(), sorted.end(), [](const QJsonObject &a, const QJsonObject &b) {
            return a.value("seq").toDouble() < b.value("seq").toDouble();
        });
        QJsonArray kept;
        for (int i = sorted.size() - RingCap; i < sorted.size(); ++i) kept.append(sorted.at(i));
        m_pulses = kept;
    }

    // Nodes and cards are replaced by each answer; move every `last` by the offset.
    QJsonArray nodes = object.value("nodes").toArray();
    for (int i = 0; i < nodes.size(); ++i) {
        if (!nodes.at(i).isObject()) continue;
        QJsonObject node = nodes.at(i).toObject();
        if (node.contains("last") && node.value("last").isDouble())
            node["last"] = node.value("last").toDouble() + m_offset;
        nodes[i] = node;
    }

    QJsonArray cards = object.value("cards").toArray();
    for (int i = 0; i < cards.size(); ++i) {
        if (!cards.at(i).isObject()) continue;
        QJsonObject card = cards.at(i).toObject();
        if (card.contains("at") && card.value("at").isDouble())
            card["at"] = card.value("at").toDouble() + m_offset;
        cards[i] = card;
    }

    QJsonObject merged;
    merged["boot"] = m_boot;
    merged["seq"] = object.value("seq");
    merged["time"] = object.value("time");
    merged["nodes"] = nodes;
    merged["pulses"] = m_pulses;
    merged["cards"] = cards;
    if (object.contains("shown")) merged["shown"] = object.value("shown");

    m_feed = QJsonDocument(merged).toJson(QJsonDocument::Compact);
    m_level = level;
    return true;
}

QByteArray SaverFeed::feed() const { return m_feed; }
QString SaverFeed::level() const { return m_level; }
double SaverFeed::clockOffset() const { return m_offset; }
QString SaverFeed::boot() const { return m_boot; }

} // namespace saver