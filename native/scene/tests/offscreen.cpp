// SPDX-License-Identifier: AGPL-3.0-or-later
#include "offscreen.h"
#include "scenedriver.h"
#include <QElapsedTimer>
#include <rhi/qrhi_platform.h>

bool Offscreen::create(QString *error) {
    m_surface.reset(QRhiGles2InitParams::newFallbackSurface());
    QRhiGles2InitParams params;
    params.fallbackSurface = m_surface.get();
    m_rhi.reset(QRhi::create(QRhi::OpenGLES2, &params));
    if (!m_rhi && error) *error = QStringLiteral("no OpenGL");
    return bool(m_rhi);
}

Offscreen::~Offscreen() {
    m_renderer.reset();
    m_target.reset();
    m_pass.reset();
    m_texture.reset();
    m_rhi.reset();
}

bool Offscreen::openGl() const { return m_rhi && m_rhi->backend() == QRhi::OpenGLES2; }

QString Offscreen::device() const { return QString::fromUtf8(m_rhi->driverInfo().deviceName); }

void Offscreen::prepare(const QSize &size) {
    if (!m_texture || m_texture->pixelSize() != size) {
        m_renderer.reset();
        m_texture.reset(m_rhi->newTexture(QRhiTexture::RGBA8, size, 1,
                                          QRhiTexture::RenderTarget | QRhiTexture::UsedAsTransferSource));
        m_texture->create();
        m_target.reset(m_rhi->newTextureRenderTarget({m_texture.get()}));
        m_pass.reset(m_target->newCompatibleRenderPassDescriptor());
        m_target->setRenderPassDescriptor(m_pass.get());
        m_target->create();
        m_renderer = std::make_unique<Scene::Renderer>();
        m_renderer->initialize(m_rhi.get(), m_pass.get());
    }
}

QImage Offscreen::render(const Scene::Frame &frame, const QSize &target) {
    const QSize size = target.isEmpty() ? frame.size : target;
    prepare(size);
    QRhiCommandBuffer *cb = nullptr;
    if (m_rhi->beginOffscreenFrame(&cb) != QRhi::FrameOpSuccess) return {};
    m_renderer->render(cb, m_target.get(), frame);
    QRhiReadbackResult result;
    QRhiResourceUpdateBatch *batch = m_rhi->nextResourceUpdateBatch();
    batch->readBackTexture({m_texture.get()}, &result);
    cb->resourceUpdate(batch);
    m_rhi->endOffscreenFrame();
    const QImage image(reinterpret_cast<const uchar *>(result.data.constData()), size.width(), size.height(),
                       QImage::Format_RGBA8888_Premultiplied);
    // OpenGL counts rows from the bottom.
    return m_rhi->isYUpInFramebuffer() ? image.mirrored() : image.copy();
}

double Offscreen::measure(const Scene::Frame &frame, int count, double *wall) {
    prepare(frame.size);
    const auto draw = [&](int times) {
        for (int i = 0; i < times; ++i) {
            QRhiCommandBuffer *cb = nullptr;
            if (m_rhi->beginOffscreenFrame(&cb) != QRhi::FrameOpSuccess) return;
            m_renderer->render(cb, m_target.get(), frame);
            m_rhi->endOffscreenFrame();
            m_rhi->finish();
        }
    };
    draw(5);   // the first ones make buffers and compile shaders
    const qint64 before = Scene::gpuBusyNs();
    QElapsedTimer timer;
    timer.start();
    draw(count);
    if (wall) *wall = timer.nsecsElapsed() / 1e6 / count;
    const qint64 after = Scene::gpuBusyNs();
    return before < 0 || after < 0 ? -1 : double(after - before) / 1e6 / count;
}
