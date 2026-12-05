// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonObject>
#include <QMap>
#include <QString>
#include <QVariant>

namespace TaosWallpaper {

struct ShaderParam {
    QString type;   // "float", "int", "bool", "color"
    double min = 0;
    double max = 1;
    QVariant defaultValue;
    QString label;
};

struct ShaderWallpaperManifest {
    int schemaVersion = 1;
    QString id;
    QString name;
    QString kind;          // "animated"
    QString renderer;      // "shader"
    QString shader;        // path to .frag file relative to package root
    QMap<QString, ShaderParam> params;
    QString preview;       // path to preview image
    QString license;
    QString author;
};

class ShaderWallpaperPackage : public QObject {
    Q_OBJECT
public:
    explicit ShaderWallpaperPackage(const QString &packagePath, QObject *parent = nullptr);

    bool isValid() const { return m_valid; }
    QString error() const { return m_error; }
    const ShaderWallpaperManifest &manifest() const { return m_manifest; }
    QString packagePath() const { return m_packagePath; }
    QString shaderPath() const { return m_packagePath + "/" + m_manifest.shader; }
    QString previewPath() const { return m_packagePath + "/" + m_manifest.preview; }

private:
    bool validateManifest(const QJsonObject &obj);
    bool validateParams(const QJsonObject &paramsObj);
    bool validateShaderFile();
    bool validatePreviewFile();

    QString m_packagePath;
    ShaderWallpaperManifest m_manifest;
    bool m_valid = false;
    QString m_error;
};

} // namespace TaosWallpaper
