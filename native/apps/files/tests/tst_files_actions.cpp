// SPDX-License-Identifier: AGPL-3.0-or-later
// New folder, rename, copy and bin on this computer. Each refusal has a success beside it, and after a
// refusal both things are as they were.
#include <QDirIterator>

#include "filestest.h"
#include "placefolder.h"

using Taos::FilesApp::PlaceFolder;

class TstFilesActions : public QObject
{
    Q_OBJECT
    PlaceFolder *m_f = nullptr;
    QString m_root;
    int m_case = 0;

    QString at(const QString &rel) const { return m_root + u'/' + rel; }
    bool done(bool started)
    {
        return started && waitFor([&] { return !m_f->busy(); }) && m_f->actionError().isEmpty();
    }
    QStringList everything() const
    {
        QStringList out;
        QDirIterator it(m_root, QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot,
                        QDirIterator::Subdirectories);
        while (it.hasNext())
            out << it.next().mid(m_root.size() + 1);
        out.sort();
        return out;
    }

private Q_SLOTS:
    void init()
    {
        m_root = qEnvironmentVariable("TEST_HOME") + u"/act"_s + QString::number(++m_case);
        writeFile(at(u"a.txt"_s), "AAA");
        writeFile(at(u"b.txt"_s), "BBB");
        writeFile(at(u"box/in.txt"_s), "IN");
        m_f = new PlaceFolder;
        m_f->setProperty("location", u"here:"_s + m_root);
        m_f->setProperty("active", true);
        QVERIFY(waitFor([&] { return prop(m_f, "state") == u"ready"_s; }));
    }
    void cleanup() { delete m_f; }

    void new_folder()
    {
        QVERIFY(!m_f->newFolder(u"box"_s));
        QVERIFY(!m_f->actionError().isEmpty());
        for (const QString &bad : {u""_s, u"."_s, u".."_s, u"a/b"_s})
            QVERIFY2(!m_f->newFolder(bad), qPrintable(bad));
        QVERIFY(done(m_f->newFolder(u"fresh"_s)));
        QVERIFY(QFileInfo(at(u"fresh"_s)).isDir());
        QVERIFY(waitFor([&] { return namesOf(m_f).contains(u"fresh"_s); }));
    }
    void rename_never_writes_over()
    {
        QVERIFY(!m_f->rename(u"a.txt"_s, u"b.txt"_s));
        QVERIFY(!m_f->actionError().isEmpty());
        QCOMPARE(readFile(at(u"a.txt"_s)), QByteArray("AAA"));
        QCOMPARE(readFile(at(u"b.txt"_s)), QByteArray("BBB"));
        // a name taken by a link that leads nowhere is taken
        QVERIFY(QFile::link(at(u"nowhere"_s), at(u"dangling"_s)));
        QVERIFY(waitFor([&] { return namesOf(m_f).contains(u"dangling"_s); }));
        QVERIFY(!m_f->rename(u"a.txt"_s, u"dangling"_s));
        QVERIFY(QFileInfo(at(u"dangling"_s)).isSymLink());
        QVERIFY(done(m_f->rename(u"a.txt"_s, u"c.txt"_s)));
        QCOMPARE(readFile(at(u"c.txt"_s)), QByteArray("AAA"));
        QVERIFY(!QFileInfo::exists(at(u"a.txt"_s)));
    }
    void a_name_taken_after_the_listing_is_still_not_written_over()
    {
        m_f->setProperty("active", false); // nothing notices the file that comes next
        writeFile(at(u"late.txt"_s), "LATE");
        m_f->rename(u"a.txt"_s, u"late.txt"_s);
        QVERIFY(!m_f->actionError().isEmpty());
        QCOMPARE(readFile(at(u"late.txt"_s)), QByteArray("LATE"));
        QCOMPARE(readFile(at(u"a.txt"_s)), QByteArray("AAA"));
    }
    void copy_never_writes_over()
    {
        const QStringList before = everything();
        QVERIFY(!m_f->copy(u"a.txt"_s, u""_s, u"b.txt"_s));
        QVERIFY(!m_f->copy(u"a.txt"_s, u""_s));           // its own name, where it is
        QVERIFY(!m_f->actionError().isEmpty());
        QCOMPARE(readFile(at(u"b.txt"_s)), QByteArray("BBB"));
        QCOMPARE(everything(), before);
        QVERIFY(done(m_f->copy(u"a.txt"_s, u"box"_s)));
        QCOMPARE(readFile(at(u"box/a.txt"_s)), QByteArray("AAA"));
        QCOMPARE(readFile(at(u"a.txt"_s)), QByteArray("AAA"));
    }
    void copy_a_folder_links_stay_links()
    {
        QVERIFY(QFile::link(u"../a.txt"_s, at(u"box/link"_s)));
        QVERIFY(!done(m_f->copy(u"box"_s, u"box"_s, u"again"_s))); // into itself
        QVERIFY(!QFileInfo::exists(at(u"box/again"_s)));
        QVERIFY(done(m_f->copy(u"box"_s, u""_s, u"box two"_s)));
        QCOMPARE(readFile(at(u"box two/in.txt"_s)), QByteArray("IN"));
        QVERIFY(QFileInfo(at(u"box two/link"_s)).isSymLink());
        QCOMPARE(QFileInfo(at(u"box two/link"_s)).readSymLink(), u"../a.txt"_s); // as written, not made absolute
    }
    void a_copy_that_fails_leaves_nothing_behind()
    {
        writeFile(at(u"box/shut.txt"_s), "S");
        QVERIFY(QFile::setPermissions(at(u"box/shut.txt"_s), {}));
        if (QFile(at(u"box/shut.txt"_s)).open(QIODevice::ReadOnly))
            QSKIP("this account reads everything");
        const QStringList before = everything();
        QVERIFY(!done(m_f->copy(u"box"_s, u""_s, u"half"_s)));
        QVERIFY(!m_f->actionError().isEmpty());
        QCOMPARE(everything(), before);
    }
    void bin_is_the_trash_of_this_computer_and_a_link_goes_alone()
    {
        QVERIFY(QFile::link(at(u"b.txt"_s), at(u"to-b"_s)));
        QVERIFY(waitFor([&] { return namesOf(m_f).contains(u"to-b"_s); }));
        const QString trash = qEnvironmentVariable("XDG_DATA_HOME") + u"/Trash"_s;
        QVERIFY(!m_f->moveToBin(u"not-there"_s));
        QVERIFY(done(m_f->moveToBin(u"a.txt"_s)));
        QVERIFY(!QFileInfo::exists(at(u"a.txt"_s)));
        QCOMPARE(readFile(trash + u"/files/a.txt"_s), QByteArray("AAA"));
        QVERIFY(readFile(trash + u"/info/a.txt.trashinfo"_s).contains("a.txt"));
        QVERIFY(done(m_f->moveToBin(u"to-b"_s)));
        QVERIFY(!QFileInfo(at(u"to-b"_s)).isSymLink());
        QCOMPARE(readFile(at(u"b.txt"_s)), QByteArray("BBB"));
    }
};

FILES_TEST_MAIN(TstFilesActions)
#include "tst_files_actions.moc"
