// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "scenecore.h"
#include <memory>
#include <rhi/qrhi.h>

namespace Scene {

// Draws one Frame with QRhi on a black ground: dust, lines, glow, shapes. It knows nothing of windows.
class Renderer {
public:
    Renderer();
    ~Renderer();
    void initialize(QRhi *rhi, QRhiRenderPassDescriptor *pass, int samples = 1);
    void render(QRhiCommandBuffer *cb, QRhiRenderTarget *target, const Frame &frame);
    void release();

private:
    struct Stream {
        std::unique_ptr<QRhiBuffer> buffer;
        quint32 bytes = 0;
    };
    void upload(QRhiResourceUpdateBatch *batch, Stream &stream, const QByteArray &data);

    QRhi *m_rhi = nullptr;
    std::unique_ptr<QRhiBuffer> m_corners, m_screen, m_dustUniform[Frame::DustLayers];
    std::unique_ptr<QRhiShaderResourceBindings> m_screenBinding, m_dustBinding[Frame::DustLayers];
    std::unique_ptr<QRhiGraphicsPipeline> m_dust, m_line, m_glow, m_shape;
    Stream m_lines, m_glows, m_shapes;
    bool m_cornersSent = false;
};

}
