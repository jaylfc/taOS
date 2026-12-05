// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtTest>

#include "shaderwallpaper.h"

using namespace TaosWallpaper;

class TestShaderWallpaper : public QObject {
    Q_OBJECT
    QTemporaryDir dir;

    void writeManifest(const QString &content) {
        QFile f(dir.path() + "/manifest.json");
        f.open(QIODevice::WriteOnly);
        f.write(content.toUtf8());
    }

    void writeShader(const QString &name, const QString &content) {
        QDir().mkpath(dir.path() + "/shaders");
        QFile f(dir.path() + "/shaders/" + name);
        f.open(QIODevice::WriteOnly);
        f.write(content.toUtf8());
    }

    void writePreview(const QString &name) {
        QDir().mkpath(dir.path() + "/preview");
        QFile f(dir.path() + "/preview/" + name);
        f.open(QIODevice::WriteOnly);
        f.write("fake png data");
    }

private slots:
    void initTestCase() {
        // Valid manifest with all required fields
        writeManifest(R"({
            "schemaVersion": 1,
            "id": "taos.neural-field",
            "name": "Neural Field",
            "kind": "animated",
            "renderer": "shader",
            "shader": "shaders/neural.frag",
            "params": {
                "density": { "type": "float", "min": 0.1, "max": 5.0, "default": 1.0 },
                "speed": { "type": "float", "min": 0.0, "max": 2.0, "default": 0.5 },
                "glow": { "type": "float", "min": 0.0, "max": 1.0, "default": 0.3 }
            },
            "preview": "preview/neural.png",
            "license": "MIT",
            "author": "taOS"
        })");
        writeShader("neural.frag", "// Simple shader\nvoid main() { gl_FragColor = vec4(1.0); }");
        writePreview("neural.png");
    }

    void validManifestLoads() {
        ShaderWallpaperPackage pkg(dir.path());
        QVERIFY(pkg.isValid());
        QCOMPARE(pkg.manifest().id, QString("taos.neural-field"));
        QCOMPARE(pkg.manifest().name, QString("Neural Field"));
        QCOMPARE(pkg.manifest().kind, QString("animated"));
        QCOMPARE(pkg.manifest().renderer, QString("shader"));
        QCOMPARE(pkg.manifest().shader, QString("shaders/neural.frag"));
        QVERIFY(pkg.manifest().params.contains("density"));
        QVERIFY(pkg.manifest().params.contains("speed"));
        QVERIFY(pkg.manifest().params.contains("glow"));
        QCOMPARE(pkg.manifest().preview, QString("preview/neural.png"));
        QCOMPARE(pkg.manifest().license, QString("MIT"));
        QCOMPARE(pkg.manifest().author, QString("taOS"));
    }

    void missingIdRejected() {
        writeManifest(R"({
            "schemaVersion": 1,
            "name": "Test",
            "kind": "animated",
            "renderer": "shader",
            "shader": "shaders/test.frag",
            "params": {},
            "preview": "preview/test.png",
            "license": "MIT",
            "author": "test"
        })");
        writeShader("test.frag", "void main() {}");
        writePreview("test.png");

        ShaderWallpaperPackage pkg(dir.path());
        QVERIFY(!pkg.isValid());
        QVERIFY(pkg.error().contains("id"));
    }

    void missingShaderRejected() {
        writeManifest(R"({
            "schemaVersion": 1,
            "id": "test.missing",
            "name": "Test",
            "kind": "animated",
            "renderer": "shader",
            "shader": "shaders/missing.frag",
            "params": {},
            "preview": "preview/test.png",
            "license": "MIT",
            "author": "test"
        })");
        writePreview("test.png");

        ShaderWallpaperPackage pkg(dir.path());
        QVERIFY(!pkg.isValid());
        QVERIFY(pkg.error().contains("shader"));
    }

    void paramRangeEnforced() {
        writeManifest(R"({
            "schemaVersion": 1,
            "id": "test.param",
            "name": "Test",
            "kind": "animated",
            "renderer": "shader",
            "shader": "shaders/test.frag",
            "params": {
                "density": { "type": "float", "min": 0.0, "max": 1.0, "default": 1.5 }
            },
            "preview": "preview/test.png",
            "license": "MIT",
            "author": "test"
        })");
        writeShader("test.frag", "void main() {}");
        writePreview("test.png");

        ShaderWallpaperPackage pkg(dir.path());
        QVERIFY(!pkg.isValid());
        QVERIFY(pkg.error().contains("default"));
    }

    void noCodeBeyondShader() {
        // Manifest with a script field should be rejected
        writeManifest(R"({
            "schemaVersion": 1,
            "id": "test.script",
            "name": "Test",
            "kind": "animated",
            "renderer": "shader",
            "shader": "shaders/test.frag",
            "params": {},
            "preview": "preview/test.png",
            "license": "MIT",
            "author": "test",
            "script": "shaders/test.js"
        })");
        writeShader("test.frag", "void main() {}");
        writePreview("test.png");

        ShaderWallpaperPackage pkg(dir.path());
        QVERIFY(!pkg.isValid());
        QVERIFY(pkg.error().contains("script"));
    }

    void invalidShaderExtensionRejected() {
        writeManifest(R"({
            "schemaVersion": 1,
            "id": "test.badext",
            "name": "Test",
            "kind": "animated",
            "renderer": "shader",
            "shader": "shaders/test.vert",
            "params": {},
            "preview": "preview/test.png",
            "license": "MIT",
            "author": "test"
        })");
        QDir().mkpath(dir.path() + "/shaders");
        QFile f(dir.path() + "/shaders/test.vert");
        f.open(QIODevice::WriteOnly);
        f.write("void main() {}");
        writePreview("test.png");

        ShaderWallpaperPackage pkg(dir.path());
        QVERIFY(!pkg.isValid());
        QVERIFY(pkg.error().contains("shader"));
    }
};

QTEST_MAIN(TestShaderWallpaper)
#include "test_shaderwallpaper.moc"
