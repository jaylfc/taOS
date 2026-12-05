// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QMap>
#include <QObject>
#include <QVariantMap>

namespace TaosSettings {

class WallpaperSettings : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString wallpaperKind READ wallpaperKind NOTIFY wallpaperKindChanged)
    Q_PROPERTY(bool livePreview READ livePreview NOTIFY livePreviewChanged)
    Q_PROPERTY(QString currentLiveWallpaper READ currentLiveWallpaper NOTIFY currentLiveWallpaperChanged)
    Q_PROPERTY(QVariantList availableLiveWallpapers READ availableLiveWallpapers NOTIFY availableLiveWallpapersChanged)
    Q_PROPERTY(QVariantList currentLiveWallpaperParams READ currentLiveWallpaperParams NOTIFY currentLiveWallpaperParamsChanged)
    Q_PROPERTY(int frameCap READ frameCap NOTIFY frameCapChanged)
    Q_PROPERTY(bool pauseOnBattery READ pauseOnBattery NOTIFY pauseOnBatteryChanged)
    Q_PROPERTY(bool reduceEffects READ reduceEffects NOTIFY reduceEffectsChanged)
public:
    explicit WallpaperSettings(QObject *parent = nullptr);

    QString wallpaperKind() const { return m_wallpaperKind; }
    bool livePreview() const { return m_livePreview; }
    QString currentLiveWallpaper() const { return m_currentLiveWallpaper; }
    QVariantList availableLiveWallpapers() const;
    QVariantList currentLiveWallpaperParams() const;
    int frameCap() const { return m_frameCap; }
    bool pauseOnBattery() const { return m_pauseOnBattery; }
    bool reduceEffects() const { return m_reduceEffects; }

    bool setWallpaperKind(const QString &kind);
    void setLivePreview(bool on);
    bool setCurrentLiveWallpaper(const QString &id);
    bool setLiveWallpaperParam(const QString &key, const QVariant &value);
    void setFrameCap(int fps);
    void setPauseOnBattery(bool on);
    void setReduceEffects(bool on);
    void requestInstall();
    bool isUserInstalled(const QString &id) const;
    void removeCurrentLiveWallpaper();

signals:
    void wallpaperKindChanged(const QString &kind);
    void livePreviewChanged(bool on);
    void currentLiveWallpaperChanged(const QString &id);
    void availableLiveWallpapersChanged();
    void currentLiveWallpaperParamsChanged();
    void frameCapChanged(int fps);
    void pauseOnBatteryChanged(bool on);
    void reduceEffectsChanged(bool on);
    void installRequested();

private:
    void loadSettings();
    void saveSettings();
    void loadBuiltinWallpapers();

    QString m_wallpaperKind = "static";
    bool m_livePreview = true;
    QString m_currentLiveWallpaper;
    int m_frameCap = 30;
    bool m_pauseOnBattery = true;
    bool m_reduceEffects = false;
    QMap<QString, QVariantMap> m_builtinWallpapers;
    QMap<QString, QVariantMap> m_userParams;
    QSet<QString> m_userInstalledIds;
};

} // namespace TaosSettings
