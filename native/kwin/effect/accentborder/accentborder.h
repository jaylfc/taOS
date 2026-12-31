// SPDX-License-Identifier: AGPL-3.0-or-later
// A line in the accent colour around windows that draw their own title bar. Windows with the taOS frame get the
// same line from the frame itself (decoration/taos/contents/ui/main.qml).
#pragma once

#include <effect/effect.h>
#include <opengl/glshader.h>

#include <QVector4D>

#include <memory>

class AccentSource;

namespace KWin {

class AccentBorderEffect : public Effect
{
    Q_OBJECT

public:
    AccentBorderEffect();
    ~AccentBorderEffect() override;

    static bool supported();

    void prePaintWindow(EffectWindow *w, WindowPrePaintData &data, std::chrono::milliseconds presentTime) override;
    void paintWindow(const RenderTarget &renderTarget, const RenderViewport &viewport, EffectWindow *w, int mask,
                     QRegion region, WindowPaintData &data) override;
    bool isActive() const override;
    bool blocksDirectScanout() const override { return false; } // a full-screen window has no line

private:
    static bool bordered(const EffectWindow *w);
    static QVector4D corners(const EffectWindow *w);
    static void repaint(const QRectF &frame);
    void watch(EffectWindow *w);
    void repaintAll();
    bool loadShader();

    std::shared_ptr<AccentSource> m_accent;
    std::unique_ptr<GLShader> m_shader;
    bool m_shaderTried = false;
    int m_box = -1;
    int m_corners = -1;
    int m_line = -1;
    int m_colour = -1;
};

} // namespace KWin
