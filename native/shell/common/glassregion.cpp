// SPDX-License-Identifier: AGPL-3.0-or-later
#include "glassregion.h"

#include <QEvent>
#include <QGuiApplication>
#include <algorithm>
#include <cmath>
#include <cstring>

#include "contrast.h"

#ifdef TAOS_HAS_WAYLAND_GLASS
#include <qpa/qplatformnativeinterface.h>
#include <wayland-client.h>
#include "blur-client-protocol.h"
#include "contrast-client-protocol.h"
#endif

namespace {

#ifdef TAOS_HAS_WAYLAND_GLASS
struct WaylandGlassGlobals {
    wl_display *display = nullptr;
    wl_registry *registry = nullptr;
    wl_compositor *compositor = nullptr;
    org_kde_kwin_blur_manager *blurManager = nullptr;
    org_kde_kwin_contrast_manager *contrastManager = nullptr;
    bool probed = false;

    static void onGlobal(void *data, wl_registry *reg, uint32_t name, const char *iface, uint32_t version) {
        auto *self = static_cast<WaylandGlassGlobals *>(data);
        if (std::strcmp(iface, wl_compositor_interface.name) == 0 && !self->compositor) {
            self->compositor = static_cast<wl_compositor *>(
                wl_registry_bind(reg, name, &wl_compositor_interface, std::min<uint32_t>(version, 4)));
        } else if (std::strcmp(iface, org_kde_kwin_blur_manager_interface.name) == 0 && !self->blurManager) {
            self->blurManager = static_cast<org_kde_kwin_blur_manager *>(
                wl_registry_bind(reg, name, &org_kde_kwin_blur_manager_interface, 1));
        } else if (std::strcmp(iface, org_kde_kwin_contrast_manager_interface.name) == 0 && !self->contrastManager) {
            self->contrastManager = static_cast<org_kde_kwin_contrast_manager *>(
                wl_registry_bind(reg, name, &org_kde_kwin_contrast_manager_interface, std::min<uint32_t>(version, 2)));
        }
    }

    static void onGlobalRemove(void *, wl_registry *, uint32_t) {}

    void ensureProbed() {
        if (probed) return;
        probed = true;
        if (!qGuiApp || !qGuiApp->platformName().contains(QLatin1String("wayland"), Qt::CaseInsensitive)) return;
        QPlatformNativeInterface *pni = qGuiApp->platformNativeInterface();
        if (!pni) return;
        display = static_cast<wl_display *>(pni->nativeResourceForIntegration("display"));
        if (!display) return;
        compositor = static_cast<wl_compositor *>(pni->nativeResourceForIntegration("compositor"));
        static const wl_registry_listener listener = {onGlobal, onGlobalRemove};
        registry = wl_display_get_registry(display);
        if (!registry) return;
        wl_registry_add_listener(registry, &listener, this);
        wl_display_roundtrip(display);
    }
};

WaylandGlassGlobals &globals() {
    static WaylandGlassGlobals g;
    g.ensureProbed();
    return g;
}

wl_surface *surfaceForWindow(QWindow *window) {
    if (!window || !qGuiApp) return nullptr;
    QPlatformNativeInterface *pni = qGuiApp->platformNativeInterface();
    if (!pni) return nullptr;
    return static_cast<wl_surface *>(pni->nativeResourceForWindow("surface", window));
}
#endif

int cornerInset(int radius, int rowFromEdge) {
    if (radius <= 0 || rowFromEdge >= radius) return 0;
    const double r = double(radius);
    const double dy = r - (double(rowFromEdge) + 0.5);
    const double dx = std::sqrt(std::max(0.0, r * r - dy * dy));
    return std::clamp(int(std::lround(r - dx)), 0, radius);
}

}  // namespace

GlassRegion::GlassRegion(QWindow *window, QObject *parent) : QObject(parent), m_window(window) {
    if (m_window) {
        m_window->installEventFilter(this);
        connect(m_window, &QWindow::visibleChanged, this, [this](bool vis) {
            if (!vis) {
                releaseSurfaceObjects();
            } else {
                apply();
            }
        });
        connect(m_window, &QWindow::screenChanged, this, [this](QScreen *) { apply(); });
    }
}

GlassRegion::~GlassRegion() {
    releaseSurfaceObjects();
}

bool GlassRegion::compositorSupportsBlur() {
#ifdef TAOS_HAS_WAYLAND_GLASS
    const auto &g = globals();
    return g.blurManager != nullptr && g.compositor != nullptr;
#else
    return false;
#endif
}

bool GlassRegion::isPhoneProfile() {
    return qEnvironmentVariable("TAOS_KWIN_PROFILE") == QLatin1String("mobile");
}

bool GlassRegion::reduceTransparency() {
    const QString v = qEnvironmentVariable("TAOS_REDUCE_TRANSPARENCY");
    return v == QLatin1String("1") || v.compare(QLatin1String("true"), Qt::CaseInsensitive) == 0;
}

bool GlassRegion::shouldBlur(const QString &surfaceKind, bool reduceTransparencyFlag, bool phoneProfileFlag) {
    if (reduceTransparencyFlag || phoneProfileFlag) return false;
    if (surfaceKind == QLatin1String("solid") || surfaceKind == QLatin1String("raised")) return false;
    return true;
}

ContrastSpec GlassRegion::contrastForVariant(bool dark) {
    return ContrastSpec{1.0, 1.0, dark ? 1.55 : 1.35};
}

QVector<QRect> GlassRegion::roundedRectStrips(const GlassRect &rect) {
    QVector<QRect> out;
    if (rect.w <= 0 || rect.h <= 0) return out;
    const int maxR = std::min(rect.w, rect.h) / 2;
    const int tl = std::clamp(rect.rTL, 0, maxR);
    const int tr = std::clamp(rect.rTR, 0, maxR);
    const int bl = std::clamp(rect.rBL, 0, maxR);
    const int br = std::clamp(rect.rBR, 0, maxR);
    const int topBand = std::max(tl, tr);
    const int botBand = std::max(bl, br);
    if (topBand <= 0 && botBand <= 0) {
        out.append(QRect(rect.x, rect.y, rect.w, rect.h));
        return out;
    }

    for (int row = 0; row < topBand; ++row) {
        const int left = cornerInset(tl, row);
        const int right = cornerInset(tr, row);
        const int spanW = rect.w - left - right;
        if (spanW > 0) out.append(QRect(rect.x + left, rect.y + row, spanW, 1));
    }

    const int midY = rect.y + topBand;
    const int midH = rect.h - topBand - botBand;
    if (midH > 0) {
        out.append(QRect(rect.x, midY, rect.w, midH));
    }

    for (int row = 0; row < botBand; ++row) {
        const int left = cornerInset(bl, row);
        const int right = cornerInset(br, row);
        const int spanW = rect.w - left - right;
        if (spanW > 0) out.append(QRect(rect.x + left, rect.y + rect.h - 1 - row, spanW, 1));
    }
    return out;
}

double GlassRegion::contrastOverBackdrop(const QColor &text, const QColor &tint, const QColor &backdrop) {
    return Contrast::ratio(text, Contrast::over(tint, backdrop));
}

QColor GlassRegion::ensureReadableTint(const QColor &baseTint, const QColor &text, double minRatio) {
    const QColor white(255, 255, 255);
    const QColor black(0, 0, 0);
    QColor c = baseTint;
    auto ok = [&](const QColor &cand) {
        return contrastOverBackdrop(text, cand, white) >= minRatio
            && contrastOverBackdrop(text, cand, black) >= minRatio;
    };
    if (ok(c)) return c;
    double lo = std::clamp(double(c.alphaF()), 0.0, 1.0);
    double hi = 1.0;
    for (int i = 0; i < 16; ++i) {
        const double mid = 0.5 * (lo + hi);
        QColor cand = c;
        cand.setAlphaF(mid);
        if (ok(cand)) hi = mid;
        else lo = mid;
    }
    c.setAlphaF(hi);
    return c;
}

void GlassRegion::setEnabled(bool on) {
    if (m_enabled == on) return;
    m_enabled = on;
    apply();
}

void GlassRegion::setDark(bool dark) {
    if (m_dark == dark) return;
    m_dark = dark;
    apply();
}

void GlassRegion::setRects(const QVector<GlassRect> &rects) {
    if (m_rects == rects) return;
    m_rects = rects;
    apply();
}

void GlassRegion::clear() {
    m_rects.clear();
    apply();
}

bool GlassRegion::active() const {
    return compositorSupportsBlur() && m_enabled && !m_rects.isEmpty();
}

bool GlassRegion::eventFilter(QObject *watched, QEvent *event) {
    if (watched == m_window) {
        switch (event->type()) {
        case QEvent::Expose:
        case QEvent::Resize:
        case QEvent::Show:
            apply();
            break;
        case QEvent::PlatformSurface:
            // Surface recreated or about to be destroyed: release old protocol handles and re-bind on next expose.
            releaseSurfaceObjects();
            break;
        default:
            break;
        }
    }
    return QObject::eventFilter(watched, event);
}

void GlassRegion::scheduleWindowCommit() {
    if (!m_window) return;
    // Let Qt's render thread commit the wl_surface cleanly (never call wl_surface_commit
    // directly from the GUI thread, which can race between Qt's attach and damage).
    m_window->requestUpdate();
    // QQuickWindow::update() ensures a frame is scheduled even when nothing new needs painting (e.g. clearing blur).
    QMetaObject::invokeMethod(m_window.data(), "update", Qt::DirectConnection);
}

void GlassRegion::releaseSurfaceObjects() {
#ifdef TAOS_HAS_WAYLAND_GLASS
    auto &g = globals();
    auto *surf = static_cast<wl_surface *>(m_boundSurface);
    if (m_blurObj) {
        org_kde_kwin_blur_release(static_cast<org_kde_kwin_blur *>(m_blurObj));
        m_blurObj = nullptr;
    }
    if (m_contrastObj) {
        org_kde_kwin_contrast_release(static_cast<org_kde_kwin_contrast *>(m_contrastObj));
        m_contrastObj = nullptr;
    }
    if (surf && m_window && surfaceForWindow(m_window) == surf) {
        if (g.blurManager) org_kde_kwin_blur_manager_unset(g.blurManager, surf);
        if (g.contrastManager) org_kde_kwin_contrast_manager_unset(g.contrastManager, surf);
        scheduleWindowCommit();
    }
    m_boundSurface = nullptr;
#endif
}

void GlassRegion::apply() {
#ifdef TAOS_HAS_WAYLAND_GLASS
    auto &g = globals();
    if (!g.blurManager || !g.compositor || !m_window) return;
    wl_surface *surf = surfaceForWindow(m_window);
    if (!surf) return;

    if (m_boundSurface && m_boundSurface != surf) {
        if (m_blurObj) {
            org_kde_kwin_blur_release(static_cast<org_kde_kwin_blur *>(m_blurObj));
            m_blurObj = nullptr;
        }
        if (m_contrastObj) {
            org_kde_kwin_contrast_release(static_cast<org_kde_kwin_contrast *>(m_contrastObj));
            m_contrastObj = nullptr;
        }
        m_boundSurface = nullptr;
    }

    if (!m_enabled || m_rects.isEmpty()) {
        releaseSurfaceObjects();
        return;
    }

    wl_region *region = wl_compositor_create_region(g.compositor);
    if (!region) return;
    for (const GlassRect &r : std::as_const(m_rects)) {
        const QVector<QRect> strips = roundedRectStrips(r);
        for (const QRect &s : strips) {
            wl_region_add(region, s.x(), s.y(), s.width(), s.height());
        }
    }

    // KWin looks at the region again only when a NEW object is attached to the surface: a commit on the one it
    // already has changes nothing on the screen (blur.cpp and surface.cpp, blurIsSet). So every change gets a new
    // object, and the old one is released after it is replaced, so there is no moment without blur.
    auto *oldBlur = static_cast<org_kde_kwin_blur *>(m_blurObj);
    auto *blur = org_kde_kwin_blur_manager_create(g.blurManager, surf);
    m_blurObj = blur;
    if (blur) {
        org_kde_kwin_blur_set_region(blur, region);
        org_kde_kwin_blur_commit(blur);
    }
    if (oldBlur) org_kde_kwin_blur_release(oldBlur);

    if (g.contrastManager) {
        auto *oldContrast = static_cast<org_kde_kwin_contrast *>(m_contrastObj);
        auto *ct = org_kde_kwin_contrast_manager_create(g.contrastManager, surf);
        m_contrastObj = ct;
        if (ct) {
            const ContrastSpec cs = contrastForVariant(m_dark);
            org_kde_kwin_contrast_set_region(ct, region);
            org_kde_kwin_contrast_set_contrast(ct, wl_fixed_from_double(cs.contrast));
            org_kde_kwin_contrast_set_intensity(ct, wl_fixed_from_double(cs.intensity));
            org_kde_kwin_contrast_set_saturation(ct, wl_fixed_from_double(cs.saturation));
            org_kde_kwin_contrast_commit(ct);
        }
        if (oldContrast) org_kde_kwin_contrast_release(oldContrast);
    }

    wl_region_destroy(region);
    m_boundSurface = surf;
    scheduleWindowCommit();
#endif
}
