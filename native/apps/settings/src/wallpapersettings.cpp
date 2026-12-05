// SPDX-License-Identifier: AGPL-3.0-or-later
#include "wallpapersettings.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStandardPaths>

using namespace TaosSettings;

WallpaperSettings::WallpaperSettings(QObject *parent)
    : QObject(parent)
{
    loadBuiltinWallpapers();
    loadSettings();
}

void WallpaperSettings::loadBuiltinWallpapers()
{
    // Built-in taOS shader wallpapers
    m_builtinWallpapers["taos.neural-field"] = {
        {"id", "taos.neural-field"},
        {"name", "Neural Field"},
        {"shaderUrl", "qrc:/taos/wallpapers/shaders/neural-field.frag"},
        {"previewUrl", "qrc:/taos/wallpapers/previews/neural-field.png"},
        {"defaultParams", QVariantMap{
            {"density", 1.0},
            {"speed", 0.5},
            {"glow", 0.3}
        }},
        {"paramSpecs", QVariantList{
            QVariantMap{{"key", "density"}, {"label", "Density"}, {"min", 0.1}, {"max", 5.0}, {"step", 0.1}},
            QVariantMap{{"key", "speed"}, {"label", "Speed"}, {"min", 0.0}, {"max", 2.0}, {"step", 0.1}},
            QVariantMap{{"key", "glow"}, {"label", "Glow"}, {"min", 0.0}, {"max", 1.0}, {"step", 0.05}}
        }},
        {"builtin", true}
    };

    m_builtinWallpapers["taos.aurora"] = {
        {"id", "taos.aurora"},
        {"name", "Soft Aurora"},
        {"shaderUrl", "qrc:/taos/wallpapers/shaders/aurora.frag"},
        {"previewUrl", "qrc:/taos/wallpapers/previews/aurora.png"},
        {"defaultParams", QVariantMap{
            {"intensity", 0.5},
            {"speed", 0.3},
            {"colorShift", 0.2}
        }},
        {"paramSpecs", QVariantList{
            QVariantMap{{"key", "intensity"}, {"label", "Intensity"}, {"min", 0.1}, {"max", 2.0}, {"step", 0.1}},
            QVariantMap{{"key", "speed"}, {"label", "Speed"}, {"min", 0.0}, {"max", 1.0}, {"step", 0.05}},
            QVariantMap{{"key", "colorShift"}, {"label", "Color Shift"}, {"min", 0.0}, {"max", 1.0}, {"step", 0.05}}
        }},
        {"builtin", true}
    };

    m_builtinWallpapers["taos.grain"] = {
        {"id", "taos.grain"},
        {"name", "Drifting Grain"},
        {"shaderUrl", "qrc:/taos/wallpapers/shaders/grain.frag"},
        {"previewUrl", "qrc:/taos/wallpapers/previews/grain.png"},
        {"defaultParams", QVariantMap{
            {"density", 0.5},
            {"scale", 1.0},
            {"speed", 0.2}
        }},
        {"paramSpecs", QVariantList{
            QVariantMap{{"key", "density"}, {"label", "Density"}, {"min", 0.1}, {"max", 2.0}, {"step", 0.1}},
            QVariantMap{{"key", "scale"}, {"label", "Scale"}, {"min", 0.5}, {"max", 5.0}, {"step", 0.1}},
            QVariantMap{{"key", "speed"}, {"label", "Speed"}, {"min", 0.0}, {"max", 1.0}, {"step", 0.05}}
        }},
        {"builtin", true}
    };
}

void WallpaperSettings::loadSettings()
{
    QString path = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + "/taos/wallpaper.json";
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) return;

    QJsonParseError err;
    QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) return;

    QJsonObject obj = doc.object();
    m_wallpaperKind = obj["kind"].toString("static");
    m_livePreview = obj["livePreview"].toBool(true);
    m_currentLiveWallpaper = obj["currentLive"].toString();
    m_frameCap = obj["frameCap"].toInt(30);
    m_pauseOnBattery = obj["pauseOnBattery"].toBool(true);
    m_reduceEffects = obj["reduceEffects"].toBool(false);

    QJsonObject paramsObj = obj["params"].toObject();
    for (auto it = paramsObj.begin(); it != paramsObj.end(); ++it) {
        QJsonObject p = it.value().toObject();
        QVariantMap m;
        for (auto it2 = p.begin(); it2 != p.end(); ++it2) {
            m[it2.key()] = it2.value().toVariant();
        }
        m_userParams[it.key()] = m;
    }

    QJsonArray installedArr = obj["userInstalled"].toArray();
    for (const QJsonValue &v : installedArr) {
        m_userInstalledIds.insert(v.toString());
    }
}

void WallpaperSettings::saveSettings()
{
    QString path = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + "/taos/wallpaper.json";
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly)) return;

    QJsonObject obj;
    obj["kind"] = m_wallpaperKind;
    obj["livePreview"] = m_livePreview;
    obj["currentLive"] = m_currentLiveWallpaper;
    obj["frameCap"] = m_frameCap;
    obj["pauseOnBattery"] = m_pauseOnBattery;
    obj["reduceEffects"] = m_reduceEffects;

    QJsonObject paramsObj;
    for (auto it = m_userParams.begin(); it != m_userParams.end(); ++it) {
        QJsonObject p;
        for (auto it2 = it.value().begin(); it2 != it.value().end(); ++it2) {
            p[it2.key()] = QJsonValue::fromVariant(it2.value());
        }
        paramsObj[it.key()] = p;
    }
    obj["params"] = paramsObj;

    QJsonArray installedArr;
    for (const QString &id : m_userInstalledIds) {
        installedArr.append(id);
    }
    obj["userInstalled"] = installedArr;

    f.write(QJsonDocument(obj).toJson(QJsonDocument::Indented));
}

QVariantList WallpaperSettings::availableLiveWallpapers() const
{
    QVariantList result;
    for (auto it = m_builtinWallpapers.begin(); it != m_builtinWallpapers.end(); ++it) {
        result.append(it.value());
    }
    // User-installed wallpapers would be added here
    return result;
}

QVariantList WallpaperSettings::currentLiveWallpaperParams() const
{
    QVariantList result;
    if (m_currentLiveWallpaper.isEmpty()) return result;

    QVariantMap wallpaper = m_builtinWallpapers.value(m_currentLiveWallpaper);
    if (wallpaper.isEmpty()) return result;

    QVariantList paramSpecs = wallpaper["paramSpecs"].toList();
    QVariantMap userParams = m_userParams.value(m_currentLiveWallpaper);
    QVariantMap defaultParams = wallpaper["defaultParams"].toMap();

    for (const QVariant &specVar : paramSpecs) {
        QVariantMap spec = specVar.toMap();
        QString key = spec["key"].toString();
        QVariantMap param;
        param["key"] = key;
        param["label"] = spec["label"];
        param["min"] = spec["min"];
        param["max"] = spec["max"];
        param["step"] = spec["step"];
        param["value"] = userParams.value(key, defaultParams.value(key));
        result.append(param);
    }
    return result;
}

bool WallpaperSettings::setWallpaperKind(const QString &kind)
{
    if (kind != "static" && kind != "live") return false;
    if (m_wallpaperKind == kind) return true;
    m_wallpaperKind = kind;
    emit wallpaperKindChanged(kind);
    saveSettings();
    return true;
}

void WallpaperSettings::setLivePreview(bool on)
{
    if (m_livePreview == on) return;
    m_livePreview = on;
    emit livePreviewChanged(on);
    saveSettings();
}

bool WallpaperSettings::setCurrentLiveWallpaper(const QString &id)
{
    if (!m_builtinWallpapers.contains(id)) return false;
    if (m_currentLiveWallpaper == id) return true;
    m_currentLiveWallpaper = id;
    emit currentLiveWallpaperChanged(id);
    emit currentLiveWallpaperParamsChanged();
    saveSettings();
    return true;
}

bool WallpaperSettings::setLiveWallpaperParam(const QString &key, const QVariant &value)
{
    if (m_currentLiveWallpaper.isEmpty()) return false;

    QVariantMap wallpaper = m_builtinWallpapers.value(m_currentLiveWallpaper);
    if (wallpaper.isEmpty()) return false;

    QVariantList paramSpecs = wallpaper["paramSpecs"].toList();
    bool found = false;
    double min = 0, max = 1;
    for (const QVariant &specVar : paramSpecs) {
        QVariantMap spec = specVar.toMap();
        if (spec["key"].toString() == key) {
            found = true;
            min = spec["min"].toDouble();
            max = spec["max"].toDouble();
            break;
        }
    }
    if (!found) return false;

    bool ok = false;
    double val = value.toDouble(&ok);
    if (!ok || val < min || val > max) return false;

    m_userParams[m_currentLiveWallpaper][key] = val;
    emit currentLiveWallpaperParamsChanged();
    saveSettings();
    return true;
}

void WallpaperSettings::setFrameCap(int fps)
{
    if (fps < 1) fps = 1;
    if (fps > 144) fps = 144;
    if (m_frameCap == fps) return;
    m_frameCap = fps;
    emit frameCapChanged(fps);
    saveSettings();
}

void WallpaperSettings::setPauseOnBattery(bool on)
{
    if (m_pauseOnBattery == on) return;
    m_pauseOnBattery = on;
    emit pauseOnBatteryChanged(on);
    saveSettings();
}

void WallpaperSettings::setReduceEffects(bool on)
{
    if (m_reduceEffects == on) return;
    m_reduceEffects = on;
    emit reduceEffectsChanged(on);
    saveSettings();
}

void WallpaperSettings::requestInstall()
{
    emit installRequested();
}

bool WallpaperSettings::isUserInstalled(const QString &id) const
{
    return m_userInstalledIds.contains(id);
}

void WallpaperSettings::removeCurrentLiveWallpaper()
{
    if (m_currentLiveWallpaper.isEmpty()) return;
    if (!m_userInstalledIds.contains(m_currentLiveWallpaper)) return;

    m_userInstalledIds.remove(m_currentLiveWallpaper);
    m_userParams.remove(m_currentLiveWallpaper);
    if (m_currentLiveWallpaper == m_currentLiveWallpaper) {
        m_currentLiveWallpaper.clear();
        emit currentLiveWallpaperChanged(m_currentLiveWallpaper);
    }
    emit availableLiveWallpapersChanged();
    saveSettings();
}
