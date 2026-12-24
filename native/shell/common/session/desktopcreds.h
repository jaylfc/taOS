// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The shared desktop sign-in file ($XDG_RUNTIME_DIR/taos/session, written by taos-session) as the
// shell components read it: the controller, the exact User-Agent the session is bound to, the session
// token and the CSRF token.
#include <QString>

namespace Taos::Shell {

/// What the session file holds (the Rust client's exported Session).
struct Credentials
{
    QString baseUrl, userAgent, session, csrf;
    bool valid() const { return !baseUrl.isEmpty() && !session.isEmpty() && !userAgent.isEmpty(); }
};
/// Reads and checks the file (owner only, mode 0600, not a symlink). Empty/invalid when absent or untrusted.
Credentials readCredentials(const QString &runtimeDir);

} // namespace Taos::Shell
