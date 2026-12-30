"""Put this machine's own secrets back into a restored backup.

A backup holds the redaction marker where a secret stood. The secret this
machine has now is filled in only when the entry is still the same one: same
name AND same address (scheme, host, port, path). Otherwise an edited or
foreign backup could have a stored key sent to another server. An entry that
does not pass comes back without its secrets, and is reported by name.

An entry is an item of a list (a provider, an agent, a webhook) or a whole
top-level section. Everything is compared in redacted form, so the check
needs no secret and a rule that hides more later only asks for more.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from tinyagentos.backup_redaction import redact_config
from tinyagentos.log_redaction import PLACEHOLDER
from tinyagentos.secret_names import key_words
from tinyagentos.secret_scrub import without_marks

# A field under one of these words says where an entry's secrets are sent.
_ADDRESS_WORDS = frozenset({
    "url", "urls", "uri", "uris", "endpoint", "endpoints", "host", "hosts", "hostname",
    "address", "addr", "port", "path", "proxy", "gateway", "base", "domain", "server",
    "servers", "socket", "scheme", "protocol", "type", "kind", "provider", "command", "cmd",
    "args", "argv", "entrypoint", "image", "script",
})
_URL_HEAD_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*://[^/?#]*)([^?#]*)")

ABSENT = "not_on_this_machine"
MOVED = "address_changed"
CHANGED = "entry_changed"


@dataclass
class RestoreReport:
    """What came back without its secret: paths, and entries by name."""
    paths: list[str] = field(default_factory=list)
    entries: list[dict] = field(default_factory=list)

    def add(self, path: str, label: str, reason: str) -> None:
        self.paths.append(path)
        entry = {"entry": label, "reason": reason}
        if entry not in self.entries:
            self.entries.append(entry)

    def message(self) -> str:
        if not self.paths:
            return "Backup restored successfully"
        names = ", ".join(dict.fromkeys(e["entry"] for e in self.entries))
        text = ("Backup restored. A backup holds no keys or passwords, and some could not be "
                f"filled in from this machine. Enter them again for: {names}.")
        if any(e["reason"] == MOVED for e in self.entries):
            text += (" Where the address in the backup differs from the one used here, the stored "
                     "key was left out on purpose, so it is never sent to another server.")
        return text


@dataclass(frozen=True)
class _Entry:
    label: str
    refused: str = ""  # why its secrets stay out, empty when they may go back


def _has_marker(value: Any) -> bool:
    if isinstance(value, str):
        return PLACEHOLDER in value
    if isinstance(value, dict):
        return any(_has_marker(k) or _has_marker(v) for k, v in value.items())
    return isinstance(value, list) and any(_has_marker(v) for v in value)


def _norm(value: Any) -> str:
    """An address without its query; the case of scheme and host is no change."""
    text = str(value).strip()
    m = _URL_HEAD_RE.match(text)
    return m[1].lower() + m[2] if m else text


def _addresses(value: Any, path: tuple = (), named: bool = False) -> dict[tuple, str]:
    """Every field of a redacted entry that says where it points."""
    out: dict[tuple, str] = {}
    if isinstance(value, dict):
        for k, v in value.items():
            words = _ADDRESS_WORDS.intersection(key_words(str(k)))
            out.update(_addresses(v, (*path, str(k)), named or bool(words)))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out.update(_addresses(v, (*path, i), named))
    elif value not in (None, "") and (named or "://" in str(value)):
        out[path] = _norm(value)
    return out


def _unmasked(backup: Any, shown: Any) -> bool:
    """True when the backup holds a plain value where this machine hides one."""
    if isinstance(shown, str) and PLACEHOLDER in shown:
        return backup not in (None, "") and not _has_marker(backup)
    if isinstance(shown, dict) and isinstance(backup, dict):
        return any(_unmasked(backup.get(k), v) for k, v in shown.items())
    if isinstance(shown, list) and isinstance(backup, list):
        return any(_unmasked(b, v) for b, v in zip(backup, shown))
    return False


def _verdict(backup: Any, shown: Any) -> str:
    if _addresses(backup) != _addresses(shown):
        return MOVED
    return CHANGED if _unmasked(backup, shown) else ""


def _idents(item: dict) -> dict:
    return {k: item[k] for k in ("name", "id") if item.get(k) not in (None, "")}


def _pick(index: int, backup: list, live: list, shown: list) -> tuple[Any, Any, str]:
    """This machine's entry for a backup list item, and why not to use it."""
    item = backup[index]
    if isinstance(item, dict) and _idents(item):
        same = [i for i, sh in enumerate(shown[:len(live)])
                if isinstance(sh, dict) and _idents(sh) == _idents(item)]
        if not same:
            return None, None, ABSENT
        # Entries that look the same in every shown field go in order, each
        # used once. With another number of them nobody can say which is which.
        twins = [i for i in same if shown[i] == item]
        if twins:
            wanted = [i for i, b in enumerate(backup) if b == item]
            if len(twins) != len(wanted):
                return None, None, CHANGED
            i = twins[wanted.index(index)]
            return live[i], shown[i], ""
        # An edited item never takes the entry that another item stands for.
        free = [i for i in same if shown[i] not in backup]
        fits = [i for i in free if not _verdict(item, shown[i])]
        if len(fits) == 1:
            return live[fits[0]], shown[fits[0]], ""
        if fits:
            return None, None, CHANGED
        i = (free or same)[0]
        return live[i], shown[i], _verdict(item, shown[i]) or CHANGED
    # Nothing to know it by (webhooks): the whole list must look the same.
    if index < len(shown) and len(backup) == len(shown) and shown[index] == item:
        return live[index], shown[index], ""
    return None, None, CHANGED if shown else ABSENT


def _fill(backup: Any, live: Any, shown: Any, path: str, entry: _Entry, report: RestoreReport) -> Any:
    """*backup* with its markers filled from *live*; *shown* is *live* redacted."""
    if not _has_marker(backup):
        return backup
    if isinstance(backup, dict):
        pairs = {}
        if isinstance(live, dict) and isinstance(shown, dict):
            pairs = {s: (lk, lv, sv) for (lk, lv), (s, sv) in zip(live.items(), shown.items())}
        out = {}
        for k, v in backup.items():
            child = f"{path}.{k}" if path else str(k)
            real, lv, sv = pairs.get(k, (None, None, None))
            if _has_marker(k):
                if entry.refused or k not in pairs or _has_marker(real):
                    report.add(child, entry.label, entry.refused or CHANGED)
                    continue  # a key without its name says nothing
                k = real
            out[k] = _fill(v, lv, sv, child, entry, report)
        return out
    if isinstance(backup, list):
        live_l, shown_l = (live, shown) if isinstance(live, list) and isinstance(shown, list) else ([], [])
        if not any(isinstance(v, (dict, list)) for v in backup):
            if not entry.refused and backup == shown_l and not _has_marker(live_l):
                return live_l
            report.add(path, entry.label, entry.refused or (CHANGED if shown_l else ABSENT))
            rest = [without_marks(v) if _has_marker(v) else v for v in backup]
            return rest if any(rest) else []
        out_l = []
        for i, v in enumerate(backup):
            lv, sv, refused = _pick(i, backup, live_l, shown_l)
            label = entry.label
            if isinstance(v, dict) and _idents(v):
                own = str(next(iter(_idents(v).values())))
                label = f"{entry.label} / {own}" if entry.label else own
            out_l.append(_fill(v, lv, sv, f"{path}[{i}]", _Entry(label, entry.refused or refused), report))
        return out_l
    if not entry.refused and backup == shown and not _has_marker(live):
        return live  # this machine's own value, string or number
    report.add(path, entry.label, entry.refused or (CHANGED if shown not in (None, "") else ABSENT))
    return without_marks(backup)


def merge_config(backup: Any, live: Any) -> tuple[Any, RestoreReport]:
    """Fill the markers of a loaded *backup* config from the *live* one."""
    report = RestoreReport()
    if not isinstance(backup, dict):
        return backup, report
    live = live if isinstance(live, dict) else {}
    shown, _ = redact_config(live)

    def _plain(data: dict) -> dict:
        return {k: v for k, v in data.items() if not isinstance(v, (dict, list))}

    top = _verdict(_plain(backup), _plain(shown))
    out = {}
    pairs = {s: (lk, lv) for (lk, lv), s in zip(live.items(), shown)}
    for k, v in backup.items():
        name = str(k)
        real, lv = pairs.get(k, (k, None))
        sv = shown.get(k)
        if _has_marker(k) and (k not in pairs or _has_marker(real)):
            report.add(name, name, ABSENT)
            continue
        if isinstance(v, dict):
            refused = _verdict(v, sv) if isinstance(sv, dict) else ABSENT
        else:
            refused = "" if isinstance(v, list) else top
        out[real if _has_marker(k) else k] = _fill(v, lv, sv, name, _Entry(name, refused), report)
    return out, report


def merge_restored_config(staged: Path, live: Path) -> RestoreReport:
    """Fill the markers in the staged config.yaml from the live one, in place."""
    text = staged.read_text()
    if PLACEHOLDER not in text:
        return RestoreReport()
    current = (yaml.safe_load(live.read_text()) if live.exists() else None) or {}
    merged, report = merge_config(yaml.safe_load(text) or {}, current)
    staged.write_text(yaml.safe_dump(merged, sort_keys=False))
    return report
