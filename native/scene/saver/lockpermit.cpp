// SPDX-License-Identifier: AGPL-3.0-or-later
#include "lockpermit.h"
#include "kde-lockscreen-overlay-client.h"
#include <QGuiApplication>
#include <cstring>
#include <wayland-client.h>

namespace {

struct Found {
    const char *wanted;
    wl_registry *registry;
    uint32_t name;
};

const wl_registry_listener listener = {
    [](void *data, wl_registry *, uint32_t name, const char *interface, uint32_t) {
        auto *found = static_cast<Found *>(data);
        if (!std::strcmp(interface, found->wanted)) found->name = name;
    },
    [](void *, wl_registry *, uint32_t) {},
};

wl_display *display() {
    auto *wayland = qGuiApp->nativeInterface<QNativeInterface::QWaylandApplication>();
    return wayland ? wayland->display() : nullptr;
}

// Looks for a global on a queue of its own, so Qt's events are left alone. The registry is returned
// when `keep` is set and the global is there.
uint32_t find(const char *wanted, wl_registry **keep) {
    wl_display *wl = display();
    if (!wl) return 0;
    wl_event_queue *queue = wl_display_create_queue(wl);
    auto *wrapper = static_cast<wl_display *>(wl_proxy_create_wrapper(wl));
    wl_proxy_set_queue(reinterpret_cast<wl_proxy *>(wrapper), queue);
    Found found{wanted, wl_display_get_registry(wrapper), 0};
    wl_proxy_wrapper_destroy(wrapper);
    wl_registry_add_listener(found.registry, &listener, &found);
    wl_display_roundtrip_queue(wl, queue);
    wl_proxy_set_queue(reinterpret_cast<wl_proxy *>(found.registry), nullptr);
    if (keep && found.name) *keep = found.registry;
    else wl_registry_destroy(found.registry);
    wl_event_queue_destroy(queue);
    return found.name;
}

}

bool compositorHas(const char *interface) { return find(interface, nullptr) != 0; }

bool LockPermit::bind() {
    wl_registry *registry = nullptr;
    const uint32_t name = find(kde_lockscreen_overlay_v1_interface.name, &registry);
    if (!name) return false;
    m_overlay = static_cast<kde_lockscreen_overlay_v1 *>(
        wl_registry_bind(registry, name, &kde_lockscreen_overlay_v1_interface, 1));
    return m_overlay != nullptr;
}

void LockPermit::allow(wl_surface *surface) {
    if (!m_overlay || !surface) return;
    kde_lockscreen_overlay_v1_allow(m_overlay, surface);
    wl_display_flush(display());
}
