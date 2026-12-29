// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QHash>
#include <QObject>
#include <QQmlEngine>

#include "dockcontroller.h"

class QQuickView;
class QScreen;
class DockMetrics;
class DockPresenceServer;
class GlassRegion;
class DockCard;
class AgentsPanel;
class LimitsPanel;
class PillClient;
class Theme;

// The layer-shell surfaces: one dock strip per output (the primary, or all) and the menu overlay.
class DockManager : public QObject {
    Q_OBJECT
public:
    DockManager(DockController *c, QQmlEngine *engine, Theme *theme, PillClient *pill = nullptr,
                DockMetrics *metrics = nullptr, QObject *parent = nullptr);
    ~DockManager() override;
    void start();
    void setPresenceBus(const QDBusConnection &bus) { m_presenceBus = bus; }
    void setAgentsPanel(AgentsPanel *p) { m_agents = p; }   // before start()
    void setLimitsPanel(LimitsPanel *p) { m_limits = p; }   // before start()
    QQuickView *overlayView() const { return m_menu; }
    void openQuickSettingsPage(const QString &kind, const QString &outputName = QString());
    bool showsPillIsland() const;
private slots:
    void apply();
    void rebuild();      // the layout changed (dock or taskbar, edge, tray): make the surfaces again
    void openMenu(qreal x, qreal y, int row);
    void closeMenu();
    void openSettings();
    void openAgents(qreal x, qreal y, const QString &outputName);
    void openLimits(qreal x, qreal y);
    void showTip(const QString &text, qreal x, qreal y, const QString &detail);
    void hideTip();
private:
    void openOverlay(const QString &qml, const QPointF &anchorInSurface, QScreen *targetScreen = nullptr,
                     const QVariantMap &extraProps = {});
    void addScreen(QScreen *s);
    void removeScreen(QScreen *s);
    void fitScreens(const QScreen *leaving = nullptr);
    void configure(QQuickView *v, QScreen *s);
    void updateBlur(QQuickView *v);
    bool showsStatusIsland() const;
    void syncPresence();
    bool wanted(QScreen *s) const;
    bool taskbar() const;
    bool quickSettingsOpen() const;
    QRect taskbarRect(const QSize &out) const;   // the taskbar surface in output coordinates
    DockController *m_c;
    QQmlEngine *m_engine;
    Theme *m_theme;
    PillClient *m_pill = nullptr;
    DockCard *m_card = nullptr;
    DockMetrics *m_metrics = nullptr;
    AgentsPanel *m_agents = nullptr;
    LimitsPanel *m_limits = nullptr;
    QDBusConnection m_presenceBus = QDBusConnection::sessionBus();
    DockPresenceServer *m_presence = nullptr;
    QHash<QScreen *, QQuickView *> m_views;
    QHash<QQuickView *, GlassRegion *> m_blurs;
    QQuickView *m_menu = nullptr;
    GlassRegion *m_menuBlur = nullptr;
    QQuickView *m_tip = nullptr;
    GlassRegion *m_tipBlur = nullptr;
    QScreen *m_menuScreen = nullptr;
};
