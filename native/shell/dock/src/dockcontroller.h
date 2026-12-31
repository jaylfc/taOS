// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QSize>
#include <QTimer>
#include <QVariantList>
#include <QtMath>
#include <functional>

#include "desktopentry.h"
#include "dockconfig.h"
#include "iconwatch.h"
#include "desktopmode.h"
#include "dockmodel.h"
#include "layout.h"
#include "taskbarmodel.h"
#include "windowengine.h"

class DockMetrics;
class PillClient;
class QQuickItem;

// The dock's brain and its QML face: owns the setting, the application index, the window engine and
// the model, turns clicks into engine calls, and computes the layout the surface follows.
class DockController : public QObject {
    Q_OBJECT
    Q_PROPERTY(DockModel *model READ model CONSTANT)
    Q_PROPERTY(TaskbarModel *taskbar READ taskbar CONSTANT)
    Q_PROPERTY(QString position READ position NOTIFY layoutChanged)
    Q_PROPERTY(bool vertical READ vertical NOTIFY layoutChanged)
    Q_PROPERTY(bool attached READ attached NOTIFY layoutChanged)
    Q_PROPERTY(bool autohide READ autohide NOTIFY layoutChanged)
    Q_PROPERTY(bool magnify READ magnify NOTIFY layoutChanged)
    Q_PROPERTY(int iconSize READ iconSize NOTIFY layoutChanged)
    // The chosen size and magnification (iconSize is smaller when the dock had to shrink to fit).
    Q_PROPERTY(int sizePx READ sizePx NOTIFY layoutChanged)
    Q_PROPERTY(int magnifyLevel READ magnifyLevel NOTIFY layoutChanged)
    // How much larger than the 28 px drawing everything in the dock is drawn, and the smallest font size (before that
    // scale) which still shows at 10 px.
    Q_PROPERTY(qreal unit READ unit NOTIFY layoutChanged)
    Q_PROPERTY(int minText READ minText NOTIFY layoutChanged)
    Q_PROPERTY(int cell READ cell NOTIFY layoutChanged)
    Q_PROPERTY(int separatorWidth READ separatorWidth NOTIFY layoutChanged)
    Q_PROPERTY(int padding READ padding NOTIFY layoutChanged)
    Q_PROPERTY(int radius READ radius NOTIFY layoutChanged)
    Q_PROPERTY(QRect stripRect READ stripRect NOTIFY layoutChanged)
    Q_PROPERTY(int slideDistance READ slideDistance NOTIFY layoutChanged)
    Q_PROPERTY(bool revealed READ revealed NOTIFY revealedChanged)
    Q_PROPERTY(bool shrunk READ shrunk NOTIFY shrunkChanged)
    Q_PROPERTY(bool keyboardActive READ keyboardActive NOTIFY keyboardActiveChanged)
    Q_PROPERTY(QVariantList menuRows READ menuRows NOTIFY menuRowsChanged)
    // The zones (see dockzones.h): the look being drawn and, in strip coordinates, each zone's rectangle, each row's
    // (offset, length) along the strip and the dividers' centres. The view draws from these; it computes no geometry.
    Q_PROPERTY(QString zoneStyle READ zoneStyle NOTIFY layoutChanged)
    Q_PROPERTY(QVariantList zoneRects READ zoneRects NOTIFY layoutChanged)
    Q_PROPERTY(QVariantList itemSlots READ itemSlots NOTIFY layoutChanged)
    Q_PROPERTY(QVariantList dividers READ dividers NOTIFY layoutChanged)
    Q_PROPERTY(bool pillExpanded READ pillExpanded NOTIFY layoutChanged)
    Q_PROPERTY(int pillExtraCross READ pillExtraCross NOTIFY layoutChanged)
    Q_PROPERTY(bool agentsCompact READ agentsCompact NOTIFY layoutChanged)
    Q_PROPERTY(QStringList visibleMetrics READ visibleMetrics NOTIFY layoutChanged)
    Q_PROPERTY(int iconRevision READ iconRevision NOTIFY iconsChanged)
    // Customise the dock (dockcontroller_edit.cpp): the sections on screen with their places in the strip, the ones
    // that can be added, the one the keyboard is on and the one being dragged.
    Q_PROPERTY(bool editing READ editing NOTIFY editingChanged)
    Q_PROPERTY(QVariantList editSections READ editSections NOTIFY layoutChanged)
    Q_PROPERTY(QVariantList editAvailable READ editAvailable NOTIFY editAvailableChanged)
    Q_PROPERTY(QString editFocus READ editFocus WRITE setEditFocus NOTIFY editFocusChanged)
    Q_PROPERTY(QString editDragId READ editDragId NOTIFY editDragChanged)
    Q_PROPERTY(bool canUndoReset READ canUndoReset NOTIFY editUndoChanged)
public:
    struct Options {
        QString configPath;
        QString engine = QStringLiteral("auto");      // auto (taos-window when installed) | cli | sway (built-in fallback)
        QStringList appDirs;                          // empty: the XDG directories
        bool watch = true;
        QString swaySocket;
        QString cliProgram = QStringLiteral("taos-window");   // the real window engine's command
        QString modePath;                             // desktop.json (default: DesktopModeFile::path())
    };
    explicit DockController(const Options &o, QObject *parent = nullptr);
    void start();

    DockModel *model() { return &m_model; }
    TaskbarModel *taskbar() { return &m_taskbar; }
    DockSettings *settings() { return &m_settings; }
    DesktopIndex *index() { return &m_index; }
    WindowEngine *engine() { return m_engine; }
    QString position() const { return m_settings.position(); }
    bool vertical() const { return m_layout.vertical; }
    bool attached() const { return m_settings.attached(); }
    // dock.json autohide, or a tiling workspace with hideInTiling: no reserved space, slides away.
    bool autohide() const { return effectiveAutohide(); }
    bool effectiveAutohide() const;
    QString currentWorkspace() const;
    bool tilingNow() const;
    DesktopModeWatcher *modes() { return &m_modes; }
    int iconSize() const { return m_layout.iconSize; }
    int cell() const { return m_layout.cell; }
    int separatorWidth() const { return m_layout.separatorWidth; }
    int padding() const { return m_layout.padding; }
    int radius() const { return m_layout.radius; }
    QRect stripRect() const { return m_layout.strip; }
    int slideDistance() const { return m_layout.slideDistance(); }
    bool magnify() const { return !m_editing && m_settings.magnify(); }   // icons hold still while customising
    int sizePx() const { return m_settings.sizePx(); }
    int magnifyLevel() const { return m_settings.magnifyLevel(); }
    qreal unit() const { return m_cells ? 1.0 : m_layout.iconSize / 28.0; }   // cells have their own fixed size
    int minText() const { return qCeil(10.0 / unit()); }
    // A slider or the drag between two sections: preview while it moves, commit once on release.
    Q_INVOKABLE void previewSetting(const QString &key, int value) { m_settings.preview(key, value); }
    Q_INVOKABLE void commitSetting(const QString &key, int value) { m_settings.set(key, QString::number(value)); }
    Q_INVOKABLE void endPreview() { m_settings.endPreview(); }
    bool revealed() const { return m_revealed; }
    // Auto-hidden for a moment already: the surface is only the thin edge line, so it blurs and covers nothing.
    bool shrunk() const { return m_shrunk; }
    bool keyboardActive() const { return m_kbd; }
    QVariantList menuRows() const { return m_menuRows; }
    QString zoneStyle() const { return m_zoneStyle; }
    QVariantList zoneRects() const;
    QVariantList itemSlots() const;
    QVariantList dividers() const;
    // The theme's say: its zone look (layout.dockZones) and whether it draws the dock as cells (which forces gaps).
    void setThemeStyle(const QString &dockZones, bool cells);

    const Layout &layout() const { return m_layout; }
    static constexpr int kEditBand = 30;
    bool editing() const { return m_editing; }
    QVariantList editSections() const;
    QVariantList editAvailable() const { return m_available; }
    Q_INVOKABLE QPointF stripOrigin(qreal outputWidth, qreal outputHeight) const {   // on a screen of that size
        return m_layout.surfacePos(QSize(int(outputWidth), int(outputHeight))) + m_layout.strip.topLeft();
    }
    QString editFocus() const { return m_editFocus; }
    void setEditFocus(const QString &id);
    QString editDragId() const { return m_editDrag; }
    bool canUndoReset() const { return m_undoable; }
    // Every edit is written at once, except a drag, which only shows until editDrop.
    Q_INVOKABLE void beginEdit();
    Q_INVOKABLE void endEdit();
    Q_INVOKABLE bool editAdd(const QString &id);
    Q_INVOKABLE bool editRemove(const QString &id);
    Q_INVOKABLE bool editStep(const QString &id, int by);      // one place along (keyboard)
    Q_INVOKABLE bool editDrag(const QString &id, int position);   // preview; an id that is away is added there
    Q_INVOKABLE bool editDragAt(const QString &id, qreal main);   // preview, by the dragged section's centre along the strip
    Q_INVOKABLE bool editDrop();
    Q_INVOKABLE void editCancel();
    Q_INVOKABLE void editReset();
    Q_INVOKABLE void editUndo();
    Q_INVOKABLE void announce(QQuickItem *item, const QString &text);
    void setOutputSize(const QSize &logical);
    QSize outputSize() const { return m_output; }
    // The pinned list for a person without a saved one: only entries that exist.
    static QStringList defaultPinned(const DesktopIndex &idx);

    // Taskbar (layout.dock "taskbar"): the start button opens the launcher; a window button focuses its window, or
    // minimises it when it is the active one, or restores it when minimised.
    Q_INVOKABLE void taskbarStart();
    static constexpr int AppsRow = -2;   // the index the QML gives the leading apps cell
    Q_INVOKABLE void taskbarActivate(int windowId);
    // The share-out of the width among the buttons: {buttonWidth, first, visible, hidden} (TaskbarLayout::compute).
    Q_INVOKABLE QVariantMap taskbarLayout(int available, int minW, int maxW, int gap, int moreW) const;
    Q_INVOKABLE void taskbarMenu(int windowId, qreal x, qreal y);      // right click: restore / minimise / close
    Q_INVOKABLE void taskbarOverflowMenu(int first, int visible, qreal x, qreal y);   // the windows that did not fit
    Q_INVOKABLE void activate(int row);
    Q_INVOKABLE void middleClick(int row);
    // Builds the right-click menu of `row` (-1: the strip) and tells the surface owner to show it at (x, y) in surface coordinates.
    Q_INVOKABLE void openMenu(int row, qreal x, qreal y);
    // The dock's own menu (empty space, a zone gap, Ctrl+Menu, `taos-dock menu`): zones, zone style, position, size...
    Q_INVOKABLE void openStripMenu(qreal x, qreal y);
    // The agents island: the panel on its own overlay (the surface owner opens it). (x, y) in surface coordinates.
    Q_INVOKABLE void openAgents(qreal x, qreal y, const QString &outputName = QString()) { if (!m_editing) emit agentsRequested(x, y, outputName); }
    void openAgentsApp();   // the Agents app's window, or start it
    Q_INVOKABLE void openLimits(qreal x, qreal y) { if (!m_editing) emit limitsRequested(x, y); }   // the AI limits panel
    void openActivityApp();
    // The file manager: its window (or start it) without a folder, else that folder in it.
    void openFiles(const QString &folder = QString());
    void overlayOpened() { m_menuBuild = nullptr; m_menuOpen = true; updateReveal(); }   // as an open menu: closeMenu() closes it, the dock stays
    // A System or Custom zone item: apps, search, overview, notifications, downloads (the clock has no action).
    void runSystemItem(const QString &id);
    // `taos-dock activate <key>`: what a click on that item does. False when no row has the key.
    bool activateKey(const QString &key);
    Q_INVOKABLE void openWindowList(int row, qreal x, qreal y);
    Q_INVOKABLE void invokeMenu(int index);
    // A row of a submenu: `path` is the index in the menu, then the index in its children, and so on.
    Q_INVOKABLE void invokePath(const QVariantList &path);
    Q_INVOKABLE void closeMenu();
    Q_INVOKABLE void openDecisionsApp();   // the resting pill, when something waits
    Q_INVOKABLE void openNotificationsApp();   // the resting pill, when nothing does
    Q_INVOKABLE void openSettings();        // Customise the dock
    Q_INVOKABLE void setPointerInside(bool inside);
    QString hoveredZone() const { return m_hoveredZone; }
    Q_INVOKABLE void setHoveredZone(const QString &zone) {
        if (m_hoveredZone == zone) return;
        m_hoveredZone = zone;
        emit hoveredZoneChanged();
    }
    // The window previews stand open (windowpreviews.h): an auto-hiding dock stays while they do.
    void setHeld(bool held) {
        if (held == m_held) return;
        m_held = held;
        if (held) { m_hideTimer.stop(); updateReveal(); } else m_hideTimer.start();
    }
    Q_INVOKABLE void reveal();
    Q_INVOKABLE void hideNow();
    // x, y: item centre in surface coordinates; detail: an optional second, secondary line (the app's location)
    Q_INVOKABLE void showTip(const QString &text, qreal x, qreal y, const QString &detail = QString());
    Q_INVOKABLE void hideTip();
    Q_INVOKABLE void grabKeyboard();      // Super+D: show the dock and take the keyboard until Escape
    Q_INVOKABLE void releaseKeyboard();
    // reveal | hide | toggle | focus | menu | activate <key> (what taos-dock <word> sends)
    void handleCommand(const QString &word);
    Q_INVOKABLE void movePinned(int from, int to);
    Q_INVOKABLE void setSetting(const QString &key, const QString &value) { m_settings.set(key, value); }
    Q_INVOKABLE void openQuickSettings(qreal x, qreal y, const QString &outputName = QString()) { emit quickSettingsRequested(x, y, outputName); }
    Q_INVOKABLE void runCommand(const QString &program, const QStringList &args = {}) { if (m_spawn) m_spawn(program, args); }
    // Status island live indicators: widens the horizontal status slot when Bluetooth or Battery are shown.
    void setStatusIndicators(bool bluetoothOn, bool batteryPresent);
    // Pill island live state: widens and/or expands the pill island (height >= 60 px for agent questions).
    void setPillGeometry(int widthPx, bool expanded, int expandedHeightPx = 64);
    void attachPill(PillClient *pill);
    void attachMetrics(DockMetrics *metrics);
    bool pillExpanded() const { return m_pillExpanded; }
    int pillExtraCross() const { return m_layout.pillExtraCross; }
    bool agentsCompact() const { return m_agentsCompact; }
    QStringList visibleMetrics() const { return m_model.visibleMetrics(); }

    // Performs an action (also used by the tests).
    void perform(const DockAction &a);
    bool launch(const QString &desktopId, bool newWindow);
    void setLauncherForTests(std::function<void(const QString &, const QStringList &)> f) { m_spawn = std::move(f); }
    void refreshModel();

    int iconRevision() const { return taos::IconWatch::revision(); }

signals:
    void iconsChanged();
    void editingChanged();
    void editFocusChanged();
    void editDragChanged();
    void editUndoChanged();
    void editAvailableChanged();
    void editSaid(const QString &text);   // what a screen reader is told
    void layoutChanged();
    void hoveredZoneChanged();
    void revealedChanged();
    void keyboardActiveChanged();
    void shrunkChanged();
    void tipRequested(const QString &text, qreal x, qreal y, const QString &detail);
    void tipHidden();
    void menuRowsChanged();
    void menuRequested(qreal x, qreal y, int row);   // the surface owner opens the menu overlay
    void quickSettingsRequested(qreal x, qreal y, const QString &outputName);
    void agentsRequested(qreal x, qreal y, const QString &outputName);
    void limitsRequested(qreal x, qreal y);
    void menuClosed();
    void settingsRequested();

private:
    void relayout();
    void rescanApps();       // an application folder changed: new or removed launcher entries show up live
    void watchAppDirs();
    void updateReveal();
    void windowAction(const QString &id);
    void invokeRow(const DockMenuRow &r, int menuRow);
    bool invokeZoneRow(const DockMenuRow &r, int menuRow);   // the zone and dock-option rows (dockcontroller_zones.cpp)
    void zoneInput(LayoutInput *in);
    void fillZones(LayoutInput *in, const QVector<DockItem> &items, bool agentsCompact) const;   // dockfold.cpp
    void applyPlan();                    // the zones and the order of sections, from the setting to the model
    void syncAvailable();                // tells the list of sections to add only when it really changed
    QVariantList m_available;
    bool commitEdit(const DockConfig &c, const QString &said);
    bool m_editing = false, m_undoable = false;
    QString m_editFocus, m_editDrag;
    DockConfig m_editBase;               // the setting when the drag began
    void syncMetricsFold();
    QPointF anchorOf(const QString &key) const;
    void showMenu(std::function<QVector<DockMenuRow>()> build, qreal x, qreal y, int row);
    static QVariantList toVariant(const QVector<DockMenuRow> &rows);
    Options m_o;
    DockSettings m_settings;
    DesktopModeWatcher m_modes;
    DesktopIndex m_index;
    QFileSystemWatcher m_appWatch;
    QTimer m_appDebounce;
    DockModel m_model;
    TaskbarModel m_taskbar;
    WindowEngine *m_engine = nullptr;
    Layout m_layout;
    QSize m_output = QSize(1920, 1080);
    QTimer m_hideTimer, m_shrinkTimer;
    bool m_shrunk = false;
    bool m_kbd = false;
    bool m_inside = false, m_menuOpen = false, m_revealed = true, m_held = false;
    QString m_hoveredZone;
    bool m_statusBtOn = false, m_statusBatteryPresent = false;
    int m_pillWidthPx = 166;
    bool m_pillExpanded = false;
    std::function<void()> m_openPillCard;   // the pill's menu: music and timer
    int m_pillHeightPx = 64;  // while expanded
    DockMetrics *m_metrics = nullptr;
    bool m_agentsCompact = false;
    bool m_inMetricFold = false;
    QVariantList m_menuRows;
    QVector<DockMenuRow> m_menu;
    std::function<QVector<DockMenuRow>()> m_menuBuild;     // rebuilds the open menu when the spaces arrive
    int m_menuRow = -1;
    std::function<void(const QString &, const QStringList &)> m_spawn;
    QString m_themeZones = QStringLiteral("pills");
    bool m_cells = false;
    QString m_zoneStyle = QStringLiteral("pills");
};
