// SPDX-License-Identifier: AGPL-3.0-or-later
// The feed the screensaver merges from the hub's activity answers (commit 2): the clock offset, the pulse
// merge by seq with a boot that empties it, the node and card replacement, and the level that never comes
// without its own feed.
#include "saverfeed.h"
#include "poweroled.h"
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTemporaryDir>
#include <QTest>

using saver::SaverFeed;

static QByteArray answerJson(const QJsonObject &answer) { return QJsonDocument(answer).toJson(QJsonDocument::Compact); }

// An answer with two named agents, one pulse and no cards. `hubTime` is the answer's own clock.
static QJsonObject answer(double hubTime, int seq = 1, double at = 1000.0) {
    QJsonArray nodes;
    nodes.append(QJsonObject{{"id", "agent:001"}, {"kind", "agent"}, {"name", "Worker 001"},
                             {"activity_shown", true}, {"last", at}});
    nodes.append(QJsonObject{{"id", "agent:002"}, {"kind", "agent"}, {"name", "Worker 002"},
                             {"activity_shown", true}, {"last", at}});
    QJsonArray pulses;
    pulses.append(QJsonObject{{"seq", seq}, {"at", at}, {"kind", "message"}, {"from", "agent:001"},
                               {"to", "agent:002"}});
    return QJsonObject{{"boot", "boot-a"}, {"seq", seq}, {"time", hubTime}, {"nodes", nodes},
                       {"pulses", pulses}, {"shown", QJsonArray{"agent:001", "agent:002"}}};
}

class TstSaverFeed : public QObject {
    Q_OBJECT
    private slots:
    // The offset moves every `at` and `last` by the difference of the two clocks (commit 2 item 8).
    void offsetMovesTimes() {
        SaverFeed feed;
        // The hub is 90 s behind the PC: its "1000" is the PC's "1090".
        QVERIFY(feed.apply(answerJson(answer(1000.0)), /*pcTime=*/1090.0, QStringLiteral("all")));
        QJsonArray pulses = QJsonDocument::fromJson(feed.feed()).object().value("pulses").toArray();
        QCOMPARE(pulses.size(), 1);
        QCOMPARE(pulses.at(0).toObject().value("at").toDouble(), 1090.0);
        QJsonArray nodes = QJsonDocument::fromJson(feed.feed()).object().value("nodes").toArray();
        QCOMPARE(nodes.at(0).toObject().value("last").toDouble(), 1090.0);
    }

    // The offset only changes when it is off by more than a second (commit 2 item 8): small jitter does not
    // move the times twice.
    void offsetIsSmooth() {
        SaverFeed feed;
        QVERIFY(feed.apply(answerJson(answer(1000.0)), /*pcTime=*/1090.0, QStringLiteral("all")));
        QCOMPARE(feed.clockOffset(), 90.0);
        // A drift of 0.5 s keeps the old offset: the times stay where they were.
        QVERIFY(feed.apply(answerJson(answer(1000.5)), /*pcTime=*/1090.0, QStringLiteral("all")));
        QCOMPARE(feed.clockOffset(), 90.0);
        // A drift of 2 s moves the offset: the times move with it.
        QVERIFY(feed.apply(answerJson(answer(1000.5)), /*pcTime=*/1092.5, QStringLiteral("all")));
        QCOMPARE(feed.clockOffset(), 92.0);
    }

    // The hub 90 s before and 90 s behind (commit 2 item 8): both directions move the times the same way.
    void offsetBothDirections() {
        SaverFeed ahead;
        QVERIFY(ahead.apply(answerJson(answer(1000.0)), /*pcTime=*/910.0, QStringLiteral("all")));
        QCOMPARE(ahead.clockOffset(), -90.0);
        QJsonArray pulses = QJsonDocument::fromJson(ahead.feed()).object().value("pulses").toArray();
        QCOMPARE(pulses.at(0).toObject().value("at").toDouble(), 910.0);

        SaverFeed behind;
        QVERIFY(behind.apply(answerJson(answer(1000.0)), /*pcTime=*/1090.0, QStringLiteral("all")));
        QCOMPARE(behind.clockOffset(), 90.0);
        pulses = QJsonDocument::fromJson(behind.feed()).object().value("pulses").toArray();
        QCOMPARE(pulses.at(0).toObject().value("at").toDouble(), 1090.0);
    }

    // The answer has only the pulses after `after`; the saver keeps the last hour's for the ring, drops
    // doubles by seq, and a new boot empties them (commit 2 item 7).
    void mergeKeepsTheRing() {
        SaverFeed feed;
        QVERIFY(feed.apply(answerJson(answer(1000.0, /*seq=*/1)), 1000.0, QStringLiteral("all")));
        QVERIFY(feed.apply(answerJson(answer(1001.0, /*seq=*/2)), 1001.0, QStringLiteral("all")));
        // The same seq again is a double and is dropped.
        QVERIFY(feed.apply(answerJson(answer(1002.0, /*seq=*/2)), 1002.0, QStringLiteral("all")));
        QJsonArray pulses = QJsonDocument::fromJson(feed.feed()).object().value("pulses").toArray();
        QCOMPARE(pulses.size(), 2);
        // A new boot empties the ring.
        QJsonObject next = answer(1003.0, /*seq=*/1);
        next["boot"] = "boot-b";
        QVERIFY(feed.apply(answerJson(next), 1003.0, QStringLiteral("all")));
        pulses = QJsonDocument::fromJson(feed.feed()).object().value("pulses").toArray();
        QCOMPARE(pulses.size(), 1);
    }

    // Nodes and cards are replaced by each answer (commit 2 item 7): an answer with one node leaves one node.
    void nodesAndCardsReplace() {
        SaverFeed feed;
        QVERIFY(feed.apply(answerJson(answer(1000.0)), 1000.0, QStringLiteral("all")));
        QJsonObject one = answer(1001.0);
        one["nodes"] = QJsonArray{QJsonObject{{"id", "agent:001"}, {"kind", "agent"}, {"name", "Worker 001"},
                                              {"activity_shown", true}}};
        QVERIFY(feed.apply(answerJson(one), 1001.0, QStringLiteral("all")));
        QJsonArray nodes = QJsonDocument::fromJson(feed.feed()).object().value("nodes").toArray();
        QCOMPARE(nodes.size(), 1);
    }

    // The level is set together with the feed of the same answer, and never comes without its own feed
    // (commit 2 item 6).
    void levelComesWithFeed() {
        SaverFeed feed;
        QVERIFY(feed.apply(answerJson(answer(1000.0)), 1000.0, QStringLiteral("names")));
        QCOMPARE(feed.level(), QStringLiteral("names"));
        QVERIFY(feed.apply(answerJson(answer(1001.0)), 1001.0, QStringLiteral("none")));
        QCOMPARE(feed.level(), QStringLiteral("none"));
        // A feed with no readable level is not applied: the old level stands.
        QVERIFY(!feed.apply(answerJson(answer(1002.0)), 1002.0, QString()));
        QCOMPARE(feed.level(), QStringLiteral("none"));
    }

    // A session node comes without `activity_shown` and is not drawn (commit 2 item 10): the merge does not
    // invent one for it.
    void sessionNodeHasNoActivityShown() {
        SaverFeed feed;
        QJsonObject withSession = answer(1000.0);
        QJsonArray nodes = withSession["nodes"].toArray();
        nodes.append(QJsonObject{{"id", "session:001"}, {"kind", "session"}, {"name", "Session"}});
        withSession["nodes"] = nodes;
        QVERIFY(feed.apply(answerJson(withSession), 1000.0, QStringLiteral("all")));
        QJsonArray merged = QJsonDocument::fromJson(feed.feed()).object().value("nodes").toArray();
        QCOMPARE(merged.size(), 3);
        QVERIFY(!merged.at(2).toObject().contains("activity_shown"));
    }

    // The `oled` key of power.json (commit 3): a missing or unreadable file reads as on, a bool is read, and a
    // value that is not a bool reads as on.
    void oledKeyReads() {
        QTemporaryDir dir;
        QVERIFY(dir.isValid());
        const QString path = dir.filePath("power.json");
        qputenv("TAOS_POWER_CONFIG", path.toUtf8());
        // A missing file reads as on.
        saver::PowerOled onAtMissing;
        QVERIFY(onAtMissing.read());
        // A file with oled false reads false.
        QFile f(path);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("{\"oled\": false}");
        f.close();
        saver::PowerOled off;
        QVERIFY(!off.read());
        // A file with a non-bool reads as on.
        QFile g(path);
        QVERIFY(g.open(QIODevice::WriteOnly));
        g.write("{\"oled\": \"yes\"}");
        g.close();
        saver::PowerOled notABool;
        QVERIFY(notABool.read());
        // A missing key reads as on.
        QFile h(path);
        QVERIFY(h.open(QIODevice::WriteOnly));
        h.write("{}");
        h.close();
        saver::PowerOled noKey;
        QVERIFY(noKey.read());
        qunsetenv("TAOS_POWER_CONFIG");
    }
};

QTEST_MAIN(TstSaverFeed)
#include "tst_saverfeed.moc"