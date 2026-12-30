// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QStringList>
#include <QTimer>
#include <memory>

#include "agents.h"
#include "config.h"
#include "engine.h"
#include "frecency.h"
#include "menucontroller.h"
#include "pointergate.h"
#include "rowmodel.h"

namespace taos::launcher {

// The launcher's brain between the engine and the QML face: the query, the rows, the selection, the
// secondary actions panel, the confirm step and what happens on Enter.
class Controller : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString query READ query NOTIFY queryChanged)
    Q_PROPERTY(bool open READ isOpen NOTIFY openChanged)
    Q_PROPERTY(QObject *rows READ rows CONSTANT)
    Q_PROPERTY(int count READ count NOTIFY rowsChanged)
    Q_PROPERTY(int currentIndex READ currentIndex NOTIFY currentChanged)
    Q_PROPERTY(bool actionsOpen READ actionsOpen NOTIFY actionsChanged)
    Q_PROPERTY(QStringList actionLabels READ actionLabels NOTIFY actionsChanged)
    Q_PROPERTY(int actionIndex READ actionIndex NOTIFY actionsChanged)
    Q_PROPERTY(QString currentHint READ currentHint NOTIFY currentChanged)
    Q_PROPERTY(QString notice READ notice NOTIFY noticeChanged)
    Q_PROPERTY(bool searching READ searching NOTIFY rowsChanged)
    Q_PROPERTY(bool launching READ launching NOTIFY launchingChanged)
    Q_PROPERTY(QString currentTitle READ currentTitle NOTIFY currentChanged)
    Q_PROPERTY(QString currentIcon READ currentIcon NOTIFY currentChanged)
    Q_PROPERTY(QString currentKind READ currentKind NOTIFY currentChanged)
    Q_PROPERTY(QObject *menu READ menuObject CONSTANT)
    Q_PROPERTY(QObject *pointer READ pointerGate CONSTANT)             // may hover steer? (pointergate.h)
    Q_PROPERTY(QString styleOverride READ styleOverride CONSTANT)   // "" = the theme decides; centered anchored ring text phone force one
    Q_PROPERTY(bool home READ home CONSTANT)                          // the home screen of a phone: always there, under the apps
    Q_PROPERTY(bool mobileProfile READ mobileProfile CONSTANT)        // the mobile profile (phone layout even when turned)
    Q_PROPERTY(bool menuMode READ menuMode CONSTANT)                  // the app menu is wired in (the daemon); tests of search alone leave it off
    Q_PROPERTY(bool menuVisible READ menuVisible NOTIFY queryChanged)   // open, nothing typed: the menu is what shows
    Q_PROPERTY(bool actionsMode READ actionsMode NOTIFY queryChanged)   // the query starts with ">": the system action menu
public:
    Controller(taos::search::SearchEngine *engine, std::shared_ptr<taos::search::Frecency> frec, QObject *parent = nullptr);

    QString query() const { return m_query; }
    bool isOpen() const { return m_open && (!m_home || m_windowVisible); }
    QObject *rows() { return &m_model; }
    int count() const { return m_model.count(); }
    int currentIndex() const { return m_cur; }
    bool actionsOpen() const { return m_actionsOpen; }
    QStringList actionLabels() const;
    int actionIndex() const { return m_actionIdx; }
    QString currentHint() const;
    QString notice() const { return m_notice; }
    bool searching() const { return m_searching; }
    bool launching() const { return m_launching; }
    QString currentTitle() const;
    QString currentIcon() const;
    QString currentKind() const;
    RowModel &model() { return m_model; }
    QObject *pointerGate() { return &m_pointer; }
    // The app menu: one model and engine for every layout. Without it the launcher is search only.
    void setMenu(std::shared_ptr<taos::search::AppMenu> apps, std::shared_ptr<taos::search::ActionMenu> actions);
    QObject *menuObject() { return m_menuCtl.get(); }
    QString styleOverride() const { return m_styleOverride; }
    void setStyleOverride(const QString &s) { m_styleOverride = s; }
    // Home mode: the launcher is never closed. What would close it (a launch, Escape, hide) puts it back to its start.
    bool home() const { return m_home; }
    void setHome(bool on) { m_home = on; }
    bool mobileProfile() const { return qEnvironmentVariable("TAOS_KWIN_PROFILE") == QLatin1String("mobile"); }
    MenuController *menuController() { return m_menuCtl.get(); }
    bool menuMode() const { return m_menuCtl != nullptr; }
    bool menuVisible() const { return m_menuCtl && m_open && (m_query.isEmpty() || m_query.startsWith(QLatin1Char('>'))); }
    bool actionsMode() const { return m_menuCtl && m_query.startsWith(QLatin1Char('>')); }
    Q_INVOKABLE void menuMove(int dx, int dy);        // arrow keys while the menu shows
    Q_INVOKABLE void menuEnter();                     // Enter while the menu shows
    Q_INVOKABLE void menuContext();                   // Menu key, Tab: the app under the cursor
    Q_INVOKABLE bool menuBack();                      // Backspace in an empty action filter: one level up
    Q_INVOKABLE void setAccessibleTarget(QObject *o) { m_a11y = o; }
    void setLaunchDelay(int ms) { m_launchMs = ms; }
    void setConfig(std::shared_ptr<taos::search::LauncherConfig> c) { m_cfg = std::move(c); }
    void setSender(std::shared_ptr<taos::search::ChatSender> s) { m_sender = std::move(s); }

    // IPC face. Return the reply text.
    QString handleCommand(const QStringList &words);

    Q_INVOKABLE void setQuery(const QString &text);
    Q_INVOKABLE void move(int delta);
    Q_INVOKABLE void hoverIndex(int i);
    Q_INVOKABLE void activate();                  // Enter
    Q_INVOKABLE void activateAlternate();         // Shift+Enter: the other send mode on a mention, else Enter
    Q_INVOKABLE void activateIndex(int i);        // click
    Q_INVOKABLE void quickPick(int n);            // Ctrl+1..9, n is 1 based
    Q_INVOKABLE void openActions();               // Tab or Right
    Q_INVOKABLE void closeActions();
    Q_INVOKABLE void moveAction(int delta);
    Q_INVOKABLE void runActionAt(int i);
    Q_INVOKABLE void setActionIndex(int i);
    Q_INVOKABLE void escape();                    // clears, then closes
    Q_INVOKABLE void hide();
    Q_INVOKABLE void closeFinished();             // the QML finished its fade out
    Q_INVOKABLE void windowDeactivated();         // lost keyboard focus
    Q_INVOKABLE void windowActivated();
    Q_INVOKABLE void announce(const QString &text);
    void setWindowVisible(bool on);
    void show();
    void toggle();

signals:
    void queryChanged();
    void openChanged();
    void rowsChanged();
    void currentChanged();
    void actionsChanged();
    void noticeChanged();
    void launchingChanged();
    void showWindow();
    void hideWindow();
    void clearInput();        // the QML text field should empty itself
    void setInputText(const QString &text);   // autocomplete: put this in the field, cursor at the end

private:
    void onUpdated(int gen, const QList<taos::search::Row> &rows, bool final);
    void select(int i, bool byUser);
    bool perform(const taos::search::Result &r, int actionIdx);
    void finishLaunch();
    void setNotice(const QString &n);
    taos::search::SearchEngine *m_engine;
    std::unique_ptr<MenuController> m_menuCtl;
    QString m_styleOverride;
    std::shared_ptr<taos::search::Frecency> m_frec;
    RowModel m_model;
    PointerGate m_pointer;
    QString m_query;
    bool m_open = false, m_actionsOpen = false, m_searching = false, m_launching = false, m_userMoved = false, m_visible = false, m_home = false, m_windowVisible = false;
    int m_cur = -1, m_actionIdx = 0, m_gen = 0;
    QString m_confirmId;      // result id waiting for a second Enter
    QString m_keptApp;        // the menu cursor's app while the lists are read again
    int m_keptRow = 0;        // and the row it was on
    QString m_notice;
    QObject *m_a11y = nullptr;
    std::shared_ptr<taos::search::LauncherConfig> m_cfg;
    std::shared_ptr<taos::search::ChatSender> m_sender;
    QTimer m_launchTimer, m_noticeTimer;
    qint64 m_shownAt = 0;
    int m_launchMs = 170;
};

}  // namespace taos::launcher
