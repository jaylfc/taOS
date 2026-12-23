// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QObject>
#include <QPointer>

class DesktopController;
class DesktopModel;
class QQmlEngine;
class QQuickView;
class QScreen;

// One desktop surface per output and the short-lived overlay for menus and the properties card.
//
// The desktop surface is a layer-shell surface on the BOTTOM layer with its own scope ("taos-desktop-icons"),
// anchored to every edge with exclusive zone 0 (the compositor keeps it clear of the bar and the dock). Bottom, not
// background: on KWin a background surface shares the desktop layer with the wallpaper, and a wallpaper that
// restarts (a theme or wallpaper change) is stacked above the icons and hides them. Measured on KWin 6.3: on the
// bottom layer the surface stays above a restarted wallpaper, below every window, out of the window switcher and the
// Overview's window list. Keyboard: on demand (a click on the desktop gives it the keys, a click on a window takes
// them back).
class DesktopManager : public QObject {
    Q_OBJECT
public:
    DesktopManager(DesktopController *c, QQmlEngine *engine, QObject *parent = nullptr);
    ~DesktopManager() override;
    void start();
    QString layerName() const { return QStringLiteral("bottom"); }

private slots:
    void overlayDone();

private:
    void addScreen(QScreen *s);
    void removeScreen(QScreen *s);
    void applyEnabled();
    void openMenu(const QString &output, qreal x, qreal y, const QStringList &keys);
    void openProperties(const QString &output, const QString &key);
    void openOverlay(QScreen *s, const QString &qml, const QVariantMap &props);
    void closeOverlay();
    QScreen *screenNamed(const QString &output) const;

    DesktopController *m_c;
    QQmlEngine *m_engine;
    QHash<QScreen *, QQuickView *> m_views;
    QHash<QScreen *, DesktopModel *> m_models;
    QPointer<QQuickView> m_overlay;
};
