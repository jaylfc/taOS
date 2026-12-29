// SPDX-License-Identifier: AGPL-3.0-or-later
// The preview panel's own layer-shell surface: it exists only while the panel is open, stands beside the dock over the
// hovered icon and reaches down to the dock's edge, so that the pointer's way there never leaves it.
#pragma once
#include <QObject>
#include <QPointer>
#include <QQuickView>

class DockController;
class GlassRegion;
class QQmlEngine;
class Theme;
class WindowPreviews;

class PreviewSurface : public QObject {
    Q_OBJECT
public:
    PreviewSurface(WindowPreviews *previews, DockController *dock, QQmlEngine *engine, Theme *theme, QObject *parent = nullptr);
    ~PreviewSurface() override;
    QQuickView *view() const { return m_view; }
    QRect geometry() const { return m_geometry; }   // on the screen it is on

private:
    void sync();
    void place();
    void destroy();
    WindowPreviews *m_previews;
    DockController *m_dock;
    QQmlEngine *m_engine;
    Theme *m_theme;
    QQuickView *m_view = nullptr;
    GlassRegion *m_blur = nullptr;
    QRect m_geometry;
};
