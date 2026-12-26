// SPDX-License-Identifier: AGPL-3.0-or-later
// The feed the screensaver merges from the hub's activity answers (commit 2). A pure piece: it takes an answer
// and the PC's time, and gives back the feed the scene draws. It does no I/O and keeps no socket, so the merge
// and the clock offset are tested without a hub.
#pragma once
#include <QByteArray>
#include <QJsonArray>
#include <QString>

namespace saver {

// The answer's own clock and the PC's clock differ; the scene plays a pulse 5 s after `at` on the PC's clock.
// So every `at` and `last` moves by the offset, which is the PC's time at the middle of the request minus the
// answer's `time`. The offset only changes when it is off by more than a second, so a small jitter does not
// move the times twice.
class SaverFeed {
public:
    SaverFeed() = default;

    // Merges one answer. `pcTime` is the PC's time at the middle of the request; `level` is the answer's level
    // ("all", "names" or "none"). Returns false when the answer is not an object or the level is missing, and
    // the feed and the level before stand.
    bool apply(const QByteArray &answer, double pcTime, const QString &level);

    // The feed the scene draws: nodes, the merged pulses and cards, `shown` and `level`.
    QByteArray feed() const;
    // The readable level of the feed (commit 2 item 6): "all", "names" or "none".
    QString level() const;
    // The clock offset in force (PC time minus the hub's), for the tests.
    double clockOffset() const;
    // The boot of the last answer, so a new one can be seen.
    QString boot() const;

private:
    QByteArray m_feed = "{}";
    QString m_level;
    double m_offset = 0.0;
    bool m_haveOffset = false;
    QString m_boot;
    // The pulses kept for the ring: the last hour's, capped, without doubles by seq.
    QJsonArray m_pulses;
};

} // namespace saver