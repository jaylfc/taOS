// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QObject>
#include <QUrl>

class QQmlEngine;
class QQuickView;
class QScreen;

// One board surface per output on the layer-shell "bottom" layer: above the wallpaper (background layer),
// below every window, filling the area the bar leaves (exclusive zone 0). Made when shown, destroyed when
// hidden (a clear full-screen surface would still catch the clicks meant for the icons layer). Outputs
// that come and go are followed live.
class Surfaces : public QObject {
    Q_OBJECT
public:
    Surfaces(QQmlEngine *engine, const QUrl &qml, QObject *parent = nullptr);
    ~Surfaces() override;
    void setShown(bool on);
    bool shown() const { return m_shown; }
    QStringList outputs() const;
private:
    void add(QScreen *s);
    void remove(QScreen *s);
    QQmlEngine *m_engine;
    QUrl m_qml;
    bool m_shown = false;
    QHash<QScreen *, QQuickView *> m_views;
};
