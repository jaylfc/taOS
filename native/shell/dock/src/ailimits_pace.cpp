// SPDX-License-Identifier: AGPL-3.0-or-later
#include "ailimits_pace.h"

#include <algorithm>
#include <cmath>

using namespace Qt::StringLiterals;

namespace AiLimits {

qint64 lengthOf(const Window &w) { return w.week ? 7 * 86400 : 5 * 3600; }

bool old(const Plan &p, qint64 now) { return p.seenAt <= 0 || now - p.seenAt > kOldAfterS; }

Pace pace(const Plan &p, const Window &w, qint64 now) {
    Pace out;
    const qint64 length = lengthOf(w);
    out.even = int(std::clamp<qint64>((w.resetsAt - now) * 100 / length, 0, 100));
    if (w.week != p.tightIsWeek || old(p, now)) return out;
    const qint64 elapsed = p.seenAt - (w.resetsAt - length);
    const int used = 100 - w.left;
    if (elapsed < length / 10 || elapsed > length || used < kMinUsed || w.left <= 0) return out;
    const qint64 runsOut = p.seenAt + std::llround(double(w.left) * double(elapsed) / used);
    if (runsOut >= w.resetsAt) out.known = true;                        // it lasts
    else if (runsOut > now) { out.known = true; out.runsOutAt = runsOut; }
    return out;
}

QString level(int left, bool runsOut) {
    if (100 - left > kBadUsed) return u"bad"_s;
    return runsOut || 100 - left > kWarnUsed ? u"warn"_s : u"ok"_s;
}

}  // namespace AiLimits
