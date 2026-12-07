"""taos_menu_core model - Menu core model providing menu items and app menus."""


def get_menu_items():
    """Get the list of menu items."""
    return ["Apple", "File", "Edit", "View", "Go", "Window", "Help"]


def get_app_menus():
    """Get the list of application menus."""
    return ["System", "Applications", "Places", "Go"]


def refresh():
    """Refresh the model state."""
    pass


def is_updated() -> bool:
    """Check if the model has been updated."""
    return True
