// SPDX-License-Identifier: AGPL-3.0-or-later
// The feed the screensaver merges from the hub's activity answers: the clock offset, the pulse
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

// A card's seq is a time in milliseconds, more than 32 bits.
static constexpr qint64 Big = 1798300000123;

static QJsonObject card(qint64 seq, double at) {
    return QJsonObject{{"seq", seq}, {"at", at}, {"node", "agent:001"}, {"kind", "asks"}, {"text", "May I?"}};
}

static QByteArray cards(double hubTime, const QList<QJsonObject> &list) {
    QJsonObject all = answer(hubTime);
    QJsonArray array;
    for (const QJsonObject &one : list) array.append(one);
    all["cards"] = array;
    return answerJson(all);
}

static QJsonObject drawnCard(const SaverFeed &feed, qint64 seq) {
    for (const QJsonValue &one : QJsonDocument::fromJson(feed.feed())["cards"].toArray())
        if (one["seq"].toInteger() == seq) return one.toObject();
    return {};
}

static double at(const SaverFeed &feed, qint64 seq) { return drawnCard(feed, seq)["at"].toDouble(); }

static QList<qint64> pulseSeqs(const SaverFeed &feed) {
    QList<qint64> seqs;
    for (const QJsonValue &one : QJsonDocument::fromJson(feed.feed())["pulses"].toArray()) seqs.append(one["seq"].toInteger());
    return seqs;
}

class TstSaverFeed : public QObject {
    Q_OBJECT
    private slots:
    // The offset moves every `at` and `last` by the difference of the two clocks.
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

    // The offset only changes when it is off by more than a second: small jitter does not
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

    // The hub 90 s before and 90 s behind: both directions move the times the same way.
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
    // doubles by seq, and a new boot empties them.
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

    // Nodes and cards are replaced by each answer: an answer with one node leaves one node.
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
    //.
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

    // A new offset moves what was kept as well: nothing jumps against what came later.
    void aNewOffsetMovesWhatWasKept() {
        SaverFeed feed;
        QVERIFY(feed.apply(answerJson(answer(1000.0, 1, 990.0)), 1000.0, QStringLiteral("all")));
        QVERIFY(feed.apply(answerJson(answer(1002.0, 2, 1001.0)), 1092.0, QStringLiteral("all")));
        const QJsonObject drawn = QJsonDocument::fromJson(feed.feed()).object();
        QCOMPARE(drawn["pulses"][0]["at"].toDouble(), 1080.0);
        QCOMPARE(drawn["pulses"][1]["at"].toDouble(), 1091.0);
        QCOMPARE(drawn["time"].toDouble(), 1092.0);
    }

    // The ring: the last hour, at most 2000.
    void theRingKeepsAnHour() {
        SaverFeed feed;
        QVERIFY(feed.apply(answerJson(answer(1000.0, 1, 1000.0)), 1000.0, QStringLiteral("all")));
        QVERIFY(feed.apply(answerJson(answer(4500.0, 2, 4500.0)), 4500.0, QStringLiteral("all")));
        QCOMPARE(pulseSeqs(feed), (QList<qint64>{1, 2}));
        QVERIFY(feed.apply(answerJson(answer(4601.0, 3, 4601.0)), 4601.0, QStringLiteral("all")));
        QCOMPARE(pulseSeqs(feed), (QList<qint64>{2, 3}));

        QJsonObject many = answer(4602.0);
        QJsonArray pulses;
        for (int i = 10; i < 2510; ++i) pulses.append(QJsonObject{{"seq", i}, {"at", 4602.0}});
        many["pulses"] = pulses;
        QVERIFY(feed.apply(answerJson(many), 4602.0, QStringLiteral("all")));
        QCOMPARE(pulseSeqs(feed).size(), 2000);
        QCOMPARE(pulseSeqs(feed).first(), 510);
        QCOMPARE(pulseSeqs(feed).last(), 2509);
    }

    // A card in the first answer keeps its time; one that turns up later is new when it is seen, and stays so.
    void aLateCardIsNewWhenSeen() {
        SaverFeed feed;
        QVERIFY(feed.apply(cards(1000.0, {card(Big, 940.0)}), 1090.0, QStringLiteral("all")));
        QCOMPARE(at(feed, Big), 1030.0);
        QVERIFY(feed.apply(cards(1010.0, {card(Big, 940.0), card(Big + 1, 950.0), card(Big + 2, 1015.0)}), 1100.0,
                           QStringLiteral("all")));
        QCOMPARE(at(feed, Big), 1030.0);
        QCOMPARE(at(feed, Big + 1), 1100.0);
        QCOMPARE(at(feed, Big + 2), 1105.0);
        QVERIFY(feed.apply(cards(1020.0, {card(Big + 1, 950.0)}), 1110.0, QStringLiteral("all")));
        QCOMPARE(at(feed, Big + 1), 1100.0);
    }

    // A card the hub no longer sends gets the time it ended, for 180 s; its agent gone, it goes at once.
    void aCardEnds() {
        SaverFeed feed;
        QVERIFY(feed.apply(cards(1000.0, {card(Big, 990.0)}), 1000.0, QStringLiteral("all")));
        QVERIFY(!drawnCard(feed, Big).contains("until"));
        QVERIFY(feed.apply(cards(1010.0, {}), 1010.0, QStringLiteral("all")));
        QCOMPARE(drawnCard(feed, Big)["until"].toDouble(), 1010.0);
        QVERIFY(feed.apply(cards(1189.0, {}), 1189.0, QStringLiteral("all")));
        QCOMPARE(drawnCard(feed, Big)["until"].toDouble(), 1010.0);
        QVERIFY(feed.apply(cards(1190.0, {}), 1190.0, QStringLiteral("all")));
        QVERIFY(drawnCard(feed, Big).isEmpty());

        QVERIFY(feed.apply(cards(1200.0, {card(Big, 1200.0)}), 1200.0, QStringLiteral("all")));
        QVERIFY(!drawnCard(feed, Big).isEmpty());
        QJsonObject alone = answer(1202.0);
        alone["nodes"] = QJsonArray{QJsonObject{{"id", "agent:002"}, {"kind", "agent"}, {"name", "Worker 002"}}};
        QVERIFY(feed.apply(answerJson(alone), 1202.0, QStringLiteral("all")));
        QVERIFY(drawnCard(feed, Big).isEmpty());
    }

    // At most 200 cards, the oldest out first.
    void cardsAreCapped() {
        QList<QJsonObject> many;
        for (int i = 0; i < 230; ++i) many.append(card(Big + i, 1000.0 + i));
        SaverFeed feed;
        QVERIFY(feed.apply(cards(2000.0, many), 2000.0, QStringLiteral("all")));
        QCOMPARE(QJsonDocument::fromJson(feed.feed())["cards"].toArray().size(), 200);
        QVERIFY(drawnCard(feed, Big + 29).isEmpty());
        QVERIFY(!drawnCard(feed, Big + 30).isEmpty());
    }

    // Another level and a new boot keep nothing that was read before.
    void anotherLevelKeepsNothing() {
        for (const bool boot : {false, true}) {
            SaverFeed feed;
            QVERIFY(feed.apply(cards(1000.0, {card(Big, 990.0)}), 1000.0, QStringLiteral("all")));
            QVERIFY(feed.feed().contains("May I"));
            QJsonObject next = answer(1002.0, 7, 1002.0);
            if (boot) next["boot"] = "boot-b";
            QVERIFY(feed.apply(answerJson(next), 1002.0, boot ? QStringLiteral("all") : QStringLiteral("names")));
            QVERIFY(!feed.feed().contains("May I"));
            QCOMPARE(pulseSeqs(feed), (QList<qint64>{7}));
        }
    }

    // A session node comes without `activity_shown` and is not drawn: the merge does not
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

    // The `oled` key of power.json: a missing or unreadable file reads as on, a bool is read, and a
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