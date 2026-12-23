// SPDX-License-Identifier: AGPL-3.0-or-later
#include "manifest.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QUrl>

#include "placement.h"

using namespace Qt::StringLiterals;

namespace TaosAppGroups {

QStringList allowedHosts()
{
    return {u"edgedl.me.gvt1.com"_s,        u"us-central1-apt.pkg.dev"_s, u"packages.mozilla.org"_s,
            u"deb.opera.com"_s,             u"brave-browser-apt-release.s3.brave.com"_s,
            u"repo.vivaldi.com"_s,          u"deb.librewolf.net"_s,       u"dl.google.com"_s,
            u"update.librewolf.net"_s,      u"downloads.claude.ai"_s,     u"autoupdate.desktop.anaconda.com"_s,
            u"download.todesktop.com"_s};
}

QString allowedPathPrefix(const QString &host)
{
    // ToDesktop serves many publishers from one host; only ComfyUI Desktop's application id is accepted.
    return host == u"download.todesktop.com"_s ? u"/241130tqe9q3y/"_s : QString();
}

namespace {

bool fail(QString *e, const QString &m)
{
    if (e)
        *e = m;
    return false;
}

bool okId(const QString &s) { return QRegularExpression(u"^[a-z][a-z0-9-]{1,40}$"_s).match(s).hasMatch(); }
bool okPkg(const QString &s) { return QRegularExpression(u"^[a-z0-9][a-z0-9+.-]{1,80}$"_s).match(s).hasMatch(); }
bool okToken(const QString &s) { return QRegularExpression(u"^[A-Za-z0-9._+/:=-]{1,200}$"_s).match(s).hasMatch(); }

bool okUrl(const QString &s, QString *e, const QString &what)
{
    const QUrl u(s, QUrl::StrictMode);
    if (!u.isValid() || u.scheme() != u"https"_s || u.host().isEmpty() || !u.userInfo().isEmpty())
        return fail(e, u"%1 must be an https URL"_s.arg(what));
    if (!allowedHosts().contains(u.host()))
        return fail(e, u"%1 host %2 is not on the allowlist"_s.arg(what, u.host()));
    const QString prefix = allowedPathPrefix(u.host());
    if (!prefix.isEmpty() && (!u.path().startsWith(prefix) || u.path().contains(u".."_s)))
        return fail(e, u"%1 path is not the publisher's path on %2"_s.arg(what, u.host()));
    return true;
}

QStringList strList(const QJsonValue &v)
{
    QStringList l;
    for (const QJsonValue &x : v.toArray())
        l << x.toString();
    return l;
}

bool parseStep(const QJsonObject &o, const QString &appId, Step *s, QString *e)
{
    const QString op = o.value(u"op"_s).toString();
    s->op = op;
    s->args = o;
    if (op == u"apt-source"_s) {
        const QString name = o.value(u"name"_s).toString();
        if (!okId(name) || !okUrl(o.value(u"uri"_s).toString(), e, u"apt-source uri"_s))
            return e && !e->isEmpty() ? false : fail(e, u"apt-source needs a valid name"_s);
        if (!okUrl(o.value(u"key_url"_s).toString(), e, u"apt-source key_url"_s))
            return false;
        if (!QRegularExpression(u"^[0-9A-F]{40}$"_s).match(o.value(u"key_fingerprint"_s).toString()).hasMatch())
            return fail(e, u"apt-source key_fingerprint must be 40 upper case hex characters"_s);
        if (!okToken(o.value(u"suite"_s).toString()))
            return fail(e, u"apt-source suite is invalid"_s);
        if (!o.value(u"arch"_s).toString().isEmpty() && !QRegularExpression(u"^[a-z0-9]+( [a-z0-9]+)*$"_s).match(o.value(u"arch"_s).toString()).hasMatch())
            return fail(e, u"apt-source arch is invalid"_s);
        const QStringList comps = strList(o.value(u"components"_s));
        if (comps.isEmpty())
            return fail(e, u"apt-source needs components"_s);
        for (const QString &c : comps)
            if (!okToken(c))
                return fail(e, u"apt-source component is invalid"_s);
        return true;
    }
    if (op == u"apt-install"_s) {
        const QStringList p = strList(o.value(u"packages"_s));
        if (p.isEmpty())
            return fail(e, u"apt-install needs packages"_s);
        for (const QString &x : p)
            if (!okPkg(x))
                return fail(e, u"apt-install package name %1 is not allowed"_s.arg(x));
        return true;
    }
    if (op == u"download-tar"_s || op == u"download-deb"_s) {
        if (!okUrl(o.value(u"url"_s).toString(), e, op + u" url"_s))
            return false;
        if (!QRegularExpression(u"^[0-9a-f]{64}$"_s).match(o.value(u"sha256"_s).toString()).hasMatch())
            return fail(e, op + u" needs a sha256 (64 lower case hex characters)"_s);
        if (op == u"download-deb"_s && !okPkg(o.value(u"package"_s).toString()))
            return fail(e, u"download-deb needs the package name it installs"_s);
        if (op == u"download-tar"_s) {
            const QString dest = o.value(u"dest"_s).toString();
            if (dest != u"/opt/"_s + appId)
                return fail(e, u"download-tar dest must be /opt/%1"_s.arg(appId));
            const int strip = o.value(u"strip"_s).toInt(0);
            if (strip < 0 || strip > 2)
                return fail(e, u"download-tar strip must be 0 to 2"_s);
        }
        return true;
    }
    if (op == u"symlink"_s) {
        const QString t = o.value(u"target"_s).toString(), l = o.value(u"link"_s).toString();
        if (!t.startsWith(u"/opt/"_s + appId + u"/"_s) || t.contains(u".."_s) || t.contains(u' '))
            return fail(e, u"symlink target must be inside /opt/%1 and have no spaces"_s.arg(appId));
        if (!QRegularExpression(u"^/usr/local/bin/[a-z0-9][a-z0-9._-]{0,60}$"_s).match(l).hasMatch())
            return fail(e, u"symlink link must be /usr/local/bin/<name>"_s);
        return true;
    }
    if (op == u"etc-default"_s) {
        // /etc/default/<name>: the only way a recipe may tell a vendor package what to do at install time
        // (for example "do not register your own apt source"). Values are plain tokens, never shell.
        if (!okId(o.value(u"name"_s).toString()))
            return fail(e, u"etc-default needs a valid name"_s);
        const QJsonObject v = o.value(u"values"_s).toObject();
        if (v.isEmpty())
            return fail(e, u"etc-default needs values"_s);
        for (auto it = v.begin(); it != v.end(); ++it)
            if (!QRegularExpression(u"^[A-Z][A-Z0-9_]{0,60}$"_s).match(it.key()).hasMatch() || !it.value().isString()
                || !QRegularExpression(u"^[A-Za-z0-9._-]{1,60}$"_s).match(it.value().toString()).hasMatch())
                return fail(e, u"etc-default has an invalid entry"_s);
        return true;
    }
    if (op == u"remove-apt-source"_s) {
        // Takes out the apt source and unattended-upgrades file a vendor package writes in its postinst, so the vendor's
        // own unpinned source cannot change what runs. Only the two files named after the package, nothing else.
        if (!okPkg(o.value(u"name"_s).toString()))
            return fail(e, u"remove-apt-source needs the package name the vendor files are named after"_s);
        return true;
    }
    if (op == u"suid-helper"_s) {
        const QString p = o.value(u"path"_s).toString();
        if (!p.startsWith(u"/opt/"_s + appId + u"/"_s) || p.contains(u".."_s) || p.contains(u' '))
            return fail(e, u"suid-helper path must be inside /opt/%1 and have no spaces"_s.arg(appId));
        return true;
    }
    return fail(e, u"unknown recipe step \"%1\" (allowed: apt-source, apt-install, download-tar, download-deb, etc-default, remove-apt-source, symlink, suid-helper)"_s.arg(op));
}

} // namespace

bool urlAllowed(const QString &url, QString *why)
{
    QString e;
    const bool ok = okUrl(url, &e, u"url"_s);
    if (!ok && why)
        *why = e;
    return ok;
}

bool validMimeType(const QString &t)
{
    static const QRegularExpression scheme(u"\\Ax-scheme-handler/[a-z][a-z0-9+.-]{0,40}\\z"_s);
    static const QRegularExpression plain(u"\\A(application|audio|font|image|inode|message|model|multipart|text|video)/[A-Za-z0-9][A-Za-z0-9.+_-]{0,100}\\z"_s);
    return scheme.match(t).hasMatch() || plain.match(t).hasMatch();
}

bool parseManifest(const QByteArray &json, Manifest *out, QString *error)
{
    QJsonParseError pe;
    const QJsonDocument d = QJsonDocument::fromJson(json, &pe);
    if (!d.isObject())
        return fail(error, u"manifest is not a JSON object: %1"_s.arg(pe.errorString()));
    const QJsonObject o = d.object();
    Manifest m;
    m.raw = o;
    // Schema 2 adds the licence block (and may add more). An engine that only knows schema 1 refuses a schema 2
    // manifest, so an old engine can never skip the acceptance gate.
    m.schema = o.value(u"schema"_s).toInt();
    if (o.value(u"kind"_s).toString() != u"container-desktop-app"_s || (m.schema != 1 && m.schema != 2))
        return fail(error, u"manifest kind must be container-desktop-app, schema 1 or 2"_s);
    m.id = o.value(u"id"_s).toString();
    if (!okId(m.id))
        return fail(error, u"manifest id is invalid"_s);
    m.name = o.value(u"name"_s).toString();
    m.description = o.value(u"description"_s).toString();
    m.publisher = o.value(u"publisher"_s).toString();
    m.homepage = o.value(u"homepage"_s).toString();
    if (m.schema == 2) {
        const QJsonObject lic = o.value(u"licence"_s).toObject();
        m.licence = lic.value(u"name"_s).toString();
        m.licenceUrl = lic.value(u"url"_s).toString();
        const QString acc = lic.value(u"accept"_s).toString(u"required"_s);
        if (acc != u"required"_s && acc != u"none"_s)
            return fail(error, u"licence.accept must be required or none"_s);
        m.licenceRequired = acc == u"required"_s;
        if (!m.licenceUrl.startsWith(u"https://"_s))
            return fail(error, u"licence.url must be https"_s);
    } else {
        m.licence = o.value(u"licence"_s).toString();
    }
    const QJsonObject feed = o.value(u"update_feed"_s).toObject();
    if (!feed.isEmpty()) {
        if (feed.value(u"format"_s).toString() != u"vendor-downloads-v1"_s)
            return fail(error, u"update_feed format must be vendor-downloads-v1"_s);
        if (!okUrl(feed.value(u"url"_s).toString(), error, u"update_feed url"_s))
            return false;
        m.updateFeedUrl = feed.value(u"url"_s).toString();
    }
    m.package = o.value(u"package"_s).toString();
    if (!m.package.isEmpty() && !okPkg(m.package))
        return fail(error, u"package is not a valid package name"_s);
    for (const QJsonValue &v : o.value(u"data"_s).toArray()) {
        const QString d = v.toString();
        if (d.isEmpty() || d.startsWith(u'/') || d.contains(u".."_s) || d.contains(u'\n') || d.contains(u'\0') || d == u"."_s)
            return fail(error, u"data paths must be relative to the app's home, without .."_s);
        m.data << d;
    }
    m.version = o.value(u"version"_s).toString();
    m.termsNote = o.value(u"terms"_s).toObject().value(u"note"_s).toString();
    m.termsUrl = o.value(u"terms"_s).toObject().value(u"url"_s).toString();
    if (m.name.isEmpty() || m.description.isEmpty() || m.publisher.isEmpty() || m.licence.isEmpty() || m.termsNote.isEmpty())
        return fail(error, u"manifest needs name, description, publisher, licence and a terms note"_s);
    if (!m.homepage.startsWith(u"https://"_s))
        return fail(error, u"homepage must be https"_s);
    m.iconGlyph = o.value(u"icon"_s).toObject().value(u"glyph"_s).toString(u"app"_s);
    if (m.iconGlyph != u"code"_s && m.iconGlyph != u"browser"_s && m.iconGlyph != u"app"_s)
        return fail(error, u"icon glyph must be code, browser or app"_s);
    m.iconContainerPath = o.value(u"icon"_s).toObject().value(u"container_path"_s).toString();
    if (!m.iconContainerPath.isEmpty()
        && (!QRegularExpression(u"^/[A-Za-z0-9._/+-]+\\.(png|svg)$"_s).match(m.iconContainerPath).hasMatch() || m.iconContainerPath.contains(u".."_s)))
        return fail(error, u"icon.container_path must be an absolute .png or .svg path inside the container"_s);
    m.categories = strList(o.value(u"categories"_s));
    m.arch = strList(o.value(u"arch"_s));
    if (m.arch.isEmpty())
        return fail(error, u"manifest needs arch"_s);
    m.mimeTypes = strList(o.value(u"mime_types"_s));
    for (const QString &mt : m.mimeTypes)
        if (!validMimeType(mt))
            return fail(error, u"mime_types has an entry that is not a plain type (%1)"_s.arg(mt.left(40).replace(QRegularExpression(u"[^A-Za-z0-9/+._-]"_s), u"?"_s)));
    const QJsonObject limits = o.value(u"limits"_s).toObject();
    for (auto it = limits.begin(); it != limits.end(); ++it)
        if (it.key() != u"memory"_s)
            return fail(error, u"unknown limit \"%1\""_s.arg(it.key()));
    m.limitsMemory = limits.value(u"memory"_s).toString();
    if (!m.limitsMemory.isEmpty() && m.limitsMemory != u"none"_s && !validMemoryLimit(m.limitsMemory))
        return fail(error, u"limits.memory must look like 12GiB or 4096MiB, or be none"_s);
    const QJsonObject dg = o.value(u"default_group"_s).toObject();
    if (!dg.isEmpty()) {
        m.defaultGroup = dg.value(u"name"_s).toString();
        m.defaultGroupDisplay = dg.value(u"display_name"_s).toString();
        if (!QRegularExpression(u"^[a-z][a-z0-9-]{1,30}$"_s).match(m.defaultGroup).hasMatch() || m.defaultGroup == u"default"_s
            || m.defaultGroupDisplay.isEmpty() || m.defaultGroupDisplay.size() > 40 || m.defaultGroupDisplay.contains(QRegularExpression(u"[\\x00-\\x1f]"_s)))
            return fail(error, u"default_group needs a valid name (not \"default\") and a display name of at most 40 characters"_s);
    }
    const QJsonObject launch = o.value(u"launch"_s).toObject();
    m.launchArgv = strList(launch.value(u"argv"_s));
    m.launchEnv = launch.value(u"env"_s).toObject();
    if (m.launchArgv.isEmpty() || !m.launchArgv.first().startsWith(u'/'))
        return fail(error, u"launch.argv must be an argument list that starts with an absolute path"_s);
    for (const QString &a : m.launchArgv)
        if (a.contains(u'\n') || a.contains(u'\0'))
            return fail(error, u"launch.argv has a bad character"_s);
    for (auto it = m.launchEnv.begin(); it != m.launchEnv.end(); ++it)
        if (!QRegularExpression(u"^[A-Z][A-Z0-9_]{0,40}$"_s).match(it.key()).hasMatch() || !it.value().isString())
            return fail(error, u"launch.env has an invalid entry"_s);
    m.windowAppId = o.value(u"window"_s).toObject().value(u"app_id"_s).toString();
    if (m.windowAppId.isEmpty() || !okToken(m.windowAppId))
        return fail(error, u"window.app_id is required"_s);
    m.singleWindow = o.value(u"window"_s).toObject().value(u"single"_s).toBool();
    m.binary = o.value(u"binary"_s).toString();
    if (!m.binary.startsWith(u'/'))
        return fail(error, u"binary must be an absolute path the install leaves behind"_s);
    const QJsonObject g = o.value(u"grants"_s).toObject();
    static const QStringList known = {u"network"_s, u"gpu"_s, u"gpu-compute"_s, u"audio"_s, u"documents"_s, u"downloads"_s, u"nesting"_s, u"camera"_s, u"microphone"_s};
    for (auto it = g.begin(); it != g.end(); ++it)
        if (!known.contains(it.key()) || !it.value().isBool())
            return fail(error, u"unknown grant \"%1\""_s.arg(it.key()));
    m.grants.network = g.value(u"network"_s).toBool();
    m.grants.gpu = g.value(u"gpu"_s).toBool();
    m.grants.gpuCompute = g.value(u"gpu-compute"_s).toBool();
    m.grants.audio = g.value(u"audio"_s).toBool();
    m.grants.documents = g.value(u"documents"_s).toBool();
    m.grants.downloads = g.value(u"downloads"_s).toBool();
    m.grants.nesting = g.value(u"nesting"_s).toBool();
    m.grants.camera = g.value(u"camera"_s).toBool();
    m.grants.microphone = g.value(u"microphone"_s).toBool();
    const QJsonArray rec = o.value(u"recipe"_s).toArray();
    if (rec.isEmpty())
        return fail(error, u"manifest needs a recipe"_s);
    for (const QJsonValue &v : rec) {
        Step s;
        QString e;
        if (!parseStep(v.toObject(), m.id, &s, &e))
            return fail(error, e);
        m.recipe.append(s);
    }
    *out = m;
    return true;
}

QJsonObject manifestSummary(const Manifest &m)
{
    QJsonObject g;
    g[u"network"_s] = m.grants.network;
    g[u"gpu"_s] = m.grants.gpu;
    g[u"gpu_compute"_s] = m.grants.gpuCompute;
    g[u"audio"_s] = m.grants.audio;
    g[u"documents"_s] = m.grants.documents;
    g[u"downloads"_s] = m.grants.downloads;
    g[u"nesting"_s] = m.grants.nesting;
    g[u"camera"_s] = m.grants.camera;
    g[u"microphone"_s] = m.grants.microphone;
    QJsonObject o;
    o[u"id"_s] = m.id;
    o[u"name"_s] = m.name;
    o[u"type"_s] = u"container-desktop-app"_s;
    o[u"description"_s] = m.description;
    o[u"publisher"_s] = m.publisher;
    o[u"homepage"_s] = m.homepage;
    o[u"licence"_s] = m.licence;
    o[u"licence_url"_s] = m.licenceUrl;
    o[u"licence_required"_s] = m.licenceRequired;
    o[u"schema"_s] = m.schema;
    bool aptApp = false;
    for (const Step &st : m.recipe)
        if (st.op == u"apt-source"_s)
            aptApp = true;
    o[u"can_update"_s] = !m.package.isEmpty() && (aptApp || !m.updateFeedUrl.isEmpty());
    o[u"terms_note"_s] = m.termsNote;
    o[u"terms_url"_s] = m.termsUrl;
    o[u"version"_s] = m.version;
    o[u"icon_glyph"_s] = m.iconGlyph;
    o[u"categories"_s] = QJsonArray::fromStringList(m.categories);
    o[u"arch"_s] = QJsonArray::fromStringList(m.arch);
    o[u"window_app_id"_s] = m.windowAppId;
    o[u"grants"_s] = g;
    o[u"memory_limit"_s] = m.limitsMemory;
    if (!m.defaultGroup.isEmpty())
        o[u"default_group"_s] = QJsonObject{{u"name"_s, m.defaultGroup}, {u"display_name"_s, m.defaultGroupDisplay}};
    return o;
}

} // namespace TaosAppGroups
