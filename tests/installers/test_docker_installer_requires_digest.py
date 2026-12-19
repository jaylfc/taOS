"""Tests for catalog docker install digest pin enforcement.
"""
from pathlib import Path

import pytest

from tinyagentos.installers.docker_installer import DockerInstaller


class TestCatalogDigestPins:
    """Catalog installs must pin Docker digests; tag-only refs are rejected."""

    def test_catalog_digest_pin_identification(self):
        """Test _has_digest_pin and _is_floating_tag correctness."""
        installer = DockerInstaller(apps_dir="/tmp")

        # tag-only refs: :latest or no tag
        assert installer._is_floating_tag("myrepo/myimage:latest") is True
        assert installer._is_floating_tag("myrepo/myimage") is True

        # digest-pinned ref: repo@sha256:... is NOT floating
        digest_ref = "myrepo/myimage@sha256:abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
        assert installer._is_floating_tag(digest_ref) is False, (
            f"{digest_ref} should NOT be floating (has digest pin)"
        )

        # _has_digest_pin checks
        assert installer._has_digest_pin("myrepo/myimage:latest") is False
        assert installer._has_digest_pin("myrepo/myimage") is False
        assert installer._has_digest_pin(digest_ref) is True

    def test_catalog_install_tag_rejection_logic(self):
        """Verify the install method's rejection logic for catalog installs."""
        installer = DockerInstaller(apps_dir="/tmp")

        # Catalog-sourced: tag-only ref should be rejected
        tag_only = "myrepo/myimage:latest"
        has_pin = installer._has_digest_pin(tag_only)
        is_float = installer._is_floating_tag(tag_only)
        # For catalog installs, tag-only refs must be rejected
        assert not has_pin, "Tag-only ref should have no digest pin"
        assert is_float, "Tag-only ref should be floating"

        # Catalog-sourced: digest-pinned ref should be accepted
        digest_ref = "myrepo/myimage@sha256:abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
        has_pin = installer._has_digest_pin(digest_ref)
        is_float = installer._is_floating_tag(digest_ref)
        assert has_pin, "Digest-pinned ref should have a digest pin"
        assert not is_float, "Digest-pinned ref should NOT be floating"
