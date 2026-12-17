// SPDX-License-Identifier: AGPL-3.0-or-later
// The per-person registry: install, switch, refuse, update and remove, on temporary folders only.
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "pluginfixture.h"
#include "pluginregistry.h"

class TestPluginRegistry : public QObject {
    Q_OBJECT
    QTemporaryDir home;
    PluginRegistry::Paths paths() const {
        return {home.path() + "/data/taos/plugins", home.path() + "/data/taos/plugin-data", home.path() + "/config/taos/plugins.json"};
    }
    QString pkgs() const { return home.path() + "/packages"; }
    static bool leftover(const QString &root) {
        for (const QFileInfo &fi : QDir(root).entryInfoList(QDir::AllEntries | QDir::Hidden | QDir::NoDotAndDotDot))
            if (fi.fileName().startsWith('.')) return true;
        return false;
    }
private slots:
    void init() {
        QDir(home.path()).removeRecursively();
        QDir().mkpath(home.path());
    }

    void installListsItSwitchedOn() {
        PluginRegistry reg(paths());
        QVERIFY(reg.entries().isEmpty());
        QString err;
        QVERIFY2(reg.install(Fixture::writePackage(pkgs(), Fixture::demoManifest()), &err), qPrintable(err));
        QCOMPARE(reg.entries().size(), 1);
        const PluginRegistry::Entry *e = reg.find("org.example.demo");
        QVERIFY(e && e->enabled);
        QVERIFY(QFileInfo(paths().root + "/org.example.demo/bin/engine").isExecutable());
        QVERIFY(!leftover(paths().root));  // no half-copied folders
        // A second registry (another process) sees the same.
        PluginRegistry other(paths());
        QVERIFY(other.find("org.example.demo"));
    }
    void switchOffAndOnIsKept() {
        PluginRegistry reg(paths());
        QVERIFY(reg.install(Fixture::writePackage(pkgs(), Fixture::demoManifest())));
        QVERIFY(reg.setEnabled("org.example.demo", false));
        QVERIFY(!reg.find("org.example.demo")->enabled);
        PluginRegistry other(paths());
        QVERIFY(!other.find("org.example.demo")->enabled);
        QVERIFY(reg.setEnabled("org.example.demo", true));
        QVERIFY(reg.find("org.example.demo")->enabled);
    }
    // Built for a plugin API this taOS does not have: installed, switched off, said in plain words.
    void unsupportedApiIsOffWithANotice() {
        QJsonObject m = Fixture::demoManifest();
        m["taos_api"] = "1.7";
        PluginRegistry reg(paths());
        QString err;
        QVERIFY2(reg.install(Fixture::writePackage(pkgs(), m), &err), qPrintable(err));
        const PluginRegistry::Entry *e = reg.find("org.example.demo");
        QVERIFY(e && !e->enabled);
        QVERIFY2(e->notice.contains("needs an update") && e->notice.contains("Demo Buds"), qPrintable(e->notice));
        QVERIFY(!reg.setEnabled("org.example.demo", true) || !reg.find("org.example.demo")->enabled);
    }
    void damagedPluginIsOffWithANotice() {
        PluginRegistry reg(paths());
        QVERIFY(reg.install(Fixture::writePackage(pkgs(), Fixture::demoManifest())));
        QFile f(paths().root + "/org.example.demo/manifest.json");
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write("{ broken");
        f.close();
        reg.reload();
        const PluginRegistry::Entry *e = reg.find("org.example.demo");
        QVERIFY(e && !e->enabled);
        QVERIFY(e->notice.contains("damaged"));
    }
    void removeLeavesNothing() {
        PluginRegistry reg(paths());
        QVERIFY(reg.install(Fixture::writePackage(pkgs(), Fixture::demoManifest())));
        QDir().mkpath(reg.dataDir("org.example.demo"));
        QFile d(reg.dataDir("org.example.demo") + "/settings.conf");
        QVERIFY(d.open(QIODevice::WriteOnly));
        d.close();
        QVERIFY(reg.setEnabled("org.example.demo", false));
        QSignalSpy about(&reg, &PluginRegistry::aboutToRemove);
        QString err;
        QVERIFY2(reg.remove("org.example.demo", &err), qPrintable(err));
        QCOMPARE(about.count(), 1);
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.demo"));
        QVERIFY(!QFileInfo::exists(reg.dataDir("org.example.demo")));
        QVERIFY(reg.entries().isEmpty());
        QFile s(paths().stateFile);
        QVERIFY(s.open(QIODevice::ReadOnly));
        QVERIFY(!s.readAll().contains("org.example.demo"));  // no state left behind either
    }
    void removeNeverLeavesThePluginsFolder() {
        PluginRegistry reg(paths());
        QDir().mkpath(home.path() + "/data/taos/precious");
        QDir().mkpath(paths().root);
        QString err;
        for (const char *bad : {"../precious", "..", "/", "org.example/../../precious", ""}) {
            QVERIFY2(!reg.remove(QLatin1String(bad), &err), bad);
        }
        QVERIFY(QFileInfo::exists(home.path() + "/data/taos/precious"));
        // A plugin folder that is a link to somewhere else is not followed.
        QFile::link(home.path() + "/data/taos/precious", paths().root + "/org.example.link");
        QVERIFY(!reg.remove("org.example.link", &err));
        QVERIFY(QFileInfo::exists(home.path() + "/data/taos/precious"));
    }
    // The folder decides who a plugin is: one that names another plugin in its manifest never stands in for it.
    void folderNameIsTheId() {
        PluginRegistry reg(paths());
        QVERIFY(reg.install(Fixture::writePackage(pkgs(), Fixture::demoManifest())));
        // a folder planted beside it, claiming to be org.example.demo
        Fixture::writePackage(paths().root, Fixture::demoManifest(), "org.example.impostor");
        reg.reload();
        QCOMPARE(reg.entries().size(), 2);
        const PluginRegistry::Entry *imp = reg.find("org.example.impostor");
        QVERIFY(imp && !imp->enabled);
        QVERIFY(imp->notice.contains("damaged"));
        QCOMPARE(reg.find("org.example.demo")->dir, paths().root + "/org.example.demo");
        QVERIFY(reg.remove("org.example.impostor"));  // removing the impostor leaves the real one alone
        QVERIFY(QFileInfo::exists(paths().root + "/org.example.demo/manifest.json"));
        QVERIFY(reg.find("org.example.demo") && reg.find("org.example.demo")->enabled);
    }
    // A plugin with a broken id in its manifest can still be removed (by its folder's name).
    void invalidManifestIdIsRemovable() {
        QJsonObject m = Fixture::demoManifest();
        m["id"] = "Not A Valid Id!";
        Fixture::writePackage(paths().root, m, "org.example.broken");
        PluginRegistry reg(paths());
        QVERIFY(reg.find("org.example.broken"));
        QVERIFY(!reg.find("org.example.broken")->enabled);
        QString err;
        QVERIFY2(reg.remove("org.example.broken", &err), qPrintable(err));
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.broken"));
    }
    void packagesWithLinksAreRefused() {
        const QString pkg = Fixture::writePackage(pkgs(), Fixture::demoManifest());
        QFile::link("/etc/passwd", pkg + "/passwd");
        PluginRegistry reg(paths());
        QString err;
        QVERIFY(!reg.install(pkg, &err));
        QVERIFY2(err.contains("link"), qPrintable(err));
        QVERIFY(!QFileInfo::exists(paths().root + "/org.example.demo"));
        QVERIFY(!leftover(paths().root));
    }
    void invalidPackageIsRefused() {
        QJsonObject m = Fixture::demoManifest();
        m["engine"] = QJsonObject{{"exec", "../../bin/sh"}};
        PluginRegistry reg(paths());
        QString err;
        QVERIFY(!reg.install(Fixture::writePackage(pkgs(), m), &err));
        QVERIFY(err.contains("engine.exec"));
        QVERIFY(reg.entries().isEmpty());
    }
    void updateReplacesInPlace() {
        PluginRegistry reg(paths());
        QVERIFY(reg.install(Fixture::writePackage(pkgs(), Fixture::demoManifest())));
        QVERIFY(reg.setEnabled("org.example.demo", false));  // the person's choice survives the update
        QJsonObject m = Fixture::demoManifest();
        m["version"] = "1.1.0";
        QVERIFY(reg.install(Fixture::writePackage(pkgs() + "/v2", m)));
        QCOMPARE(reg.find("org.example.demo")->manifest.version, QStringLiteral("1.1.0"));
        QVERIFY(!reg.find("org.example.demo")->enabled);
        QVERIFY(!leftover(paths().root));
    }
    void othersSeeChangesLive() {
        PluginRegistry watcher(paths());
        watcher.watch();
        QSignalSpy changed(&watcher, &PluginRegistry::changed);
        PluginRegistry writer(paths());
        QVERIFY(writer.install(Fixture::writePackage(pkgs(), Fixture::demoManifest())));
        QTRY_VERIFY(watcher.find("org.example.demo"));
        QVERIFY(writer.setEnabled("org.example.demo", false));
        QTRY_VERIFY(!watcher.find("org.example.demo")->enabled);
        QVERIFY(writer.remove("org.example.demo"));
        QTRY_VERIFY(!watcher.find("org.example.demo"));
    }
};
QTEST_MAIN(TestPluginRegistry)
#include "test_pluginregistry.moc"
