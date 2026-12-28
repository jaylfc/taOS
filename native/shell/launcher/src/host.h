// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QQmlEngine>
#include <QQuickView>

#include "controller.h"

class GlassRegion;
class Theme;
namespace GlassPanels { class Tracker; }

namespace taos::launcher {

// Owns the one layer-shell surface (layer OVERLAY, all four edges, exclusive keyboard) on the focused
// output. The QML scene stays loaded while the window is hidden, so showing costs one surface commit.
class Host : public QObject {
    Q_OBJECT
public:
    Host(QQmlEngine *engine, Controller *c, Theme *theme = nullptr, QObject *parent = nullptr);
    ~Host() override;
    bool load(const QUrl &qml, QString *error);
    QQuickView *view() const { return m_view; }
private:
    void show();
    void hide();
    QQmlEngine *m_engine;
    Controller *m_c;
    Theme *m_theme = nullptr;
    QQuickView *m_view = nullptr;
    GlassRegion *m_blur = nullptr;
    GlassPanels::Tracker *m_tracker = nullptr;
};

}  // namespace taos::launcher
