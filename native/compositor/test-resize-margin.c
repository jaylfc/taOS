// Stub-verification harness for tsk-udt73f. Compiles the REAL find_edge (verbatim from
// swayfx 0.6.1 sway/input/seatop_default.c) against minimal stubs to prove the resize
// hit-test behavior. Stock build => RED (csd/none get no edge); patched build => GREEN.
// Sanctioned technique when the host lacks the runtime toolchain (swayfx needs a DRM
// render node for its GLES2 renderer; this container has no /dev/dri access).
//
// Select the function under test at compile time:
//   gcc -DFIND_EDGE_STOCK   ... (RED baseline, default)
//   gcc -DFIND_EDGE_PATCHED ... (the tsk-udt73f patch)
// The cases below encode the card's test spec; a correct patch turns every line GREEN.
#include <stdbool.h>
#include <stdio.h>

enum wlr_edges {
	WLR_EDGE_NONE = 0,
	WLR_EDGE_TOP = 1 << 0,
	WLR_EDGE_BOTTOM = 1 << 1,
	WLR_EDGE_LEFT = 1 << 2,
	WLR_EDGE_RIGHT = 1 << 3,
};
enum sway_container_border { B_NONE, B_PIXEL, B_NORMAL, B_CSD };
enum sway_fullscreen_mode { FULLSCREEN_NONE, FULLSCREEN_WORKSPACE, FULLSCREEN_GLOBAL };

struct wlr_surface { int dummy; };
struct sway_view { struct wlr_surface *surface; };
struct sway_container_state {
	double x, y, width, height;
	enum sway_fullscreen_mode fullscreen_mode;
	enum sway_container_border border;
	int border_thickness;
	bool floating;
};
struct sway_container {
	struct sway_view *view;
	struct sway_container_state current, pending;
};
struct cursor_pos { double x, y; };
struct sway_cursor { struct cursor_pos *cursor; };

static bool container_is_floating(struct sway_container *c) { return c->pending.floating; }
static bool edge_is_external(struct sway_container *c, enum wlr_edges e) { (void)c;(void)e; return false; }
// config stub: the shipped patch reads config->resize_margin; mirror that name.
struct stub_config { int resize_margin; } stub_config = { .resize_margin = 8 };

#if defined(FIND_EDGE_PATCHED)
#include "find-edge-patched.inc"  // the tsk-udt73f patch (GREEN target)
#else
#include "find-edge-stock.inc"    // STOCK find_edge + find_resize_edge (RED baseline)
#endif

static int failures = 0;
static void expect(const char *name, struct sway_container *c, double cx, double cy,
		enum wlr_edges want) {
	struct cursor_pos pos = { cx, cy };
	struct sway_cursor cc = { .cursor = &pos };
	enum wlr_edges got = find_resize_edge(c, NULL, &cc);
	if (got != want) { printf("FAIL %s: want %d got %d\n", name, want, got); failures++; }
	else printf("ok   %s: %d\n", name, got);
}

int main(void) {
	struct sway_view v = { .surface = &(struct wlr_surface){0} };

	// Floating CSD window (frameless Electron app case), no visible border, content (100,100) 400x300.
	struct sway_container csd = {0};
	csd.view = &v; csd.pending.border = B_CSD; csd.pending.border_thickness = 0;
	csd.pending.floating = true; csd.pending.x=100; csd.pending.y=100;
	csd.pending.width=400; csd.pending.height=300;

	// Floating pixel-1-border window (stopgap case).
	struct sway_container px1 = {0};
	px1.view = &v; px1.pending.border = B_PIXEL; px1.pending.border_thickness = 1;
	px1.pending.floating = true; px1.pending.x=100; px1.pending.y=100;
	px1.pending.width=400; px1.pending.height=300;

	// Tiled window (must stay border-only, no margin).
	struct sway_container tiled = {0};
	tiled.view = &v; tiled.pending.border = B_PIXEL; tiled.pending.border_thickness = 2;
	tiled.pending.floating = false; tiled.pending.x=0; tiled.pending.y=0;
	tiled.pending.width=800; tiled.pending.height=600;

	// csd, 4px outside right edge (x=504,y=200): stock NONE (defect), patched RIGHT.
	expect("csd_right_margin4", &csd, 504, 200, WLR_EDGE_RIGHT);
	// csd, 10px outside bottom-right corner (x=510,y=410): stock NONE, patched RIGHT|BOTTOM.
	expect("csd_corner_margin10", &csd, 510, 410, WLR_EDGE_RIGHT|WLR_EDGE_BOTTOM);
	// csd, 4px outside top edge (x=300,y=96): stock NONE, patched TOP.
	expect("csd_top_margin4", &csd, 300, 96, WLR_EDGE_TOP);
	// px1, 4px outside right edge (x=504,y=200): patched RIGHT (band 1+8=9 covers 504).
	expect("px1_right_margin4", &px1, 504, 200, WLR_EDGE_RIGHT);
	// tiled find_edge threshold is UNCHANGED by the patch (stock has no upper bound, so
	// x=806 past the 800-wide right edge returns RIGHT, same as stock). The card's
	// "tiled windows unaffected" guarantee is structural: the patch adds margin ONLY when
	// floating, so a tiled window's grab band stays border_thickness. This case pins that
	// the tiled threshold did not regress.
	expect("tiled_threshold_unchanged", &tiled, 806, 300, WLR_EDGE_RIGHT);
	// tiled, on its 2px border (x=799): RIGHT (tiled border resize still works).
	expect("tiled_on_border", &tiled, 799, 300, WLR_EDGE_RIGHT);

	printf("\nRESULT: %d failure(s)\n", failures);
	return failures ? 1 : 0;
}
