// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// WindowActions through KWin's org_kde_plasma_window_management, which only taos-bar is granted
// (native/kwin/grants/my.taos.bar.desktop). One window is asked for at a time, by its id; the list of windows the
// protocol offers is not kept. A connection of its own, so the bar's drawing does not depend on it.
#include <QString>
#include <QElapsedTimer>
#include <memory>
#include <vector>
#include "windowactions.h"

class QSocketNotifier;
struct wl_display;
struct wl_output;
struct wl_registry;
struct org_kde_plasma_window;
struct org_kde_plasma_window_management;

class PlasmaWindows : public WindowActions {
    Q_OBJECT
public:
    explicit PlasmaWindows(QObject *parent = nullptr);
    ~PlasmaWindows() override;
    void start();
    void watch(const QString &uuid) override;
    std::optional<WindowState> state(const QString &uuid) const override;
    QList<ScreenChoice> screens() const override;
    bool close(const QString &uuid) override;
    bool minimise(const QString &uuid) override;
    bool setMaximised(const QString &uuid, bool on) override;
    bool moveToDesktop(const QString &uuid, const QString &desktop) override;
    bool moveToScreen(const QString &uuid, const QString &screen) override;

    // For the listeners of the protocol (plasmalisteners.cpp).
    struct Output {
        PlasmaWindows *self;
        uint32_t global;
        wl_output *proxy;
        ScreenChoice screen;
    };
    void addGlobal(wl_registry *registry, uint32_t name, const char *interface, uint32_t version);
    void removeGlobal(uint32_t name);
    void touch();
    WindowState &watched() { return m_state; }
    void ready() { m_ready = true; touch(); }
    void gone();

private:
    void read();
    void flush();
    void drop();
    void release();
    void ask();
    org_kde_plasma_window *target(const QString &uuid) const;

    wl_display *m_display = nullptr;
    wl_registry *m_registry = nullptr;
    org_kde_plasma_window_management *m_manager = nullptr;
    org_kde_plasma_window *m_window = nullptr;
    std::vector<std::unique_ptr<Output>> m_outputs;
    std::unique_ptr<QSocketNotifier> m_notifier;
    QElapsedTimer m_dropped;
    QString m_uuid;
    WindowState m_state;
    bool m_ready = false;
};
