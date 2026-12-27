// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusConnection>
#include <QQuickItem>
#include <QQuickView>
#include <QQmlEngine>
#include <QSignalSpy>
#include <QtTest>

#include "audio.h"
#include "battery.h"
#include "bluezclient.h"
#include "dockcontroller.h"
#include "glasspanels.h"
#include "network.h"
#include "nmclient.h"
#include "pulsebackend.h"
#include "theme.h"
#include "thememanager.h"

namespace {
class FakeAudioBackend final : public AudioBackend {
public:
    explicit FakeAudioBackend(QObject *parent = nullptr) : AudioBackend(parent) {}
    const AudioState &state() const override { return m_state; }
    void setDefault(bool, const QString &) override {}
    void setVolume(bool, quint32, int) override {}
    void setMute(bool, quint32, bool) override {}
    void setPort(bool, quint32, const QString &) override {}
    void setCardProfile(quint32, const QString &) override {}
    void startMeter(const QString &) override {}
    void stopMeter() override {}
private:
    AudioState m_state;
};
}   // namespace

class DockStatusQmlTest : public QObject {
    Q_OBJECT
private slots:
    void statusFaceAndQuickSettingsRenderWithGlassPanel() {
        Theme theme;
        ThemeManager themes(&theme, ThemeManager::Options{});
        DockController::Options opt;
        opt.engine = QStringLiteral("fake");
        DockController dock(opt);
        Network network;
        NmClient nm(QDBusConnection::systemBus());
        BluezClient bluez(QDBusConnection::systemBus());
        FakeAudioBackend backend;
        Audio audio(&backend);
        Battery battery;

        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Themes", &themes);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock.settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Network", &network);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Wifi", &nm);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Bluetooth", &bluez);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Audio", &audio);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Battery", &battery);

        QQmlEngine engine;
        // 1. StatusFace.qml loads cleanly.
        {
            QQuickView v(&engine, nullptr);
            v.setResizeMode(QQuickView::SizeRootObjectToView);
            v.resize(96, 40);
            v.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/StatusFace.qml")));
            QVERIFY2(v.errors().isEmpty(), qPrintable(v.errors().isEmpty() ? QString() : v.errors().first().toString()));
            QVERIFY(v.rootObject() != nullptr);
            v.show();
            QTest::qWait(40);
        }

        // 2. QuickSettings.qml loads cleanly, exposes glassPanel, and resizes on subpage switch.
        {
            QQuickView v(&engine, nullptr);
            v.setResizeMode(QQuickView::SizeRootObjectToView);
            v.setInitialProperties({{QStringLiteral("anchorX"), 640}, {QStringLiteral("anchorY"), 700},
                                    {QStringLiteral("edge"), QStringLiteral("bottom")}});
            v.resize(1280, 720);
            v.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/QuickSettings.qml")));
            QVERIFY2(v.errors().isEmpty(), qPrintable(v.errors().isEmpty() ? QString() : v.errors().first().toString()));
            QQuickItem *root = v.rootObject();
            QVERIFY(root != nullptr);
            v.show();
            QTest::qWait(50);

            const QVector<GlassRect> mainRects = GlassPanels::collect(root);
            QCOMPARE(mainRects.size(), 1);
            QVERIFY(mainRects[0].w >= 300);
            QVERIFY(mainRects[0].h >= 120);
            QVERIFY(mainRects[0].rTL >= 16);

            // Switching to a subpage updates the glassPanel height.
            root->setProperty("subpage", QStringLiteral("sound"));
            QTest::qWait(50);
            const QVector<GlassRect> subRects = GlassPanels::collect(root);
            QCOMPARE(subRects.size(), 1);
            QVERIFY(subRects[0].h > 40);
            QVERIFY(subRects[0].h != mainRects[0].h);

            // Escape from a subpage returns to the main page without closing the popup.
            QTest::keyClick(&v, Qt::Key_Escape);
            QTest::qWait(30);
            QCOMPARE(root->property("subpage").toString(), QString());
        }
    }
};

QTEST_MAIN(DockStatusQmlTest)
#include "test_dockstatusqml.moc"
