// SPDX-License-Identifier: AGPL-3.0-or-later
// taos-appgroups engine: app groups (one Incus container + one grant set each) and the desktop apps installed into
// them. A plain library with no UI; the CLI, the Store and an agent all call this. See README.md.
#pragma once
#include <QJsonObject>
#include <QString>
#include <QStringList>
#include <functional>

#include "manifest.h"
#include "owner.h"

namespace TaosAppGroups {

// Exit codes (the CLI returns Result::exit).
enum Exit {
    ExitOk = 0,
    ExitFailed = 1,
    ExitUsage = 2,
    ExitNotFound = 3,
    ExitIncus = 4,     // incus missing, not reachable or not allowed for this person
    ExitRefused = 5,   // manifest invalid, architecture not supported, policy
    ExitStep = 6,      // an install step failed (the log path is in the error)
    ExitConflict = 7,  // already exists or in use
    ExitNoSession = 8, // run: no desktop session to show the window in
    ExitUnavailable = 9, // the chosen install target exists in the design but is not built yet
    ExitLicence = 10    // needs the person's own confirmation in the Store (a licence to accept, or an unverified update); what to confirm is in Result::data
};

struct Result {
    bool ok = true;
    int exit = ExitOk;
    QString error;
    QJsonObject data;
    static Result fail(int code, const QString &msg) { Result r; r.ok = false; r.exit = code; r.error = msg; return r; }
};

using Progress = std::function<void(const QJsonObject &)>;  // {event: step|detail, n, of, text}

constexpr const char *kDefaultGroup = "default";
constexpr const char *kDefaultContainer = "user-apps";
constexpr const char *kProfile = "user-apps";
constexpr const char *kDefaultDisplayName = "My apps";
// The memory cap a new group is made with, and the container setting that keeps a group's own cap while an app's ask
// replaces it.
constexpr const char *kDefaultMemory = "8GiB";
constexpr const char *kDefaultMemoryKey = "user.taos.default_memory";

struct InstallOptions {
    // The single-use nonce the Store minted when the person pressed "I agree" for this app's licence (action
    // licence.accept, subject = the app id). Empty: the install is refused with ExitLicence. Who accepted is taken from
    // the Store's answer, never from text the caller supplies.
    QString ownerNonce;
    // No --target was given: install into the group the manifest suggests (default_group), made if it is missing.
    bool useSuggestedGroup = false;
};

// Shell snippets the engine runs inside a container (public so the tests can run them on a real directory).
// Per-host lock and runtime files that must never travel with a moved profile: Chromium/Electron Singleton*, Firefox
// .parentlock and its "lock" symlink, and any socket file. Arguments: <home> <relative path>...
QString hostLockCleanupScript();
// Sets gtk-application-prefer-dark-theme in the app home's gtk-3.0 and gtk-4.0 settings.ini, keeping every other key.
// Arguments: <home> <0|1>
QString gtkDarkSettingScript();

class Engine {
public:
    Engine();
    Result ensureDefault(const Progress &p = {});
    Result groups();
    Result groupCreate(const QString &name, const Progress &p = {}, const QString &displayName = {});
    Result install(const QString &appId, const QString &group, const Progress &p = {}, const InstallOptions &opt = {});
    // Moves an installed app and its data to another group: staged install there, copy, verify, switch, then the old
    // data is renamed to a dated backup (never deleted) and the old copy of the app is removed. Refused while running.
    Result move(const QString &appId, const QString &toGroup, const Progress &p = {});
    // A person's own icon for an app (wins over the package's); `iconClear` goes back to the package's icon.
    Result iconSet(const QString &appId, const QString &file);
    Result iconClear(const QString &appId);
    // Records the person's acceptance of the licence the catalogue now names, for an app installed before licences were
    // recorded. Installs nothing and changes nothing else.
    Result acceptLicence(const QString &appId, const QString &ownerNonce);
    // The URL broker. Opens only web links (in the person's chosen browser: one for everything, or one for a group) and
    // the schemes that an installed app registers (sign-in callbacks, back to that app). A localhost sign-in callback
    // (redirect_uri=http://127.0.0.1:PORT) is forwarded from the browser's group to the app's group for that port only,
    // and closed again after the callback or a timeout.
    Result openUrl(const QString &url, const QString &fromGroup);
    Result browserGet();
    Result browserSet(const QString &appOrHost, const QString &group);   // group empty: for everything
    Result browserClear(const QString &group);
    Result backups();
    Result backupDelete(const QString &appId, const QString &stamp);
    // Looks for (checkOnly) or installs a newer version: from the app's apt source, or from the publisher's feed.
    // A newer version whose checksum only the download's own feed vouches for (not the manifest's pin, not a signed
    // source) is never installed silently: --check reports exactly what was and was not verified, and the install
    // needs the person's confirmation (ownerNonce: action update.unverified, subject <app>@<version>#<sha256>).
    Result update(const QString &appId, bool checkOnly, const Progress &p = {}, const QString &ownerNonce = {});
    // Placement (see placement.h): which graphics card an app gets and an optional memory cap for its group. `gpu` is a PCI
    // address or "auto"; `memory` is "12GiB", "4096MiB" or "none"; an empty string leaves that setting as it is. The
    // group's devices and limit are re-applied at once. `placementGet` with an empty id lists every setting and this computer's graphics cards.
    // `gpus` empty leaves the cards as they are; {"auto"} goes back to the default card.
    Result placementSet(const QString &appId, const QStringList &gpus, const QString &memory);
    Result placementClear(const QString &appId);
    Result placementGet(const QString &appId);
    Result remove(const QString &appId, bool purgeData, const Progress &p = {});
    Result list(bool available);
    Result catalog();
    Result status();
    // The session-start health check (`taos-appgroups health`): for every app group container, verify each session
    // socket device's connect socket; remove the ones whose socket is gone and re-apply the live session's Wayland and
    // audio devices (the audio one only when the group holds the audio grant and its pulse socket is live). Run at
    // session start (taos-kwin-session). Never removes a device it cannot prove is dead.
    Result health();
    // Rewrites the launcher entry and icon of every installed app (after a binary moved, or into another data home).
    Result syncLaunchers();
    // Session socket devices whose socket the caller cannot see: listed, and removed only with force (never automatic).
    Result devicesPrune(bool force);
    // Blocks until the app exits; the Result exit is the app's own exit code on success.
    Result run(const QString &appId, const QStringList &extraArgs);

    // Where things are (public for tests and the CLI).
    // --target group:<name> | host | worker:<name>. Fills *group for a group target; host and worker targets return
    // ExitUnavailable with the reason (never a silent fallback to a group).
    static Result parseTarget(const QString &target, bool acceptedHostWarning, QString *group);
    static QString dataRoot();
    static QString applicationsDir();
    static QString containerFor(const QString &group);
    static bool validGroupName(const QString &g);
    QStringList catalogDirs() const;

    struct Impl;  // public so the implementation's helpers can name it; not API
private:
    Result runRecipe(const Manifest &m, const QString &group, bool *created);
    Impl *d;
};

} // namespace TaosAppGroups
