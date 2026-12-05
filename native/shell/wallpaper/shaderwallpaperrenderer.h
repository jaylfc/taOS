// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QSize>
#include <QString>

namespace TaosWallpaper {

class ShaderWallpaperRenderer : public QObject {
    Q_OBJECT
    Q_PROPERTY(int frameCap READ frameCap WRITE setFrameCap NOTIFY frameCapChanged)
    Q_PROPERTY(bool paused READ paused NOTIFY pausedChanged)
    Q_PROPERTY(QSize outputSize READ outputSize NOTIFY outputSizeChanged)
public:
    explicit ShaderWallpaperRenderer(const QString &shaderPath, QObject *parent = nullptr);
    ~ShaderWallpaperRenderer() override;

    int frameCap() const { return m_frameCap; }
    void setFrameCap(int fps);
    bool paused() const { return m_paused; }
    QSize outputSize() const { return m_outputSize; }

    void setOutputSize(const QSize &size);
    void setPaused(bool paused);
    void setShader(const QString &shaderPath);

signals:
    void frameCapChanged(int fps);
    void pausedChanged(bool paused);
    void outputSizeChanged(const QSize &size);
    void errorOccurred(const QString &msg);

private:
    QString m_shaderPath;
    int m_frameCap = 30;
    bool m_paused = false;
    QSize m_outputSize;
};

} // namespace TaosWallpaper
