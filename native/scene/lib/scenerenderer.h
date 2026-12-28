// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "scenecore.h"
#include <map>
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
    // The beams: added up at a quarter of the size in a float texture, then laid on the picture. A graphics chip that
    // cannot do that gets the picture without beams.
    void prepareBeams(const QSize &size);
    void upload(QRhiResourceUpdateBatch *batch, Stream &stream, const QByteArray &data);

    QRhi *m_rhi = nullptr;
    std::unique_ptr<QRhiBuffer> m_corners, m_screen, m_dustUniform[Frame::DustLayers];
    std::unique_ptr<QRhiShaderResourceBindings> m_screenBinding, m_dustBinding[Frame::DustLayers];
    std::unique_ptr<QRhiGraphicsPipeline> m_dust, m_line, m_glow, m_shape;
    QRhiRenderPassDescriptor *m_pass = nullptr;
    int m_samples = 1;
    bool m_noBeams = false;
    std::unique_ptr<QRhiTexture> m_beamTexture;
    std::unique_ptr<QRhiTextureRenderTarget> m_beamTarget;
    std::unique_ptr<QRhiRenderPassDescriptor> m_beamPass;
    std::unique_ptr<QRhiBuffer> m_beamUniform;
    std::unique_ptr<QRhiShaderResourceBindings> m_beamBinding;
    std::unique_ptr<QRhiGraphicsPipeline> m_beam, m_beamOut;
    Stream m_beams;
    Stream m_lines, m_glows, m_shapes;
    bool m_cornersSent = false;

    // One texture for each painted picture on the screen.
    struct Picture {
        std::unique_ptr<QRhiTexture> texture;
        std::unique_ptr<QRhiShaderResourceBindings> binding;
    };
    std::map<QString, Picture> m_pictures;
    std::unique_ptr<QRhiSampler> m_sampler;
    std::unique_ptr<QRhiTexture> m_noTexture;
    std::unique_ptr<QRhiShaderResourceBindings> m_noPicture;
    std::unique_ptr<QRhiGraphicsPipeline> m_sprite;
    Stream m_sprites;
};

}
