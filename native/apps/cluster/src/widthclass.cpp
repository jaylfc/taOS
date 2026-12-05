// SPDX-License-Identifier: AGPL-3.0-or-later
#include "widthclass.h"

WidthClass::WidthClass(QObject *parent) : QObject(parent) {}

void WidthClass::setWidth(int w)
{
    if (m_width == w)
        return;
    m_width = w;
    recompute(w);
    emit widthChanged();
    emit widthClassChanged();
}

void WidthClass::recompute(int w)
{
    const bool compact = w < 640;
    const bool expanded = w >= 640 && w < 1400;
    const bool wide = w >= 1400 && w < 3000;
    const bool xwide = w >= 3000;
    if (m_compact == compact && m_expanded == expanded && m_wide == wide && m_xwide == xwide)
        return;
    m_compact = compact;
    m_expanded = expanded;
    m_wide = wide;
    m_xwide = xwide;
    if (compact) m_widthClass = QStringLiteral("compact");
    else if (expanded) m_widthClass = QStringLiteral("expanded");
    else if (wide) m_widthClass = QStringLiteral("wide");
    else m_widthClass = QStringLiteral("xwide");
}
