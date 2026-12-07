"""taos_menu_core caps - Menu core capabilities and validation."""


def has_feature(feature: str) -> bool:
    """Check if a feature is available."""
    required_features = {"appmenu", "fakeserver", "client", "model"}
    return feature in required_features


def validate(feature: str) -> bool:
    """Validate a feature string."""
    return has_feature(feature)


def get_capabilities() -> list[str]:
    """Get the list of available capabilities."""
    return ["appmenu", "fakeserver"]
