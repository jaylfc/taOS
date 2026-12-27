// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QColor>
#include <QObject>
#include <QPointer>
#include <QRect>
#include <QString>
#include <QVector>
#include <QWindow>

struct GlassRect {
    int x = 0;
    int y = 0;
    int w = 0;
    int h = 0;
    int rTL = 0;
    int rTR = 0;
    int rBL = 0;
    int rBR = 0;

    GlassRect() = default;
    GlassRect(int x_, int y_, int w_, int h_, int radius_)
        : x(x_), y(y_), w(w_), h(h_), rTL(radius_), rTR(radius_), rBL(radius_), rBR(radius_) {}
    GlassRect(int x_, int y_, int w_, int h_, int tl, int tr, int bl, int br)
        : x(x_), y(y_), w(w_), h(h_), rTL(tl), rTR(tr), rBL(bl), rBR(br) {}

    bool operator==(const GlassRect &o) const {
        return x == o.x && y == o.y && w == o.w && h == o.h
            && rTL == o.rTL && rTR == o.rTR && rBL == o.rBL && rBR == o.rBR;
    }
    bool operator!=(const GlassRect &o) const { return !(*this == o); }
};

struct ContrastSpec {
    double contrast = 1.0;
    double intensity = 1.0;
    double saturation = 1.0;
};

// Requests real compositor blur (org_kde_kwin_blur_manager v1) and background
// contrast (org_kde_kwin_contrast_manager v2) behind a QWindow on KWin.
// Both Wayland globals are optional: when absent (sway, offscreen tests, other
// compositors), every method is a safe no-op and compositorSupportsBlur() is false.
class GlassRegion : public QObject {
    Q_OBJECT
public:
    explicit GlassRegion(QWindow *window, QObject *parent = nullptr);
    ~GlassRegion() override;

    static bool compositorSupportsBlur();
    static bool isPhoneProfile();
    static bool reduceTransparency();
    static bool shouldBlur(const QString &surfaceKind, bool reduceTransparencyFlag, bool phoneProfileFlag);
    static ContrastSpec contrastForVariant(bool dark);
    static QVector<QRect> roundedRectStrips(const GlassRect &rect);

    // WCAG contrast ratio of `text` over `tint` composited on top of `backdrop`.
    static double contrastOverBackdrop(const QColor &text, const QColor &tint, const QColor &backdrop);
    // Strengthens `baseTint` alpha (if needed) so `text` reaches at least `minRatio`
    // over both pure white and pure black wallpapers.
    static QColor ensureReadableTint(const QColor &baseTint, const QColor &text, double minRatio = 4.5);

    void setEnabled(bool on);
    void setDark(bool dark);
    void setRects(const QVector<GlassRect> &rects);
    void clear();

    bool enabled() const { return m_enabled; }
    const QVector<GlassRect> &rects() const { return m_rects; }
    bool active() const;

protected:
    bool eventFilter(QObject *watched, QEvent *event) override;

private:
    void apply();
    void releaseSurfaceObjects();
    void scheduleWindowCommit();

    QPointer<QWindow> m_window;
    bool m_enabled = false;
    bool m_dark = true;
    QVector<GlassRect> m_rects;
    void *m_blurObj = nullptr;
    void *m_contrastObj = nullptr;
    void *m_boundSurface = nullptr;
};
