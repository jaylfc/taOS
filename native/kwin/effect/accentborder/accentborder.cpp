// SPDX-License-Identifier: AGPL-3.0-or-later
#include "accentborder.h"

#include "accentsource.h"

#include <core/colorspace.h>
#include <core/rendertarget.h>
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
#include <QVector3D>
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

// The sides of the window that lie at the edge of the place windows have: beyond it is a panel or no screen at all.
struct Sides { bool left, top, right, bottom; };

Sides atEdge(const EffectWindow *w)
{
    const QRectF area = effects->clientArea(MaximizeArea, w), frame = w->frameGeometry();
    return {sameEdge(frame.left(), area.left()), sameEdge(frame.top(), area.top()),
            sameEdge(frame.right(), area.right()), sameEdge(frame.bottom(), area.bottom())};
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
    const Sides edge = atEdge(w);
    return !(edge.left && edge.top && edge.right && edge.bottom);
}

// KWin does not tell how a program rounds its corners, and a tiled window may keep some of them round. A corner whose
// pixel is solid is square, and so is one in the corner of the screen. In the order of the shader: right bottom,
// right top, left bottom, left top.
QVector4D AccentBorderEffect::corners(const EffectWindow *w)
{
    const Sides edge = atEdge(w);
    const SurfaceItem *surface = w->windowItem()->surfaceItem();
    // the surface may be larger than the window (shadow): the window in the surface's own measure
    const QRect in = surface ? QRectF(-surface->position(), w->frameGeometry().size()).toRect() : QRect();
    const auto round = [&](const QPoint &pixel, bool screenCorner) -> float {
        return screenCorner || (surface && surface->opaque().contains(pixel)) ? 0 : Round;
    };
    return {round(in.bottomRight(), edge.right && edge.bottom), round(in.topRight(), edge.right && edge.top),
            round(in.bottomLeft(), edge.left && edge.bottom), round(in.topLeft(), edge.left && edge.top)};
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
uniform vec4 corners;  // right bottom, right top, left bottom, left top
uniform float line;
uniform vec4 colour;   // premultiplied
void main()
{
    vec2 p = texcoord0 - box.xy;
    vec2 side = p.x > 0.0 ? corners.xy : corners.zw;
    float corner = p.y > 0.0 ? side.x : side.y;
    vec2 q = abs(p) - box.zw + vec2(corner);
    float away = corner > 0.0 ? length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - corner : max(q.x, q.y);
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
    m_corners = m_shader->uniformLocation("corners");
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
    // where nothing of the window's surroundings can be seen the line lies on the window
    const Sides edge = atEdge(w);
    const QRectF body = frame.adjusted(edge.left ? Line : 0, edge.top ? Line : 0, edge.right ? -Line : 0, edge.bottom ? -Line : 0);
    const QRectF box = scaled(body, scale), quad = scaled(all, scale);
    // The picture is not always plain sRGB: KWin dims a screen without a backlight of its own in here, and HDR.
    const QVector3D colour = ColorDescription::sRGB.mapTo(QVector3D(accent.redF(), accent.greenF(), accent.blueF()),
                                                          renderTarget.colorDescription(), RenderingIntent::Perceptual);
    const float strength = data.opacity() * (effects->activeWindow() == w ? 1 : Behind);

    ShaderBinder binder(m_shader.get());
    m_shader->setUniform(GLShader::Mat4Uniform::ModelViewProjectionMatrix, viewport.projectionMatrix());
    m_shader->setUniform(m_box, QVector4D(box.center().x(), box.center().y(), box.width() / 2, box.height() / 2));
    m_shader->setUniform(m_corners, corners(w) * float(scale));
    m_shader->setUniform(m_line, float(Line * scale));
    m_shader->setUniform(m_colour, QVector4D(colour, 1) * strength);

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
