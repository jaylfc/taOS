// SPDX-License-Identifier: AGPL-3.0-or-later
// The feed the scene draws, merged from the hub's activity answers. A pure piece: an answer and the PC's time go
// in, the feed comes out. No input or output, so the merge and the clocks are tested without a hub.
#pragma once
#include <QByteArray>
#include <QHash>
#include <QJsonObject>
#include <QMap>
#include <QString>

namespace saver {

// The hub's clock and the PC's differ, and the scene goes by the PC's. Everything is kept in the hub's time and
// moved when the feed is written, so a new offset moves what was kept too.
class SaverFeed {
public:
    // Merges one answer. `pcTime` is the PC's time at the middle of the request; `level` is the answer's level.
    // False when the answer is not an object or has no level: what was there stands.
    bool apply(const QByteArray &answer, double pcTime, const QString &level);

    // The feed for the scene, in the PC's time.
    QByteArray feed() const;
    QString level() const { return m_level; }
    // The PC's time minus the hub's.
    double clockOffset() const { return m_offset; }
    QString boot() const { return m_boot; }

private:
    void mergePulses(double now);
    void mergeCards(double now, bool first);

    struct Card {
        QJsonObject card;
        double at = 0.0;
        double until = 0.0;     // when the hub stopped sending it, 0 while it does
    };

    QJsonObject m_answer;               // the newest one: the nodes and everything that is not merged
    QMap<qint64, QJsonObject> m_pulses; // by seq, so there are no doubles and the oldest is first
    QHash<QString, Card> m_cards;       // by node, seq and kind
    QString m_level;
    QString m_boot;
    double m_offset = 0.0;
    bool m_haveOffset = false;
};

} // namespace saver
