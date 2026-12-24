import json

import pytest

from conftest import hand_install
from taos_update import check, status

A, B = "a" * 40, "b" * 40


def test_verified_newer_build_is_offered(cfg, server):
    server.publish(A, 10, "new")
    got = check.check(cfg)
    assert got["state"] == "available" and got["offer"]["commit"] == A and got["offer"]["verified"]
    assert got["offer"]["changes"] == [{"title": "Change new", "text": "Plain words."}]


def test_hand_install_has_unknown_version(cfg, server):
    hand_install(cfg.root)
    server.publish(A, 10, "new")
    assert status.status(cfg)["installed"] is None
    assert check.check(cfg)["state"] == "available"


@pytest.mark.parametrize("kwargs", [{"refuse": True}, {"predicate": "https://in-toto.io/attestation/link/v0.3"}])
def test_unverified_is_never_offered(cfg, server, kwargs):
    server.publish(A, 10, "new", **kwargs)
    got = check.check(cfg)
    assert got["state"] == "unverified" and got["offer"] is None


def test_manifest_changed_after_signing_is_unverified(cfg, server):
    server.publish(A, 10, "new")
    m = server.dir / "update-manifest.json"
    m.write_text(m.read_text().replace('"build": 10', '"build": 99'))
    assert check.check(cfg)["state"] == "unverified"


def test_no_attestation_published_is_unverified_not_offline(cfg, server):
    server.publish(A, 10, "new")
    (server.dir / "update-manifest.sigstore.json").unlink()
    assert check.check(cfg)["state"] == "unverified"


def test_server_unreachable_is_offline_never_up_to_date(cfg, server):
    cfg.base_url = (server.dir / "gone").as_uri()
    assert check.check(cfg)["state"] == "offline"


def test_older_or_equal_signed_build_is_not_offered(cfg, server):
    status.write_installed(cfg, {"current": {"commit": B, "build": 20}, "previous": None})
    for build in (19, 20):
        server.publish(A, build, "old")
        got = check.check(cfg)
        assert got["state"] == "up-to-date" and got["offer"] is None


@pytest.mark.parametrize("bad", [{"commit": "../x"}, {"build": "10"}, {"bundle": {"name": "../x", "sha256": "0" * 64}},
                                 {"scheme": "other"}, {"version": 2}])
def test_malformed_manifest_is_refused(bad):
    from taos_update import manifest
    good = {"scheme": "taos-update-manifest", "version": 1, "commit": A, "build": 1, "qt": "6.12.1", "release": "native-aaaaaaa",
            "bundle": {"name": "x.tar.zst", "sha256": "0" * 64, "size": 1}, "session_deb": None, "changes": []}
    manifest.parse(json.dumps(good).encode())
    with pytest.raises(manifest.BadManifest):
        manifest.parse(json.dumps({**good, **bad}).encode())
