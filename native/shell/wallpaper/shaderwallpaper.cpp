// SPDX-License-Identifier: AGPL-3.0-or-later
#include "shaderwallpaper.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonValue>

using namespace TaosWallpaper;

ShaderWallpaperPackage::ShaderWallpaperPackage(const QString &packagePath, QObject *parent)
    : QObject(parent), m_packagePath(packagePath)
{
    QFile f(packagePath + "/manifest.json");
    if (!f.open(QIODevice::ReadOnly)) {
        m_error = "Cannot open manifest.json";
        return;
    }

    QJsonParseError err;
    QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) {
        m_error = "Invalid JSON in manifest: " + err.errorString();
        return;
    }

    if (!validateManifest(doc.object())) {
        return;
    }

    if (!validateShaderFile()) {
        return;
    }

    if (!validatePreviewFile()) {
        return;
    }

    m_valid = true;
}

bool ShaderWallpaperPackage::validateManifest(const QJsonObject &obj)
{
    // Check schema version
    if (!obj.contains("schemaVersion") || !obj["schemaVersion"].isDouble()) {
        m_error = "Missing or invalid schemaVersion";
        return false;
    }
    int schema = obj["schemaVersion"].toInt();
    if (schema != 1) {
        m_error = "Unsupported schema version: " + QString::number(schema);
        return false;
    }

    // Required fields
    const QStringList required = {"id", "name", "kind", "renderer", "shader", "params", "preview", "license", "author"};
    for (const QString &field : required) {
        if (!obj.contains(field)) {
            m_error = "Missing required field: " + field;
            return false;
        }
    }

    m_manifest.id = obj["id"].toString();
    m_manifest.name = obj["name"].toString();
    m_manifest.kind = obj["kind"].toString();
    m_manifest.renderer = obj["renderer"].toString();
    m_manifest.shader = obj["shader"].toString();
    m_manifest.preview = obj["preview"].toString();
    m_manifest.license = obj["license"].toString();
    m_manifest.author = obj["author"].toString();

    // Validate kind
    if (m_manifest.kind != "animated") {
        m_error = "kind must be 'animated'";
        return false;
    }

    // Validate renderer
    if (m_manifest.renderer != "shader") {
        m_error = "renderer must be 'shader'";
        return false;
    }

    // Validate shader extension
    if (!m_manifest.shader.endsWith(".frag", Qt::CaseInsensitive)) {
        m_error = "shader must be a .frag file";
        return false;
    }

    // No arbitrary code fields allowed
    const QStringList forbidden = {"script", "code", "exec", "command", "binary", "entry"};
    for (const QString &f : forbidden) {
        if (obj.contains(f)) {
            m_error = "Forbidden field in manifest: " + f;
            return false;
        }
    }

    // Validate params
    if (!validateParams(obj["params"].toObject())) {
        return false;
    }

    return true;
}

bool ShaderWallpaperPackage::validateParams(const QJsonObject &paramsObj)
{
    for (auto it = paramsObj.begin(); it != paramsObj.end(); ++it) {
        const QString key = it.key();
        const QJsonObject param = it.value().toObject();

        if (!param.contains("type")) {
            m_error = "Parameter '" + key + "' missing type";
            return false;
        }

        ShaderParam p;
        p.type = param["type"].toString();
        p.min = param["min"].toDouble(0);
        p.max = param["max"].toDouble(1);
        p.defaultValue = param["default"].toVariant();
        p.label = param["label"].toString(key);

        // Validate type
        if (p.type != "float" && p.type != "int" && p.type != "bool" && p.type != "color") {
            m_error = "Parameter '" + key + "' has invalid type: " + p.type;
            return false;
        }

        // Validate default is within range
        if (p.type == "float" || p.type == "int") {
            double def = p.defaultValue.toDouble();
            if (def < p.min || def > p.max) {
                m_error = "Parameter '" + key + "' default value out of range [" +
                          QString::number(p.min) + ", " + QString::number(p.max) + "]";
                return false;
            }
        }

        if (p.min >= p.max) {
            m_error = "Parameter '" + key + "' min must be less than max";
            return false;
        }

        m_manifest.params[key] = p;
    }

    return true;
}

bool ShaderWallpaperPackage::validateShaderFile()
{
    QString path = m_packagePath + "/" + m_manifest.shader;
    QFileInfo fi(path);
    if (!fi.exists() || !fi.isFile()) {
        m_error = "Shader file not found: " + m_manifest.shader;
        return false;
    }

    // Basic check: file should not be empty and should contain GLSL-like content
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) {
        m_error = "Cannot read shader file: " + m_manifest.shader;
        return false;
    }
    QByteArray content = f.readAll();
    if (content.isEmpty()) {
        m_error = "Shader file is empty: " + m_manifest.shader;
        return false;
    }

    // Ensure it's not a script (no shebang, no JS-like patterns)
    if (content.startsWith("#!") || content.contains("function ") || content.contains("export ")) {
        m_error = "Shader file appears to be a script, not GLSL: " + m_manifest.shader;
        return false;
    }

    return true;
}

bool ShaderWallpaperPackage::validatePreviewFile()
{
    QString path = m_packagePath + "/" + m_manifest.preview;
    QFileInfo fi(path);
    if (!fi.exists() || !fi.isFile()) {
        m_error = "Preview file not found: " + m_manifest.preview;
        return false;
    }
    return true;
}
