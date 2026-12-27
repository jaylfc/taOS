// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDBusConnection>
#include <QDir>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QSignalSpy>
#include <QtTest>

#include "audio.h"
#include "battery.h"
#include "bluezclient.h"
#include "displayconfig.h"
#include "displaycontroller.h"
#include "dockcontroller.h"
#include "glasspanels.h"
#include "menuhost.h"
#include "network.h"
#include "nmclient.h"
#include "pluginfaces.h"
#include "pluginregistry.h"
#include "swayrunner.h"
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
    void statusFaceAndQuickSettingsReuseBarMenusAndClip() {
        QTemporaryDir tmp;
        Theme theme;
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        ThemeManager themes(&theme, to);
        QVERIFY(themes.start());
        DockController::Options opt;
        opt.engine = QStringLiteral("fake");
        DockController dock(opt);
        Network network;
        NmClient nm(QDBusConnection::systemBus());
        BluezClient bluez(QDBusConnection::systemBus());
        FakeAudioBackend backend;
        Audio audio(&backend);
        MenuHost menuHost(&nm, &bluez, &audio);
        Battery battery;
        SwayMsg swayMsg;
        DisplayController display(&swayMsg, DisplayConfigFile());
        PluginFaces plugins(PluginRegistry::Paths::defaults(), QDBusConnection::sessionBus());

        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Themes", &themes);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", &dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock.settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Network", &network);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Wifi", &nm);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Bluetooth", &bluez);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Audio", &audio);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Battery", &battery);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Themes", &themes);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Network", &network);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Wifi", &nm);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Bluetooth", &bluez);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Audio", &audio);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Battery", &battery);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Display", &display);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", &menuHost);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Plugins", &plugins);

        QQmlEngine engine;
        const QString shotsDir = qEnvironmentVariable("TAOS_G2_SHOTS_DIR");
        if (!shotsDir.isEmpty()) QDir().mkpath(shotsDir);

        // 1. StatusFace.qml loads cleanly with real NetworkIcon and VolumeIcon.
        {
            QQuickView v(&engine, nullptr);
            v.setResizeMode(QQuickView::SizeRootObjectToView);
            v.resize(130, 40);
            v.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/StatusFace.qml")));
            QVERIFY2(v.errors().isEmpty(), qPrintable(v.errors().isEmpty() ? QString() : v.errors().first().toString()));
            QVERIFY(v.rootObject() != nullptr);
            v.show();
            QTest::qWait(60);
            if (!shotsDir.isEmpty()) v.grabWindow().save(shotsDir + QStringLiteral("/status-island-dark.png"));
        }

        // 2. QuickSettings.qml loads cleanly, exposes glassPanel, embeds real Net/Audio/DisplayMenuBody, and clips.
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
            QTest::qWait(60);

            const QVector<GlassRect> mainRects = GlassPanels::collect(root);
            QCOMPARE(mainRects.size(), 1);
            QVERIFY(mainRects[0].w >= 340);
            QVERIFY(mainRects[0].h >= 180);
            QVERIFY(mainRects[0].rTL >= 16);
            if (!shotsDir.isEmpty()) v.grabWindow().save(shotsDir + QStringLiteral("/quicksettings-dark.png"));

            // Second-level pages embed the real bar menu bodies (NetMenuBody, AudioMenuBody, DisplayMenuBody).
            for (const QString &page : {QStringLiteral("net"), QStringLiteral("audio"), QStringLiteral("display")}) {
                root->setProperty("subpage", page);
                QTest::qWait(60);
                const QVector<GlassRect> subRects = GlassPanels::collect(root);
                QCOMPARE(subRects.size(), 1);
                QVERIFY(subRects[0].h > 60);
                QVERIFY(subRects[0].h <= 720 - 32);
            }

            // Escape from a subpage returns to the main page without closing the popup.
            QTest::keyClick(&v, Qt::Key_Escape);
            QTest::qWait(30);
            QCOMPARE(root->property("subpage").toString(), QString());
        }
    }
};

QTEST_MAIN(DockStatusQmlTest)
#include "test_dockstatusqml.moc"
