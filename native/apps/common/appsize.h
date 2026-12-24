// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QPointer>
#include <QQuickItem>
#include <QQuickWindow>

namespace Taos::Apps {

class AppSize : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QObject *target READ target WRITE setTarget NOTIFY targetChanged)
    Q_PROPERTY(SizeClass sizeClass READ sizeClass NOTIFY sizeClassChanged)
    Q_PROPERTY(bool compact READ compact NOTIFY sizeClassChanged)
public:
    enum SizeClass { Compact = 0, Regular = 1, Expanded = 2 };
    Q_ENUM(SizeClass)

    explicit AppSize(QObject *parent = nullptr);

    QObject *target() const { return m_target; }
    void setTarget(QObject *obj);

    SizeClass sizeClass() const { return m_sizeClass; }
    bool compact() const { return m_sizeClass == Compact; }

Q_SIGNALS:
    void targetChanged();
    void sizeClassChanged();

private:
    void update();
    qreal targetWidth() const;
    QQuickWindow *windowFor(QObject *obj) const;

    QPointer<QObject> m_target;
    QPointer<QQuickItem> m_item;
    QPointer<QQuickWindow> m_window;
    SizeClass m_sizeClass = Compact;
};

void registerAppSizeQmlType();

} // namespace Taos::Apps
