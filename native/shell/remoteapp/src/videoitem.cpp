// SPDX-License-Identifier: GPL-3.0-or-later
#include "videoitem.h"
#include "keys.h"
#include "stream.h"

#include <QDBusConnection>
#include <QDBusMessage>
#include <QGuiApplication>
#include <QInputMethod>
#include <QQuickWindow>
#include <QSGGeometryNode>
#include <QSGMaterial>
#include <QSGTexture>
#include <rhi/qrhi.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <utility>

// --- the picture -----------------------------------------------------------

namespace {

class Plane : public QSGTexture {
public:
    explicit Plane(int index) : m_i(index) { setFiltering(Linear); setHorizontalWrapMode(ClampToEdge); setVerticalWrapMode(ClampToEdge); }
    ~Plane() override { if (m_t) m_t->deleteLater(); }
    void set(FramePtr f) { m_f = std::move(f); m_dirty = true; }
    qint64 comparisonKey() const override { return m_t ? qint64(qintptr(m_t)) : qint64(qintptr(this)); }
    QRhiTexture *rhiTexture() const override { return m_t; }
    QSize textureSize() const override { return m_t ? m_t->pixelSize() : QSize(1, 1); }
    bool hasAlphaChannel() const override { return false; }
    bool hasMipmaps() const override { return false; }
    void commitTextureOperations(QRhi *rhi, QRhiResourceUpdateBatch *u) override {
        if (!m_dirty && m_t) return;
        m_dirty = false;
        const bool nv = m_f && m_f->format == AV_PIX_FMT_NV12;
        QSize s(1, 1);
        if (m_f && !(nv && m_i == 2)) s = m_i ? QSize((m_f->width + 1) / 2, (m_f->height + 1) / 2) : QSize(m_f->width, m_f->height);
        const auto fmt = nv && m_i == 1 ? QRhiTexture::RG8 : QRhiTexture::R8;
        if (!m_t || m_t->pixelSize() != s || m_t->format() != fmt) {
            if (m_t) m_t->deleteLater();
            m_t = rhi->newTexture(fmt, s);
            if (!m_t->create()) qWarning("no texture for the picture");
        }
        QByteArray bytes(1, m_i ? '\x80' : '\x10');
        quint32 stride = 1;
        if (m_f && m_f->data[m_i]) {
            stride = quint32(m_f->linesize[m_i]);
            bytes = QByteArray::fromRawData(reinterpret_cast<const char *>(m_f->data[m_i]), qsizetype(stride) * (s.height() - 1) + s.width() * (fmt == QRhiTexture::RG8 ? 2 : 1));
        }
        QRhiTextureSubresourceUploadDescription d(bytes);
        d.setDataStride(stride);
        u->uploadTexture(m_t, QRhiTextureUploadDescription({0, 0, d}));
    }

private:
    int m_i;
    bool m_dirty = true;
    FramePtr m_f;  // kept until the next picture: the upload reads from it
    QRhiTexture *m_t = nullptr;
};

class Material : public QSGMaterial {
public:
    Material() { for (int i = 0; i < 3; ++i) planes[i] = std::make_unique<Plane>(i); }
    QSGMaterialType *type() const override { static QSGMaterialType t; return &t; }
    QSGMaterialShader *createShader(QSGRendererInterface::RenderMode) const override;
    int compare(const QSGMaterial *o) const override { return this == o ? 0 : (this < o ? -1 : 1); }
    std::unique_ptr<Plane> planes[3];
    float nv12 = 0, full = 0;
};

class Shader : public QSGMaterialShader {
public:
    Shader() {
        setShaderFileName(VertexStage, QStringLiteral(":/remoteapp/shaders/video.vert.qsb"));
        setShaderFileName(FragmentStage, QStringLiteral(":/remoteapp/shaders/video.frag.qsb"));
    }
    bool updateUniformData(RenderState &s, QSGMaterial *n, QSGMaterial *) override {
        auto *m = static_cast<Material *>(n);
        char *p = s.uniformData()->data();
        if (s.isMatrixDirty()) std::memcpy(p, s.combinedMatrix().constData(), 64);
        const float v[3] = {s.opacity(), m->nv12, m->full};
        std::memcpy(p + 64, v, sizeof v);
        return true;
    }
    void updateSampledImage(RenderState &s, int binding, QSGTexture **t, QSGMaterial *n, QSGMaterial *) override {
        Plane *p = static_cast<Material *>(n)->planes[binding - 1].get();
        p->commitTextureOperations(s.rhi(), s.resourceUpdateBatch());
        *t = p;
    }
};

QSGMaterialShader *Material::createShader(QSGRendererInterface::RenderMode) const { return new Shader; }

}  // namespace

VideoItem::VideoItem(QQuickItem *parent) : QQuickItem(parent) {
    setFlag(ItemHasContents);
    setFlag(ItemIsFocusScope, false);
    setAcceptTouchEvents(true);
    setAcceptHoverEvents(true);
    setAcceptedMouseButtons(Qt::AllButtons);
    m_clock.start();
    m_wait.setSingleShot(true);
    m_wait.setTimerType(Qt::PreciseTimer);
    connect(&m_wait, &QTimer::timeout, this, [this] { m_g.tick(m_clock.elapsed()); arm(); });
}

VideoItem::~VideoItem() { m_stream = nullptr; }

void VideoItem::present(FramePtr f) {
    { QMutexLocker l(&m_lock); m_next = std::move(f); }
    QMetaObject::invokeMethod(this, [this] { update(); }, Qt::QueuedConnection);
}

QSGNode *VideoItem::updatePaintNode(QSGNode *old, UpdatePaintNodeData *) {
    FramePtr f;
    { QMutexLocker l(&m_lock); f = std::move(m_next); m_next.reset(); }
    auto *n = static_cast<QSGGeometryNode *>(old);
    if (!n) {
        if (!f) return nullptr;
        n = new QSGGeometryNode;
        n->setGeometry(new QSGGeometry(QSGGeometry::defaultAttributes_TexturedPoint2D(), 4));
        n->setMaterial(new Material);
        n->setFlags(QSGNode::OwnsGeometry | QSGNode::OwnsMaterial);
    }
    if (f) {
        auto *m = static_cast<Material *>(n->material());
        m->nv12 = f->format == AV_PIX_FMT_NV12;
        m->full = f->color_range == AVCOL_RANGE_JPEG || f->format == AV_PIX_FMT_YUVJ420P;
        for (auto &p : m->planes) p->set(f);
        n->markDirty(QSGNode::DirtyMaterial);
        ++m_shown;
    }
    QSGGeometry::updateTexturedRectGeometry(n->geometry(), boundingRect(), QRectF(0, 0, 1, 1));
    n->markDirty(QSGNode::DirtyGeometry);
    return n;
}

// --- fingers ----------------------------------------------------------------

void VideoItem::arm() {
    const qint64 d = m_g.deadline();
    if (d < 0) m_wait.stop();
    else m_wait.start(int(std::max<qint64>(0, d - m_clock.elapsed())));
}

void VideoItem::touchEvent(QTouchEvent *e) {
    if (e->type() == QEvent::TouchCancel) { m_g.cancel(); arm(); e->accept(); return; }
    const qint64 t = m_clock.elapsed();
    m_g.tick(t);
    for (const auto &p : e->points()) {
        const QPointF q = p.position();
        m_lastFinger = t;
        m_fingerAt = q;
        switch (p.state()) {
        case QEventPoint::Pressed: m_g.down(p.id(), q.x(), q.y(), t); emit touched(); break;
        case QEventPoint::Updated: m_g.move(p.id(), q.x(), q.y(), t); break;
        case QEventPoint::Released: m_g.up(p.id(), t); break;
        default: break;
        }
    }
    arm();
    e->accept();
}

void VideoItem::setTrackpad(bool on) {
    if (on == trackpad()) return;
    m_g.setMode(on ? gestures::Mode::Trackpad : gestures::Mode::Touch);
    arm();
    emit trackpadChanged();
}

void VideoItem::setPointer(QPointF p, bool tell) {
    m_pointer = {std::clamp(p.x(), 0.0, std::max(0.0, width() - 1)), std::clamp(p.y(), 0.0, std::max(0.0, height() - 1))};
    emit pointerChanged();
    if (tell && m_stream) m_stream->mousePosition(m_pointer.x(), m_pointer.y(), width(), height());
}

void VideoItem::moveTo(double x, double y) { go({x, y}); }
// The pointer is ours: it moves at once, the host is told where it is.
// While a button is held it gets plain motion instead: 3D programs hold the pointer still during
// a drag and go on past the edge of the window. Afterwards the position is told again.
void VideoItem::moveBy(int dx, int dy) { go(m_pointer + QPointF(dx, dy)); }
void VideoItem::go(QPointF to) {
    if (!m_held) { setPointer(to); return; }
    if (m_stream) m_stream->mouseMotion(to.x() - m_pointer.x(), to.y() - m_pointer.y(), width(), height());
    m_dragged = true;
    setPointer(to, false);
}

void VideoItem::button(gestures::Button b, bool down) {
    if (m_stream) m_stream->mouseButton(b == gestures::Button::Left ? 1 : b == gestures::Button::Middle ? 2 : 3, down);
    m_held = std::max(0, m_held + (down ? 1 : -1));
    if (!down) {
        if (!m_held && std::exchange(m_dragged, false)) setPointer(m_pointer);
        usedSticky();
    }
}
void VideoItem::wheel(int v, int h) { if (m_stream) m_stream->wheel(v, h); }
void VideoItem::ctrl(bool down) {
    m_gestureCtrl = down;
    if (!m_sticky[0]) rawKey(keys::Ctrl, down);
}

void VideoItem::geometryChange(const QRectF &n, const QRectF &o) {
    QQuickItem::geometryChange(n, o);
    if (n.size() == o.size() || n.isEmpty()) return;
    m_g.cancel();
    m_pointer = o.isEmpty() ? QPointF(n.width() / 2, n.height() / 2) : QPointF(m_pointer.x() * n.width() / o.width(), m_pointer.y() * n.height() / o.height());
    emit pointerChanged();
}

// --- a real mouse -----------------------------------------------------------

static int mouseNumber(Qt::MouseButton b) { return b == Qt::LeftButton ? 1 : b == Qt::MiddleButton ? 2 : b == Qt::RightButton ? 3 : 0; }
void VideoItem::mousePressEvent(QMouseEvent *e) { setPointer(e->position()); if (m_stream && mouseNumber(e->button())) m_stream->mouseButton(mouseNumber(e->button()), true); }
void VideoItem::mouseMoveEvent(QMouseEvent *e) { setPointer(e->position()); }
void VideoItem::mouseReleaseEvent(QMouseEvent *e) { if (m_stream && mouseNumber(e->button())) m_stream->mouseButton(mouseNumber(e->button()), false); usedSticky(); }
// After a touch Qt makes up a hover where the finger was. That is no mouse, and in trackpad
// mode the pointer would jump there.
void VideoItem::hoverMoveEvent(QHoverEvent *e) {
    if (m_lastFinger >= 0 && (m_clock.elapsed() - m_lastFinger < 700 || e->position() == m_fingerAt)) return;
    m_lastFinger = -1;
    setPointer(e->position());
}
void VideoItem::wheelEvent(QWheelEvent *e) { if (m_stream) m_stream->wheel(e->angleDelta().y(), e->angleDelta().x()); }

// --- keys -------------------------------------------------------------------

char VideoItem::modifiers() const {
    return char((m_sticky[1] || m_down.contains(keys::Shift) ? 1 : 0) | (m_sticky[0] || m_gestureCtrl || m_down.contains(keys::Ctrl) ? 2 : 0) | (m_sticky[2] || m_down.contains(keys::Alt) ? 4 : 0));
}

void VideoItem::rawKey(int vk, bool down) { if (m_stream) m_stream->key(vk, down, modifiers()); }

void VideoItem::tapSticky(int i) {
    static const int vk[] = {keys::Ctrl, keys::Shift, keys::Alt};
    if (i < 0 || i > 2) return;
    m_sticky[i] = (m_sticky[i] + 1) % 3;
    if (m_sticky[i] == 1) rawKey(vk[i], true);
    if (m_sticky[i] == 0) rawKey(vk[i], false);
    emit stickyChanged();
}

void VideoItem::usedSticky() {
    for (int i = 0; i < 3; ++i)
        if (m_sticky[i] == 1) { m_sticky[i] = 2; tapSticky(i); }
}

void VideoItem::tapKey(int k) {
    if (const int vk = keys::fromQt(k)) { rawKey(vk, true); rawKey(vk, false); usedSticky(); }
}

void VideoItem::releaseAll() {
    m_g.cancel();
    arm();
    const auto down = m_down;
    m_down.clear();
    for (int vk : down) rawKey(vk, false);
    for (int i = 0; i < 3; ++i)
        if (m_sticky[i]) { m_sticky[i] = 2; tapSticky(i); }
}

void VideoItem::typeText(const QString &s) {
    for (int i = 0; i < s.size(); ++i) {
        bool shift = false;
        if (const int vk = keys::fromChar(s[i], &shift)) {
            const bool press = shift && !(modifiers() & 1);
            if (press) { m_down.insert(keys::Shift); rawKey(keys::Shift, true); }
            rawKey(vk, true);
            rawKey(vk, false);
            if (press) { m_down.remove(keys::Shift); rawKey(keys::Shift, false); }
        } else {
            const int n = s[i].isHighSurrogate() && i + 1 < s.size() ? 2 : 1;
            if (m_stream) m_stream->text(s.mid(i, n));
            i += n - 1;
        }
        usedSticky();
    }
}

void VideoItem::keyPressEvent(QKeyEvent *e) {
    int vk = keys::fromQt(e->key());
    bool shift = false;
    if (!vk && !e->text().isEmpty()) vk = keys::fromChar(e->text().at(0), &shift);
    if (vk) { m_down.insert(vk); rawKey(vk, true); }
    else if (!e->text().isEmpty() && e->text().at(0).isPrint()) typeText(e->text());
}

void VideoItem::keyReleaseEvent(QKeyEvent *e) {
    if (e->isAutoRepeat()) return;
    int vk = keys::fromQt(e->key());
    bool shift = false;
    if (!vk && !e->text().isEmpty()) vk = keys::fromChar(e->text().at(0), &shift);
    if (vk && m_down.remove(vk)) { rawKey(vk, false); if (vk != keys::Shift && vk != keys::Ctrl && vk != keys::Alt) usedSticky(); }
}

void VideoItem::setTyping(bool on) {
    if (on == m_typing) return;
    m_typing = on;
    setFlag(ItemAcceptsInputMethod, on);
    if (on) {
        forceActiveFocus();
        QGuiApplication::inputMethod()->update(Qt::ImQueryAll);
        QGuiApplication::inputMethod()->show();
    } else {
        QGuiApplication::inputMethod()->hide();
    }
    // Qt 6.11 with text-input-v3 never tells the compositor that the field is done, so squeekboard
    // would stay. Where it runs it is told directly; elsewhere nobody listens.
    QDBusMessage m = QDBusMessage::createMethodCall("sm.puri.OSK0", "/sm/puri/OSK0", "sm.puri.OSK0", "SetVisible");
    m.setAutoStartService(false);
    m << on;
    QDBusConnection::sessionBus().send(m);
    emit typingChanged();
}

void VideoItem::inputMethodEvent(QInputMethodEvent *e) {
    for (int i = 0; i < e->replacementLength(); ++i) tapKey(Qt::Key_Backspace);
    typeText(e->commitString());
    e->accept();
}

QVariant VideoItem::inputMethodQuery(Qt::InputMethodQuery q) const {
    switch (q) {
    case Qt::ImEnabled: return m_typing;
    case Qt::ImHints: return int(Qt::ImhNoPredictiveText | Qt::ImhNoAutoUppercase);
    case Qt::ImCursorRectangle: return QRectF(m_pointer, QSizeF(1, 20));
    case Qt::ImSurroundingText: return QString();
    case Qt::ImCursorPosition: case Qt::ImAnchorPosition: return 0;
    default: return QQuickItem::inputMethodQuery(q);
    }
}

void VideoItem::focusOutEvent(QFocusEvent *e) { releaseAll(); QQuickItem::focusOutEvent(e); }
