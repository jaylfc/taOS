// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QMargins>
#include <QObject>
#include <QQmlEngine>
#include <QSet>
#include <QString>

class QQuickView;
class QScreen;
class DockPresenceClient;
class GlassRegion;
class MenuHost;
class PhoneShade;
class Theme;

// BarManager: one layer-shell bar per output, created and destroyed as
// outputs appear and disappear.
class BarManager : public QObject {
    Q_OBJECT
public:
    QQmlEngine *engine() { return &m_engine; }  // for other windows of this process (singletons belong to one engine)
    // "left,top,right", each a whole number from 0 to 400. Anything else: false, *area stays as it was.
    // With refScale a fourth value is allowed: the scale of the screen the three were measured at, 0.5 to 8 (default 2).
    static bool parseSafeArea(const QString &text, QMargins *area, qreal *refScale = nullptr);
    // The same physical room on the glass at a different logical scale.
    static QMargins scaleSafeArea(const QMargins &area, qreal refScale, qreal screenScale);

    struct Options {
        int height = 40;          // used when heightPinned (--height), else the theme's layout.barHeight
        bool heightPinned = false;
        QMargins safeArea;        // room for a camera hole and round corners; bottom unused
        qreal safeAreaRefScale = 2.0; // logical scale the safeArea values were measured at
        Theme *theme = nullptr;   // layout and skin: which surfaces exist, where, how tall
        QString trayUrl;
        QString onlyOutput;  // empty: every output
        QString qmlUrl;
        QString phoneQmlUrl;      // the phone's bar with the pull-down panel; empty: qmlUrl there too
        QString networkMenuUrl, audioMenuUrl, displayMenuUrl, systemMenuUrl, osdUrl, appMenuUrl;
        QString pilldBusName;   // empty: session bus; private bus connection name in tests
        MenuHost *host = nullptr;
        DockPresenceClient *dockPresence = nullptr;
    };
    BarManager(const Options &o, QObject *parent = nullptr);
    ~BarManager() override;
    void start();
    int barCount() const { return m_views.size(); }
    int trayCount() const { return m_trays.size(); }
    int barHeight() const;
    QString describeOutputs() const;
    bool menuOpen() const { return m_menu != nullptr; }
    QString openKind() const { return m_menu ? m_menuKind : QString(); }
    // A bar that draws app menus is up: a top bar of the panel kind.
    bool showsAppMenus() const;
    bool osdVisible() const;
    PhoneShade *shadeOf(QQuickView *v) const;   // nullptr on the desktop
    QList<QQuickView *> bars() const { return m_views.values(); }

public slots:
    void openMenu(const QString &kind, const QString &output, qreal anchorRight);
    // The on-screen level flash for the volume keys (kind: "volume" or "mic"; percent -1: no device).
    void showOsd(const QString &kind, int percent, bool muted);
    void closeMenu();
    // The desktop is locked, or nobody knows: the pull-down panels close and stay closed.
    void setLocked(bool locked);

signals:
    void surfacesChanged();

private:
    void rebuild();      // the layout changed: create, move or destroy the bar and tray surfaces
    void addScreen(QScreen *s);
    void addTray(QScreen *s);
    void removeScreen(QScreen *s);
    void resyncScreen(QScreen *s);
    void handleSurfaceLost(QScreen *s);
    void applySafeArea(QQuickView *v);   // the room of Options::safeArea, converted to the real scale of this window
    bool eventFilter(QObject *watched, QEvent *event) override;
    // tallHeight: how high the window really is while the pull-down panel is out; what it reserves stays `height`.
    void configureSurface(QQuickView *v, QScreen *s, int height, bool atBottom, bool reserve, const char *scope, int tallHeight = 0);
    void configureBar(QQuickView *v, QScreen *s);
    void updateSurfaceBlur(QQuickView *v, const QString &surfaceKind, int radius = 0);
    void syncAllBlurs();
    Options m_o;
    QQmlEngine m_engine;  // shared: singleton instances belong to one engine
    QHash<QScreen *, QQuickView *> m_views;
    QHash<QScreen *, QQuickView *> m_trays;   // taskbar layouts without a top bar: the tray, a surface of its own at the taskbar's end
    QHash<QQuickView *, GlassRegion *> m_blurs;
    QSet<QScreen *> m_warnedOutputs;
    QQuickView *m_menu = nullptr;
    GlassRegion *m_menuBlur = nullptr;
    QString m_menuKind;
    QQuickView *m_osd = nullptr;
    GlassRegion *m_osdBlur = nullptr;
    QScreen *m_menuScreen = nullptr;
    bool m_locked = true;
};
