// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "desktopitems.h"
#include "fileops.h"
#include "iconsenv.h"
#include "iconsettings.h"
#include "mimeapps.h"

// What shows on the desktop, and what the desktop does to files: never overwrite, never unlink, never leave the test home.
class TestDesktopItems : public QObject {
    Q_OBJECT
    static QStringList keys(const QVector<DesktopItem> &v) { QStringList k; for (const auto &i : v) k << i.key; return k; }
private slots:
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
};

QTEST_GUILESS_MAIN(TestDesktopItems)
#include "test_desktopitems.moc"
