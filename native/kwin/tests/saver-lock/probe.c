// SPDX-License-Identifier: AGPL-3.0-or-later
// A full-screen layer surface with one moving dot, asking KWin to show it above the lock screen.
// Test program only. It logs every input event it is given, so a test can show it was given none.
//
//   probe [--desktop] [--opaque] [--layer overlay|top] [--allow after-role|before-role|after-map|never]
//         [--input empty|full] [--keyboard none|exclusive] [--inhibit] [--open|--locked]
// --open and --locked stand in for taos-saver-host: opaque, a "drew" line for each second in which it drew.
// --open takes the keyboard and pointer and exits 0 on a key, click or touch (not on motion); only --locked asks
// to be shown above the lock screen, and takes no input.
// --inhibit holds a Wayland idle inhibitor for its window, as a video player does.
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>

#include "idle-inhibit-client.h"
#include "lockscreen-overlay-client.h"
#include "wlr-layer-shell-client.h"
#include "xdg-shell-client.h"

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct wl_seat *seat;
static struct zwlr_layer_shell_v1 *shell;
static struct kde_lockscreen_overlay_v1 *overlay;
static struct zwp_idle_inhibit_manager_v1 *inhibit_manager;
static struct wl_surface *surface;
static struct zwlr_layer_surface_v1 *layer_surface;

static int width, height, configured, waiting;
static int desktop, opaque, full_input, exclusive_keyboard, inhibit, heartbeat, frames, window;
static struct xdg_wm_base *wm;
static struct buffer { struct wl_buffer *wl; uint32_t *px; int busy; } buffers[2];

#define LOG(...) (printf(__VA_ARGS__), putchar('\n'), fflush(stdout))

static void kb_keymap(void *d, struct wl_keyboard *k, uint32_t f, int32_t fd, uint32_t size) { close(fd); }
static void kb_enter(void *d, struct wl_keyboard *k, uint32_t s, struct wl_surface *sf, struct wl_array *a) { LOG("INPUT keyboard enter"); }
static void kb_leave(void *d, struct wl_keyboard *k, uint32_t s, struct wl_surface *sf) {}
static int leaves_on_input;   // --open: a key, a click or a touch ends it with code 0; motion does not
static void dismissed(const char *by) { if (leaves_on_input) { LOG("dismissed by %s", by); exit(0); } }
static void kb_key(void *d, struct wl_keyboard *k, uint32_t s, uint32_t t, uint32_t key, uint32_t state) {
    LOG("INPUT keyboard key %u %u", key, state);
    if (state) dismissed("a key");
}
static void kb_mods(void *d, struct wl_keyboard *k, uint32_t s, uint32_t a, uint32_t b, uint32_t c, uint32_t g) {}
static void kb_repeat(void *d, struct wl_keyboard *k, int32_t r, int32_t dl) {}
static const struct wl_keyboard_listener kb_listener = {kb_keymap, kb_enter, kb_leave, kb_key, kb_mods, kb_repeat};

static void pt_enter(void *d, struct wl_pointer *p, uint32_t s, struct wl_surface *sf, wl_fixed_t x, wl_fixed_t y) { LOG("INPUT pointer enter"); }
static void pt_leave(void *d, struct wl_pointer *p, uint32_t s, struct wl_surface *sf) {}
static void pt_motion(void *d, struct wl_pointer *p, uint32_t t, wl_fixed_t x, wl_fixed_t y) { LOG("INPUT pointer motion"); }
static void pt_button(void *d, struct wl_pointer *p, uint32_t s, uint32_t t, uint32_t b, uint32_t st) {
    LOG("INPUT pointer button %u %u", b, st);
    if (st) dismissed("a click");
}
static void pt_axis(void *d, struct wl_pointer *p, uint32_t t, uint32_t a, wl_fixed_t v) { LOG("INPUT pointer axis"); }
static const struct wl_pointer_listener pt_listener = {pt_enter, pt_leave, pt_motion, pt_button, pt_axis};

static void tc_down(void *d, struct wl_touch *t, uint32_t s, uint32_t tm, struct wl_surface *sf, int32_t id, wl_fixed_t x, wl_fixed_t y) {
    LOG("INPUT touch down");
    dismissed("a touch");
}
static void tc_up(void *d, struct wl_touch *t, uint32_t s, uint32_t tm, int32_t id) {}
static void tc_motion(void *d, struct wl_touch *t, uint32_t tm, int32_t id, wl_fixed_t x, wl_fixed_t y) {}
static void tc_frame(void *d, struct wl_touch *t) {}
static void tc_cancel(void *d, struct wl_touch *t) {}
static const struct wl_touch_listener tc_listener = {tc_down, tc_up, tc_motion, tc_frame, tc_cancel};

// The seat's devices come and go; take each one as soon as it exists.
static void seat_caps(void *d, struct wl_seat *s, uint32_t caps) {
    static struct wl_keyboard *k;
    static struct wl_pointer *p;
    static struct wl_touch *t;
    if ((caps & WL_SEAT_CAPABILITY_KEYBOARD) && !k) wl_keyboard_add_listener(k = wl_seat_get_keyboard(s), &kb_listener, NULL);
    if ((caps & WL_SEAT_CAPABILITY_POINTER) && !p) wl_pointer_add_listener(p = wl_seat_get_pointer(s), &pt_listener, NULL);
    if ((caps & WL_SEAT_CAPABILITY_TOUCH) && !t) wl_touch_add_listener(t = wl_seat_get_touch(s), &tc_listener, NULL);
    LOG("seat capabilities %u", caps);
}
static void seat_name(void *d, struct wl_seat *s, const char *n) {}
static const struct wl_seat_listener seat_listener = {seat_caps, seat_name};

static void wm_ping(void *d, struct xdg_wm_base *b, uint32_t serial) { xdg_wm_base_pong(b, serial); }
static const struct xdg_wm_base_listener wm_listener = {wm_ping};

static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t version) {
    if (!strcmp(iface, "wl_compositor")) compositor = wl_registry_bind(r, name, &wl_compositor_interface, 4);
    else if (!strcmp(iface, "wl_shm")) shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (!strcmp(iface, "wl_seat")) wl_seat_add_listener(seat = wl_registry_bind(r, name, &wl_seat_interface, 1), &seat_listener, NULL);
    else if (!strcmp(iface, "zwlr_layer_shell_v1")) shell = wl_registry_bind(r, name, &zwlr_layer_shell_v1_interface, 1);
    else if (!strcmp(iface, "xdg_wm_base")) xdg_wm_base_add_listener(wm = wl_registry_bind(r, name, &xdg_wm_base_interface, 1), &wm_listener, NULL);
    else if (!strcmp(iface, "zwp_idle_inhibit_manager_v1")) inhibit_manager = wl_registry_bind(r, name, &zwp_idle_inhibit_manager_v1_interface, 1);
    else if (!strcmp(iface, "kde_lockscreen_overlay_v1")) overlay = wl_registry_bind(r, name, &kde_lockscreen_overlay_v1_interface, 1);
}
static void global_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener registry_listener = {global, global_remove};

static void released(void *d, struct wl_buffer *b) { ((struct buffer *)d)->busy = 0; }
static const struct wl_buffer_listener buffer_listener = {released};

static void make_buffers(void) {
    size_t one = (size_t)width * height * 4;
    int fd = memfd_create("probe", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, one * 2)) { perror("memfd"); exit(1); }
    char *map = mmap(NULL, one * 2, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (map == MAP_FAILED) { perror("mmap"); exit(1); }
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, one * 2);
    for (int i = 0; i < 2; i++) {
        buffers[i].px = (uint32_t *)(map + i * one);
        buffers[i].wl = wl_shm_pool_create_buffer(pool, i * one, width, height, width * 4, WL_SHM_FORMAT_ARGB8888);
        wl_buffer_add_listener(buffers[i].wl, &buffer_listener, &buffers[i]);
    }
    wl_shm_pool_destroy(pool);
    close(fd);
}

static void draw(uint32_t ms);
static void frame_done(void *d, struct wl_callback *cb, uint32_t ms) {
    wl_callback_destroy(cb);
    waiting = 0;
    draw(ms);
}
static const struct wl_callback_listener frame_listener = {frame_done};

// The desktop stand-in is solid magenta. The picture is a green square "dot" on nothing (or near black).
static void draw(uint32_t ms) {
    struct buffer *b = !buffers[0].busy ? &buffers[0] : &buffers[1];
    uint32_t bg = desktop ? 0xffff00ff : opaque ? 0xff000020 : 0x00000000;
    for (int i = 0; i < width * height; i++) b->px[i] = bg;
    if (!desktop) {
        int size = 60, x = (ms / 4) % (width - size), y = height * 3 / 4;
        for (int j = y; j < y + size; j++)
            for (int i = x; i < x + size; i++) b->px[j * width + i] = 0xff00ff00;
    }
    struct wl_callback *cb = wl_surface_frame(surface);
    wl_callback_add_listener(cb, &frame_listener, NULL);
    waiting = 1;
    b->busy = 1;
    wl_surface_attach(surface, b->wl, 0, 0);
    wl_surface_damage_buffer(surface, 0, 0, width, height);
    wl_surface_commit(surface);
    if (++frames == 1 || frames == 30) LOG("drawn frame %d", frames);
    static uint32_t second = UINT32_MAX;
    if (heartbeat && ms / 1000 != second) second = ms / 1000, LOG("drew");
}

static void configure(void *d, struct zwlr_layer_surface_v1 *ls, uint32_t serial, uint32_t w, uint32_t h) {
    zwlr_layer_surface_v1_ack_configure(ls, serial);
    if (!configured) { width = w; height = h; configured = 1; LOG("configured %ux%u", w, h); }
}
static void closed(void *d, struct zwlr_layer_surface_v1 *ls) { LOG("closed by the compositor"); exit(4); }
static const struct zwlr_layer_surface_v1_listener layer_listener = {configure, closed};

// --window: an ordinary application window, full screen (a film, say).
static void window_configure(void *d, struct xdg_surface *s, uint32_t serial) {
    xdg_surface_ack_configure(s, serial);
    if (!configured) { configured = 1; width = 640; height = 360; }
}
static const struct xdg_surface_listener window_listener = {window_configure};

static void protocol_failed(struct wl_display *display) {
    const struct wl_interface *iface = NULL;
    uint32_t id = 0, code = wl_display_get_protocol_error(display, &iface, &id);
    LOG("PROTOCOL-ERROR %s code %u", iface ? iface->name : "?", code);
    exit(3);
}

int main(int argc, char **argv) {
    const char *allow = "after-role";
    uint32_t layer = ZWLR_LAYER_SHELL_V1_LAYER_OVERLAY;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : "";
        if (!strcmp(a, "--desktop")) desktop = 1, layer = ZWLR_LAYER_SHELL_V1_LAYER_TOP, allow = "never";
        else if (!strcmp(a, "--opaque")) opaque = 1;
        else if (!strcmp(a, "--inhibit")) inhibit = 1;
        else if (!strcmp(a, "--window")) window = desktop = 1;
        else if (!strcmp(a, "--open")) heartbeat = opaque = leaves_on_input = full_input = exclusive_keyboard = 1, allow = "never";
        else if (!strcmp(a, "--locked")) heartbeat = opaque = 1;
        else if (!strcmp(a, "--layer")) layer = strcmp(v, "top") ? ZWLR_LAYER_SHELL_V1_LAYER_OVERLAY : ZWLR_LAYER_SHELL_V1_LAYER_TOP, i++;
        else if (!strcmp(a, "--allow")) allow = v, i++;
        else if (!strcmp(a, "--input")) full_input = !strcmp(v, "full"), i++;
        else if (!strcmp(a, "--keyboard")) exclusive_keyboard = !strcmp(v, "exclusive"), i++;
        else { fprintf(stderr, "unknown argument %s\n", a); return 2; }
    }
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) { fprintf(stderr, "no Wayland display\n"); return 1; }
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &registry_listener, NULL);
    wl_display_roundtrip(display);
    wl_display_roundtrip(display);
    if (!compositor || !shm || !shell) { fprintf(stderr, "compositor lacks a needed interface\n"); return 1; }
    if (!desktop) LOG(overlay ? "kde_lockscreen_overlay_v1 offered" : "NO-PERMISSION kde_lockscreen_overlay_v1 not offered");

    surface = wl_compositor_create_surface(compositor);
    if (window) {
        struct xdg_surface *xs = xdg_wm_base_get_xdg_surface(wm, surface);
        xdg_surface_add_listener(xs, &window_listener, NULL);
        xdg_toplevel_set_fullscreen(xdg_surface_get_toplevel(xs), NULL);
        wl_surface_commit(surface);
        while (!configured)
            if (wl_display_dispatch(display) < 0) protocol_failed(display);
        make_buffers();
        draw(0);
        LOG("full screen window");
        while (wl_display_dispatch(display) >= 0) {}
        protocol_failed(display);
    }
    int ask = overlay && strcmp(allow, "never");
    if (ask && !strcmp(allow, "before-role")) { kde_lockscreen_overlay_v1_allow(overlay, surface); LOG("allow sent before-role"); }
    layer_surface = zwlr_layer_shell_v1_get_layer_surface(shell, surface, NULL, layer, "taos-saver-proof");
    zwlr_layer_surface_v1_add_listener(layer_surface, &layer_listener, NULL);
    if (ask && !strcmp(allow, "after-role")) { kde_lockscreen_overlay_v1_allow(overlay, surface); LOG("allow sent after-role"); }
    zwlr_layer_surface_v1_set_anchor(layer_surface, 15);
    zwlr_layer_surface_v1_set_exclusive_zone(layer_surface, -1);
    zwlr_layer_surface_v1_set_keyboard_interactivity(layer_surface, exclusive_keyboard);
    if (!full_input) {
        struct wl_region *none = wl_compositor_create_region(compositor);
        wl_surface_set_input_region(surface, none);
        wl_region_destroy(none);
    }
    if (inhibit && inhibit_manager) zwp_idle_inhibit_manager_v1_create_inhibitor(inhibit_manager, surface), LOG("inhibiting");
    wl_surface_commit(surface);
    while (!configured)
        if (wl_display_dispatch(display) < 0) protocol_failed(display);
    make_buffers();
    draw(0);
    if (ask && !strcmp(allow, "after-map")) {
        if (wl_display_roundtrip(display) < 0) protocol_failed(display);
        kde_lockscreen_overlay_v1_allow(overlay, surface);
        LOG("allow sent after-map");
    }
    while (wl_display_dispatch(display) >= 0) {}
    protocol_failed(display);
}
