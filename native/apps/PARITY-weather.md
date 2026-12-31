# Parity: native Weather

Sources of truth: the web app (`desktop/src/apps/weather/*` on `dev`) and the shell's
weather cache (`native/shell/weather/taos-weather-cache`).

| Web feature | Native | Notes |
| --- | --- | --- |
| Weather codes to icons and labels | done | `WeatherModel::iconForCode` / `textForCode` in `src/weathermodel.cpp`; icons in `WeatherIcon.qml`. |
| Current temperature, condition, place | done | `WeatherEngine` in `src/weatherengine.cpp`, with current conditions and 7-day forecast from Open-Meteo. |
| Search for a town or city | done | Open-Meteo geocoding search with 300 ms debounce. |
| 7-day forecast | done | Daily forecast from Open-Meteo. |
| Set as home / recent locations | done | Home and recent places stored in preferences and locally. |
| Unit toggles | done | Temperature and wind unit toggles stored in preferences and locally. |
| Offline: last forecast with fetch time | done | Last forecast cached locally and shown with fetch time when offline. |
| Loading state | done | `WeatherEngine::loading`. |
| No place chosen | done | Empty state before a place is selected. |
| Damaged kept forecast | done | Checked like a fresh answer; a damaged file counts as none. |
| Opens on the forecast (phone) | native only | With a home place set, the phone view starts on its forecast; Back leads to the places. |
| Fresh while open | native only | The open window asks again every 15 minutes. |
| Error with retry | done | Search and forecast errors show "Try again". |
| Signed out | done | Place and units are kept on this computer. |
| Very long place name | done | Clipped to 48 characters. |
