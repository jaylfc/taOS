// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QStandardPaths>
#include <QtTest>

#include "shaderwallpapermanager.h"
#include "shaderwallpaper.h"

using namespace TaosWallpaper;

class TestShaderWallpaperManager : public QObject {
    Q_OBJECT
    QTemporaryDir tempDir;
    QString m_oldDataLoc;
    QString m_oldConfigLoc;

    void writePackage(const QString &id, const QString &name, const QString &shaderContent = "// shader\nvoid main() {}") {
        QString pkgDir = tempDir.path() + "/data/taos/wallpapers/" + id;
        QDir().mkpath(pkgDir + "/shaders");
        QDir().mkpath(pkgDir + "/preview");

        QFile manifest(pkgDir + "/manifest.json");
        manifest.open(QIODevice::WriteOnly);
        manifest.write(QString(R"({
            "schemaVersion": 1,
            "id": "%1",
            "name": "%2",
            "kind": "animated",
            "renderer": "shader",
            "shader": "shaders/main.frag",
            "params": {
                "density": { "type": "float", "min": 0.1, "max": 5.0, "default": 1.0 },
                "speed": { "type": "float", "min": 0.0, "max": 2.0, "default": 0.5 }
            },
            "preview": "preview/preview.png",
            "license": "MIT",
            "author": "taOS"
        })").arg(id, name).toUtf8());

        QFile shader(pkgDir + "/shaders/main.frag");
        shader.open(QIODevice::WriteOnly);
        shader.write(shaderContent.toUtf8());

        QFile preview(pkgDir + "/preview/preview.png");
        preview.open(QIODevice::WriteOnly);
        preview.write("fake png");
    }

    void setTestPaths() {
        m_oldDataLoc = qEnvironmentVariable("XDG_DATA_HOME");
        m_oldConfigLoc = qEnvironmentVariable("XDG_CONFIG_HOME");
        qputenv("XDG_DATA_HOME", tempDir.path() + "/data");
        qputenv("XDG_CONFIG_HOME", tempDir.path() + "/config");
    }

    void restorePaths() {
        if (m_oldDataLoc.isEmpty()) qunsetenv("XDG_DATA_HOME"); else qputenv("XDG_DATA_HOME", m_oldDataLoc.toUtf8());
        if (m_oldConfigLoc.isEmpty()) qunsetenv("XDG_CONFIG_HOME"); else qputenv("XDG_CONFIG_HOME", m_oldConfigLoc.toUtf8());
    }

private slots:
    void initTestCase() {
        setTestPaths();
        writePackage("taos.neural", "Neural Field");
        writePackage("taos.aurora", "Soft Aurora");
        writePackage("taos.grain", "Drifting Grain");
    }

    void cleanupTestCase() {
        restorePaths();
    }

    void managerLoadsInstalledPackages() {
        ShaderWallpaperManager mgr;
        QStringList available = mgr.availableWallpapers();
        QVERIFY(available.contains("taos.neural"));
        QVERIFY(available.contains("taos.aurora"));
        QVERIFY(available.contains("taos.grain"));
        QCOMPARE(available.size(), 3);
    }

    void installPackageAddsToAvailable() {
        ShaderWallpaperManager mgr;
        QString newPkg = tempDir.path() + "/newpkg";
        QDir().mkpath(newPkg + "/shaders");
        QDir().mkpath(newPkg + "/preview");

        QFile manifest(newPkg + "/manifest.json");
        manifest.open(QIODevice::WriteOnly);
        manifest.write(R"({
            "schemaVersion": 1,
            "id": "taos.new",
            "name": "New Wallpaper",
            "kind": "animated",
            "renderer": "shader",
            "shader": "shaders/main.frag",
            "params": {},
            "preview": "preview/preview.png",
            "license": "MIT",
            "author": "test"
        })");

        QFile shader(newPkg + "/shaders/main.frag");
        shader.open(QIODevice::WriteOnly);
        shader.write("void main() {}");

        QFile preview(newPkg + "/preview/preview.png");
        preview.open(QIODevice::WriteOnly);
        preview.write("fake");

        QVERIFY(mgr.installPackage(newPkg));
        QVERIFY(mgr.availableWallpapers().contains("taos.new"));
    }

    void installInvalidPackageFails() {
        ShaderWallpaperManager mgr;
        QString badPkg = tempDir.path() + "/badpkg";
        QDir().mkpath(badPkg);

        QFile manifest(badPkg + "/manifest.json");
        manifest.open(QIODevice::WriteOnly);
        manifest.write(R"({"id": "bad"})"); // Invalid manifest

        QVERIFY(!mgr.installPackage(badPkg));
        QVERIFY(!mgr.availableWallpapers().contains("bad"));
    }

    void removePackageRemovesFromAvailable() {
        ShaderWallpaperManager mgr;
        QVERIFY(mgr.availableWallpapers().contains("taos.neural"));
        QVERIFY(mgr.removePackage("taos.neural"));
        QVERIFY(!mgr.availableWallpapers().contains("taos.neural"));
    }

    void setWallpaperChangesCurrent() {
        ShaderWallpaperManager mgr;
        QSignalSpy spy(&mgr, &ShaderWallpaperManager::currentWallpaperChanged);
        QVERIFY(mgr.setWallpaper("taos.aurora"));
        QCOMPARE(mgr.currentWallpaper(), QString("taos.aurora"));
        QCOMPARE(spy.size(), 1);
        QCOMPARE(spy.first().first().toString(), QString("taos.aurora"));
    }

    void setWallpaperUnknownIdFails() {
        ShaderWallpaperManager mgr;
        QVERIFY(!mgr.setWallpaper("unknown"));
        QVERIFY(mgr.currentWallpaper().isEmpty());
    }

    void setParamValidatesRange() {
        ShaderWallpaperManager mgr;
        mgr.setWallpaper("taos.neural");

        // Valid value
        QVERIFY(mgr.setParam("density", 2.0));
        QCOMPARE(mgr.paramsFor("taos.neural")["density"].toDouble(), 2.0);

        // Out of range
        QVERIFY(!mgr.setParam("density", 10.0));
        QCOMPARE(mgr.paramsFor("taos.neural")["density"].toDouble(), 2.0);

        // Below min
        QVERIFY(!mgr.setParam("density", 0.05));
        QCOMPARE(mgr.paramsFor("taos.neural")["density"].toDouble(), 2.0);
    }

    void paramsForReturnsDefaultsWhenNotSet() {
        ShaderWallpaperManager mgr;
        mgr.setWallpaper("taos.neural");
        QVariantMap params = mgr.paramsFor("taos.neural");
        QCOMPARE(params["density"].toDouble(), 1.0);
        QCOMPARE(params["speed"].toDouble(), 0.5);
    }

    void frameCapPersists() {
        ShaderWallpaperManager mgr;
        QSignalSpy spy(&mgr, &ShaderWallpaperManager::frameCapChanged);
        mgr.setFrameCap(60);
        QCOMPARE(mgr.frameCap(), 60);
        QCOMPARE(spy.size(), 1);
    }

    void pauseOnBatteryPersists() {
        ShaderWallpaperManager mgr;
        QSignalSpy spy(&mgr, &ShaderWallpaperManager::pauseOnBatteryChanged);
        mgr.setPauseOnBattery(false);
        QVERIFY(!mgr.pauseOnBattery());
        QCOMPARE(spy.size(), 1);
        QCOMPARE(spy.first().first().toBool(), false);
    }

    void reduceEffectsPersists() {
        ShaderWallpaperManager mgr;
        QSignalSpy spy(&mgr, &ShaderWallpaperManager::reduceEffectsChanged);
        mgr.setReduceEffects(true);
        QVERIFY(mgr.reduceEffects());
        QCOMPARE(spy.size(), 1);
        QCOMPARE(spy.first().first().toBool(), true);
    }

    void settingsRoundTrip() {
        // First manager saves settings
        {
            ShaderWallpaperManager mgr;
            mgr.setWallpaper("taos.aurora");
            mgr.setFrameCap(60);
            mgr.setPauseOnBattery(false);
            mgr.setReduceEffects(true);
            mgr.setParam("density", 3.0);
        }
        // Second manager loads settings
        {
            ShaderWallpaperManager mgr;
            QCOMPARE(mgr.currentWallpaper(), QString("taos.aurora"));
            QCOMPARE(mgr.frameCap(), 60);
            QVERIFY(!mgr.pauseOnBattery());
            QVERIFY(mgr.reduceEffects());
            QCOMPARE(mgr.paramsFor("taos.aurora")["density"].toDouble(), 3.0);
        }
    }
};

QTEST_MAIN(TestShaderWallpaperManager)
#include "test_shaderwallpapermanager.moc"
