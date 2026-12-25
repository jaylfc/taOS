// SPDX-License-Identifier: AGPL-3.0-or-later
#include "loadguard.h"

namespace Scene {

LoadGuard::Level LoadGuard::look(double now, bool over) {
    if (over) {
        m_underSince = -1;
        if (m_overSince < 0) m_overSince = now;
        if (now - m_overSince >= DownSeconds && m_level < SlowFrames) {
            m_level = Level(m_level + 1);
            m_overSince = now;   // the new step gets its own 5 seconds
        }
    } else {
        m_overSince = -1;
        if (m_underSince < 0) m_underSince = now;
        if (now - m_underSince >= UpSeconds && m_level > Full) {
            m_level = Level(m_level - 1);
            m_underSince = now;
        }
    }
    return m_level;
}

}
