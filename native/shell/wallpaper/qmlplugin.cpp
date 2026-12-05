// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QQmlEngine>
#include <QQmlExtensionPlugin>

class TaosWallpaperQmlPlugin : public QQmlExtensionPlugin {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.qt-project.Qt.QQmlExtensionInterface")

public:
    void registerTypes(const char *uri) override {
        Q_ASSERT(uri == QLatin1String("Taos.Wallpaper"));
        // ShaderWallpaperItem is registered via qml_register_type in the generated code
    }
};

#include "qmlplugin.moc"
