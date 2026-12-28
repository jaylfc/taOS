// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "desktopitems.h"
#include "fileops.h"
#include "iconsenv.h"
#include "iconsettings.h"
#include "mimeapps.h"
#include "desktopcontroller.h"
#include "desktopview.h"
#include <QJsonDocument>
#include <QJsonObject>
#include <QFileInfo>

// What shows on the desktop, and what the desktop does to files: never overwrite, never unlink, never leave the test home.
class TestDesktopItems : public QObject {
    Q_OBJECT
    static QStringList keys(const QVector<DesktopItem> &v) { QStringList k; for (const auto &i : v) k << i.key; return k; }
private slots:
    void overviewModeHidesTheIconsLayer() {
        // the shared desktop view file (desktop.json "mode"): overview unmaps this layer, icons or junk maps it,
        // and the change arrives through the folder watch, without polling
        IconsHome h;
        const QString view = h.dir.path() + "/config/taos/desktop.json";
        QVERIFY2(h.dir.isValid(), qPrintable(h.dir.errorString()));
        QVERIFY2(QDir().mkpath(QFileInfo(view).absolutePath()), qPrintable(view));
        auto put = [&](const QByteArray &json) {
            QFile f(view + ".tmp");
            QVERIFY(f.open(QIODevice::WriteOnly));
            f.write(json);
            f.close();
            QVERIFY(QFile::remove(view) || !QFile::exists(view));
            QVERIFY(QFile::rename(view + ".tmp", view));
        };
        put(R"({"default":"tiling","mode":"icons"})");
        DesktopController desk(DesktopController::Options{h.settings(), true, view});
        QVERIFY(desk.active());
        QSignalSpy changed(&desk, &DesktopController::settingsChanged);
        QVERIFY(DesktopViewFile::write(view, "overview"));
        QTRY_VERIFY_WITH_TIMEOUT(!desk.active(), 2000);
        QVERIFY(changed.count() >= 1);
        QFile f(view);
        QVERIFY(f.open(QIODevice::ReadOnly));
        QCOMPARE(QJsonDocument::fromJson(f.readAll()).object().value("default").toString(), QStringLiteral("tiling"));
        f.close();
        put(R"({"default":"tiling","mode":"party"})");   // any other value reads as icons
        QTRY_VERIFY_WITH_TIMEOUT(desk.active(), 2000);
        QVERIFY(DesktopViewFile::write(view, "overview"));
        QTRY_VERIFY_WITH_TIMEOUT(!desk.active(), 2000);
        QVERIFY(QFile::remove(view));                       // a missing file reads as icons
        QTRY_VERIFY_WITH_TIMEOUT(desk.active(), 2000);
        // its own "enabled": false keeps the layer off even in icons mode
        QVERIFY(desk.liveSettings()->update([](IconSettings *s) { s->enabled = false; }));
        QTRY_VERIFY_WITH_TIMEOUT(!desk.active(), 2000);
    }
    void openWithFallsBackToTheParentType() {
        // only text/plain has an app: a Markdown file is offered it (text/markdown's parent), an exact lookup is empty
        QTemporaryDir d;
        QDir().mkpath(d.path() + "/apps/applications");
        QFile e(d.path() + "/apps/applications/notes.desktop");
        QVERIFY(e.open(QIODevice::WriteOnly));
        e.write("[Desktop Entry]\nType=Application\nName=Notes\nExec=notes %f\nMimeType=text/plain;\n");
        e.close();
        QFile c(d.path() + "/apps/applications/mimeinfo.cache");
        QVERIFY(c.open(QIODevice::WriteOnly));
        c.write("[MIME Cache]\ntext/plain=notes.desktop;\n");
        c.close();
        const QStringList data{d.path() + "/apps"}, config{d.path() + "/cfg"};
        QVERIFY(MimeApps::forExactType("text/markdown", data, config).isEmpty());
        const QVector<MimeApp> apps = MimeApps::forType("text/markdown", data, config);
        QCOMPARE(apps.size(), 1);
        QCOMPARE(apps.first().name, QStringLiteral("Notes"));
        QVERIFY(apps.first().isDefault);
    }
    void homeTrashThenFoldersFirst() {
        IconsHome h;
        h.write("b.txt");
        h.write("A.txt");
        h.mkdir("Projects");
        h.write(".hidden");
        const QVector<DesktopItem> items = DesktopItems::scan(IconSettings());
        QCOMPARE(keys(items), (QStringList{"home", "trash", "file:Projects", "file:A.txt", "file:b.txt"}));
        QCOMPARE(items.at(2).kind, QStringLiteral("folder"));
        QCOMPARE(items.at(3).description, QStringLiteral("Plain text document"));
        QCOMPARE(DesktopItems::desktopDir(), h.desktop());
    }
    void settingsHideHomeAndTrash() {
        IconsHome h;
        IconSettings s;
        s.showHome = false;
        s.showTrash = false;
        QVERIFY(DesktopItems::scan(s).isEmpty());
    }
    void launcherShowsItsName() {
        IconsHome h;
        h.write("files.desktop", "[Desktop Entry]\nType=Application\nName=Files\nIcon=system-file-manager\nExec=thunar %U\n");
        const QVector<DesktopItem> items = DesktopItems::scan(IconSettings());
        const int i = DesktopItems::find(items, "Files");
        QVERIFY(i >= 0);
        QCOMPARE(items.at(i).kind, QStringLiteral("launcher"));
        QCOMPARE(items.at(i).key, QStringLiteral("file:files.desktop"));
        QVERIFY(items.at(i).iconName.startsWith("system-file-manager|"));   // the theme's icon, then the bundled app tile
    }
    void sortByDateNewestFirst() {
        IconsHome h;
        const QString old = h.write("old.txt");
        h.write("new.txt");
        QFile f(old);
        QVERIFY(f.open(QIODevice::ReadWrite));
        QVERIFY(f.setFileTime(QDateTime::currentDateTime().addDays(-3), QFileDevice::FileModificationTime));
        f.close();
        IconSettings s;
        s.sort = "date";
        s.showHome = s.showTrash = false;
        QCOMPARE(keys(DesktopItems::scan(s)), (QStringList{"file:new.txt", "file:old.txt"}));
    }
    void findByKeyNamePathAndCase() {
        IconsHome h;
        const QString p = h.write("Report.pdf");
        const QVector<DesktopItem> items = DesktopItems::scan(IconSettings());
        const int i = DesktopItems::find(items, "file:Report.pdf");
        QVERIFY(i >= 0);
        QCOMPARE(DesktopItems::find(items, "Report.pdf"), i);
        QCOMPARE(DesktopItems::find(items, p), i);
        QCOMPARE(DesktopItems::find(items, "report.PDF"), i);
        QCOMPARE(DesktopItems::find(items, "nothing"), -1);
    }
    void renameRefusesAnExistingName() {
        IconsHome h;
        const QString a = h.write("a.txt", "keep me");
        h.write("b.txt", "and me");
        QString err, np;
        QVERIFY(!FileOps::rename(a, "b.txt", &np, &err));
        QVERIFY2(err.contains("already exists"), qPrintable(err));
        QFile b(h.desktop() + "/b.txt");
        QVERIFY(b.open(QIODevice::ReadOnly));
        QCOMPARE(b.readAll(), QByteArray("and me"));   // nothing overwritten
        QVERIFY(QFile::exists(a));
        QVERIFY(!FileOps::rename(a, "x/y", &np, &err));
        QVERIFY(!FileOps::rename(a, "  ", &np, &err));
        QVERIFY(!FileOps::rename(a, "..", &np, &err));
        QVERIFY(FileOps::rename(a, "A.txt", &np, &err));   // a case-only change of the same file is fine
        QVERIFY(QFile::exists(h.desktop() + "/A.txt"));
    }
    void trashGoesToThisHomesTrash() {
        IconsHome h;
        const QString p = h.write("draft.txt");
        QCOMPARE(DesktopItems::trashCount(), 0);
        QString err;
        QVERIFY2(FileOps::trash(p, &err), qPrintable(err));
        QVERIFY(!QFile::exists(p));
        QVERIFY(QFile::exists(h.trashFiles() + "/draft.txt"));            // restorable, inside the test home
        QVERIFY(QFile::exists(h.trashInfo() + "/draft.txt.trashinfo"));
        QCOMPARE(DesktopItems::trashCount(), 1);
        const QVector<DesktopItem> items = DesktopItems::scan(IconSettings());
        QVERIFY(items.at(1).iconName.endsWith("trash-full.svg"));
        QVERIFY(FileOps::emptyTrash(&err));
        QCOMPARE(DesktopItems::trashCount(), 0);
    }
    void newFolderNumbersInsteadOfClashing() {
        IconsHome h;
        QString c1, c2, err;
        QVERIFY(FileOps::newFolder(h.desktop(), QString(), &c1, &err));
        QVERIFY(FileOps::newFolder(h.desktop(), QString(), &c2, &err));
        QCOMPARE(QFileInfo(c1).fileName(), QStringLiteral("New folder"));
        QCOMPARE(QFileInfo(c2).fileName(), QStringLiteral("New folder 2"));
    }
    void moveIntoRefusesClashAndSelf() {
        IconsHome h;
        const QString dir = h.mkdir("Box");
        const QString a = h.write("a.txt", "outer");
        QFile inner(dir + "/a.txt");
        QVERIFY(inner.open(QIODevice::WriteOnly));
        inner.write("inner");
        inner.close();
        QString err;
        QVERIFY(!FileOps::moveInto({a}, dir, &err));
        QVERIFY(QFile::exists(a));
        QVERIFY(!FileOps::moveInto({dir}, dir + "/", &err));
        const QString b = h.write("b.txt");
        QVERIFY(FileOps::moveInto({b}, dir, &err));
        QVERIFY(QFile::exists(dir + "/b.txt"));
    }
    void copyIntoNamesACopy() {
        IconsHome h;
        const QString src = h.write("notes.md", "n");
        QString err;
        QVERIFY(FileOps::copyInto({src}, h.desktop(), &err));
        QVERIFY(QFile::exists(h.desktop() + "/notes copy.md"));
        QVERIFY(FileOps::copyInto({src}, h.desktop(), &err));
        QVERIFY(QFile::exists(h.desktop() + "/notes copy 2.md"));
    }
    // Desktop files and mime lists for the file manager tests. Every one lives in the test home, and the
    // system application dirs are out of reach, so the machine's own apps never take part.
    static void putFile(const QString &path, const QByteArray &body) {
        QVERIFY(QDir().mkpath(QFileInfo(path).absolutePath()));
        QFile f(path);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(body);
    }
    static void putApp(const IconsHome &h, const QString &id, const QByteArray &categories) {
        const QByteArray prog = id.chopped(8).toUtf8();
        putFile(h.data() + "/applications/" + id,
                "[Desktop Entry]\nType=Application\nName=" + prog + "\nExec=" + prog + " %U\nCategories=" + categories + "\n");
    }
    static void putCache(const IconsHome &h, const QByteArray &ids) {
        putFile(h.data() + "/applications/mimeinfo.cache", "[MIME Cache]\ninode/directory=" + ids + "\n");
    }
    static void putDefault(const IconsHome &h, const QByteArray &id) {
        putFile(h.dir.path() + "/config/mimeapps.list", "[Default Applications]\ninode/directory=" + id + "\n");
    }
    // A gio that only writes down how it was called, first on PATH.
    static QString fakeGio(const IconsHome &h) {
        const QString bin = h.dir.path() + "/bin";
        putFile(bin + "/gio", "#!/bin/sh\necho \"$*\" >> \"" + h.dir.path().toUtf8() + "/gio.log\"\n");
        QFile::setPermissions(bin + "/gio", QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
        qputenv("PATH", (bin + u':' + qEnvironmentVariable("PATH")).toUtf8());
        return h.dir.path() + "/gio.log";
    }
    static QStringList gioCalls(const QString &log) {
        QFile f(log);
        if (!f.open(QIODevice::ReadOnly)) return {};
        return QString::fromUtf8(f.readAll()).split(u'\n', Qt::SkipEmptyParts);
    }
    static DesktopItem itemOf(const QString &kind, const QString &path = {}) {
        DesktopItem it;
        it.kind = kind;
        it.path = path;
        return it;
    }
    void foldersOpenInTheFileManager() {
        IconsHome h;
        qputenv("XDG_DATA_DIRS", (h.dir.path() + "/sysdata").toUtf8());
        putApp(h, "editor.desktop", "Utility;TextEditor;");
        putApp(h, "files.desktop", "System;FileTools;FileManager;");
        putApp(h, "otherfiles.desktop", "System;FileManager;");
        const QStringList data{h.data()}, config{h.dir.path() + "/config"};

        // editor first and file manager second in mimeinfo.cache: the file manager
        putCache(h, "editor.desktop;files.desktop;");
        QCOMPARE(MimeApps::fileManager(data, config), QStringLiteral("files.desktop"));

        // an editor as the person's default for inode/directory still gives the file manager
        putDefault(h, "editor.desktop;");
        QCOMPARE(MimeApps::forExactType("inode/directory", data, config).first().id, QStringLiteral("editor.desktop"));
        QCOMPARE(MimeApps::fileManager(data, config), QStringLiteral("files.desktop"));

        // a file manager as the default beats another one
        putCache(h, "editor.desktop;files.desktop;otherfiles.desktop;");
        putDefault(h, "otherfiles.desktop;");
        QCOMPARE(MimeApps::fileManager(data, config), QStringLiteral("otherfiles.desktop"));

        // opening: the Trash, Home and a folder go to the file manager through gio launch
        const QString log = fakeGio(h);
        const QString files = h.data() + "/applications/otherfiles.desktop";
        const QString folder = h.mkdir("Projects");
        QString err;
        QVERIFY2(FileOps::open(itemOf("trash"), &err), qPrintable(err));
        QVERIFY2(FileOps::open(itemOf("home", QDir::homePath()), &err), qPrintable(err));
        QVERIFY2(FileOps::open(itemOf("folder", folder), &err), qPrintable(err));
        QTRY_COMPARE_WITH_TIMEOUT(gioCalls(log).size(), 3, 3000);
        QCOMPARE(gioCalls(log), (QStringList{"launch " + files + " trash:///", "launch " + files + " " + QDir::homePath(),
                                             "launch " + files + " " + folder}));

        // a text file still goes to gio open
        const QString text = h.write("notes.txt");
        QVERIFY2(FileOps::open(itemOf("file", text), &err), qPrintable(err));
        QTRY_COMPARE_WITH_TIMEOUT(gioCalls(log).size(), 4, 3000);
        QCOMPARE(gioCalls(log).last(), QStringLiteral("open ") + text);
    }
    void noFileManagerOpensNothing() {
        // only an editor: an empty string, and open of the Trash returns the error and starts nothing
        IconsHome h;
        qputenv("XDG_DATA_DIRS", (h.dir.path() + "/sysdata").toUtf8());
        putApp(h, "editor.desktop", "Utility;TextEditor;");
        putCache(h, "editor.desktop;");
        putDefault(h, "editor.desktop;");
        QCOMPARE(MimeApps::fileManager({h.data()}, {h.dir.path() + "/config"}), QString());
        const QString log = fakeGio(h);
        QString err;
        QVERIFY(!FileOps::open(itemOf("trash"), &err));
        QCOMPARE(err, QStringLiteral("No file manager is installed. Get one from the Store."));
        QVERIFY(!FileOps::open(itemOf("folder", h.mkdir("Projects")), &err));
        QCOMPARE(err, QStringLiteral("No file manager is installed. Get one from the Store."));
        QTest::qWait(300);
        QVERIFY(gioCalls(log).isEmpty());
    }
};

QTEST_GUILESS_MAIN(TestDesktopItems)
#include "test_desktopitems.moc"
