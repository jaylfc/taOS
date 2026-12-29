# Screensaver settings

<!-- How a person's screensaver settings are kept on the controller. NOT compiled
into the agent manual (it is at its size limit); read it in the repo, the way
repo/19-screensaver-scene.md is. -->

Screensaver settings are one shared list, `shared/scene/settings.json`. The native page, the web page, the command and the API are made from that list. This package stores the rows kept for the signed-in person. Saving a row writes no activity event and starts no picture.

## Who can read and write

`GET /api/desktop/screensaver` and `PUT /api/desktop/screensaver` use the signed-in session. A member can save their own rows. The body is `{"key": "speed", "value": 60}`. The path, the body and the query carry no account id, so one session addresses only that person's rows. An admin session reads and writes that admin's own rows. The host token and an agent token are refused.

## What is stored

A row kept for the person (`kept` is `P`) whose kind is a choice, a percent or an object is written to the controller, one file per person. Rows kept on the device (`D`) and rows kept in the existing power file (`L`) appear in the same list, with the same defaults, and this API leaves them where they already live. `agents_shown` names the existing `activity_shown` mark. Those switches stay on `GET /api/activity/agents` and `PUT /api/activity/agents/{canonical_id}`.

## Defaults before a person saves

The password is required 15 minutes after the screensaver starts. The mouse looks around. While locked, the picture is movement without names. The three choices are movement without names, decoration only, and a still dark lock screen. Text in news cards is off. The clock is off. An agent without the `activity_shown` mark is absent from the picture.

A file that cannot be read is an error. The answer is not the defaults.

The guide for contributors is `docs/screensaver-settings.md`.
