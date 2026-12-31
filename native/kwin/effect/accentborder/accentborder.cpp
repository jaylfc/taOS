// SPDX-License-Identifier: AGPL-3.0-or-later
#include "accentborder.h"

#include "accentsource.h"

#include <core/renderviewport.h>
#include <effect/effecthandler.h>
#include <effect/effectwindow.h>
#include <opengl/glshadermanager.h>
#include <opengl/glvertexbuffer.h>
#include <opengl/openglcontext.h>
#include <scene/surfaceitem.h>
#include <scene/windowitem.h>
#include <window.h>

#include <QVector2D>
#include <QVector4D>
#include <array>
#include <cmath>

namespace KWin {

namespace {
constexpr qreal Line = 2;       // logical pixels, as the line of the taOS frame
constexpr qreal Margin = Line + 1; // and a pixel for its soft edge
constexpr qreal Round = 12;
constexpr qreal Behind = 0.55;  // strength on windows that are not in use

QRectF scaled(const QRectF &r, qreal s)
{
    return {r.x() * s, r.y() * s, r.width() * s, r.height() * s};
}

bool sameEdge(qreal a, qreal b)
{
    return std::abs(a - b) <= 2;
}
} // namespace

AccentBorderEffect::AccentBorderEffect()
    : m_accent(AccentSource::shared())
{
    connect(m_accent.get(), &AccentSource::changed, this, &AccentBorderEffect::repaintAll);
    connect(effects, &EffectsHandler::windowActivated, this, &AccentBorderEffect::repaintAll);
    connect(effects, &EffectsHandler::windowAdded, this, &AccentBorderEffect::watch);
    connect(effects, &EffectsHandler::windowClosed, this, [](EffectWindow *w) { repaint(w->frameGeometry()); });
    const auto windows = effects->stackingOrder();
    for (EffectWindow *w : windows)
        watch(w);
}

AccentBorderEffect::~AccentBorderEffect()
{
    if (m_shader) {
        effects->makeOpenGLContextCurrent();
        m_shader.reset();
    }
}

bool AccentBorderEffect::supported()
{
    return effects->isOpenGLCompositing();
}

// The line lies outside the window, where KWin does not know that something has changed.
void AccentBorderEffect::watch(EffectWindow *w)
{
    connect(w, &EffectWindow::windowFrameGeometryChanged, this, [](EffectWindow *w, const QRectF &old) {
        repaint(old);
        repaint(w->frameGeometry());
    });
    const auto again = [](EffectWindow *w) { repaint(w->frameGeometry()); };
    connect(w, &EffectWindow::windowFullScreenChanged, this, again);
    connect(w, &EffectWindow::windowMaximizedStateChanged, this, again);
    connect(w, &EffectWindow::windowDecorationChanged, this, again);
    connect(w, &EffectWindow::minimizedChanged, this, again);
    repaint(w->frameGeometry());
}

void AccentBorderEffect::repaint(const QRectF &frame)
{
    effects->addRepaint(frame.adjusted(-Margin, -Margin, Margin, Margin).toAlignedRect());
}

void AccentBorderEffect::repaintAll()
{
    const auto windows = effects->stackingOrder();
    for (const EffectWindow *w : windows)
        if (bordered(w))
            repaint(w->frameGeometry());
}

bool AccentBorderEffect::bordered(const EffectWindow *w)
{
    if (w->isDeleted() || !w->isManaged() || w->hasDecoration() || w->isFullScreen() || w->isMinimized()
        || w->isLockScreen() || w->isPopupWindow() || w->isSpecialWindow() || !(w->isNormalWindow() || w->isDialog()))
        return false;
    // Panels, the dock and the like: KWin only knows a few of them by name and calls the others normal windows.
    if (w->window() && w->window()->inherits("KWin::LayerShellV1Window"))
        return false;
    const QRectF area = effects->clientArea(MaximizeArea, w), frame = w->frameGeometry();
    return !(sameEdge(frame.left(), area.left()) && sameEdge(frame.right(), area.right())
             && sameEdge(frame.top(), area.top()) && sameEdge(frame.bottom(), area.bottom()));
}

// KWin does not tell how a program rounds its corners. If the pixel in the corner is solid they are square, and
// programs drop theirs when the window is tiled.
qreal AccentBorderEffect::radius(const EffectWindow *w)
{
    const QRectF area = effects->clientArea(MaximizeArea, w), frame = w->frameGeometry();
    const bool tiled = sameEdge(frame.left(), area.left()) || sameEdge(frame.right(), area.right())
        || sameEdge(frame.top(), area.top()) || sameEdge(frame.bottom(), area.bottom());
    if (tiled)
        return 0;
    const SurfaceItem *surface = w->windowItem()->surfaceItem();
    // the surface may be larger than the window (shadow): the corner of the window in the surface's own measure
    return surface && surface->opaque().contains((-surface->position()).toPoint()) ? 0 : Round;
}

bool AccentBorderEffect::isActive() const
{
    const auto windows = effects->stackingOrder();
    return std::any_of(windows.begin(), windows.end(), &AccentBorderEffect::bordered);
}

bool AccentBorderEffect::loadShader()
{
    if (m_shaderTried)
        return bool(m_shader);
    m_shaderTried = true;
    const auto context = OpenGlContext::currentContext();
    const bool es = context->isOpenGLES();
    const bool modern = context->glslVersion() >= (es ? Version(3, 0) : Version(1, 40));
    QByteArray code;
    if (modern)
        code = es ? "#version 300 es\nprecision highp float;\n" : "#version 140\n";
    else if (es)
        code = "precision highp float;\n";
    code += modern ? "in vec2 texcoord0;\nout vec4 result;\n" : "varying vec2 texcoord0;\n#define result gl_FragColor\n";
    code += R"(
uniform vec4 box;      // middle and half size of the window
uniform float corner;
uniform float line;
uniform vec4 colour;   // premultiplied
void main()
{
    vec2 q = abs(texcoord0 - box.xy) - box.zw + vec2(corner);
    float away = length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - corner;
    float a = clamp(away + 0.5, 0.0, 1.0) * clamp(line - away + 0.5, 0.0, 1.0);
    result = colour * a;
}
)";
    m_shader = ShaderManager::instance()->generateCustomShader(ShaderTrait::MapTexture, QByteArray(), code);
    if (!m_shader || !m_shader->isValid()) {
        qWarning("taos_accent_border: no shader, windows with their own title bar get no line");
        m_shader.reset();
        return false;
    }
    m_box = m_shader->uniformLocation("box");
    m_round = m_shader->uniformLocation("corner");
    m_line = m_shader->uniformLocation("line");
    m_colour = m_shader->uniformLocation("colour");
    return true;
}

void AccentBorderEffect::prePaintWindow(EffectWindow *w, WindowPrePaintData &data, std::chrono::milliseconds presentTime)
{
    if (bordered(w))
        data.setTransformed(); // paints outside its own rectangle: KWin must not cut the region to it
    effects->prePaintWindow(w, data, presentTime);
}

void AccentBorderEffect::paintWindow(const RenderTarget &renderTarget, const RenderViewport &viewport, EffectWindow *w,
                                     int mask, QRegion region, WindowPaintData &data)
{
    effects->paintWindow(renderTarget, viewport, w, mask, region, data);
    // a window that is being scaled, moved or faded by another effect goes without
    if (!bordered(w) || data.xScale() != 1 || data.yScale() != 1 || data.rotationAngle() != 0
        || data.xTranslation() != 0 || data.yTranslation() != 0 || !loadShader())
        return;
    const QColor accent = m_accent->colorAt(QDateTime::currentDateTime());
    if (!accent.isValid())
        return;

    const QRectF frame = w->frameGeometry(), all = frame.adjusted(-Margin, -Margin, Margin, Margin);
    region &= all.toAlignedRect();
    if (region.isEmpty())
        return;
    const qreal scale = viewport.scale();
    const QRectF box = scaled(frame, scale), quad = scaled(all, scale);
    const float strength = data.opacity() * (effects->activeWindow() == w ? 1 : Behind);

    ShaderBinder binder(m_shader.get());
    m_shader->setUniform(GLShader::Mat4Uniform::ModelViewProjectionMatrix, viewport.projectionMatrix());
    m_shader->setUniform(m_box, QVector4D(box.center().x(), box.center().y(), box.width() / 2, box.height() / 2));
    m_shader->setUniform(m_round, float(radius(w) * scale));
    m_shader->setUniform(m_line, float(Line * scale));
    m_shader->setUniform(m_colour, QVector4D(accent.redF(), accent.greenF(), accent.blueF(), 1) * strength);

    const auto corner = [](const QPointF &p) { return GLVertex2D{QVector2D(p), QVector2D(p)}; };
    const std::array vertices{corner(quad.topLeft()), corner(quad.bottomLeft()), corner(quad.topRight()),
                              corner(quad.topRight()), corner(quad.bottomLeft()), corner(quad.bottomRight())};
    GLVertexBuffer *buffer = GLVertexBuffer::streamingBuffer();
    buffer->reset();
    buffer->setVertices(vertices);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    glEnable(GL_SCISSOR_TEST);
    buffer->render(viewport.mapToRenderTarget(region), GL_TRIANGLES, true);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_BLEND);
}

KWIN_EFFECT_FACTORY_SUPPORTED(AccentBorderEffect, "metadata.json", return AccentBorderEffect::supported();)

} // namespace KWin

#include "accentborder.moc"
