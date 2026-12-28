// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The layer-shell surfaces of taos-toasts: one per screen the settings ask for (the primary one, or all), in the
// overlay layer, anchored to the chosen corner, exactly as large as the stack (so nothing else is covered or takes
// clicks) and unmapped while there is nothing to show. Keyboard: the surface asks the compositor for it only when it
// needs it -- a reply field is open, or the keyboard way (`taos-toasts focus`) has been asked for -- and gives it
// back when the person leaves; otherwise it asks for None, so it never competes with what is being typed into.
#include <QHash>
#include <QObject>
#include <QSet>

#include <LayerShellQt/Window>

class QQmlEngine;
class QQuickView;
class QScreen;
class DockPresenceClient;
class ToastController;
class ToastSettings;

class ToastManager : public QObject
{
    Q_OBJECT
public:
    ToastManager(ToastController *ctl, ToastSettings *settings, QQmlEngine *engine,
                 DockPresenceClient *dockPresence = nullptr, QObject *parent = nullptr);
    ~ToastManager() override;
    void start();
    // Show the toast stack on `output` (or primary when empty) even while the dock pill is present there,
    // so a card opened from the pill keeps full toast functions (inline reply, full text, all actions).
    void openCard(quint32 notifyId, const QString &output = QString());
    QList<QQuickView *> views() const { return m_views.values(); }
    /// What the surfaces ask of the compositor for keyboard input: OnDemand only while the surface holds the keyboard
    /// (a reply is open, or the keyboard way was asked for), else None. The surface never takes the keyboard on its
    /// own; it asks for it, focuses the newest card, and gives it back when the person leaves.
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
    DockPresenceClient *m_dockPresence = nullptr;
    QHash<QString, QString> m_openCards; // outputKey -> pinned toast key
    QHash<QScreen *, QQuickView *> m_views;
};
