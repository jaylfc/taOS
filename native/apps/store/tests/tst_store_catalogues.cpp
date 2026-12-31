// SPDX-License-Identifier: AGPL-3.0-or-later
// Bringing Flathub's catalogue here. `flatpak` is a small script in a temporary folder.
#include "fakesource.h"
#include "index_test_util.h"
#include "systemapps/storecatalogues.h"

using namespace IndexTest;
using Taos::Store::StoreCatalogues;

class TstStoreCatalogues : public QObject {
    Q_OBJECT

    QByteArray m_path;

    struct Home : Computer {
        StoreCatalogues c;
        Home()
        {
            c.setFlatpakRoots({flatpak()});
            c.setDebianRoots({lists()});
            c.setStampPath(stamp());
            qputenv("PATH", QFile::encodeName(dir.filePath(u"bin"_s)));
        }
        QString stamp() const { return dir.filePath(u"cache/store/refreshed"_s); }
        QString log() const { return dir.filePath(u"calls"_s); }
        void flatpakIs(const QByteArray &body) const
        {
            script(dir.filePath(u"bin/flatpak"_s), "echo \"$*\" >> '" + QFile::encodeName(log()) + "'\n" + body + "\n");
        }
        QByteArrayList calls() const { return read(log()).trimmed().split('\n'); }
        QByteArray catalogueAppears() const
        {
            return "case $1 in update) printf x > '" + QFile::encodeName(flathubFile()) + "';; esac";
        }
    };

private Q_SLOTS:
    void init() { m_path = qgetenv("PATH"); }
    void cleanup() { qputenv("PATH", m_path); }

    void adds_the_place_then_refreshes_once_a_day()
    {
        Home h;
        h.flatpakIs(h.catalogueAppears());
        QDir().mkpath(QFileInfo(h.flathubFile()).path());
        QSignalSpy states(&h.c, &StoreCatalogues::stateChanged), done(&h.c, &StoreCatalogues::finished);
        h.c.prepare();
        QVERIFY(h.c.busy());
        h.c.prepare();   // a second page asks: no second run
        QVERIFY(done.wait());
        QCOMPARE(h.calls(), QByteArrayList({"remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo",
                                            "update --user --noninteractive --appstream flathub"}));
        QCOMPARE(states.last(), QVariantList({u"flathub"_s, u"ready"_s}));
        QVERIFY(!h.c.busy() && !h.c.retryPlanned());

        h.c.prepare();
        QCOMPARE(done.size(), 2);
        QCOMPARE(h.calls().size(), 2);
        QFile f(h.stamp());
        QVERIFY(f.open(QIODevice::ReadWrite));
        QVERIFY(f.setFileTime(QDateTime::currentDateTime().addDays(-2), QFileDevice::FileModificationTime));
        f.close();
        h.c.prepare();
        QVERIFY(done.wait());
        QCOMPARE(h.calls().size(), 4);
    }

    void debian_is_only_looked_for()
    {
        Home h;   // no flatpak here at all
        QSignalSpy states(&h.c, &StoreCatalogues::stateChanged);
        h.c.prepare();
        QCOMPARE(states.at(0), QVariantList({u"debian"_s, u"missing"_s}));
        QCOMPARE(states.last(), QVariantList({u"flathub"_s, u"missing"_s}));
        QVERIFY(!h.c.busy() && !h.c.retryPlanned());
        write(h.debianFile(), "x");
        states.clear();
        h.c.prepare();
        QCOMPARE(states.at(0), QVariantList({u"debian"_s, u"ready"_s}));
    }

    void a_failure_is_tried_again_by_itself_data()
    {
        QTest::addColumn<QByteArray>("body");
        QTest::addColumn<int>("callsPerTry");
        QTest::newRow("no network") << QByteArray("exit 1") << 1;
        QTest::newRow("the refresh fails") << QByteArray("case $1 in update) exit 1;; esac") << 2;
        QTest::newRow("crashes") << QByteArray("kill -SEGV $$") << 1;
    }
    void a_failure_is_tried_again_by_itself()
    {
        QFETCH(QByteArray, body);
        QFETCH(int, callsPerTry);
        Home h;
        h.flatpakIs(body);
        h.c.setFirstRetry(400);
        QSignalSpy done(&h.c, &StoreCatalogues::finished);
        h.c.prepare();
        QVERIFY(done.wait());
        QVERIFY(!h.c.busy() && h.c.retryPlanned());
        QVERIFY(!QFileInfo::exists(h.stamp()));
        QCOMPARE(h.calls().size(), callsPerTry);
        QTest::qWait(100);
        QCOMPARE(done.size(), 1);   // one failure is told once
        QVERIFY(done.wait(10000));
        QCOMPARE(h.calls().size(), 2 * callsPerTry);
    }

    void a_flatpak_that_cannot_start()
    {
        Home h;
        script(h.dir.filePath(u"bin/flatpak"_s), {});
        write(h.dir.filePath(u"bin/flatpak"_s), "#!/nowhere/sh\n");
        QSignalSpy done(&h.c, &StoreCatalogues::finished);
        h.c.prepare();
        QVERIFY(done.wait());
        QCOMPARE(done.size(), 1);
        QVERIFY(!h.c.busy() && h.c.retryPlanned());
    }

    void the_person_can_ask_at_once()
    {
        Home h;
        h.flatpakIs("exit 1");
        h.c.setFirstRetry(60000);
        QSignalSpy done(&h.c, &StoreCatalogues::finished);
        h.c.prepare();
        QVERIFY(done.wait());
        h.flatpakIs(h.catalogueAppears());
        QDir().mkpath(QFileInfo(h.flathubFile()).path());
        h.c.retry();
        QVERIFY(done.wait());
        QVERIFY(!h.c.retryPlanned());
        QVERIFY(QFileInfo::exists(h.stamp()));
    }

    void leaving_during_a_download_is_quick_and_quiet()
    {
        QTest::failOnWarning(QRegularExpression(u".*"_s));
        QElapsedTimer t;
        {
            Home h;
            h.flatpakIs("exec /bin/sleep 60");
            h.c.prepare();
            QTRY_VERIFY(QFileInfo::exists(h.log()));
            t.start();
        }
        QVERIFY2(t.elapsed() < 2000, qPrintable(QString::number(t.elapsed())));
    }

    void the_stand_in_source_answers_every_call()
    {
        Taos::Store::FakeSource s(u"flathub"_s);
        QSignalSpy finished(&s, &Taos::Store::AppSource::finished), size(&s, &Taos::Store::AppSource::dataSizeReady);
        s.install({u"a.1"_s, u"flathub"_s});
        QCOMPARE(s.installedIds(), QStringList{u"a.1"_s});
        s.remove(u"a.1"_s);
        QVERIFY(s.installedIds().isEmpty());
        s.dataSize(u"a.1"_s);
        QCOMPARE(finished.size(), 2);
        QCOMPARE(size.size(), 1);
    }
};

QTEST_GUILESS_MAIN(TstStoreCatalogues)
#include "tst_store_catalogues.moc"
