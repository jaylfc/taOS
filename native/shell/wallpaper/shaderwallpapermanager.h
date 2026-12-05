// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QMap>
#include <QObject>
#include <QString>

#include "shaderwallpaper.h"

namespace TaosWallpaper {

class ShaderWallpaperManager : public QObject {
    Q_OBJECT
    Q_PROPERTY(QStringList availableWallpapers READ availableWallpapers NOTIFY availableWallpapersChanged)
    Q_PROPERTY(QString currentWallpaper READ currentWallpaper NOTIFY currentWallpaperChanged)
    Q_PROPERTY(int frameCap READ frameCap WRITE setFrameCap NOTIFY frameCapChanged)
    Q_PROPERTY(bool pauseOnBattery READ pauseOnBattery WRITE setPauseOnBattery NOTIFY pauseOnBatteryChanged)
    Q_PROPERTY(bool reduceEffects READ reduceEffects WRITE setReduceEffects NOTIFY reduceEffectsChanged)
public:
    static ShaderWallpaperManager *instance();
    explicit ShaderWallpaperManager(QObject *parent = nullptr);

    QStringList availableWallpapers() const;
    QString currentWallpaper() const { return m_currentId; }
    int frameCap() const { return m_frameCap; }
    bool pauseOnBattery() const { return m_pauseOnBattery; }
    bool reduceEffects() const { return m_reduceEffects; }

    Q_INVOKABLE bool installPackage(const QString &packagePath);
    Q_INVOKABLE bool removePackage(const QString &id);
    Q_INVOKABLE bool setWallpaper(const QString &id);
    Q_INVOKABLE bool setParam(const QString &key, const QVariant &value);
    Q_INVOKABLE QVariantMap paramsFor(const QString &id) const;
    void setFrameCap(int fps);
    void setPauseOnBattery(bool on);
    void setReduceEffects(bool on);

    void onOutputCovered(const QString &output, bool covered);
    void onOutputOff(const QString &output, bool off);
    void onSessionLocked(bool locked);
    void onBatterySaver(bool active);

signals:
    void availableWallpapersChanged();
    void currentWallpaperChanged(const QString &id);
    void frameCapChanged(int fps);
    void pauseOnBatteryChanged(bool on);
    void reduceEffectsChanged(bool on);
    void packageInstalled(const QString &id);
    void packageRemoved(const QString &id);
    void errorOccurred(const QString &msg);

private:
    void loadInstalledPackages();
    QString packageDir() const;
    QString settingsPath() const;
    void saveSettings();
    void loadSettings();

    QMap<QString, ShaderWallpaperManifest> m_manifests;
    QString m_currentId;
    int m_frameCap = 30;
    bool m_pauseOnBattery = true;
    bool m_reduceEffects = false;
    QMap<QString, QVariantMap> m_userParams;
};

} // namespace TaosWallpaper
