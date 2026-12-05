// SPDX-License-Identifier: AGPL-3.0-or-later
#include "shaderwallpapermanager.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStandardPaths>
#include <QTimer>

using namespace TaosWallpaper;

static ShaderWallpaperManager *s_instance = nullptr;

ShaderWallpaperManager *ShaderWallpaperManager::instance()
{
    if (!s_instance) {
        s_instance = new ShaderWallpaperManager(qApp);
    }
    return s_instance;
}

ShaderWallpaperManager::ShaderWallpaperManager(QObject *parent)
    : QObject(parent)
{
    loadInstalledPackages();
    loadSettings();
}

QString ShaderWallpaperManager::packageDir() const
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/taos/wallpapers";
}

QString ShaderWallpaperManager::settingsPath() const
{
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + "/taos/wallpaper.json";
}

void ShaderWallpaperManager::loadInstalledPackages()
{
    QString dir = packageDir();
    QDir d(dir);
    if (!d.exists()) return;

    for (const QString &entry : d.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
        QString pkgPath = dir + "/" + entry;
        ShaderWallpaperPackage pkg(pkgPath);
        if (pkg.isValid()) {
            m_manifests[pkg.manifest().id] = pkg.manifest();
        }
    }
    emit availableWallpapersChanged();
}

void ShaderWallpaperManager::loadSettings()
{
    QFile f(settingsPath());
    if (!f.open(QIODevice::ReadOnly)) return;

    QJsonParseError err;
    QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &err);
    if (err.error != QJsonParseError::NoError || !doc.isObject()) return;

    QJsonObject obj = doc.object();
    m_currentId = obj["current"].toString();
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
}

void ShaderWallpaperManager::saveSettings()
{
    QDir().mkpath(QFileInfo(settingsPath()).absolutePath());
    QFile f(settingsPath());
    if (!f.open(QIODevice::WriteOnly)) return;

    QJsonObject obj;
    obj["current"] = m_currentId;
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

    f.write(QJsonDocument(obj).toJson(QJsonDocument::Indented));
}

QStringList ShaderWallpaperManager::availableWallpapers() const
{
    return m_manifests.keys();
}

bool ShaderWallpaperManager::installPackage(const QString &packagePath)
{
    ShaderWallpaperPackage pkg(packagePath);
    if (!pkg.isValid()) {
        emit errorOccurred(pkg.error());
        return false;
    }

    QString destDir = packageDir() + "/" + pkg.manifest().id;
    QDir().mkpath(destDir);

    // Copy all files
    QDir srcDir(packagePath);
    for (const QFileInfo &fi : srcDir.entryInfoList(QDir::Files | QDir::NoDotAndDotDot | QDir::Hidden)) {
        QFile::copy(fi.absoluteFilePath(), destDir + "/" + fi.fileName());
    }
    for (const QString &subdir : srcDir.entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
        QDir(destDir).mkpath(subdir);
        QDir subSrc(packagePath + "/" + subdir);
        for (const QFileInfo &fi : subSrc.entryInfoList(QDir::Files | QDir::NoDotAndDotDot)) {
            QFile::copy(fi.absoluteFilePath(), destDir + "/" + subdir + "/" + fi.fileName());
        }
    }

    m_manifests[pkg.manifest().id] = pkg.manifest();
    emit availableWallpapersChanged();
    emit packageInstalled(pkg.manifest().id);
    return true;
}

bool ShaderWallpaperManager::removePackage(const QString &id)
{
    if (!m_manifests.contains(id)) return false;

    QString destDir = packageDir() + "/" + id;
    QDir d(destDir);
    if (d.exists()) {
        d.removeRecursively();
    }

    m_manifests.remove(id);
    m_userParams.remove(id);
    if (m_currentId == id) {
        m_currentId.clear();
        emit currentWallpaperChanged(m_currentId);
    }
    saveSettings();
    emit availableWallpapersChanged();
    emit packageRemoved(id);
    return true;
}

bool ShaderWallpaperManager::setWallpaper(const QString &id)
{
    if (!m_manifests.contains(id)) return false;
    m_currentId = id;
    emit currentWallpaperChanged(id);
    saveSettings();
    return true;
}

bool ShaderWallpaperManager::setParam(const QString &key, const QVariant &value)
{
    if (!m_manifests.contains(m_currentId)) return false;
    const auto &manifest = m_manifests[m_currentId];
    if (!manifest.params.contains(key)) return false;

    const ShaderParam &param = manifest.params[key];
    bool ok = false;
    double val = value.toDouble(&ok);
    if (!ok) return false;

    if (val < param.min || val > param.max) return false;

    m_userParams[m_currentId][key] = val;
    saveSettings();
    return true;
}

QVariantMap ShaderWallpaperManager::paramsFor(const QString &id) const
{
    QVariantMap result;
    if (!m_manifests.contains(id)) return result;

    const auto &manifest = m_manifests[id];
    for (auto it = manifest.params.begin(); it != manifest.params.end(); ++it) {
        result[it.key()] = m_userParams.value(id).value(it.key(), it.value().defaultValue);
    }
    return result;
}

void ShaderWallpaperManager::setFrameCap(int fps)
{
    if (fps < 1) fps = 1;
    if (fps > 144) fps = 144;
    if (m_frameCap == fps) return;
    m_frameCap = fps;
    emit frameCapChanged(fps);
    saveSettings();
}

void ShaderWallpaperManager::setPauseOnBattery(bool on)
{
    if (m_pauseOnBattery == on) return;
    m_pauseOnBattery = on;
    emit pauseOnBatteryChanged(on);
    saveSettings();
}

void ShaderWallpaperManager::setReduceEffects(bool on)
{
    if (m_reduceEffects == on) return;
    m_reduceEffects = on;
    emit reduceEffectsChanged(on);
    saveSettings();
}

void ShaderWallpaperManager::onOutputCovered(const QString &output, bool covered)
{
    Q_UNUSED(output);
    // Would notify renderers to pause/resume
}

void ShaderWallpaperManager::onOutputOff(const QString &output, bool off)
{
    Q_UNUSED(output);
    // Would notify renderers to pause/resume
}

void ShaderWallpaperManager::onSessionLocked(bool locked)
{
    // Would notify renderers to pause/resume
}

void ShaderWallpaperManager::onBatterySaver(bool active)
{
    // Would notify renderers to pause/resume if pauseOnBattery is enabled
}
