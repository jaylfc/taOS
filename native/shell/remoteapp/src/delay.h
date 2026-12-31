// SPDX-License-Identifier: GPL-3.0-or-later
// From a pointer movement here to the first decoded picture that shows its effect.
#pragma once
#include "stream.h"
#include <QElapsedTimer>
#include <QStringList>
#include <algorithm>
#include <cmath>
#include <vector>

class Delay {
public:
    explicit Delay(const QString &at) {
        const QStringList l = at.split(',');
        m_x = l.value(0).toInt();
        m_y = l.value(1).toInt();
        m_t.start();
    }
    // Any thread of the decoder. The brightness of a small field around the point.
    void look(const AVFrame &f) {
        if (m_x < 40 || m_y < 12 || m_x + 40 >= f.width || m_y + 12 >= f.height) return;
        long sum = 0;
        for (int y = m_y - 12; y < m_y + 12; ++y)
            for (int x = m_x - 40; x < m_x + 40; ++x) sum += f.data[0][y * f.linesize[0] + x];
        const double now = double(sum) / (24 * 80);
        QMutexLocker l(&m_lock);
        if (m_sent >= 0 && std::abs(now - m_before) > 2) {
            m_ms.push_back(double(m_t.nsecsElapsed() - m_sent) / 1e6);
            m_sent = -1;
        }
        m_now = now;
    }
    bool step(Stream &s, QSize size) {
        double to;
        {
            QMutexLocker l(&m_lock);
            if (++m_n > 21) {
                std::sort(m_ms.begin(), m_ms.end());
                if (m_ms.empty()) std::fprintf(stderr, "delay: nothing changed at that point\n");
                else std::fprintf(stderr, "delay from pointer to picture, %zu times: least %.0f, middle %.0f, most %.0f ms\n", m_ms.size(), m_ms.front(), m_ms[m_ms.size() / 2], m_ms.back());
                return true;
            }
            m_before = m_now;
            to = m_n % 2 ? m_y : 4;
            m_sent = m_t.nsecsElapsed();
        }
        s.mousePosition(m_x, to, size.width(), size.height());
        return false;
    }

private:
    QMutex m_lock;
    QElapsedTimer m_t;
    int m_x = 0, m_y = 0, m_n = 0;
    double m_now = 0, m_before = 0;
    qint64 m_sent = -1;
    std::vector<double> m_ms;
};
