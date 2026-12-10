// PATCHED find_edge + find_resize_edge for tsk-udt73f, BYTE-FAITHFUL to the shipped
// swayfx-0.6.1-resize-margin.patch (sway/input/seatop_default.c). Change vs stock:
//  - find_edge is byte-for-byte STOCK (it also drives the on_border / on_contents
//    click semantics, so it must not change).
//  - find_resize_edge gains the invisible resize margin: for floating resizable
//    toplevels it OR-s in a margin band of config->resize_margin around the visible
//    edge, in ALL border modes (including csd/none and pixel 1), with corner
//    combination via |= so a corner grab resizes both axes. The floating resize
//    trigger and the hover cursor read find_resize_edge, so the margin is reachable
//    there and the cursor shape follows automatically.
//  - tiled path is byte-for-byte the stock logic (margin only applies when floating).
// `config->resize_margin` is stubbed by the harness (see stub_config).
static enum wlr_edges find_edge(struct sway_container *cont,
		struct wlr_surface *surface, struct sway_cursor *cursor) {
	if (!cont->view || (surface && cont->view->surface != surface)) {
		return WLR_EDGE_NONE;
	}
	if (cont->pending.border == B_NONE || !cont->pending.border_thickness ||
			cont->pending.border == B_CSD) {
		return WLR_EDGE_NONE;
	}
	if (cont->pending.fullscreen_mode) {
		return WLR_EDGE_NONE;
	}

	enum wlr_edges edge = 0;
	if (cursor->cursor->x < cont->pending.x + cont->pending.border_thickness) {
		edge |= WLR_EDGE_LEFT;
	}
	if (cursor->cursor->y < cont->pending.y + cont->pending.border_thickness) {
		edge |= WLR_EDGE_TOP;
	}
	if (cursor->cursor->x >= cont->pending.x + cont->pending.width - cont->pending.border_thickness) {
		edge |= WLR_EDGE_RIGHT;
	}
	if (cursor->cursor->y >= cont->pending.y + cont->pending.height - cont->pending.border_thickness) {
		edge |= WLR_EDGE_BOTTOM;
	}

	return edge;
}

enum wlr_edges find_resize_edge(struct sway_container *cont,
		struct wlr_surface *surface, struct sway_cursor *cursor) {
	enum wlr_edges edge = find_edge(cont, surface, cursor);
	if (edge && !container_is_floating(cont) && edge_is_external(cont, edge)) {
		return WLR_EDGE_NONE;
	}

	if (container_is_floating(cont) && stub_config.resize_margin > 0 &&
			!cont->pending.fullscreen_mode) {
		int m = stub_config.resize_margin;
		enum wlr_edges margin_edge = 0;
		if (cursor->cursor->x < cont->pending.x + m) {
			margin_edge |= WLR_EDGE_LEFT;
		}
		if (cursor->cursor->y < cont->pending.y + m) {
			margin_edge |= WLR_EDGE_TOP;
		}
		if (cursor->cursor->x >= cont->pending.x + cont->pending.width - m) {
			margin_edge |= WLR_EDGE_RIGHT;
		}
		if (cursor->cursor->y >= cont->pending.y + cont->pending.height - m) {
			margin_edge |= WLR_EDGE_BOTTOM;
		}
		edge |= margin_edge;
	}

	return edge;
}
