// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The layer-shell surfaces of taos-toasts: one per screen the settings ask for (the primary one, or all), in the
// overlay layer, anchored to the chosen corner, exactly as large as the stack (so nothing else is covered or takes
// clicks) and unmapped while there is nothing to show. Keyboard: OnDemand, so a toast can be reached with the
// keyboard (Tab into the surface); the surface itself never grabs focus -- it only asks for it while a reply is typed.
#include <QHash>
#include <QObject>

#include <LayerShellQt/Window>

class QQmlEngine;
class QQuickView;
class QScreen;
class ToastController;
class ToastSettings;

class ToastManager : public QObject
{
    Q_OBJECT
public:
    ToastManager(ToastController *ctl, ToastSettings *settings, QQmlEngine *engine, QObject *parent = nullptr);
    ~ToastManager() override;
    void start();
    QList<QQuickView *> views() const { return m_views.values(); }
    /// What the surfaces ask of the compositor for keyboard input. OnDemand whenever a surface is mapped (toasts are
    /// showing), so a toast can be reached with the keyboard; None while nothing is mapped, so an empty shell never
    /// asks for anything. The surface never grabs focus -- it only asks for it while a reply is typed.
    LayerShellQt::Window::KeyboardInteractivity keyboardInteractivity() const;

private:
    bool wanted(QScreen *s) const;
    void addScreen(QScreen *s);
    void removeScreen(QScreen *s);
    void syncScreens();
    void configure(QQuickView *v, QScreen *s);
    void fit(QQuickView *v);
    void applyAll();

    ToastController *m_ctl;
    ToastSettings *m_settings;
    QQmlEngine *m_engine;
    QHash<QScreen *, QQuickView *> m_views;
};
