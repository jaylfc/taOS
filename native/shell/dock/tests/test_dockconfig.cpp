// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDir>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "dockcli.h"
#include "dockconfig.h"

class DockConfigTest : public QObject {
    Q_OBJECT
private slots:
    void roundTrip() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/taos/dock.json");   // the folder does not exist yet
        DockConfig c;
        c.position = QStringLiteral("left"); c.attached = true; c.autohide = true; c.size = QStringLiteral("large");
        c.magnify = QStringLiteral("true"); c.hideInTiling = false; c.outputs = QStringLiteral("all");
        c.pinned = {QStringLiteral("a"), QStringLiteral("b")}; c.pinnedSet = true;
        QVERIFY(DockConfigFile::write(p, c));
        DockConfig r;
        QVERIFY(DockConfigFile::read(p, &r));
        QVERIFY(r == c);
        // atomic: no temp file is left beside it
        QCOMPARE(QDir(QFileInfo(p).absolutePath()).entryList(QDir::Files).size(), 1);
    }
    void gapSettingRoundTripsAndValidates() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        DockConfig c;
        QCOMPARE(c.gap, -1);                       // unset: the session default applies
        QVERIFY(DockConfigFile::setKey(&c, QStringLiteral("gap"), QStringLiteral("4")));
        QCOMPARE(c.gap, 4);
        QCOMPARE(DockConfigFile::getKey(c, QStringLiteral("gap")), QStringLiteral("4"));
        QVERIFY(DockConfigFile::write(p, c));
        DockConfig r;
        QVERIFY(DockConfigFile::read(p, &r));
        QCOMPARE(r.gap, 4);
        QVERIFY(!DockConfigFile::setKey(&c, QStringLiteral("gap"), QStringLiteral("25")));
        QVERIFY(!DockConfigFile::setKey(&c, QStringLiteral("gap"), QStringLiteral("wide")));
        QVERIFY(DockConfigFile::setKey(&c, QStringLiteral("gap"), QStringLiteral("default")));
        QCOMPARE(c.gap, -1);
    }
    void previewKeysFromTheCommandLine() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        QString out, err;
        const auto run = [&](const QStringList &args) { out.clear(); return DockCli::run(args, p, &out, &err, {}); };
        QCOMPARE(run({QStringLiteral("get"), QStringLiteral("previews")}), 0);
        QCOMPARE(out, QStringLiteral("true\n"));
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("previews"), QStringLiteral("false")}), 0);
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("previewDelay"), QStringLiteral("800")}), 0);
        QCOMPARE(run({QStringLiteral("set"), QStringLiteral("previewDelay"), QStringLiteral("2001")}), 1);
        QCOMPARE(run({QStringLiteral("get"), QStringLiteral("previews")}), 0);
        QCOMPARE(out, QStringLiteral("false\n"));
        QCOMPARE(run({QStringLiteral("get"), QStringLiteral("previewDelay")}), 0);
        QCOMPARE(out, QStringLiteral("800\n"));
    }
    void defaultsAndSanitising() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        DockConfig r;
        QVERIFY(!DockConfigFile::read(p, &r));
        QCOMPARE(r.position, QStringLiteral("bottom"));
        QVERIFY(!r.pinnedSet);
        QVERIFY(r.hideInTiling);
        QFile f(p);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(R"({"position":"top","size":"huge","outputs":"some","attached":"yes","pinned":["x","x",""]})");
        f.close();
        QVERIFY(DockConfigFile::read(p, &r));
        QCOMPARE(r.position, QStringLiteral("bottom"));
        QCOMPARE(r.size, QStringLiteral("small"));
        QCOMPARE(r.outputs, QStringLiteral("primary"));
        QVERIFY(!r.attached);
        QCOMPARE(r.pinned, QStringList{QStringLiteral("x")});
        QVERIFY(r.pinnedSet);
    }
    void liveReloadFollowsExternalWrites() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        DockConfig c;
        QVERIFY(DockConfigFile::write(p, c));
        DockSettings s(p);
        QCOMPARE(s.position(), QStringLiteral("bottom"));
        QSignalSpy spy(&s, &DockSettings::changed);
        c.position = QStringLiteral("right");
        QVERIFY(DockConfigFile::write(p, c));          // a CLI or another process, by atomic rename
        QTRY_COMPARE(s.position(), QStringLiteral("right"));
        QVERIFY(spy.count() >= 1);
        c.autohide = true;
        QVERIFY(DockConfigFile::write(p, c));          // and again: the watch survives the rename
        QTRY_VERIFY(s.autohide());
        QSignalSpy pin(&s, &DockSettings::pinnedChanged);
        c.pinned = {QStringLiteral("z")}; c.pinnedSet = true;
        QVERIFY(DockConfigFile::write(p, c));
        QTRY_COMPARE(pin.count(), 1);
        QCOMPARE(s.config().pinned, QStringList{QStringLiteral("z")});
    }
    void aFileThatAppearsLaterIsPickedUp() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        DockSettings s(p);
        QVERIFY(!s.autohide());
        DockConfig c; c.autohide = true;
        QVERIFY(DockConfigFile::write(p, c));
        QTRY_VERIFY(s.autohide());
    }
    void setWritesAndRejectsBadValues() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        DockSettings s(p, false);
        QVERIFY(s.set(QStringLiteral("size"), QStringLiteral("small")));
        QVERIFY(!s.set(QStringLiteral("size"), QStringLiteral("tiny")));
        QVERIFY(!s.lastError().isEmpty());
        QVERIFY(!s.set(QStringLiteral("nonsense"), QStringLiteral("x")));
        QVERIFY(s.set(QStringLiteral("hideInTiling"), QStringLiteral("off")));
        DockConfig r;
        QVERIFY(DockConfigFile::read(p, &r));
        QCOMPARE(r.size, QStringLiteral("small"));
        QVERIFY(!r.hideInTiling);
    }
    void cliGetSetPinList() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        const QStringList dirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        QString out, err;
        QCOMPARE(DockCli::run({QStringLiteral("set"), QStringLiteral("position"), QStringLiteral("left")}, p, &out, &err, dirs), 0);
        out.clear();
        QCOMPARE(DockCli::run({QStringLiteral("get"), QStringLiteral("position")}, p, &out, &err, dirs), 0);
        QCOMPARE(out, QStringLiteral("left\n"));
        QCOMPARE(DockCli::run({QStringLiteral("set"), QStringLiteral("position"), QStringLiteral("up")}, p, &out, &err, dirs), 1);
        QVERIFY(!err.isEmpty());
        // a new person's pinned list is the defaults; pin adds to it, unpin removes
        out.clear();
        QCOMPARE(DockCli::run({QStringLiteral("list")}, p, &out, &err, dirs), 0);
        QVERIFY(out.contains(QStringLiteral("my.taos.dashboard")));
        QVERIFY(out.contains(QStringLiteral("foot")));
        QCOMPARE(DockCli::run({QStringLiteral("unpin"), QStringLiteral("foot")}, p, &out, &err, dirs), 0);
        out.clear();
        QCOMPARE(DockCli::run({QStringLiteral("list")}, p, &out, &err, dirs), 0);
        QVERIFY(!out.contains(QStringLiteral("foot\t")));
        QCOMPARE(DockCli::run({QStringLiteral("pin"), QStringLiteral("foot.desktop")}, p, &out, &err, dirs), 0);
        QCOMPARE(DockCli::run({QStringLiteral("pin"), QStringLiteral("does-not-exist")}, p, &out, &err, dirs), 1);
        DockConfig r;
        QVERIFY(DockConfigFile::read(p, &r));
        QVERIFY(r.pinned.contains(QStringLiteral("foot")));
        QCOMPARE(r.position, QStringLiteral("left"));   // pin did not disturb the other keys
    }
    // Row 14: how the AI limits island draws itself. Kept in dock.json; anything else means rings.
    void limitsStyleRoundTripsAndValidates() {
        DockConfig c;
        QVERIFY(DockConfigFile::setKey(&c, QStringLiteral("limitsStyle"), QStringLiteral("names")));
        QCOMPARE(DockConfigFile::getKey(c, QStringLiteral("limitsStyle")), QStringLiteral("names"));
        QVERIFY(c != DockConfig());
        QVERIFY(!DockConfigFile::setKey(&c, QStringLiteral("limitsStyle"), QStringLiteral("pies")));
        QTemporaryDir dir;
        const QString path = dir.filePath(QStringLiteral("dock.json"));
        QVERIFY(DockConfigFile::write(path, c));
        DockConfig back;
        QVERIFY(DockConfigFile::read(path, &back));
        QCOMPARE(DockConfigFile::getKey(back, QStringLiteral("limitsStyle")), QStringLiteral("names"));
        QFile f(path);
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write("{\"limitsStyle\":7}");
        f.close();
        QVERIFY(DockConfigFile::read(path, &back));
        QCOMPARE(DockConfigFile::getKey(back, QStringLiteral("limitsStyle")), QStringLiteral("rings"));
    }
    void minimiseIntoIconBrokenValueDefaultsFalse() {
        QTemporaryDir d;
        const QString p = d.path() + QStringLiteral("/dock.json");
        QFile f(p);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(R"({"minimiseIntoIcon":"yes","autohide":true})");
        f.close();
        DockConfig r;
        QVERIFY(DockConfigFile::read(p, &r));
        QVERIFY(!r.minimiseIntoIcon);
        QVERIFY(r.autohide);
    }
};
QTEST_MAIN(DockConfigTest)
#include "test_dockconfig.moc"
