// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

namespace Scene {

// Design section 5: over budget for 5 seconds takes one step down, 5 minutes
// within budget takes one step back up.
class LoadGuard {
public:
    enum Level { Full, LessGlow, HalfSize, SlowFrames };
    static constexpr double DownSeconds = 5, UpSeconds = 300;

    // One look, about once a second. Returns the level to draw at now.
    Level look(double now, bool over);
    Level level() const { return m_level; }
    double glow() const { return m_level >= LessGlow ? 0.45 : 1.0; }
    double scale() const { return m_level >= HalfSize ? 0.5 : 1.0; }
    int fps() const { return m_level >= SlowFrames ? 20 : 30; }

private:
    Level m_level = Full;
    double m_overSince = -1, m_underSince = -1;
};

}
