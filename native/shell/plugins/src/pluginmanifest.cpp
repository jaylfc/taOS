// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pluginmanifest.h"

#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QRegularExpression>

namespace {
const QRegularExpression kIdRe(QStringLiteral("^[a-z][a-z0-9-]*(\\.[a-z][a-z0-9-]*)+$"));
const QRegularExpression kActionRe(QStringLiteral("^[a-z][A-Za-z0-9]{0,39}$"));
const QRegularExpression kKeyRe(QStringLiteral("^[A-Za-z][A-Za-z0-9_]{0,39}$"));
const QRegularExpression kApiRe(QStringLiteral("^(\\d+)\\.(\\d+)$"));

QString str(const QJsonObject &o, const char *k) { return o.value(QLatin1String(k)).toString(); }

// One declarative widget: known type, its fields present, its action declared, keys well formed.
void checkWidget(const QJsonObject &w, const QVariantMap &actions, const QString &where, QStringList &errors) {
    const QString type = str(w, "type");
    const QString at = QStringLiteral("%1: %2").arg(where, type.isEmpty() ? QStringLiteral("widget") : type);
    auto needKey = [&](const char *field, bool optional = false) {
        const QJsonValue v = w.value(QLatin1String(field));
        if (v.isUndefined() && optional) return;
        if (!v.isString() || !kKeyRe.match(v.toString()).hasMatch())
            errors << QStringLiteral("%1: \"%2\" must name a state key").arg(at, QLatin1String(field));
    };
    // Every plugin-supplied text has a ceiling: a label fits a control, a note fits two lines.
    auto needText = [&](const char *field, bool optional = false, int max = 40) {
        const QJsonValue v = w.value(QLatin1String(field));
        if (v.isUndefined() && optional) return;
        if (!v.isString() || v.toString().isEmpty() || v.toString().size() > max)
            errors << QStringLiteral("%1: \"%2\" must be a text of 1 to %3 characters").arg(at, QLatin1String(field)).arg(max);
    };
    auto needAction = [&]() {
        const QString a = str(w, "action");
        if (!actions.contains(a)) errors << QStringLiteral("%1: action \"%2\" is not declared in \"actions\"").arg(at, a);
    };
    if (w.contains(QStringLiteral("visibleIf")) && (!w.value(QStringLiteral("visibleIf")).isString() || str(w, "visibleIf").size() > 80))
        errors << QStringLiteral("%1: \"visibleIf\" must be a text").arg(at);
    if (type == QLatin1String("status")) {
        needText("text", false, 160);
    } else if (type == QLatin1String("battery")) {
        const QJsonArray cells = w.value(QStringLiteral("cells")).toArray();
        if (cells.isEmpty() || cells.size() > 3) errors << QStringLiteral("%1: 1 to 3 \"cells\"").arg(at);
        for (const QJsonValue &c : cells) {
            const QJsonObject o = c.toObject();
            if (str(o, "label").isEmpty() || str(o, "label").size() > 20 || !kKeyRe.match(str(o, "level")).hasMatch())
                errors << QStringLiteral("%1: each cell needs a label and a level key").arg(at);
            if (o.contains(QStringLiteral("charging")) && !kKeyRe.match(str(o, "charging")).hasMatch())
                errors << QStringLiteral("%1: \"charging\" must name a state key").arg(at);
        }
    } else if (type == QLatin1String("segmented")) {
        needText("label");
        needKey("current");
        needKey("pending", true);
        const QJsonValue opts = w.value(QStringLiteral("options"));
        if (!(opts.isString() && kKeyRe.match(opts.toString()).hasMatch()) && !(opts.isArray() && !opts.toArray().isEmpty() && opts.toArray().size() <= 6))
            errors << QStringLiteral("%1: \"options\" must be a state key or a list of 1 to 6").arg(at);
        for (const QJsonValue &o : opts.toArray()) {
            const QString value = o.isString() ? o.toString() : o.toObject().value(QStringLiteral("value")).toString();
            const QString label = o.isString() ? value : o.toObject().value(QStringLiteral("label")).toString();
            if (value.isEmpty() || value.size() > 40 || label.isEmpty() || label.size() > 20 || o.toObject().value(QStringLiteral("name")).toString().size() > 60)
                errors << QStringLiteral("%1: each option needs a value (up to 40), a label (up to 20) and at most a 60-character name").arg(at);
        }
        if (w.contains(QStringLiteral("labels")) && !w.value(QStringLiteral("labels")).isObject())
            errors << QStringLiteral("%1: \"labels\" must be an object").arg(at);
        const QJsonObject labels = w.value(QStringLiteral("labels")).toObject();
        if (labels.size() > 12) errors << QStringLiteral("%1: at most 12 labels").arg(at);
        for (auto it = labels.begin(); it != labels.end(); ++it) {
            const QJsonObject l = it.value().toObject();
            if (it.key().isEmpty() || it.key().size() > 40 || !it.value().isObject() || str(l, "label").isEmpty() || str(l, "label").size() > 20
                || str(l, "name").size() > 60)
                errors << QStringLiteral("%1: label \"%2\" needs a label of up to 20 characters (and a name of up to 60)").arg(at, it.key().left(40));
        }
        needAction();
    } else if (type == QLatin1String("toggle")) {
        needText("title", false, 40);
        needText("note", true, 60);
        needKey("bind");
        needAction();
    } else if (type == QLatin1String("rename")) {
        needText("label", false, 20);
        needKey("bind");
        needAction();
    } else if (type == QLatin1String("button")) {
        needText("label", false, 20);
        needAction();
    } else {
        errors << QStringLiteral("%1: unknown widget type").arg(at);
    }
}

QVariantList section(const QJsonObject &point, const QVariantMap &actions, const QString &where, QStringList &errors) {
    const QJsonValue v = point.value(QStringLiteral("section"));
    if (!v.isArray() || v.toArray().isEmpty()) {
        errors << QStringLiteral("%1: \"section\" must be a non-empty list of widgets").arg(where);
        return {};
    }
    if (v.toArray().size() > 24) errors << QStringLiteral("%1: at most 24 widgets").arg(where);
    for (const QJsonValue &w : v.toArray()) checkWidget(w.toObject(), actions, where, errors);
    return v.toArray().toVariantList();
}
}  // namespace

QString PluginApi::engineBusName(const QString &pluginId) { return QStringLiteral("org.taos.plugin.") + pluginId; }
bool PluginApi::validId(const QString &id) { return id.size() <= 100 && kIdRe.match(id).hasMatch(); }

QStringList PluginApi::systemPackageDirs() {
    const QString env = qEnvironmentVariable("TAOS_PLUGIN_PACKAGES");
    if (!env.isEmpty()) return env.split(QLatin1Char(':'), Qt::SkipEmptyParts);
    return {QCoreApplication::applicationDirPath() + QStringLiteral("/../share/taos/plugin-packages"),
            QStringLiteral("/usr/local/share/taos/plugin-packages"), QStringLiteral("/usr/share/taos/plugin-packages")};
}

bool PluginApi::isFirstParty(const QString &packageDir) {
    const QString pkg = QFileInfo(packageDir).canonicalFilePath();
    if (pkg.isEmpty()) return false;
    for (const QString &d : systemPackageDirs()) {
        const QString root = QFileInfo(d).canonicalFilePath();
        if (!root.isEmpty() && QFileInfo(pkg).absolutePath() == root) return true;
    }
    return false;
}

bool DeviceMatcher::matches(const QStringList &deviceUuids, const QString &deviceModalias) const {
    for (const QString &u : uuids)
        for (const QString &d : deviceUuids)
            if (u.compare(d, Qt::CaseInsensitive) == 0) return true;
    for (const QString &m : modalias)
        if (!m.isEmpty() && deviceModalias.startsWith(m, Qt::CaseInsensitive)) return true;
    return false;
}

DeviceMatcher DeviceMatcher::fromJson(const QJsonObject &o) {
    DeviceMatcher m;
    for (const QJsonValue &v : o.value(QStringLiteral("uuids")).toArray()) m.uuids << v.toString().toLower();
    for (const QJsonValue &v : o.value(QStringLiteral("modalias")).toArray()) m.modalias << v.toString();
    return m;
}

PluginManifest PluginManifest::parse(const QByteArray &json, const QString &dir) {
    PluginManifest m;
    QJsonParseError pe;
    const QJsonDocument doc = QJsonDocument::fromJson(json, &pe);
    if (!doc.isObject()) {
        m.errors << QStringLiteral("manifest.json is not a JSON object (%1)").arg(pe.errorString());
        return m;
    }
    const QJsonObject o = doc.object();
    if (o.value(QStringLiteral("schemaVersion")) != QJsonValue(1)) m.errors << QStringLiteral("schemaVersion must be the number 1");
    m.id = str(o, "id");
    if (!PluginApi::validId(m.id)) m.errors << QStringLiteral("id \"%1\" is not a reverse-DNS id (like org.example.thing)").arg(m.id);
    m.name = str(o, "name");
    if (m.name.isEmpty() || m.name.size() > 120) m.errors << QStringLiteral("name is missing or longer than 120 characters");
    m.version = str(o, "version");
    if (m.version.isEmpty() || m.version.size() > 64) m.errors << QStringLiteral("version is missing");
    m.author = str(o, "author");
    if (m.author.size() > 80) m.errors << QStringLiteral("author is longer than 80 characters");
    m.description = str(o, "description");
    if (m.description.size() > 500) m.errors << QStringLiteral("description is longer than 500 characters");
    if (str(o, "license").size() > 80) m.errors << QStringLiteral("license is longer than 80 characters");
    m.license = str(o, "license");
    m.taosApi = str(o, "taos_api");
    m.icon = str(o, "icon");
    if (!m.icon.isEmpty()) {
        const QString clean = QDir::cleanPath(m.icon);
        if (QDir::isAbsolutePath(m.icon) || clean != m.icon || clean.startsWith(QLatin1String("..")) || !(m.icon.endsWith(QLatin1String(".svg")) || m.icon.endsWith(QLatin1String(".png"))))
            m.errors << QStringLiteral("icon must be an .svg or .png inside the plugin folder");
        else if (!dir.isEmpty()) {
            const QFileInfo fi(dir + QLatin1Char('/') + m.icon);
            if (fi.isSymLink() || !fi.isFile()) m.errors << QStringLiteral("icon \"%1\" is not a file in the plugin folder").arg(m.icon);
        }
    }
    const auto api = kApiRe.match(m.taosApi);
    if (api.hasMatch()) {
        m.apiMajor = api.captured(1).toInt();
        m.apiMinor = api.captured(2).toInt();
    } else {
        m.errors << QStringLiteral("taos_api must be like \"1.0\"");
    }
    // Nothing is verified yet, so nothing may claim to be signed: "local" is the only accepted value.
    m.signature = o.value(QStringLiteral("signature")).toString();
    if (m.signature != QLatin1String("local"))
        m.errors << QStringLiteral("signature must be \"local\": plugin signing does not exist yet, so no package may claim a signature");

    // actions: what faces and agents may ask the engine to do
    const QJsonObject acts = o.value(QStringLiteral("actions")).toObject();
    if (acts.size() > 16) m.errors << QStringLiteral("at most 16 actions");
    for (auto it = acts.begin(); it != acts.end(); ++it) {
        const QString type = it.value().toString();
        if (!kActionRe.match(it.key()).hasMatch() || !(type.isEmpty() || type == QLatin1String("s") || type == QLatin1String("b") || type == QLatin1String("i")))
            m.errors << QStringLiteral("action \"%1\" must be a camelCase name with type \"\", \"s\", \"b\" or \"i\"").arg(it.key());
        else
            m.actions.insert(it.key(), type);
    }
    // grants: asked for, shown before install
    if (o.value(QStringLiteral("grants")).toArray().size() > 8) m.errors << QStringLiteral("at most 8 grants");
    for (const QJsonValue &g : o.value(QStringLiteral("grants")).toArray()) {
        const QJsonObject go = g.toObject();
        if (!PluginApi::grants().contains(str(go, "id")) || str(go, "why").isEmpty() || str(go, "why").size() > 160)
            m.errors << QStringLiteral("grant \"%1\" is unknown or has no \"why\"").arg(str(go, "id"));
        m.grants << go.toVariantMap();
    }
    // engine: a program inside the plugin folder
    const QJsonObject eng = o.value(QStringLiteral("engine")).toObject();
    if (!eng.isEmpty()) {
        m.engineExec = str(eng, "exec");
        for (const QJsonValue &a : eng.value(QStringLiteral("args")).toArray()) m.engineArgs << a.toString().left(200);
        if (m.engineArgs.size() > 8) m.errors << QStringLiteral("engine: at most 8 args");
        const QString clean = QDir::cleanPath(m.engineExec);
        if (m.engineExec.isEmpty() || QDir::isAbsolutePath(m.engineExec) || clean.startsWith(QLatin1String("..")) || clean != m.engineExec
            || m.engineExec.contains(QLatin1Char('\\')))
            m.errors << QStringLiteral("engine.exec must be a plain path inside the plugin folder");
        else if (!dir.isEmpty()) {
            const QFileInfo fi(dir + QLatin1Char('/') + m.engineExec);
            if (fi.isSymLink() || !fi.isFile() || !fi.isExecutable())
                m.errors << QStringLiteral("engine.exec \"%1\" is not an executable file in the plugin folder").arg(m.engineExec);
        }
    }
    // extension points
    for (const QJsonValue &v : o.value(QStringLiteral("extends")).toArray()) {
        const QString p = v.toString();
        if (PluginApi::points().contains(p)) m.extends << p;
        else m.unknownPoints << p;
    }
    if (m.extends.isEmpty() && m.unknownPoints.isEmpty()) m.errors << QStringLiteral("extends lists no extension point");
    if (m.hasPoint(QStringLiteral("audio.device"))) {
        const QJsonObject p = o.value(QStringLiteral("audio.device")).toObject();
        m.match = DeviceMatcher::fromJson(p.value(QStringLiteral("match")).toObject());
        if (m.match.isEmpty()) m.errors << QStringLiteral("audio.device: \"match\" needs uuids or modalias");
        m.deviceSection = section(p, m.actions, QStringLiteral("audio.device"), m.errors);
        m.deviceGlyph = str(p, "glyph");
        if (!m.deviceGlyph.isEmpty() && !QStringList{QStringLiteral("earbuds"), QStringLiteral("headphones"), QStringLiteral("speaker")}.contains(m.deviceGlyph))
            m.errors << QStringLiteral("audio.device: glyph must be earbuds, headphones or speaker");
        m.deviceSummary = str(p, "summary");
        if (m.deviceSummary.size() > 60 || str(p, "summaryIf").size() > 80) m.errors << QStringLiteral("audio.device: summary is longer than 60 characters");
        m.deviceSummaryIf = str(p, "summaryIf");
    }
    if (m.hasPoint(QStringLiteral("settings.panel"))) {
        const QJsonObject p = o.value(QStringLiteral("settings.panel")).toObject();
        m.settingsTitle = str(p, "title");
        m.settingsPage = str(p, "page");
        m.settingsVisibleIf = str(p, "visibleIf");
        if (m.settingsTitle.size() > 40) m.errors << QStringLiteral("settings.panel: title is longer than 40 characters");
        if (m.settingsTitle.isEmpty() || !QStringList{QStringLiteral("network"), QStringLiteral("sound")}.contains(m.settingsPage))
            m.errors << QStringLiteral("settings.panel: needs a title and a page (network or sound)");
        m.settingsSection = section(p, m.actions, QStringLiteral("settings.panel"), m.errors);
    }
    if ((m.hasPoint(QStringLiteral("audio.device")) || m.hasPoint(QStringLiteral("settings.panel"))) && m.engineExec.isEmpty())
        m.errors << QStringLiteral("audio.device and settings.panel need an engine to talk to");
    return m;
}

PluginManifest PluginManifest::load(const QString &dir) {
    QFile f(dir + QStringLiteral("/manifest.json"));
    if (QFileInfo(f.fileName()).isSymLink() || !f.open(QIODevice::ReadOnly)) {
        PluginManifest m;
        m.errors << QStringLiteral("no readable manifest.json");
        return m;
    }
    return parse(f.read(256 * 1024), dir);
}
