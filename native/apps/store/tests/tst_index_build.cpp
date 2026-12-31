// SPDX-License-Identifier: AGPL-3.0-or-later
// When the index is built, how often, and what is left when that fails.
#include "index_test_util.h"

using namespace IndexTest;

class TstIndexBuild : public QObject {
    Q_OBJECT

    static void setDate(const QString &path, const QDateTime &when)
    {
        QFile f(path);
        QVERIFY(f.open(QIODevice::ReadWrite));
        QVERIFY(f.setFileTime(when, QFileDevice::FileModificationTime));
    }
    static QByteArray real() { return "exec '" TAOS_STORE_INDEXER "' \"$@\""; }

private Q_SLOTS:
    void nothing_there_is_missing_and_then_appears()
    {
        Computer pc;
        SysIndex idx;
        pc.setUp(idx, pc.countingIndexer(real()));
        QVERIFY(refreshed(idx));
        QCOMPARE(idx.state(u"flathub"_s), SysIndex::Missing);
        QCOMPARE(idx.state(u"debian"_s), SysIndex::Missing);
        QVERIFY(!idx.usable());
        QCOMPARE(pc.starts(), 0);
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        QVERIFY(refreshed(idx));
        QCOMPARE(idx.state(u"flathub"_s), SysIndex::Ready);
        QCOMPARE(idx.state(u"debian"_s), SysIndex::Missing);
        QCOMPARE(names(search(idx, u"gimp"_s)), QStringList{u"GIMP"_s});
    }

    void catalogues_that_went_away_leave_the_search()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        idx.setRoots({pc.dir.filePath(u"none"_s)}, {});
        QVERIFY(refreshed(idx));
        QCOMPARE(idx.state(u"flathub"_s), SysIndex::Missing);
        QVERIFY(idx.usable());
        QCOMPARE(names(search(idx, u"gimp"_s)), QStringList{u"GIMP"_s});
    }

    void looking_twice_builds_once()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        write(pc.debianFile(), data(u"debian.yml"_s));
        write(pc.lists() + u"/y_main_dep11_Components-amd64.yml.gz"_s, data(u"debian_r2.yml"_s));
        SysIndex idx;
        pc.setUp(idx, pc.countingIndexer(real()));
        idx.refresh();
        QVERIFY(refreshed(idx));
        QVERIFY(refreshed(idx));
        QTest::qWait(300);
        QCOMPARE(pc.starts(), 1);
        QCOMPARE(names(search(idx, u"gitg"_s)), QStringList{u"gitg"_s});   // the second Debian file is in as well
    }

    void two_folders_of_one_kind_are_both_read_and_built_once()
    {
        Computer pc;
        write(pc.debianFile(), data(u"debian.yml"_s));
        const QString other = pc.dir.filePath(u"other"_s);
        write(other + u"/z_dep11_Components-amd64.yml"_s, data(u"debian_r2.yml"_s));
        SysIndex idx;
        pc.setUp(idx, pc.countingIndexer(real()));
        idx.setRoots({}, {pc.lists(), other});
        QVERIFY(refreshed(idx));
        QTest::qWait(300);
        QCOMPARE(pc.starts(), 1);
        QCOMPARE(search(idx, u"gimp"_s).size() + search(idx, u"gitg"_s).size(), 2);
    }

    void a_new_catalogue_with_an_old_date_is_read()
    {
        Computer pc;
        write(pc.flathubFile(), catalogue(component("a.1", "Before")));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        write(pc.flathubFile(), catalogue(component("a.1", "Afterwards")));
        setDate(pc.flathubFile(), QDateTime::currentDateTime().addYears(-1));
        QVERIFY(refreshed(idx));
        QCOMPARE(names(search(idx, {})), QStringList{u"Afterwards"_s});
    }

    // Flatpak gives every version the same dates and moves the link "active" to another folder.
    void a_new_version_of_equal_size_and_date_is_read()
    {
        Computer pc;
        const QString arch = pc.flatpak() + u"/appstream/flathub/x86_64/"_s;
        const QDateTime same = QDateTime::fromSecsSinceEpoch(1);
        SysIndex idx;
        pc.setUp(idx);
        for (const QString &name : {u"Aaaa"_s, u"Bbbb"_s}) {
            write(arch + name + u"/appstream.xml"_s, catalogue(component("a.1", name.toLatin1())));
            setDate(arch + name + u"/appstream.xml"_s, same);
            QFile::remove(arch + u"active"_s);
            QVERIFY(QFile::link(name, arch + u"active"_s));
            QVERIFY(refreshed(idx));
            QCOMPARE(names(search(idx, {})), QStringList{name});
        }
    }

    void a_failed_build_is_not_repeated_data()
    {
        QTest::addColumn<QByteArray>("then");
        QTest::newRow("broken catalogue") << real();
        QTest::newRow("ends with an error") << QByteArray("exit 1");
        QTest::newRow("says it is done, but wrote nothing") << QByteArray("exit 0");
        QTest::newRow("crashes") << QByteArray("kill -SEGV $$");
    }
    void a_failed_build_is_not_repeated()
    {
        QFETCH(QByteArray, then);
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        write(pc.flathubFile(), data(u"flathub.xml"_s).left(1500));
        SysIndex fresh;   // like the Store after its next start
        pc.setUp(fresh, pc.countingIndexer(then));
        QVERIFY(refreshed(fresh));
        for (int i = 0; i < 10; ++i) fresh.refresh();
        QTest::qWait(1000);
        QCOMPARE(pc.starts(), 1);
        QCOMPARE(fresh.state(u"flathub"_s), SysIndex::Ready);   // the index of before
        QCOMPARE(names(search(fresh, u"gimp"_s)), QStringList{u"GIMP"_s});
    }

    void a_build_program_that_is_not_there()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        SysIndex idx;
        pc.setUp(idx, u"/nowhere/taos-store-index"_s);
        QVERIFY(refreshed(idx));
        QCOMPARE(idx.state(u"flathub"_s), SysIndex::Missing);
        write(pc.flathubFile(), data(u"flathub_r2.xml"_s));   // another catalogue is another try
        idx.setIndexer(QStringLiteral(TAOS_STORE_INDEXER));
        QVERIFY(refreshed(idx));
        QCOMPARE(idx.state(u"flathub"_s), SysIndex::Ready);
    }

    void a_damaged_index_is_built_again()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        write(pc.index(), QByteArray(5000, 'x'));
        SysIndex idx;
        pc.setUp(idx);
        QVERIFY(refreshed(idx));
        QCOMPARE(idx.state(u"flathub"_s), SysIndex::Ready);
        QCOMPARE(names(search(idx, u"gimp"_s)), QStringList{u"GIMP"_s});
    }

    void two_stores_at_once()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        SysIndex a, b;
        pc.setUp(a, pc.countingIndexer(real()));
        pc.setUp(b, pc.countingIndexer(real()));
        a.refresh();
        QVERIFY(refreshed(b));
        QTRY_VERIFY(!building(a) && a.usable());
        QTest::qWait(300);
        QVERIFY(pc.starts() <= 2);
        QCOMPARE(search(a, {}).size(), search(b, {}).size());
    }

    void leaving_in_the_middle_is_quick_and_quiet()
    {
        Computer pc;
        write(pc.flathubFile(), data(u"flathub.xml"_s));
        QTest::failOnWarning(QRegularExpression(u".*"_s));
        QElapsedTimer t;
        {
            SysIndex idx;
            pc.setUp(idx, pc.countingIndexer("exec sleep 60"));
            idx.refresh();
            QTRY_COMPARE(pc.starts(), 1);
            idx.search(u"gimp"_s, {}, 10, 0);
            t.start();
        }
        QVERIFY2(t.elapsed() < 2000, qPrintable(QString::number(t.elapsed())));
        {
            SysIndex idx;
            pc.setUp(idx);
            QVERIFY(refreshed(idx));
            for (int i = 0; i < 50; ++i) idx.search(u"gimp"_s, {}, 10, 0);
        }
        { SysIndex never_used; }
    }
};

QTEST_GUILESS_MAIN(TstIndexBuild)
#include "tst_index_build.moc"
