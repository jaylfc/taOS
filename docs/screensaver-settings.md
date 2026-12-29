# Screensaver settings

`shared/scene/settings.json` is the one list of screensaver rows. The native page, the web page, the command and the API are made from it. This package reads and writes the rows kept for the signed-in person. It does not draw, and it does not start a picture.

## The list

The file is version 1. `search_words` are `screensaver`, `idle picture`, `live wallpaper`, `visualiser`. Each row has `key`, `words`, `line`, `group`, `kind`, `choices`, `default`, `kept`, and sometimes `note`.

`kept` is where the value lives:

- `P`: the person, on the controller. This API stores these.
- `D`: this device. Listed here, stored with the device.
- `L`: the existing power file. Listed here, stored with power.
- empty: a button or a status line. Listed, not a stored value.

Kinds: `choice`, `percent`, `time_range`, `actions`, `status`, `agent_list`, `object`. A choice is a list of `{value, words}`. A percent is `{min, max, step, unit}`. On and off are the strings `on` and `off`.

Search words, groups and the order of the rows are part of the list. A page or a command that invents its own copy will drift.

## API

`GET /api/desktop/screensaver` returns the list plus `value` and `writable` on every row. `value` is the person's saved value when this API stores that row, otherwise the default from the list.

`PUT /api/desktop/screensaver` takes `{"key": "speed", "value": 60}`. A member's session is enough. The body has no account id. An unknown key is refused. A value outside the choices is refused, including a boolean where the choice is a number. Rows that this API does not store are refused, including device rows, power rows, and `agents_shown`.

The route is `tinyagentos/routes/screensaver.py`. It is mounted from `tinyagentos/routes/lock_settings.py` so a member can write it. The desktop router's writes are for an admin. The write uses the session CSRF check.

## Store

`tinyagentos/screensaver_store.py` keeps one JSON file per person under the controller data directory, `screensaver/<user id>.json`, shape `{"v": 1, "values": {...}}`. The directory is mode `0700` and the file is mode `0600`. The write is atomic. A missing file means nothing is saved yet. A file that cannot be parsed, or that has the wrong shape, is an error (HTTP 500). The response does not fill in the defaults, and it does not include a filesystem path.

`agents_shown` points at the `activity_shown` mark. Switches stay on `tinyagentos/routes/activity_agents.py`.

## Defaults named by the design

Password: 15 minutes (`require_password` default `"15"`). Mouse: looks around. While locked: movement without names, and exactly three choices. Text in news cards: off. Clock: off. Scene: Neurons, with Drift as the other built-in. Brightness 70, speed 100, glow 70, trails 60, dust 50. The screensaver row defaults to on for a new desktop, and its note says an existing install, a phone and a server stay off until the person chooses. This package does not turn a picture on.

## Rules that hold here

A save is not recorded as activity. An agent without `activity_shown` is absent from the picture. Names and text stay off while the view is locked: the while-locked default is movement without names, and text defaults to off.

Preview and Back to defaults are rows in the list. Starting, stopping and clearing are later packages.
