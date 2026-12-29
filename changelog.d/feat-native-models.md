- Replaced the separate native Providers app with the unified native Models app (`my.taos.models`, `taos-models`) with three pages: On your computers, Cloud services, and Offline model.
- Kept backwards-compatible links for `my.taos.providers` (`NoDisplay=true`) and `taos-providers` so they open Models on Cloud services with a single icon in the launcher.
- Models, order of a provider: the window now shows what the controller reports after saving. A controller that cannot change the order yet (before #5186) is named as such instead of looking like success, and a number outside 1 to 999 says what is wanted.
- Models, keys: replacing a key that other providers also use now gives only this provider the new one, unless "Change it for them too" is switched on. Agents: `ProvidersEngine::replaceKey(name, key, everyone)`.
- Models, downloads: running downloads keep the order they started in, and Retry is offered only when the model of the download is known.
- Models: a message, a running check or an open sheet of one provider no longer stays under the next one; accepting the offline model licence is no longer shown as an error when the controller's answer is only short; "Add a computer" says when Cluster cannot be opened.
- Upgrades over the separate Providers app remove its old program once Models is installed.

