// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "iconsenv.h"
#include "iconsettings.h"

// The agent path, through the real binary: exit codes, the JSON an agent reads, and refusals.
class TestDesktopCli : public QObject {
    Q_OBJECT
    struct Run { int rc; QString out, err; };
    static Run cli(const QStringList &args) {
        QProcess p;
        p.setProcessEnvironment(QProcessEnvironment::systemEnvironment());   // IconsHome set the isolated paths
        p.start(QStringLiteral(TAOS_DESKTOP_ICONS_BIN), args);
        if (!p.waitForFinished(20000)) { p.kill(); return {-1, {}, QStringLiteral("timeout")}; }
        return {p.exitCode(), QString::fromUtf8(p.readAllStandardOutput()), QString::fromUtf8(p.readAllStandardError())};
    }
private slots:
    void listJson() {
        IconsHome h;
        h.write("plan.txt");
        h.mkdir("Work");
        const Run r = cli({"list", "--json"});
        QCOMPARE(r.rc, 0);
        const QJsonArray a = QJsonDocument::fromJson(r.out.toUtf8()).array();
        QCOMPARE(a.size(), 4);
        QCOMPARE(a.at(0).toObject().value("key").toString(), QStringLiteral("home"));
        QCOMPARE(a.at(2).toObject().value("name").toString(), QStringLiteral("Work"));
        QCOMPARE(a.at(3).toObject().value("path").toString(), h.desktop() + "/plan.txt");
    }
    void setGetShowHideEnable() {
        IconsHome h;
        QCOMPARE(cli({"set", "iconSize", "large"}).rc, 0);
        QCOMPARE(cli({"get", "iconSize"}).out.trimmed(), QStringLiteral("large"));
        QCOMPARE(cli({"set", "iconSize", "enormous"}).rc, 2);
        QCOMPARE(cli({"set", "colour", "red"}).rc, 2);
        QCOMPARE(cli({"hide"}).rc, 0);
        QCOMPARE(cli({"get", "show"}).out.trimmed(), QStringLiteral("false"));
        QCOMPARE(cli({"toggle"}).rc, 0);
        QCOMPARE(cli({"get", "show"}).out.trimmed(), QStringLiteral("true"));
        QCOMPARE(cli({"disable"}).rc, 0);
        IconSettings s;
        QVERIFY(IconSettingsFile::read(h.settings(), &s));
        QVERIFY(!s.enabled);
        QCOMPARE(s.iconSize, QStringLiteral("large"));   // one key changed, the others kept
        const Run st = cli({"status"});
        QCOMPARE(st.rc, 0);
        QVERIFY(st.out.contains("enabled: false"));
        QVERIFY(st.out.contains("running: no"));
    }
    void renameTrashNewFolder() {
        IconsHome h;
        h.write("a.txt", "A");
        h.write("b.txt", "B");
        const Run clash = cli({"rename", "a.txt", "b.txt"});
        QCOMPARE(clash.rc, 1);
        QVERIFY(clash.err.contains("already exists"));
        QCOMPARE(cli({"rename", "a.txt", "c.txt"}).rc, 0);
        QVERIFY(QFile::exists(h.desktop() + "/c.txt"));
        QCOMPARE(cli({"rename", "home", "x"}).rc, 1);
        QCOMPARE(cli({"trash", "c.txt"}).rc, 0);
        QVERIFY(QFile::exists(h.trashFiles() + "/c.txt"));
        QCOMPARE(cli({"trash", "nothing-here"}).rc, 1);
        const Run nf = cli({"new-folder", "Ideas"});
        QCOMPARE(nf.rc, 0);
        QCOMPARE(nf.out.trimmed(), QStringLiteral("file:Ideas"));
        QVERIFY(QFileInfo(h.desktop() + "/Ideas").isDir());
    }
    void menuAndRun() {
        IconsHome h;
        h.write("a.txt");
        const Run m = cli({"menu", "--json"});
        QCOMPARE(m.rc, 0);
        QVERIFY(m.out.contains("\"desktop.new-folder\""));
        const Run fm = cli({"menu", "a.txt"});
        QVERIFY(fm.out.contains("file.trash"));
        QCOMPARE(cli({"run", "desktop.arrange:date"}).rc, 0);
        QCOMPARE(cli({"get", "sort"}).out.trimmed(), QStringLiteral("date"));
        QCOMPARE(cli({"run", "file.rename", "a.txt"}).rc, 2);   // needs the screen: the CLI says which command to use
        QCOMPARE(cli({"arrange", "colour"}).rc, 1);
    }
    void screenVerbsSayWhenNoDesktopRuns() {
        IconsHome h;
        const Run r = cli({"menu-open"});
        QCOMPARE(r.rc, 1);
        QVERIFY(r.err.contains("not running"));
        QCOMPARE(cli({"frobnicate"}).rc, 2);
    }
};

QTEST_GUILESS_MAIN(TestDesktopCli)
#include "test_desktopcli.moc"
