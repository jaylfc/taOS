// SPDX-License-Identifier: AGPL-3.0-or-later
#include "shaderwallpaperrenderer.h"

#include <QFile>
#include <QQuickWindow>
#include <QSGRendererInterface>

using namespace TaosWallpaper;

ShaderWallpaperRenderer::ShaderWallpaperRenderer(const QString &shaderPath, QObject *parent)
    : QObject(parent), m_shaderPath(shaderPath)
{
}

ShaderWallpaperRenderer::~ShaderWallpaperRenderer() = default;

void ShaderWallpaperRenderer::setFrameCap(int fps)
{
    if (fps < 1) fps = 1;
    if (fps > 144) fps = 144;
    if (m_frameCap == fps) return;
    m_frameCap = fps;
    emit frameCapChanged(fps);
}

void ShaderWallpaperRenderer::setOutputSize(const QSize &size)
{
    if (m_outputSize == size) return;
    m_outputSize = size;
    emit outputSizeChanged(size);
}

void ShaderWallpaperRenderer::setPaused(bool paused)
{
    if (m_paused == paused) return;
    m_paused = paused;
    emit pausedChanged(paused);
}

void ShaderWallpaperRenderer::setShader(const QString &shaderPath)
{
    if (m_shaderPath == shaderPath) return;
    m_shaderPath = shaderPath;
    // Shader reload would happen here
}
