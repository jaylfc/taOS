# SPDX-License-Identifier: AGPL-3.0-or-later
"""Is this manifest ours? A GitHub build attestation of OUR workflow on OUR branch, checked with cosign.

cosign 2.5.0 does not enforce --type with a new-format bundle (it printed "Verified OK" for the wrong one), so
the predicate type and the subject are read here from the same bytes whose signature cosign checked."""
import base64
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from .config import Config, UpdateError

REPOSITORY = "jaylfc/taOS"
REF = "refs/heads/native"
IDENTITY = f"https://github.com/{REPOSITORY}/.github/workflows/native.yml@{REF}"
ISSUER = "https://token.actions.githubusercontent.com"
PREDICATE = "https://slsa.dev/provenance/v1"


class Unverified(UpdateError):
    pass


def command(cfg: Config, bundle: Path, subject: Path) -> list:
    return [cfg.cosign, "verify-blob-attestation", "--new-bundle-format", "--bundle", str(bundle),
            "--trusted-root", str(cfg.trusted_root), "--certificate-identity", IDENTITY,
            "--certificate-oidc-issuer", ISSUER, "--certificate-github-workflow-repository", REPOSITORY,
            "--certificate-github-workflow-ref", REF, "--certificate-github-workflow-trigger", "push",
            "--type", "slsaprovenance1", str(subject)]


def verify(cfg: Config, manifest: bytes, attestation: bytes) -> None:
    """Raise Unverified unless `attestation` proves `manifest` was built by our CI."""
    with tempfile.TemporaryDirectory(prefix="taos-verify-") as tmp:   # 0700: nobody can swap them meanwhile
        subject, bundle = Path(tmp, "update-manifest.json"), Path(tmp, "attestation.json")
        subject.write_bytes(manifest)
        bundle.write_bytes(attestation)
        try:
            done = subprocess.run(command(cfg, bundle, subject), capture_output=True, timeout=120,
                                  env={"HOME": tmp, "PATH": "/usr/bin:/bin"})
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Unverified("The signature of this update could not be checked.") from exc
    if done.returncode != 0:
        raise Unverified("This update is not signed by taOS, so it will not be installed.")
    try:
        statement = json.loads(base64.b64decode(json.loads(attestation)["dsseEnvelope"]["payload"]))
        digests = [s["digest"].get("sha256") for s in statement["subject"]]
        right = statement["predicateType"] == PREDICATE and hashlib.sha256(manifest).hexdigest() in digests
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Unverified("The signature of this update could not be read.") from exc
    if not right:
        raise Unverified("This update is signed for something else, so it will not be installed.")
