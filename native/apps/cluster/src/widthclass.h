// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QString>

// The window's width class: compact / expanded / wide / xwide. Computed here, in
// one place, so no QML file compares widths itself; pages bind to widthClass.
class WidthClass : public QObject
{
    Q_OBJECT
    Q_ENUM(Class)
    Q_PROPERTY(int width READ width WRITE setWidth NOTIFY widthChanged)
    Q_PROPERTY(QString widthClass READ widthClass NOTIFY widthClassChanged)
    Q_PROPERTY(bool compact READ compact NOTIFY widthClassChanged)
    Q_PROPERTY(bool expanded READ expanded NOTIFY widthClassChanged)
    Q_PROPERTY(bool wide READ wide NOTIFY widthClassChanged)
    Q_PROPERTY(bool xwide READ xwide NOTIFY widthClassChanged)
public:
    enum Class { Compact, Expanded, Wide, XWide };
    explicit WidthClass(QObject *parent = nullptr);
    int width() const { return m_width; }
    void setWidth(int w);
    QString widthClass() const { return m_widthClass; }
    bool compact() const { return m_compact; }
    bool expanded() const { return m_expanded; }
    bool wide() const { return m_wide; }
    bool xwide() const { return m_xwide; }
Q_SIGNALS:
    void widthChanged();
    void widthClassChanged();
private:
    void recompute(int w);
    int m_width = 0;
    QString m_widthClass;
    bool m_compact = false, m_expanded = false, m_wide = false, m_xwide = false;
};
