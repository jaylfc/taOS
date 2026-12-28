"""The credential file: line 1 the credential, then, for a controller with its
own certificate, that certificate's SHA-256 fingerprint and its TLS port. A
program writes it."""
from __future__ import annotations

from pathlib import Path

from tinyagentos.atomic_io import atomic_write_text
from tinyagentos.session_collector.pinning import parse_fingerprint
from tinyagentos.session_collector.private_file import read_private

_PREFIX = "taoscol_"


def _credential(text: str) -> str:
    if not (text.startswith(_PREFIX) and text.isascii() and text.isprintable() and " " not in text):
        raise SystemExit("the credential file does not hold a collector credential")
    return text


def _port(text: str) -> int:
    if not (text.isascii() and text.isdigit() and len(text) <= 5 and 0 < int(text) < 65536):
        raise SystemExit("the TLS port in the credential file is not a port number")
    return int(text)


def read_credential(path: Path) -> tuple[str, str | None, int | None]:
    """The credential, the pinned fingerprint and the TLS port (None: not given)."""
    try:
        text = read_private(path, forbidden=0o077)
    except SystemExit as exc:
        raise SystemExit(f"the credential file {exc}") from None
    lines = text.splitlines()
    if len(lines) not in (1, 2, 3):
        raise SystemExit("the credential file does not hold a collector credential")
    pin = parse_fingerprint(lines[1]) if len(lines) > 1 else None
    port = _port(lines[2]) if len(lines) > 2 else None
    return _credential(lines[0]), pin, port


def write_credential(path: Path, credential: str, fingerprint: str | None = None,
                     tls_port: int | None = None) -> None:
    """Replace the whole file at once, mode 600. The last two values are the
    controller's ``server_cert_fingerprint`` and ``tls_port``."""
    lines = [_credential(credential)]
    if fingerprint is not None:
        parse_fingerprint(fingerprint)
        lines.append(fingerprint.strip())
    if tls_port is not None:
        if fingerprint is None:
            raise SystemExit("a TLS port is stored only with a certificate fingerprint")
        lines.append(str(_port(str(tls_port))))
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    atomic_write_text(path, "".join(f"{line}\n" for line in lines), mode=0o600)
