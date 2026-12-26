// SPDX-License-Identifier: AGPL-3.0-or-later
#include "saverfeed.h"
#include <QJsonArray>
#include <QJsonDocument>
#include <algorithm>
#include <cmath>

namespace saver {
namespace {
// The ring shows the pulses of the last hour.
constexpr double RingSeconds = 3600.0;
constexpr int RingCap = 2000;
// A card the hub no longer sends stays this long, so that it can end on the screen instead of vanishing.
constexpr double CardSeconds = 180.0;
constexpr int CardCap = 200;
// A smaller change of the clocks is the network's.
constexpr double OffsetJitterSeconds = 1.0;

void shift(QJsonObject &object, const QString &key, double by) {
    const QJsonValue value = object.value(key);
    if (value.isDouble()) object[key] = value.toDouble() + by;
}
} // namespace

bool SaverFeed::apply(const QByteArray &answer, double pcTime, const QString &level) {
    const QJsonDocument doc = QJsonDocument::fromJson(answer);
    if (!doc.isObject() || level.isEmpty()) return false;
    m_answer = doc.object();

    const QJsonValue time = m_answer.value("time");
    if (time.isDouble()) {
        const double offset = pcTime - time.toDouble();
        if (!m_haveOffset || std::abs(offset - m_offset) > OffsetJitterSeconds) m_offset = offset;
        m_haveOffset = true;
    }
    const double now = time.isDouble() ? time.toDouble() : pcTime - m_offset;

    // Another level may show less, and a hub that started anew counts from the beginning: nothing is kept.
    const QString boot = m_answer.value("boot").toString();
    const bool first = m_level != level || m_boot != boot;
    if (first) {
        m_pulses.clear();
        m_cards.clear();
    }
    m_level = level;
    m_boot = boot;
    mergePulses(now);
    mergeCards(now, first);
    return true;
}

void SaverFeed::mergePulses(double now) {
    const QJsonArray pulses = m_answer.value("pulses").toArray();
    for (const QJsonValue &value : pulses) {
        const QJsonObject pulse = value.toObject();
        if (pulse.value("seq").isDouble()) m_pulses.insert(pulse.value("seq").toInteger(), pulse);
    }
    m_pulses.removeIf([now](QMap<qint64, QJsonObject>::iterator kept) {
        return kept.value().value("at").toDouble() < now - RingSeconds;
    });
    while (m_pulses.size() > RingCap) m_pulses.erase(m_pulses.begin());
}

void SaverFeed::mergeCards(double now, bool first) {
    QHash<QString, Card> cards;
    const QJsonArray sent = m_answer.value("cards").toArray();
    for (const QJsonValue &value : sent) {
        Card card{value.toObject(), value.toObject().value("at").toDouble()};
        // seq is in milliseconds, more than 32 bits.
        const QString id = card.card.value("node").toString() + '\n' + card.card.value("kind").toString() + '\n'
            + QString::number(card.card.value("seq").toInteger());
        const auto known = m_cards.constFind(id);
        // What happened can reach the hub late. It is new when it is seen, not in the past; that time stays.
        if (known != m_cards.constEnd()) card.at = known->at;
        else if (!first) card.at = std::max(card.at, now);
        cards.insert(id, card);
    }
    QStringList nodes;
    for (const QJsonValue &node : m_answer.value("nodes").toArray()) nodes.append(node.toObject().value("id").toString());
    for (auto old = m_cards.cbegin(); old != m_cards.cend(); ++old) {
        if (cards.contains(old.key()) || !nodes.contains(old->card.value("node").toString())) continue;
        Card card = *old;
        if (card.until == 0.0) card.until = now;
        if (now - card.until < CardSeconds) cards.insert(old.key(), card);
    }
    while (cards.size() > CardCap)
        cards.erase(std::min_element(cards.begin(), cards.end(), [](const Card &a, const Card &b) { return a.at < b.at; }));
    m_cards = cards;
}

QByteArray SaverFeed::feed() const {
    QJsonObject feed = m_answer;
    shift(feed, "time", m_offset);
    QJsonArray nodes, pulses, cards;
    for (const QJsonValue &value : m_answer.value("nodes").toArray()) {
        QJsonObject node = value.toObject();
        shift(node, "last", m_offset);
        nodes.append(node);
    }
    for (QJsonObject pulse : m_pulses) {
        shift(pulse, "at", m_offset);
        pulses.append(pulse);
    }
    for (const Card &kept : m_cards) {
        QJsonObject card = kept.card;
        card["at"] = kept.at + m_offset;
        if (kept.until > 0.0) card["until"] = kept.until + m_offset;
        cards.append(card);
    }
    feed["nodes"] = nodes;
    feed["pulses"] = pulses;
    feed["cards"] = cards;
    return QJsonDocument(feed).toJson(QJsonDocument::Compact);
}

} // namespace saver
