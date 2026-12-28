// SPDX-License-Identifier: AGPL-3.0-or-later
#include "scenerenderer.h"
#include <QFile>

static void initSceneShaders() { Q_INIT_RESOURCE(taosscene_shaders); }

namespace Scene {
namespace {

QShader shader(const QString &name) {
    initSceneShaders();
    QFile f(QStringLiteral(":/taosscene/shaders/") + name + QStringLiteral(".qsb"));
    if (!f.open(QIODevice::ReadOnly)) qFatal("scene: shader %s is not in the program", qUtf8Printable(name));
    return QShader::fromSerialized(f.readAll());
}

enum class Blend { Add, Over };

std::unique_ptr<QRhiGraphicsPipeline> pipeline(QRhi *rhi, QRhiRenderPassDescriptor *pass, int samples,
                                               const QString &vertex, const QString &fragment,
                                               const QRhiVertexInputLayout &layout,
                                               QRhiShaderResourceBindings *bindings, Blend blend, bool needed = true) {
    std::unique_ptr<QRhiGraphicsPipeline> p(rhi->newGraphicsPipeline());
    p->setShaderStages({{QRhiShaderStage::Vertex, shader(vertex)}, {QRhiShaderStage::Fragment, shader(fragment)}});
    p->setTopology(QRhiGraphicsPipeline::TriangleStrip);
    p->setVertexInputLayout(layout);
    p->setShaderResourceBindings(bindings);
    p->setRenderPassDescriptor(pass);
    p->setSampleCount(samples);
    QRhiGraphicsPipeline::TargetBlend target;   // colours are premultiplied
    target.enable = true;
    target.srcColor = target.srcAlpha = QRhiGraphicsPipeline::One;
    target.dstColor = target.dstAlpha = blend == Blend::Add ? QRhiGraphicsPipeline::One
                                                            : QRhiGraphicsPipeline::OneMinusSrcAlpha;
    p->setTargetBlends({target});
    if (p->create()) return p;
    if (!needed) return nullptr;
    qFatal("scene: cannot make the %s pipeline", qUtf8Printable(fragment));
}

QRhiVertexInputLayout quadLayout() {
    using A = QRhiVertexInputAttribute;
    const quint32 f = sizeof(float);
    QRhiVertexInputLayout quad;
    quad.setBindings({{2 * f}, {Frame::QuadFloats * f, QRhiVertexInputBinding::PerInstance}});
    quad.setAttributes({{0, 0, A::Float2, 0}, {1, 1, A::Float4, 0}, {1, 2, A::Float4, 4 * f}, {1, 3, A::Float, 8 * f}});
    return quad;
}

}

Renderer::Renderer() = default;
Renderer::~Renderer() { release(); }

void Renderer::release() {
    m_beam.reset(); m_beamOut.reset(); m_beamBinding.reset(); m_beamUniform.reset(); m_beams = {};
    m_beamTarget.reset(); m_beamPass.reset(); m_beamTexture.reset();
    m_noBeams = false;
    m_dust.reset(); m_line.reset(); m_glow.reset(); m_shape.reset();
    m_screenBinding.reset();
    m_sprite.reset(); m_pictures.clear(); m_noPicture.reset(); m_noTexture.reset(); m_sampler.reset(); m_sprites = {};
    for (int i = 0; i < Frame::DustLayers; ++i) { m_dustBinding[i].reset(); m_dustUniform[i].reset(); }
    m_screen.reset(); m_corners.reset();
    m_lines = {}; m_glows = {}; m_shapes = {};
    m_cornersSent = false;
    m_rhi = nullptr;
}

void Renderer::initialize(QRhi *rhi, QRhiRenderPassDescriptor *pass, int samples) {
    if (m_rhi == rhi && m_glow) return;
    release();
    m_rhi = rhi;
    m_pass = pass;
    m_samples = samples;
    m_corners.reset(rhi->newBuffer(QRhiBuffer::Immutable, QRhiBuffer::VertexBuffer, 8 * sizeof(float)));
    m_corners->create();
    m_screen.reset(rhi->newBuffer(QRhiBuffer::Dynamic, QRhiBuffer::UniformBuffer, 16));
    m_screen->create();
    m_screenBinding.reset(rhi->newShaderResourceBindings());
    m_screenBinding->setBindings({QRhiShaderResourceBinding::uniformBuffer(
        0, QRhiShaderResourceBinding::VertexStage, m_screen.get())});
    m_screenBinding->create();
    for (int i = 0; i < Frame::DustLayers; ++i) {
        m_dustUniform[i].reset(rhi->newBuffer(QRhiBuffer::Dynamic, QRhiBuffer::UniformBuffer, 32));
        m_dustUniform[i]->create();
        m_dustBinding[i].reset(rhi->newShaderResourceBindings());
        m_dustBinding[i]->setBindings({QRhiShaderResourceBinding::uniformBuffer(
            0, QRhiShaderResourceBinding::FragmentStage, m_dustUniform[i].get())});
        m_dustBinding[i]->create();
    }

    using A = QRhiVertexInputAttribute;
    const quint32 f = sizeof(float);
    QRhiVertexInputLayout full;
    full.setBindings({{2 * f}});
    full.setAttributes({{0, 0, A::Float2, 0}});
    const QRhiVertexInputLayout quad = quadLayout();
    QRhiVertexInputLayout segment;
    segment.setBindings({{2 * f}, {Frame::LineFloats * f, QRhiVertexInputBinding::PerInstance}});
    segment.setAttributes({{0, 0, A::Float2, 0}, {1, 1, A::Float4, 0}, {1, 2, A::Float4, 4 * f}, {1, 3, A::Float3, 8 * f}});

    m_sampler.reset(rhi->newSampler(QRhiSampler::Linear, QRhiSampler::Linear, QRhiSampler::None,
                                    QRhiSampler::ClampToEdge, QRhiSampler::ClampToEdge));
    m_sampler->create();
    // The pipeline is made against a binding of the same shape as each picture's.
    m_noTexture.reset(rhi->newTexture(QRhiTexture::RGBA8, QSize(1, 1)));
    m_noTexture->create();
    m_noPicture.reset(rhi->newShaderResourceBindings());
    m_noPicture->setBindings({
        QRhiShaderResourceBinding::uniformBuffer(0, QRhiShaderResourceBinding::VertexStage, m_screen.get()),
        QRhiShaderResourceBinding::sampledTexture(1, QRhiShaderResourceBinding::FragmentStage, m_noTexture.get(), m_sampler.get())});
    m_noPicture->create();
    QRhiVertexInputLayout rect;
    rect.setBindings({{2 * f}, {5 * f, QRhiVertexInputBinding::PerInstance}});
    rect.setAttributes({{0, 0, A::Float2, 0}, {1, 1, A::Float4, 0}, {1, 2, A::Float, 4 * f}});

    const auto s = [](const char *n) { return QString::fromLatin1(n); };
    m_dust = pipeline(rhi, pass, samples, s("full.vert"), s("dust.frag"), full, m_dustBinding[0].get(), Blend::Add);
    m_line = pipeline(rhi, pass, samples, s("segment.vert"), s("line.frag"), segment, m_screenBinding.get(), Blend::Add);
    m_glow = pipeline(rhi, pass, samples, s("quad.vert"), s("glow.frag"), quad, m_screenBinding.get(), Blend::Add);
    m_shape = pipeline(rhi, pass, samples, s("quad.vert"), s("shape.frag"), quad, m_screenBinding.get(), Blend::Over);
    m_sprite = pipeline(rhi, pass, samples, s("sprite.vert"), s("sprite.frag"), rect, m_noPicture.get(), Blend::Over);
}

void Renderer::prepareBeams(const QSize &size) {
    if (m_noBeams || (m_beamTexture && m_beamTexture->pixelSize() == size)) return;
    m_beam.reset(); m_beamOut.reset(); m_beamBinding.reset();
    m_beamTarget.reset(); m_beamPass.reset(); m_beamTexture.reset();
    m_noBeams = true;   // until everything below is there
    if (!m_rhi->isTextureFormatSupported(QRhiTexture::RGBA16F, QRhiTexture::RenderTarget)) return;
    m_beamTexture.reset(m_rhi->newTexture(QRhiTexture::RGBA16F, size, 1, QRhiTexture::RenderTarget));
    if (!m_beamTexture->create()) return;
    m_beamTarget.reset(m_rhi->newTextureRenderTarget({m_beamTexture.get()}));
    m_beamPass.reset(m_beamTarget->newCompatibleRenderPassDescriptor());
    m_beamTarget->setRenderPassDescriptor(m_beamPass.get());
    if (!m_beamTarget->create()) return;
    if (!m_beamUniform) {
        m_beamUniform.reset(m_rhi->newBuffer(QRhiBuffer::Dynamic, QRhiBuffer::UniformBuffer, 32));
        if (!m_beamUniform->create()) return;
    }
    m_beamBinding.reset(m_rhi->newShaderResourceBindings());
    m_beamBinding->setBindings({
        QRhiShaderResourceBinding::uniformBuffer(0, QRhiShaderResourceBinding::FragmentStage, m_beamUniform.get()),
        QRhiShaderResourceBinding::sampledTexture(1, QRhiShaderResourceBinding::FragmentStage, m_beamTexture.get(), m_sampler.get())});
    if (!m_beamBinding->create()) return;
    QRhiVertexInputLayout full;
    full.setBindings({{2 * sizeof(float)}});
    full.setAttributes({{0, 0, QRhiVertexInputAttribute::Float2, 0}});
    m_beam = pipeline(m_rhi, m_beamPass.get(), 1, QStringLiteral("quad.vert"), QStringLiteral("beams.frag"), quadLayout(),
                      m_screenBinding.get(), Blend::Add, false);
    m_beamOut = pipeline(m_rhi, m_pass, m_samples, QStringLiteral("full.vert"), QStringLiteral("beamsout.frag"), full,
                         m_beamBinding.get(), Blend::Add, false);
    m_noBeams = !m_beam || !m_beamOut;
}

void Renderer::upload(QRhiResourceUpdateBatch *batch, Stream &stream, const QByteArray &data) {
    const quint32 size = quint32(data.size());
    if (!size) return;
    if (!stream.buffer || stream.bytes < size) {
        stream.bytes = size + size / 2;
        stream.buffer.reset(m_rhi->newBuffer(QRhiBuffer::Dynamic, QRhiBuffer::VertexBuffer, stream.bytes));
        stream.buffer->create();
    }
    batch->updateDynamicBuffer(stream.buffer.get(), 0, size, data.constData());
}

void Renderer::render(QRhiCommandBuffer *cb, QRhiRenderTarget *target, const Frame &frame) {
    QRhiResourceUpdateBatch *batch = m_rhi->nextResourceUpdateBatch();
    const QSize out = target->pixelSize();
    if (!m_cornersSent) {
        static const float corners[] = {0, 0, 1, 0, 0, 1, 1, 1};
        batch->uploadStaticBuffer(m_corners.get(), corners);
        m_cornersSent = true;
    }
    const float screen[4] = {float(qMax(1, frame.size.width())), float(qMax(1, frame.size.height())), 0, 0};
    batch->updateDynamicBuffer(m_screen.get(), 0, sizeof(screen), screen);
    // The dust shader counts in target pixels: a half size target gets half the unit.
    const float scale = frame.size.isEmpty() ? 1.f : float(out.width()) / float(frame.size.width());
    for (int i = 0; i < Frame::DustLayers; ++i) {
        const float *d = frame.dust.data() + 4 * i;   // unit, time, seed, brightness
        const float block[8] = {d[0] * scale, d[0] * scale, d[1], d[2], d[3], frame.sparse, 0, 0};
        batch->updateDynamicBuffer(m_dustUniform[i].get(), 0, sizeof(block), block);
    }
    if (!frame.beam.isEmpty()) prepareBeams(QSize(qMax(1, out.width() / 4), qMax(1, out.height() / 4)));
    const bool beams = !frame.beam.isEmpty() && !m_noBeams;
    if (beams) {
        const float block[8] = {float(out.width()), float(out.height()), 0, 0,
                                frame.clear[0], frame.clear[1], frame.clear[2], frame.clear[3]};
        batch->updateDynamicBuffer(m_beamUniform.get(), 0, sizeof(block), block);
        upload(batch, m_beams, frame.beam);
    }
    upload(batch, m_lines, frame.line);
    upload(batch, m_glows, frame.glow);
    upload(batch, m_shapes, frame.shape);
    QByteArray rects;
    std::map<QString, Picture> pictures;
    for (const Sprite &sprite : frame.sprites) {
        const float rect[5] = {sprite.x, sprite.y, float(sprite.image.width()), float(sprite.image.height()), sprite.alpha};
        rects.append(reinterpret_cast<const char *>(rect), sizeof(rect));
        if (pictures.count(sprite.key)) continue;
        if (auto had = m_pictures.find(sprite.key); had != m_pictures.end()) {
            pictures.insert(m_pictures.extract(had));
            continue;
        }
        Picture picture;
        picture.texture.reset(m_rhi->newTexture(QRhiTexture::RGBA8, sprite.image.size()));
        picture.texture->create();
        batch->uploadTexture(picture.texture.get(), sprite.image);
        picture.binding.reset(m_rhi->newShaderResourceBindings());
        picture.binding->setBindings({
            QRhiShaderResourceBinding::uniformBuffer(0, QRhiShaderResourceBinding::VertexStage, m_screen.get()),
            QRhiShaderResourceBinding::sampledTexture(1, QRhiShaderResourceBinding::FragmentStage, picture.texture.get(), m_sampler.get())});
        picture.binding->create();
        pictures.emplace(sprite.key, std::move(picture));
    }
    // What is no longer shown leaves the graphics chip's memory too.
    m_pictures = std::move(pictures);
    upload(batch, m_sprites, rects);

    const QRhiCommandBuffer::VertexInput corners(m_corners.get(), 0);
    if (beams) {
        const QSize small = m_beamTexture->pixelSize();
        cb->beginPass(m_beamTarget.get(), Qt::black, {1.0f, 0}, batch);
        batch = nullptr;
        cb->setGraphicsPipeline(m_beam.get());
        cb->setViewport({0, 0, float(small.width()), float(small.height())});
        cb->setShaderResources(m_screenBinding.get());
        const QRhiCommandBuffer::VertexInput inputs[] = {corners, {m_beams.buffer.get(), 0}};
        cb->setVertexInput(0, 2, inputs);
        cb->draw(4, quint32(frame.beam.size() / (Frame::QuadFloats * sizeof(float))));
        cb->endPass();
    }
    cb->beginPass(target, Qt::black, {1.0f, 0}, batch);
    cb->setViewport({0, 0, float(out.width()), float(out.height())});
    cb->setGraphicsPipeline(m_dust.get());
    for (int i = 0; i < Frame::DustLayers; ++i) {
        if (frame.dust[4 * i] <= 0 || frame.dust[4 * i + 3] <= 0) continue;
        cb->setShaderResources(m_dustBinding[i].get());
        cb->setVertexInput(0, 1, &corners);
        cb->draw(4);
    }
    if (beams) {
        cb->setGraphicsPipeline(m_beamOut.get());
        cb->setShaderResources(m_beamBinding.get());
        cb->setVertexInput(0, 1, &corners);
        cb->draw(4);
    }
    const auto instances = [&](QRhiGraphicsPipeline *p, const Stream &stream, const QByteArray &data, int floats) {
        const quint32 count = quint32(data.size() / (floats * sizeof(float)));
        if (!count) return;
        cb->setGraphicsPipeline(p);
        cb->setShaderResources(m_screenBinding.get());
        const QRhiCommandBuffer::VertexInput inputs[] = {corners, {stream.buffer.get(), 0}};
        cb->setVertexInput(0, 2, inputs);
        cb->draw(4, count);
    };
    instances(m_line.get(), m_lines, frame.line, Frame::LineFloats);
    instances(m_glow.get(), m_glows, frame.glow, Frame::QuadFloats);
    instances(m_shape.get(), m_shapes, frame.shape, Frame::QuadFloats);
    if (!frame.sprites.isEmpty()) {
        cb->setGraphicsPipeline(m_sprite.get());
        for (int i = 0; i < frame.sprites.size(); ++i) {
            cb->setShaderResources(m_pictures.at(frame.sprites[i].key).binding.get());
            const QRhiCommandBuffer::VertexInput inputs[] = {corners, {m_sprites.buffer.get(), quint32(i * 5 * sizeof(float))}};
            cb->setVertexInput(0, 2, inputs);
            cb->draw(4);
        }
    }
    cb->endPass();
}

}
