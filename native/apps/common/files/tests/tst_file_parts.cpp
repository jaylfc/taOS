// SPDX-License-Identifier: AGPL-3.0-or-later
// The shared file parts take a place, not a project: "workspace" and a project's files ask their own routes,
// changing the place keeps nothing of the old one and no place asks nothing. Against the fake controller, whose
// files routes come from projects/files/tests/fake_files.py. Also: nothing in this folder may lean on Projects.
#include <QDirIterator>
#include <QTemporaryDir>

#include "../../../projects/tests/shellhelpers.h"
#include "docengine.h"
#include "fileactions.h"
#include "filesengine.h"
#include "taosqt/api.h"
#include "uploads.h"

namespace Parts = Taos::FileParts;

class TstFileParts : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    quint16 m_port = 0;
    Parts::FilesEngine *m_files = nullptr;

    QJsonObject stats() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})); }
    int watchOpen() { return stats().value(u"watch_open"_s).toInt(); }
    QStringList asked()
    {
        QStringList out;
        for (const QJsonValue &v : stats().value(u"files_reqs"_s).toArray())
            out << v.toObject().value(u"path"_s).toString();
        return out;
    }
    QString str(const char *p) const { return m_files->property(p).toString(); }
    QStringList names() const { return m_files->property("names").toStringList(); }
    bool show(const QString &place)
    {
        m_files->setProperty("location", place);
        m_files->setProperty("active", true);
        return waitFor([&] { return str("state") == u"ready"_s && !names().isEmpty() && !str("statsText").isEmpty(); });
    }
    /// Every route of this place was asked, and nothing outside it.
    void askedOnly(const QString &place)
    {
        const QString root = Taos::Files::root(place);
        QVERIFY(!root.isEmpty());
        QVERIFY(waitFor([&] { return asked().contains(root + u"/stats"_s); }));
        const QStringList all = asked();
        QVERIFY(all.contains(root + u"/files"_s));
        QVERIFY(all.contains(root + u"/files/watch"_s));
        for (const QString &path : all)
            QVERIFY2(path.startsWith(root + u'/'), qPrintable(path));
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        m_port = quint16(m_fake->url().port());
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void init()
    {
        httpRaw(m_port, "POST", "/__fake/projects", R"({"seed":true})");
        m_files = new Parts::FilesEngine;
    }
    void cleanup()
    {
        delete m_files;
        m_files = nullptr;
        QVERIFY(waitFor([&] { return watchOpen() == 0; }));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void workspace_asks_the_workspace_route()
    {
        QVERIFY(show(u"workspace"_s));
        QVERIFY(names().contains(u"desk.txt"_s));
        askedOnly(u"workspace"_s);
    }

    void a_project_asks_the_project_route()
    {
        QVERIFY(show(u"project:taos"_s));
        QVERIFY(names().contains(u"reports"_s));
        askedOnly(u"project:taos"_s);
    }

    void another_place_keeps_nothing_of_the_old_one()
    {
        QVERIFY(show(u"project:taos"_s));
        m_files->openFolder(u"reports"_s);
        QVERIFY(waitFor([&] { return names().contains(u"weekly.md"_s) && watchOpen() == 1; }));
        m_files->select(u"weekly.md"_s);
        const int watched = stats().value(u"watch_total"_s).toInt();
        m_files->setProperty("location", u"workspace"_s);
        // at once, before anything has answered
        QVERIFY(names().isEmpty());
        QCOMPARE(str("selectedName"), QString());
        QCOMPARE(str("path"), QString());
        QCOMPARE(str("statsText"), QString());
        QVERIFY(waitFor([&] { return names().contains(u"desk.txt"_s); }));
        QVERIFY(!names().contains(u"reports"_s));
        // the old watch is closed, one for the new place is open
        QVERIFY(waitFor([&] { return watchOpen() == 1 && stats().value(u"watch_total"_s).toInt() == watched + 1; }));
        QVERIFY(asked().contains(Taos::Files::watchPath(u"workspace"_s)));
    }

    void no_place_asks_nothing()
    {
        m_files->setProperty("active", true);
        m_files->refresh();
        m_files->setProperty("location", QString());
        Parts::UploadsEngine uploads;
        QTemporaryDir dir;
        QFile file(dir.filePath(u"a.txt"_s));
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.close();
        QCOMPARE(uploads.add(QString(), QString(), {QUrl::fromLocalFile(file.fileName())}), 0);
        QTest::qWait(400);
        QCOMPARE(asked(), QStringList());
    }

    void the_other_engines_use_the_place()
    {
        QVERIFY(show(u"workspace"_s));
        Parts::FileActions actions;
        actions.setProperty("files", QVariant::fromValue<QObject *>(m_files));
        actions.newFolder(u"drafts"_s);
        QVERIFY(waitFor([&] { return asked().contains(u"/api/workspace/mkdir"_s); }));

        Parts::DocEngine doc;
        doc.setProperty("location", u"workspace"_s);
        doc.load(u"desk.txt"_s, u"desk.txt"_s, 5);
        QVERIFY(waitFor([&] { return doc.state() == u"ready"_s; }));
        QVERIFY(asked().contains(u"/api/workspace/files/desk.txt"_s));

        Parts::UploadsEngine uploads;
        QTemporaryDir dir;
        QFile file(dir.filePath(u"sent.txt"_s));
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.write("x");
        file.close();
        QCOMPARE(uploads.add(u"workspace"_s, QString(), {QUrl::fromLocalFile(file.fileName())}), 1);
        QVERIFY(waitFor([&] { return uploads.finished() == 1; }));
        QVERIFY(asked().contains(u"/api/workspace/files/upload"_s));
        for (const QString &path : asked())
            QVERIFY2(path.startsWith(u"/api/workspace/"_s), qPrintable(path));
    }

    void the_words_name_the_place()
    {
        QVERIFY(show(u"workspace"_s));
        QVERIFY2(str("statsText").contains(u" in this folder, "_s), qPrintable(str("statsText")));
        delete m_files;
        m_files = new Parts::FilesEngine;
        m_files->setProperty("placeName", u"this project"_s);
        QVERIFY(show(u"project:taos"_s));
        QVERIFY2(str("statsText").contains(u" in this project, "_s), qPrintable(str("statsText")));
        httpRaw(m_port, "POST", "/__fake/projects", R"({"files":{"unknown_stats":true}})");
        m_files->refresh();
        QVERIFY(waitFor([&] { return str("statsText") == u"Project size unknown"_s; }));
        m_files->setProperty("placeName", u"this folder"_s);
        m_files->refresh();
        QVERIFY(waitFor([&] { return str("statsText") == u"Folder size unknown"_s; }));
    }

    void the_parts_do_not_lean_on_projects()
    {
        // put together here, so that this file does not hold what it looks for
        const QStringList forbidden{u"Taos."_s + u"Projects"_s, u"Projects"_s + u"App"_s, u"\"project"_s + u":\""_s};
        QDirIterator it(QStringLiteral(FILE_PARTS_DIR), QDir::Files, QDirIterator::Subdirectories);
        int read = 0;
        while (it.hasNext()) {
            QFile f(it.next());
            QVERIFY(f.open(QIODevice::ReadOnly));
            const QString text = QString::fromUtf8(f.readAll());
            ++read;
            for (const QString &word : forbidden)
                QVERIFY2(!text.contains(word), qPrintable(f.fileName() + u" holds "_s + word));
        }
        QVERIFY(read > 0);
    }
};

QTEST_MAIN(TstFileParts)
#include "tst_file_parts.moc"
