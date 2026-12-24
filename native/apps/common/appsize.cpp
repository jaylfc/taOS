// SPDX-License-Identifier: AGPL-3.0-or-later
#include "appsize.h"

#include <QtQml/qqml.h>

namespace Taos::Apps {

AppSize::AppSize(QObject *parent) : QObject(parent) {}

QQuickWindow *AppSize::windowFor(QObject *obj) const
{
    if (!obj)
        return nullptr;
    if (auto *w = qobject_cast<QQuickWindow *>(obj))
        return w;
    if (auto *it = qobject_cast<QQuickItem *>(obj))
        return it->window();
    return nullptr;
}

void AppSize::setTarget(QObject *obj)
{
    if (m_target == obj)
        return;
    if (m_item)
        m_item->disconnect(this);
    if (m_window)
        m_window->disconnect(this);

    m_target = obj;
    m_item = qobject_cast<QQuickItem *>(obj);
    m_window = windowFor(obj);

    if (m_item) {
        connect(m_item, &QQuickItem::widthChanged, this, &AppSize::update);
        connect(m_item, &QQuickItem::windowChanged, this, [this]() {
            if (m_window)
                m_window->disconnect(this);
            m_window = windowFor(m_item);
            if (m_window)
                connect(m_window, &QQuickWindow::widthChanged, this, &AppSize::update, Qt::UniqueConnection);
            update();
        });
    }
    if (m_window)
        connect(m_window, &QQuickWindow::widthChanged, this, &AppSize::update, Qt::UniqueConnection);

    Q_EMIT targetChanged();
    update();
}

qreal AppSize::targetWidth() const
{
    if (m_window)
        return m_window->width();
    if (m_item)
        return m_item->width();
    return 0;
}

void AppSize::update()
{
    const qreal w = targetWidth();
    SizeClass next = Compact;
    if (w >= 1024)
        next = Expanded;
    else if (w >= 600)
        next = Regular;
    if (next == m_sizeClass)
        return;
    m_sizeClass = next;
    Q_EMIT sizeClassChanged();
}

void registerAppSizeQmlType()
{
    qmlRegisterType<AppSize>("Taos.Apps", 1, 0, "AppSize");
}

Q_COREAPP_STARTUP_FUNCTION(registerAppSizeQmlType)

} // namespace Taos::Apps
