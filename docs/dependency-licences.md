# Dependency licence inventory

taOS ships under AGPL-3.0-or-later only (`LICENSE`); there is no commercial
licence. A dependency is acceptable when its licence is compatible with
AGPL-3.0-or-later as shipped.

This file records the licences that needed a decision — not every transitive
package. Add a row whenever a new dependency is dual-licensed, is copyleft, or
offers an extra that would pull in something copyleft.

## Recorded elections

| Package | Licence | Election / decision |
| --- | --- | --- |
| `python-slugify` (core) | MIT | Accepted as-is. |
| `text-unidecode` (via `python-slugify`) | Artistic-1.0 **OR** GPL-2.0-or-later | **We elect the Artistic-1.0 arm.** It is permissive and compatible with the AGPL. This election is deliberate and must survive any dependency refresh. |
| `pypdf` (core) | BSD-3-Clause | Accepted as-is. Pure Python, permissive, no copyleft concerns. |
| `@excalidraw/excalidraw` | MIT | Accepted as-is. Core drawing engine. |
| `@excalidraw/mermaid-to-excalidraw` | MIT | Accepted as-is. Mermaid diagram conversion. |
| `python-docx` (library extra) | MIT | Accepted as-is. Optional DOCX processor dependency (taOS #128). |
| `python-pptx` (library extra) | MIT | Accepted as-is. Optional PPTX processor dependency (taOS #128). |
| `openpyxl` (library extra) | MIT | Accepted as-is. Optional XLSX processor dependency (taOS #128). |
| `defusedxml` (library extra) | PSF | Accepted as-is. Optional hardened XML parser for EPUB ingest (taOS #128). |
| `icalendar` (core) | BSD-2-Clause | Accepted as-is. Reads and checks calendar repeat rules. |
| `recurring-ical-events` (core) | LGPL-3.0-or-later | Accepted: compatible with AGPL-3.0-or-later. Expands repeating events; used unmodified as a separate package. |
| `x-wr-timezone` (via `recurring-ical-events`) | LGPL-3.0-or-later | Accepted: same decision as `recurring-ical-events`. |
| `tzdata` (via `icalendar`) | Apache-2.0 | Accepted as-is. IANA time zone data. |

## Blocked

| Package | Licence | Why |
| --- | --- | --- |
| `Unidecode` (i.e. the `python-slugify[unidecode]` extra) | GPL-2.0-or-later, **no permissive arm** | Kept out by choice: `text-unidecode` covers the need with a permissive licence, so there is no reason to ship a GPL-only transliterator. (It was a hard blocker while a commercial licence existed; under AGPL-only it is compatible, but the rule stays.) Never add the `unidecode` extra to `python-slugify`, and never depend on `Unidecode` directly. `python-slugify` uses `text-unidecode` when the extra is absent, which is what we want. |
| `tldraw` / `@tldraw/*` | Source-available; incompatible with AGPL s10 and COMMERCIAL-LICENSE | Removed in favour of Excalidraw (MIT). The source-available licence forbids commercial use and is incompatible with AGPL s10. Never re-add. |

`tests/test_config_slugify.py::TestTheGplUnidecodeIsNeverInstalled` enforces the
blocked row mechanically against `pyproject.toml` and `uv.lock`, so the rule
fails CI rather than relying on a reviewer noticing it.

## How `scripts/check_install_licences.py` classifies a licence

It reads PyPI classifiers (`License :: OSI Approved :: ...`), SPDX ids and SPDX
expressions. AND needs every operand allowed (a non-allowed operand blocks);
OR passes when one side is allowed; WITH is checked against a list of
permission-adding exceptions (Commons Clause blocks). Allowed: permissive
licences, LGPL, MPL-2.0, GPL-2.0-or-later, GPL-3.0, AGPL-3.0. Blocked:
GPL-2.0-only, proprietary or `LicenseRef-`, non-commercial, no-derivatives,
SSPL, BSL, Elastic. Anything else fails as `unknown-licence`; add it to the
table in the script (and here) once a person has decided it is acceptable.
