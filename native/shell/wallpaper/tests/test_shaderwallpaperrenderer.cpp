// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QSignalSpy>
#include <QtTest>

#include "shaderwallpaperrenderer.h"
#include "shaderwallpaper.h"

using namespace TaosWallpaper;

class TestShaderWallpaperRenderer : public QObject {
    Q_OBJECT
    QTemporaryDir dir;

    void writeShader(const QString &name, const QString &content) {
        QDir().mkpath(dir.path() + "/shaders");
        QFile f(dir.path() + "/shaders/" + name);
        f.open(QIODevice::WriteOnly);
        f.write(content.toUtf8());
    }

private slots:
    void initTestCase() {
        writeShader("test.frag", "// Simple shader\nvoid main() { gl_FragColor = vec4(1.0); }");
    }

    void defaultFrameCapIs30() {
        ShaderWallpaperRenderer renderer(dir.path() + "/shaders/test.frag");
        QCOMPARE(renderer.frameCap(), 30);
    }

    void frameCapCanBeSet() {
        ShaderWallpaperRenderer renderer(dir.path() + "/shaders/test.frag");
        QSignalSpy spy(&renderer, &ShaderWallpaperRenderer::frameCapChanged);
        renderer.setFrameCap(60);
        QCOMPARE(renderer.frameCap(), 60);
        QCOMPARE(spy.size(), 1);
        QCOMPARE(spy.first().first().toInt(), 60);
    }

    void frameCapClampedToRange() {
        ShaderWallpaperRenderer renderer(dir.path() + "/shaders/test.frag");
        renderer.setFrameCap(0);
        QCOMPARE(renderer.frameCap(), 1);
        renderer.setFrameCap(200);
        QCOMPARE(renderer.frameCap(), 144);
    }

    void pausedDefaultsToFalse() {
        ShaderWallpaperRenderer renderer(dir.path() + "/shaders/test.frag");
        QVERIFY(!renderer.paused());
    }

    void pausedCanBeSet() {
        ShaderWallpaperRenderer renderer(dir.path() + "/shaders/test.frag");
        QSignalSpy spy(&renderer, &ShaderWallpaperRenderer::pausedChanged);
        renderer.setPaused(true);
        QVERIFY(renderer.paused());
        QCOMPARE(spy.size(), 1);
        QCOMPARE(spy.first().first().toBool(), true);
    }

    void outputSizeCanBeSet() {
        ShaderWallpaperRenderer renderer(dir.path() + "/shaders/test.frag");
        QSignalSpy spy(&renderer, &ShaderWallpaperRenderer::outputSizeChanged);
        renderer.setOutputSize(QSize(1920, 1080));
        QCOMPARE(renderer.outputSize(), QSize(1920, 1080));
        QCOMPARE(spy.size(), 1);
    }
};

QTEST_MAIN(TestShaderWallpaperRenderer)
#include "test_shaderwallpaperrenderer.moc"
