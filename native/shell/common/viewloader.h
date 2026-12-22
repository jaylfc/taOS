// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QVariantMap>

class QQuickView;
class QUrl;

namespace taos {

// Load qml into a shell window with that window's own `FormFactor` in its context. Use it instead of
// QQuickView::setSource: the shell's singletons are instances, which QML allows in one engine only, so the
// windows of a program share an engine and what differs per window has to live in a context per window.
// `props` are the root item's initial properties. On failure it returns false with the view empty; the errors
// go to `errors` when given, else they are printed as "<what>: ...".
bool loadView(QQuickView *view, const QUrl &qml, const char *what, const QVariantMap &props = {}, QString *errors = nullptr);

}  // namespace taos
