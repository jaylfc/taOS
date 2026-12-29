// SPDX-License-Identifier: AGPL-3.0-or-later
#include "plasmalisteners.h"

#include <wayland-client.h>

#include "plasma-window-management-client-protocol.h"

namespace plasma {
namespace {
// A captureless generic lambda turns into whichever function pointer the field wants.
constexpr auto ignored = [](auto...) {};

PlasmaWindows *self(void *data) { return static_cast<PlasmaWindows *>(data); }
PlasmaWindows::Output *output(void *data) { return static_cast<PlasmaWindows::Output *>(data); }

void states(void *data, org_kde_plasma_window *, uint32_t flags) {
    WindowState &s = self(data)->watched();
    const auto has = [flags](uint32_t flag) { return (flags & flag) != 0; };
    s.closeable = has(ORG_KDE_PLASMA_WINDOW_MANAGEMENT_STATE_CLOSEABLE);
    s.minimisable = has(ORG_KDE_PLASMA_WINDOW_MANAGEMENT_STATE_MINIMIZABLE);
    s.maximisable = has(ORG_KDE_PLASMA_WINDOW_MANAGEMENT_STATE_MAXIMIZABLE);
    s.movable = has(ORG_KDE_PLASMA_WINDOW_MANAGEMENT_STATE_MOVABLE);
    s.desktopChangeable = has(ORG_KDE_PLASMA_WINDOW_MANAGEMENT_STATE_VIRTUAL_DESKTOP_CHANGEABLE);
    s.maximised = has(ORG_KDE_PLASMA_WINDOW_MANAGEMENT_STATE_MAXIMIZED);
    self(data)->touch();
}

const wl_registry_listener kRegistry = {
    [](void *data, wl_registry *registry, uint32_t name, const char *interface, uint32_t version) {
        self(data)->addGlobal(registry, name, interface, version);
    },
    [](void *data, wl_registry *, uint32_t name) { self(data)->removeGlobal(name); }};
}  // namespace

void listen(wl_registry *registry, PlasmaWindows *who) { wl_registry_add_listener(registry, &kRegistry, who); }

void listen(org_kde_plasma_window_management *manager) {
    static const org_kde_plasma_window_management_listener listener = [] {
        org_kde_plasma_window_management_listener l{};
        l.show_desktop_changed = ignored;
        l.window = ignored;
        l.stacking_order_changed = ignored;
        l.stacking_order_uuid_changed = ignored;
        l.window_with_uuid = ignored;
        l.stacking_order_changed_2 = ignored;
        return l;
    }();
    org_kde_plasma_window_management_add_listener(manager, &listener, nullptr);
}

void listen(org_kde_plasma_window *window, PlasmaWindows *who) {
    static const org_kde_plasma_window_listener listener = [] {
        org_kde_plasma_window_listener l{};
        l.title_changed = ignored;
        l.app_id_changed = ignored;
        l.state_changed = states;
        l.virtual_desktop_changed = ignored;
        l.themed_icon_name_changed = ignored;
        l.unmapped = [](void *data, org_kde_plasma_window *) { self(data)->gone(); };
        l.initial_state = [](void *data, org_kde_plasma_window *) { self(data)->ready(); };
        l.parent_window = ignored;
        l.geometry = ignored;
        l.icon_changed = ignored;
        l.pid_changed = ignored;
        l.virtual_desktop_entered = [](void *data, org_kde_plasma_window *, const char *id) {
            QStringList &on = self(data)->watched().desktops;
            if (!on.contains(QString::fromUtf8(id))) on << QString::fromUtf8(id);
            self(data)->touch();
        };
        l.virtual_desktop_left = [](void *data, org_kde_plasma_window *, const char *id) {
            self(data)->watched().desktops.removeAll(QString::fromUtf8(id));
            self(data)->touch();
        };
        l.application_menu = ignored;
        l.activity_entered = ignored;
        l.activity_left = ignored;
        l.resource_name_changed = ignored;
        l.client_geometry = ignored;
        return l;
    }();
    org_kde_plasma_window_add_listener(window, &listener, who);
}

void listen(PlasmaWindows::Output *out) {
    static const wl_output_listener listener = [] {
        wl_output_listener l{};
        l.geometry = ignored;
        l.mode = ignored;
        l.scale = ignored;
        l.name = [](void *data, wl_output *, const char *name) { output(data)->screen.name = QString::fromUtf8(name); };
        l.description = [](void *data, wl_output *, const char *text) {
            output(data)->screen.label = QString::fromUtf8(text);
        };
        l.done = [](void *data, wl_output *) { output(data)->self->touch(); };
        return l;
    }();
    wl_output_add_listener(out->proxy, &listener, out);
}
}  // namespace plasma
