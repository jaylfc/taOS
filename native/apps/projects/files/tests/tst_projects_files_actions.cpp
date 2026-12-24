// SPDX-License-Identifier: AGPL-3.0-or-later
// New folder, Move to trash and Copy path (src/fileactions.*) against the fake controller
// (tests/fake_files.py): bad and existing names, a folder made at the root and inside a folder, a file and a
// folder moved to the trash, an empty entry, a refusal, an answer that comes after the folder changed, the
// clipboard, and no engine.
#include <QClipboard>
#include <QDir>
#include <QGuiApplication>
#include <QSignalSpy>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"
#include "../src/fileactions.h"
#include "../src/filesengine.h"

using Taos::ProjectsApp::FileActions;

class TstProjectsFilesActions : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;
    QQuickWindow *m_window = nullptr;
    FileActions *m_actions = nullptr;

    void control(const QJsonObject &files)
    {
        httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(QJsonObject{{u"files"_s, files}}).toJson(QJsonDocument::Compact));
    }
    void failNext(const QString &path)
    {
        control({{u"fail"_s, QJsonObject{{u"status"_s, 403}, {u"error"_s, u"You can only read here"_s}, {u"path"_s, path}}}});
    }
    QJsonObject stats() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})); }
    int watchOpen() { return stats().value(u"watch_open"_s).toInt(); }
    /// How many files requests so far used the method, and went to the path when one is given (as sent over the wire).
    int count(const QString &method, const QString &path = {})
    {
        int n = 0;
        for (const QJsonValue &v : stats().value(u"files_reqs"_s).toArray()) {
            const QJsonObject o = v.toObject();
            n += o.value(u"method"_s).toString() == method && (path.isEmpty() || o.value(u"path"_s).toString() == path);
        }
        return n;
    }
    static QObject *named(QQuickWindow *w, const QString &n) { return w->objectName() == n ? w : w->findChild<QObject *>(n, Qt::FindChildrenRecursively); }
    QObject *engine()
    {
        QQuickItem *tab = m_window ? byName(m_window, u"filesTab"_s) : nullptr;
        return tab ? tab->findChild<QObject *>(u"filesEngine"_s) : nullptr;
    }
    QString str(const char *p) { return engine() ? engine()->property(p).toString() : QString(); }
    QStringList names() { return engine() ? engine()->property("names").toStringList() : QStringList(); }
    QString errorText() { return m_actions->property("errorText").toString(); }
    bool busy() { return m_actions->property("busy").toBool(); }
    bool inFolder(const QString &path, const QString &name) { return waitFor([&] { return str("path") == path && names().contains(name); }); }
    void openFolder(const QString &path) { QMetaObject::invokeMethod(engine(), "openFolder", Q_ARG(QString, path)); }
    QVariantMap row(const QString &name)
    {
        auto *rows = engine()->property("rows").value<QObject *>();
        for (int i = 0; rows && i < rows->property("count").toInt(); ++i) {
            QVariantMap r;
            QMetaObject::invokeMethod(rows, "get", Q_RETURN_ARG(QVariantMap, r), Q_ARG(int, i));
            if (r.value(u"name"_s).toString() == name)
                return r;
        }
        return {};
    }
    bool start()
    {
        m_window = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!m_window)
            return false;
        m_window->resize(1280, 820);
        QObject *e = named(m_window, u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s; }, 15000))
            return false;
        QObject *tabs = named(m_window, u"tabRegistry"_s);
        if (!waitFor([&] { return tabs->property("ids").toStringList().contains(u"files"_s); }))
            return false;
        QMetaObject::invokeMethod(tabs, "pick", Q_ARG(QVariant, u"files"_s));
        if (!inFolder(QString(), u"reports"_s))
            return false;
        m_actions = new FileActions;
        m_actions->setProperty("files", QVariant::fromValue(engine()));
        for (const char *p : {"files", "busy", "errorText"})
            if (m_actions->metaObject()->indexOfProperty(p) < 0)
                return false;
        return m_actions->property("files").value<QObject *>() == engine();
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_cache.isValid());
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        m_port = quint16(m_fake->url().port());
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase() { delete m_host; delete m_fake; }
    void init()
    {
        httpRaw(m_port, "POST", "/__fake/projects", R"({"seed":true})");
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
        QGuiApplication::clipboard()->clear();
    }
    void cleanup()
    {
        delete m_actions;
        m_actions = nullptr;
        m_window = nullptr;
        m_host->unload();
        QVERIFY(waitFor([&] { return watchOpen() == 0; }));
    }
    void bad_and_existing_names_are_refused_and_nothing_is_sent()
    {
        QVERIFY(start());
        const QString empty = u"Type a name for the folder."_s;
        const QString bad = u"A folder name can't be . or .. or have a / in it."_s;
        const QList<QPair<QString, QString>> cases{
            {QString(), empty}, {u"   "_s, empty}, {u"."_s, bad}, {u".."_s, bad}, {u"a/b"_s, bad},
            {u"nul"_s + QChar(0) + u"x"_s, bad}, {QString(256, u'a'), u"That name is too long."_s},
            {u"reports"_s, u"There is already something called \"reports\" here."_s}};
        for (const auto &c : cases) {
            m_actions->clearError();
            m_actions->newFolder(c.first);
            QTest::qWait(200);
            QCOMPARE(errorText(), c.second);
            QCOMPARE(count(u"POST"_s), 0);
            QVERIFY(!busy());
        }
        QCOMPARE(m_actions->nameProblem(u"Reports"_s), QString());
        QSignalSpy made(m_actions, &FileActions::folderMade);
        m_actions->newFolder(u"Reports"_s);
        QVERIFY(waitFor([&] { return made.count() == 1; }));
        QCOMPARE(count(u"POST"_s, u"/api/projects/taos/mkdir"_s), 1);
        QVERIFY(waitFor([&] { return !busy(); }));
    }
    void a_new_folder_appears_where_you_are()
    {
        QVERIFY(start());
        QSignalSpy made(m_actions, &FileActions::folderMade);
        m_actions->newFolder(u"  drafts  "_s);   // trimmed first
        QVERIFY(busy());
        QVERIFY(waitFor([&] { return made.count() == 1; }));
        QCOMPARE(made.at(0).at(0).toString(), u"drafts"_s);
        QCOMPARE(count(u"POST"_s, u"/api/projects/taos/mkdir"_s), 1);
        QVERIFY(!busy()); QCOMPARE(errorText(), QString());
        QVERIFY(waitFor([&] { return names().contains(u"drafts"_s); }));

        openFolder(u"reports"_s);
        QVERIFY(inFolder(u"reports"_s, u"weekly.md"_s));
        m_actions->newFolder(u"notes"_s);
        QVERIFY(waitFor([&] { return made.count() == 2; }));
        QCOMPARE(count(u"POST"_s, u"/api/projects/taos/mkdir"_s), 2);
        QVERIFY(waitFor([&] { return names().contains(u"notes"_s); }));
        openFolder(QString());
        QVERIFY(inFolder(QString(), u"reports"_s));
        QVERIFY(!names().contains(u"notes"_s));   // made inside reports, not at the root
    }
    void trash_moves_one_file_and_one_folder()
    {
        QVERIFY(start());
        QSignalSpy gone(m_actions, &FileActions::trashed);
        const QStringList before = names();
        QStringList left = before;
        for (const QString &name : {u"notes.txt"_s, u"assets"_s}) {
            QVERIFY(before.contains(name));
            m_actions->moveToTrash(row(name));
            QVERIFY(waitFor([&] { return gone.count() == before.size() - left.size() + 1; }));
            QCOMPARE(gone.last().at(0).toString(), name);
            QCOMPARE(count(u"DELETE"_s, u"/api/projects/taos/files/"_s + name), 1);
            QVERIFY(waitFor([&] { return !names().contains(name); }));
            left.removeAll(name);
            QCOMPARE(names(), left);
        }
        QVERIFY(!busy());

        // an odd name: spaces, #, % and a letter outside ASCII
        openFolder(u"reports"_s);
        const QString odd = u"Q4 plan #2 100% caf\u00e9.md"_s;
        QVERIFY(inFolder(u"reports"_s, odd));
        const QVariantMap oddRow = row(odd);
        QCOMPARE(oddRow.value(u"path"_s).toString(), u"reports/"_s + odd);
        m_actions->moveToTrash(oddRow);
        QVERIFY(waitFor([&] { return gone.count() == 3; }));
        QCOMPARE(count(u"DELETE"_s, u"/api/projects/taos/files/reports/Q4%20plan%20%232%20100%25%20caf%C3%A9.md"_s), 1);
        QVERIFY(waitFor([&] { return !names().contains(odd); }));
        QVERIFY(names().contains(u"weekly.md"_s));
        QCOMPARE(count(u"DELETE"_s), 3);
    }
    void an_empty_entry_sends_nothing()
    {
        QVERIFY(start());
        QSignalSpy gone(m_actions, &FileActions::trashed);
        m_actions->moveToTrash({});
        m_actions->moveToTrash({{u"name"_s, u"notes.txt"_s}, {u"path"_s, QString()}});
        QTest::qWait(300);
        QCOMPARE(count(u"DELETE"_s), 0);
        m_actions->moveToTrash(row(u"notes.txt"_s));
        QVERIFY(waitFor([&] { return gone.count() == 1; }));
        QCOMPARE(count(u"DELETE"_s), 1);
        QVERIFY(waitFor([&] { return !names().contains(u"notes.txt"_s); }));
    }
    void a_refusal_keeps_the_row_and_says_why()
    {
        QVERIFY(start());
        QSignalSpy made(m_actions, &FileActions::folderMade);
        QSignalSpy gone(m_actions, &FileActions::trashed);
        failNext(u"mkdir"_s);
        m_actions->newFolder(u"drafts"_s);
        QVERIFY(waitFor([&] { return !errorText().isEmpty(); }));
        QVERIFY(!busy()); QCOMPARE(made.count(), 0);
        QTest::qWait(200);
        QVERIFY(!names().contains(u"drafts"_s));

        m_actions->clearError(); QCOMPARE(errorText(), QString());
        failNext(u"notes.txt"_s);
        m_actions->moveToTrash(row(u"notes.txt"_s));
        QVERIFY(waitFor([&] { return !errorText().isEmpty(); }));
        QVERIFY(!busy()); QCOMPARE(gone.count(), 0);
        QTest::qWait(200);
        QVERIFY(names().contains(u"notes.txt"_s));
    }
    void a_late_answer_does_not_reach_the_next_folder()
    {
        QVERIFY(start());
        QSignalSpy made(m_actions, &FileActions::folderMade);
        // refused, so a late answer would show as an error on the new folder
        failNext(u"mkdir"_s);
        m_actions->newFolder(u"drafts"_s);
        openFolder(u"reports"_s);   // before the event loop runs again
        QVERIFY(inFolder(u"reports"_s, u"weekly.md"_s));
        QTest::qWait(500);
        QCOMPARE(count(u"POST"_s, u"/api/projects/taos/mkdir"_s), 1);   // it was sent, and answered
        QVERIFY(!busy()); QCOMPARE(errorText(), QString());
        QCOMPARE(made.count(), 0);

        // the same when the answer is good
        openFolder(QString());
        QVERIFY(inFolder(QString(), u"reports"_s));
        m_actions->newFolder(u"later"_s);
        openFolder(u"reports"_s);
        QVERIFY(inFolder(u"reports"_s, u"weekly.md"_s));
        QTest::qWait(500);
        QCOMPARE(count(u"POST"_s, u"/api/projects/taos/mkdir"_s), 2);
        QVERIFY(!busy()); QCOMPARE(errorText(), QString());
        QCOMPARE(made.count(), 0);
    }
    void copy_path_is_on_the_clipboard()
    {
        QVERIFY(start());
        openFolder(u"reports"_s);
        QVERIFY(inFolder(u"reports"_s, u"weekly.md"_s));
        m_actions->copyPath(row(u"weekly.md"_s));
        QCOMPARE(QGuiApplication::clipboard()->text(), u"reports/weekly.md"_s);
    }
    void no_files_no_crash()
    {
        QVERIFY(start());
        FileActions bare;
        QCOMPARE(bare.nameProblem(u"reports"_s), QString());
        bare.newFolder(u"drafts"_s);
        bare.moveToTrash({{u"name"_s, u"notes.txt"_s}, {u"path"_s, u"notes.txt"_s}});
        bare.copyPath({{u"path"_s, u"notes.txt"_s}});
        bare.clearError();
        bare.setProperty("files", QVariant::fromValue<QObject *>(m_actions));
        QCOMPARE(bare.property("files").value<QObject *>(), nullptr);
        bare.newFolder(u"drafts"_s);
        auto *own = new Taos::ProjectsApp::FilesEngine;
        bare.setProperty("files", QVariant::fromValue<QObject *>(own));
        QCOMPARE(bare.property("files").value<QObject *>(), static_cast<QObject *>(own));
        delete own;
        QCOMPARE(bare.property("files").value<QObject *>(), nullptr);
        bare.newFolder(u"drafts"_s);
        bare.moveToTrash({{u"name"_s, u"notes.txt"_s}, {u"path"_s, u"notes.txt"_s}});
        QTest::qWait(300);
        QCOMPARE(count(u"POST"_s), 0);
        QCOMPARE(count(u"DELETE"_s), 0);
        QVERIFY(!bare.busy());
        m_actions->setProperty("files", QVariant::fromValue(&bare));
        QCOMPARE(m_actions->property("files").value<QObject *>(), nullptr);
        m_actions->setProperty("files", QVariant::fromValue(engine()));
        QSignalSpy made(m_actions, &FileActions::folderMade);
        m_actions->newFolder(u"drafts"_s);
        QVERIFY(waitFor([&] { return made.count() == 1; }));
        QCOMPARE(count(u"POST"_s), 1);
    }
};

QTEST_MAIN(TstProjectsFilesActions)
#include "tst_projects_files_actions.moc"
