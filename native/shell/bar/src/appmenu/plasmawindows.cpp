// SPDX-License-Identifier: AGPL-3.0-or-later
#include "plasmawindows.h"

#include <QSocketNotifier>
#include <algorithm>
#include <cerrno>
#include <cstring>
#include <wayland-client.h>

#include "plasma-window-management-client-protocol.h"
#include "plasmalisteners.h"

namespace {
constexpr uint32_t kManagerVersion = 18;  // org_kde_plasma_window goes to 18
constexpr int kRetryMs = 5000;
}  // namespace

PlasmaWindows::PlasmaWindows(QObject *parent) : WindowActions(parent) {}

PlasmaWindows::~PlasmaWindows() { drop(); }

void PlasmaWindows::start() {
    // Without the variable libwayland would try "wayland-0", which may be somebody else's session.
    if (m_display || qEnvironmentVariableIsEmpty("WAYLAND_DISPLAY")) return;
    m_display = wl_display_connect(nullptr);
    if (!m_display) return;
    m_registry = wl_display_get_registry(m_display);
    plasma::listen(m_registry, this);
    m_notifier = std::make_unique<QSocketNotifier>(wl_display_get_fd(m_display), QSocketNotifier::Read);
    connect(m_notifier.get(), &QSocketNotifier::activated, this, &PlasmaWindows::read);
    flush();
}

void PlasmaWindows::addGlobal(wl_registry *registry, uint32_t name, const char *interface, uint32_t version) {
    if (!std::strcmp(interface, org_kde_plasma_window_management_interface.name) && !m_manager) {
        m_manager = static_cast<org_kde_plasma_window_management *>(wl_registry_bind(
            registry, name, &org_kde_plasma_window_management_interface, std::min(version, kManagerVersion)));
        plasma::listen(m_manager);
        ask();
    } else if (!std::strcmp(interface, wl_output_interface.name) && version >= 4) {
        m_outputs.push_back(std::make_unique<Output>(Output{this, name, nullptr, {}}));
        Output *out = m_outputs.back().get();
        out->proxy = static_cast<wl_output *>(wl_registry_bind(registry, name, &wl_output_interface, 4));
        plasma::listen(out);
    }
}

void PlasmaWindows::removeGlobal(uint32_t name) {
    const auto it = std::find_if(m_outputs.begin(), m_outputs.end(),
                                 [name](const std::unique_ptr<Output> &o) { return o->global == name; });
    if (it == m_outputs.end()) return;
    wl_output_release((*it)->proxy);
    m_outputs.erase(it);
    touch();
}

// Queued: whoever listens may watch another window, which must not happen inside a protocol event.
void PlasmaWindows::touch() { QMetaObject::invokeMethod(this, &WindowActions::changed, Qt::QueuedConnection); }

void PlasmaWindows::read() {
    while (wl_display_prepare_read(m_display) != 0)
        if (wl_display_dispatch_pending(m_display) < 0) return drop();
    if (wl_display_read_events(m_display) < 0 || wl_display_dispatch_pending(m_display) < 0) return drop();
    flush();
}

void PlasmaWindows::flush() {
    // EAGAIN: the rest goes with the next flush. Any other error shows on the socket and ends in drop().
    if (m_display && wl_display_flush(m_display) < 0 && errno != EAGAIN) m_notifier->setEnabled(true);
}

void PlasmaWindows::release() {
    if (m_window) org_kde_plasma_window_destroy(m_window);
    m_window = nullptr;
    m_state = {};
    m_ready = false;
}

void PlasmaWindows::drop() {
    if (!m_display) return;
    // drop() can run inside the notifier's own signal: it is only switched off here and deleted afterwards.
    m_notifier->setEnabled(false);
    m_notifier.release()->deleteLater();
    release();
    for (const auto &o : m_outputs) wl_output_destroy(o->proxy);
    m_outputs.clear();
    if (m_manager) org_kde_plasma_window_management_destroy(m_manager);
    m_manager = nullptr;
    wl_registry_destroy(m_registry);
    m_registry = nullptr;
    wl_display_disconnect(m_display);
    m_display = nullptr;
    m_dropped.start();
    touch();
}

void PlasmaWindows::ask() {
    if (!m_manager || m_window || m_uuid.isEmpty()) return;
    m_window = org_kde_plasma_window_management_get_window_by_uuid(m_manager, m_uuid.toUtf8().constData());
    plasma::listen(m_window, this);
    flush();
}

void PlasmaWindows::watch(const QString &uuid) {
    if (uuid != m_uuid) {
        release();
        m_uuid = uuid;
    }
    // A lost connection is tried again, at most every few seconds.
    if (!m_display && !uuid.isEmpty() && m_dropped.isValid() && m_dropped.hasExpired(kRetryMs)) start();
    ask();
    flush();
}

void PlasmaWindows::gone() {
    release();
    touch();
}

org_kde_plasma_window *PlasmaWindows::target(const QString &uuid) const {
    return m_ready && !uuid.isEmpty() && uuid == m_uuid ? m_window : nullptr;
}

std::optional<WindowState> PlasmaWindows::state(const QString &uuid) const {
    if (!target(uuid)) return std::nullopt;
    return m_state;
}

QList<ScreenChoice> PlasmaWindows::screens() const {
    QList<ScreenChoice> out;
    for (const auto &o : m_outputs)
        if (!o->screen.name.isEmpty()) out << o->screen;
    std::sort(out.begin(), out.end(), [](const ScreenChoice &a, const ScreenChoice &b) { return a.name < b.name; });
    return out;
}

bool PlasmaWindows::close(const QString &uuid) {
    org_kde_plasma_window *w = target(uuid);
    if (!w) return false;
    org_kde_plasma_window_close(w);
    flush();
    return true;
}

bool PlasmaWindows::minimise(const QString &uuid) {
    org_kde_plasma_window *w = target(uuid);
    if (!w) return false;
    const uint32_t flag = ORG_KDE_PLASMA_WINDOW_MANAGEMENT_STATE_MINIMIZED;
    org_kde_plasma_window_set_state(w, flag, flag);
    flush();
    return true;
}

bool PlasmaWindows::setMaximised(const QString &uuid, bool on) {
    org_kde_plasma_window *w = target(uuid);
    if (!w) return false;
    const uint32_t flag = ORG_KDE_PLASMA_WINDOW_MANAGEMENT_STATE_MAXIMIZED;
    org_kde_plasma_window_set_state(w, flag, on ? flag : 0);
    flush();
    return true;
}

bool PlasmaWindows::moveToDesktop(const QString &uuid, const QString &desktop) {
    org_kde_plasma_window *w = target(uuid);
    if (!w || desktop.isEmpty()) return false;
    org_kde_plasma_window_request_enter_virtual_desktop(w, desktop.toUtf8().constData());
    for (const QString &old : std::as_const(m_state.desktops))
        if (old != desktop) org_kde_plasma_window_request_leave_virtual_desktop(w, old.toUtf8().constData());
    flush();
    return true;
}

bool PlasmaWindows::moveToScreen(const QString &uuid, const QString &screen) {
    org_kde_plasma_window *w = target(uuid);
    if (!w || org_kde_plasma_window_get_version(w) < ORG_KDE_PLASMA_WINDOW_SEND_TO_OUTPUT_SINCE_VERSION)
        return false;
    for (const auto &o : m_outputs)
        if (o->screen.name == screen) {
            org_kde_plasma_window_send_to_output(w, o->proxy);
            flush();
            return true;
        }
    return false;
}
