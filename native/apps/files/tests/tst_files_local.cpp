// SPDX-License-Identifier: AGPL-3.0-or-later
// This computer's folders: what is listed, every state, changes while open, late answers, 10 000 names.
#include <QScopeGuard>
#include <QSemaphore>
#include <unistd.h>

#include "filestest.h"
#include "placefolder.h"

using Taos::FilesApp::Listing;
using Taos::FilesApp::PlaceFolder;

class TstFilesLocal : public QObject
{
    Q_OBJECT
    PlaceFolder *m_f = nullptr;
    QString m_root;
    int m_case = 0;

    bool show(const QString &dir)
    {
        m_f->setProperty("location", u"here:"_s + dir);
        m_f->setProperty("active", true);
        return waitFor([&] { return prop(m_f, "state") != u"loading"_s; });
    }
    QVariantMap row(const QString &name)
    {
        m_f->select(name);
        return m_f->selected();
    }

private Q_SLOTS:
    void init()
    {
        m_root = qEnvironmentVariable("TEST_HOME") + u"/case"_s + QString::number(++m_case);
        QDir().mkpath(m_root);
        m_f = new PlaceFolder;
    }
    void cleanup() { delete m_f; }

    void lists_what_is_there_links_and_dot_names_marked()
    {
        writeFile(m_root + u"/a.txt"_s, "12345");
        writeFile(m_root + u"/.secret"_s);
        QDir().mkpath(m_root + u"/sub"_s);
        QVERIFY(QFile::link(m_root + u"/sub"_s, m_root + u"/way"_s));
        QVERIFY(QFile::link(m_root + u"/nowhere"_s, m_root + u"/broken"_s));
        QVERIFY(show(m_root));
        QCOMPARE(prop(m_f, "state"), u"ready"_s);
        QCOMPARE(namesOf(m_f), (QStringList{u"sub"_s, u"way"_s, u".secret"_s, u"a.txt"_s, u"broken"_s}));
        QCOMPARE(row(u"a.txt"_s).value(u"size"_s).toDouble(), 5.0);
        QVERIFY(!row(u"a.txt"_s).value(u"isLink"_s).toBool());
        QVERIFY(row(u".secret"_s).value(u"hidden"_s).toBool());
        QVERIFY(!row(u"a.txt"_s).value(u"hidden"_s).toBool());
        QVERIFY(row(u"way"_s).value(u"isLink"_s).toBool());
        QVERIFY(row(u"way"_s).value(u"isDir"_s).toBool());
        QVERIFY(row(u"broken"_s).value(u"isLink"_s).toBool());
        QCOMPARE(row(u"broken"_s).value(u"size"_s).toDouble(), -1.0);
        QVERIFY(m_f->can().contains(u"rename"_s));
    }
    void loading_first_then_an_empty_folder_says_empty()
    {
        QSemaphore go;
        m_f->setScanner([&go](const QString &d) {
            go.acquire();
            return Taos::FilesApp::scanFolder(d);
        });
        m_f->setProperty("location", u"here:"_s + m_root);
        m_f->setProperty("active", true);
        QCOMPARE(prop(m_f, "state"), u"loading"_s);
        go.release(100);
        QVERIFY(waitFor([&] { return prop(m_f, "state") == u"ready"_s; }));
        QCOMPARE(m_f->count(), 0);
        QCOMPARE(prop(m_f, "reason"), u"empty"_s);
    }
    void no_permission_is_refused_not_empty()
    {
        if (::geteuid() == 0)
            QSKIP("root reads everything");
        const QString shut = m_root + u"/shut"_s, open = m_root + u"/open"_s;
        writeFile(shut + u"/x"_s);
        writeFile(open + u"/x"_s);
        QVERIFY(QFile::setPermissions(shut, {}));
        // also when a check fails: a folder nobody can open would stay behind
        const auto reopen = qScopeGuard([&] {
            QFile::setPermissions(shut, QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        });
        QVERIFY(show(shut));
        QCOMPARE(prop(m_f, "state"), u"refused"_s);
        QCOMPARE(prop(m_f, "reason"), u"refused"_s);
        QVERIFY(!prop(m_f, "errorText").isEmpty());
        QVERIFY(show(open));
        QCOMPARE(namesOf(m_f), QStringList{u"x"_s});
    }
    void a_folder_that_goes_while_open_moves_up_and_says_so()
    {
        writeFile(m_root + u"/sub/x"_s);
        QVERIFY(show(m_root));
        m_f->openFolder(u"sub"_s);
        QVERIFY(waitFor([&] { return namesOf(m_f) == QStringList{u"x"_s}; }));
        QVERIFY(QDir(m_root + u"/sub"_s).removeRecursively());
        QVERIFY(waitFor([&] { return prop(m_f, "path").isEmpty() && prop(m_f, "state") == u"ready"_s; }));
        QVERIFY(prop(m_f, "notice").contains(u"sub"_s));
    }
    void changes_while_open_show()
    {
        writeFile(m_root + u"/a"_s, "1");
        QVERIFY(show(m_root));
        QVERIFY(m_f->live());
        writeFile(m_root + u"/b"_s);
        QVERIFY(waitFor([&] { return namesOf(m_f) == (QStringList{u"a"_s, u"b"_s}); }));
        writeFile(m_root + u"/a"_s, "1234567");
        QVERIFY(waitFor([&] { return row(u"a"_s).value(u"size"_s).toDouble() == 7.0; }));
        QVERIFY(QFile::remove(m_root + u"/b"_s));
        QVERIFY(waitFor([&] { return namesOf(m_f) == QStringList{u"a"_s}; }));
    }
    void a_late_answer_of_an_earlier_folder_changes_nothing()
    {
        writeFile(m_root + u"/first/old.txt"_s);
        writeFile(m_root + u"/second/new.txt"_s);
        QSemaphore go, done;
        m_f->setScanner([&](const QString &d) {
            const bool held = d.endsWith(u"/first"_s);
            if (held)
                go.acquire();
            const Listing l = Taos::FilesApp::scanFolder(d);
            if (held)
                done.release();
            return l;
        });
        m_f->setProperty("location", u"here:"_s + m_root + u"/first"_s);
        m_f->setProperty("active", true);
        QVERIFY(show(m_root + u"/second"_s));
        QCOMPARE(namesOf(m_f), QStringList{u"new.txt"_s});
        go.release();
        QVERIFY(done.tryAcquire(1, 5000));
        QTest::qWait(200);
        QCOMPARE(namesOf(m_f), QStringList{u"new.txt"_s});
    }
    void ten_thousand_names_without_stopping_the_event_loop()
    {
        for (int i = 0; i < 10000; ++i)
            writeFile(m_root + u"/file-"_s + QString::number(i), "");
        QElapsedTimer beat;
        qint64 worst = 0;
        QTimer pulse;
        connect(&pulse, &QTimer::timeout, this, [&] { worst = qMax(worst, beat.restart()); });
        beat.start();
        pulse.start(5);
        QTest::qWait(30);
        worst = 0;
        QVERIFY(show(m_root));
        QTest::qWait(50);
        QCOMPARE(m_f->count(), 10000);
        QVERIFY(namesOf(m_f).contains(u"file-9999"_s));
        qInfo() << "longest the event loop stood still (ms):" << worst;
        QVERIFY2(worst <= 100, qPrintable(QString::number(worst)));
        // a change in that folder while it is open
        worst = 0;
        beat.restart();
        writeFile(m_root + u"/zz-new"_s);
        QVERIFY(waitFor([&] { return m_f->count() == 10001; }));
        QTest::qWait(50);
        qInfo() << "longest while it changed (ms):" << worst;
        QVERIFY2(worst <= 100, qPrintable(QString::number(worst)));
    }
};

FILES_TEST_MAIN(TstFilesLocal)
#include "tst_files_local.moc"
