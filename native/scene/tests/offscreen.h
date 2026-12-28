// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "scenerenderer.h"
#include <QImage>
#include <QOffscreenSurface>

// The picture without a window: the same renderer, into a texture, read back.
class Offscreen {
public:
    bool create(QString *error = nullptr);
    ~Offscreen();
    QImage render(const Scene::Frame &frame, const QSize &target = QSize());
    // Draws the frame `count` times without reading it back. Milliseconds of the graphics chip for one of them,
    // from the driver's own count, or -1 when the driver does not say. *wall: the same by the clock.
    double measure(const Scene::Frame &frame, int count, double *wall);
    bool openGl() const;
    QString device() const;   // the graphics chip or software renderer OpenGL names

private:
    void prepare(const QSize &size);
    std::unique_ptr<QOffscreenSurface> m_surface;
    std::unique_ptr<QRhi> m_rhi;
    std::unique_ptr<QRhiTexture> m_texture;
    std::unique_ptr<QRhiTextureRenderTarget> m_target;
    std::unique_ptr<QRhiRenderPassDescriptor> m_pass;
    std::unique_ptr<Scene::Renderer> m_renderer;
};
