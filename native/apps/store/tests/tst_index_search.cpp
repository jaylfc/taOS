// SPDX-License-Identifier: AGPL-3.0-or-later
// Searching: the order, letters with accents, pages, and an index that is replaced at the same time.
#include "index_test_util.h"

#include <ctime>

using namespace IndexTest;

class TstIndexSearch : public QObject {
    Q_OBJECT

    static double cpuMs(clockid_t clock)
    {
        timespec t{};
        clock_gettime(clock, &t);
        return double(t.tv_sec) * 1000 + double(t.tv_nsec) / 1e6;
    }

private Q_SLOTS:
    void name_then_keywords_then_summary()
    {
        Computer pc;
        write(pc.flathubFile(), catalogue(component("a.1", "Zeta", "<summary>Plays a song</summary>")
            + component("a.2", "Yota", "<keywords><keyword>song</keyword></keywords>")
            + component("a.3", "My Song") + component("a.4", "Songbook") + component("a.5", "Song")
            + component("a.6", "Other", "<description><p>song</p></description>")));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        const QStringList order{u"Song"_s, u"Songbook"_s, u"My Song"_s, u"Yota"_s, u"Zeta"_s};
        QCOMPARE(names(search(idx, u"song"_s)), order);
        QCOMPARE(names(search(idx, u"  SONG "_s)), order);
        QCOMPARE(names(search(idx, u"song"_s, {}, 2, 1)), order.mid(1, 2));
        QCOMPARE(names(search(idx, u"song book"_s)), QStringList());
    }

    void accents_and_odd_signs()
    {
        Computer pc;
        write(pc.flathubFile(), catalogue(component("a.1", "Música") + component("a.2", "Straße") + component("a.3", "Notepad++")
            + component("a.4", "Łódź Øre")));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        QCOMPARE(names(search(idx, u"musica"_s)), QStringList{u"Música"_s});
        QCOMPARE(names(search(idx, u"MÚSICA"_s)), QStringList{u"Música"_s});
        QCOMPARE(names(search(idx, u"strasse"_s)), QStringList{u"Straße"_s});
        QCOMPARE(names(search(idx, u"straße"_s)), QStringList{u"Straße"_s});
        QCOMPARE(names(search(idx, u"lodz ore"_s)), QStringList{u"Łódź Øre"_s});
        QCOMPARE(names(search(idx, u"notepad++"_s)), QStringList{u"Notepad++"_s});
        for (const QString &odd : {u"\""_s, u"*"_s, u"'; DROP TABLE apps"_s, u"NEAR("_s, u"\"\" OR a"_s, u"++"_s})
            QVERIFY2(search(idx, odd).isEmpty(), qPrintable(odd));
        QCOMPARE(search(idx, {}).size(), 4);
    }

    void categories_and_pages()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        QCOMPARE(names(search(idx, {}, u"graphics"_s)), QStringList({u"GIMP"_s, u"Inkscape"_s}));
        QCOMPARE(names(search(idx, u"gimp"_s, u"graphics"_s)), QStringList{u"GIMP"_s});
        QVERIFY(search(idx, u"gimp"_s, u"office"_s).isEmpty());
        QCOMPARE(names(search(idx, {}, {}, 2, 1)), QStringList({u"Clashy"_s, u"GIMP"_s}));
        QSignalSpy answers(&idx, &SysIndex::categoriesFound);
        idx.categories();
        QVERIFY(answers.wait());
        QCOMPARE(answers.first().at(1).toStringList(), QStringList({u"graphics"_s, u"internet"_s, u"office"_s, u"tools"_s}));
    }

    void no_index_gives_empty_answers()
    {
        SysIndex idx;
        QVERIFY(search(idx, u"gimp"_s).isEmpty());
        QVERIFY(byId(idx, u"org.gimp.GIMP"_s).id.isEmpty());
    }

    void answers_stay_right_while_the_index_is_replaced()
    {
        Computer pc;
        SysIndex idx;
        pc.setUp(idx);
        QByteArray built[2];
        for (int i = 0; i < 2; ++i) {
            write(pc.flathubFile(), catalogue(component("a.App", i ? "Alpha second" : "Alpha first")));
            SysIndex builder;
            pc.setUp(builder);
            QVERIFY(refreshed(builder));
            built[i] = read(pc.index());
        }
        QHash<quint64, QStringList> answers;
        connect(&idx, &SysIndex::found, this, [&](quint64 number, const QList<SysApp> &apps) { answers.insert(number, names(apps)); });
        const QString next = pc.dir.filePath(u"next"_s);
        for (int i = 0; i < 200; ++i) {
            write(next, built[i % 2]);
            QCOMPARE(::rename(qPrintable(next), qPrintable(pc.index())), 0);
            const quint64 number = idx.search(u"alpha"_s, {}, 10, 0);
            if (i % 4 == 0) QVERIFY(QTest::qWaitFor([&] { return answers.contains(number); }, 10000));
            if (i % 4 == 0) QCOMPARE(answers.value(number), QStringList{i % 2 ? u"Alpha second"_s : u"Alpha first"_s});
        }
        for (const QStringList &found : std::as_const(answers)) QVERIFY(found.size() == 1 && found.first().startsWith(u"Alpha"_s));
    }

    void the_search_runs_beside_the_main_thread()
    {
        Computer pc;
        QByteArray many;
        for (int i = 0; i < 6000; ++i) {
            const QByteArray n = QByteArray::number(i);
            many += component("a.App" + n, "App " + n, "<summary>Summary for app " + n + "</summary><description><p>"
                              + QByteArray(2000, 'd') + "</p></description>");
        }
        write(pc.flathubFile(), catalogue(many));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        QCOMPARE(search(idx, u"app 42"_s, {}, 1).first().name, u"App 42"_s);
        // processor time, not a clock: a busy build machine must not decide this test
        const double mainBefore = cpuMs(CLOCK_THREAD_CPUTIME_ID), allBefore = cpuMs(CLOCK_PROCESS_CPUTIME_ID);
        for (int i = 0; i < 30; ++i) QCOMPARE(search(idx, u"app"_s, {}, 20).size(), 20);
        const double onMain = cpuMs(CLOCK_THREAD_CPUTIME_ID) - mainBefore, all = cpuMs(CLOCK_PROCESS_CPUTIME_ID) - allBefore;
        qInfo("30 searches with 6000 hits each: %.0f ms, %.0f ms of it on the main thread", all, onMain);
        QVERIFY(onMain < all / 4);
    }

    void typing_fast_answers_the_last_word()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        QSignalSpy answers(&idx, &SysIndex::found);
        quint64 last = 0;
        for (const QString &text : {u"i"_s, u"in"_s, u"ink"_s, u"inks"_s}) last = idx.search(text, {}, 10, 0);
        QVERIFY(answers.wait());
        QTest::qWait(100);
        QCOMPARE(answers.size(), 1);   // those overtaken are not answered any more
        QCOMPARE(answers.first().at(0).toULongLong(), last);
    }
};

QTEST_GUILESS_MAIN(TstIndexSearch)
#include "tst_index_search.moc"
