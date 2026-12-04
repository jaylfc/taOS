// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pluginfaces.h"

#include <QDBusArgument>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusVariant>
#include <QRegularExpression>

#include "pluginsupervisor.h"

namespace {
QVariant unwrap(const QVariant &v) {
    if (v.metaType() == QMetaType::fromType<QDBusVariant>()) return unwrap(v.value<QDBusVariant>().variant());
    return v;
}
QVariantMap toMap(const QVariant &v) {
    const QVariant u = unwrap(v);
    if (u.metaType() == QMetaType::fromType<QDBusArgument>()) return qdbus_cast<QVariantMap>(u.value<QDBusArgument>());
    return u.toMap();
}
// Engine values in plain Qt types: lists of text stay lists, anything else stays as sent.
QVariantMap normalise(const QVariantMap &raw) {
    QVariantMap s;
    for (auto it = raw.cbegin(); it != raw.cend(); ++it) {
        QVariant x = unwrap(it.value());
        if (x.metaType() == QMetaType::fromType<QDBusArgument>()) {
            const QDBusArgument a = x.value<QDBusArgument>();
            x = a.currentType() == QDBusArgument::ArrayType ? QVariant(qdbus_cast<QStringList>(a)) : QVariant();
        }
        s.insert(it.key(), x);
    }
    return s;
}
void call(const QDBusConnection &bus, const QString &svc, const QString &path, const QString &iface, const QString &method,
          const QVariantList &args, QObject *ctx, std::function<void(const QDBusMessage &)> done) {
    QDBusMessage m = QDBusMessage::createMethodCall(svc, path, iface, method);
    m.setArguments(args);
    auto *w = new QDBusPendingCallWatcher(QDBusConnection(bus).asyncCall(m, 10000), ctx);
    QObject::connect(w, &QDBusPendingCallWatcher::finished, ctx, [w, done] {
        const QDBusMessage r = w->reply();
        w->deleteLater();
        if (done) done(r);
    });
}
}  // namespace

// ---- PluginFace -----------------------------------------------------------

PluginFace::PluginFace(const PluginManifest &m, const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_m(m), m_bus(bus), m_watcher(PluginApi::engineBusName(m.id), bus, QDBusServiceWatcher::WatchForOwnerChange) {
    connect(&m_watcher, &QDBusServiceWatcher::serviceRegistered, this, &PluginFace::fetch);
    connect(&m_watcher, &QDBusServiceWatcher::serviceUnregistered, this, [this] {
        m_available = false;
        ++m_rev;
        emit stateChanged();
    });
    if (m_bus.isConnected()) {
        m_bus.connect(PluginApi::engineBusName(m.id), PluginApi::enginePath(), PluginApi::engineInterface(), QStringLiteral("StateChanged"),
                      this, SLOT(onState(QVariantMap)));
        fetch();
    }
}

void PluginFace::fetch() {
    if (!m_bus.isConnected()) return;
    call(m_bus, PluginApi::engineBusName(m_m.id), PluginApi::enginePath(), PluginApi::engineInterface(), QStringLiteral("GetState"), {}, this,
         [this](const QDBusMessage &r) {
             if (r.type() == QDBusMessage::ErrorMessage) {
                 if (m_available) { m_available = false; ++m_rev; emit stateChanged(); }
                 return;
             }
             onState(toMap(r.arguments().value(0)));
         });
}

void PluginFace::onState(const QVariantMap &s) {
    m_available = true;
    applyState(normalise(s));
}

void PluginFace::applyState(const QVariantMap &s) {
    const QString oldError = m_state.value(QStringLiteral("error")).toString();
    m_state = s;
    if (!m_bus.isConnected()) m_available = true;  // fed by hand
    ++m_rev;
    emit stateChanged();
    const QString e = s.value(QStringLiteral("error")).toString();
    if (!e.isEmpty() && e != oldError) setError(e);
}

QString PluginFace::str(const QString &key) const {
    const QVariant v = m_state.value(key);
    return v.canConvert<QString>() && v.metaType() != QMetaType::fromType<QVariantMap>() ? v.toString().left(200) : QString();
}

int PluginFace::num(const QString &key, int fallback) const {
    bool ok = false;
    const int n = m_state.value(key).toInt(&ok);
    return ok ? n : fallback;
}

bool PluginFace::flag(const QString &key) const {
    const QVariant v = m_state.value(key);
    return v.metaType() == QMetaType::fromType<bool>() ? v.toBool() : false;
}

QStringList PluginFace::list(const QString &key) const {
    const QVariant v = m_state.value(key);
    if (v.metaType() == QMetaType::fromType<QStringList>()) return v.toStringList().mid(0, 12);
    if (v.metaType() == QMetaType::fromType<QVariantList>()) {
        QStringList out;
        for (const QVariant &x : v.toList()) if (x.canConvert<QString>()) out << x.toString();
        return out.mid(0, 12);
    }
    return {};
}

bool PluginFace::test(const QString &expr) const {
    const QString e = expr.trimmed();
    if (e.isEmpty()) return true;
    const int ne = e.indexOf(QLatin1String("!=")), eq = e.indexOf(QLatin1String("=="));
    if (ne > 0) return str(e.left(ne).trimmed()) != e.mid(ne + 2).trimmed();
    if (eq > 0) return str(e.left(eq).trimmed()) == e.mid(eq + 2).trimmed();
    if (e.startsWith(QLatin1Char('!'))) return !flag(e.mid(1).trimmed());
    return flag(e);
}

QString PluginFace::fill(const QString &tpl) const {
    static const QRegularExpression re(QStringLiteral("\\{([A-Za-z][A-Za-z0-9_]{0,39})\\}"));
    QString out;
    int last = 0;
    auto it = re.globalMatch(tpl);
    while (it.hasNext()) {
        const auto m = it.next();
        out += tpl.mid(last, m.capturedStart() - last) + str(m.captured(1));
        last = m.capturedEnd();
    }
    return out + tpl.mid(last);
}

void PluginFace::invoke(const QString &action, const QVariant &value) {
    clearError();
    if (!m_m.actions.contains(action)) { setError(tr("%1 has no action \"%2\".").arg(m_m.name, action)); return; }
    const QString type = m_m.actions.value(action).toString();
    QVariant arg = type == QLatin1String("b") ? QVariant(value.toBool()) : type == QLatin1String("i") ? QVariant(value.toInt())
                 : type == QLatin1String("s") ? QVariant(value.toString()) : QVariant(QString());
    if (!m_bus.isConnected()) { setError(tr("%1 is not running.").arg(m_m.name)); return; }
    call(m_bus, PluginApi::engineBusName(m_m.id), PluginApi::enginePath(), PluginApi::engineInterface(), QStringLiteral("Invoke"),
         {action, QVariant::fromValue(QDBusVariant(arg))}, this, [this](const QDBusMessage &r) {
             if (r.type() == QDBusMessage::ErrorMessage)
                 setError(r.errorMessage().isEmpty() ? tr("%1 did not answer.").arg(m_m.name) : r.errorMessage().left(300));
         });
}

void PluginFace::ensure() {
    if (!m_bus.isConnected() || m_available) return;
    call(m_bus, PluginHostService::service(), PluginHostService::path(), PluginHostService::iface(), QStringLiteral("Ensure"), {m_m.id}, this,
         [this](const QDBusMessage &r) {
             if (r.type() == QDBusMessage::ErrorMessage && r.errorName() != QLatin1String("org.freedesktop.DBus.Error.ServiceUnknown"))
                 setError(r.errorMessage().left(300));
         });
}

void PluginFace::setError(const QString &e) {
    if (m_error == e) return;
    m_error = e;
    emit errorChanged();
}
void PluginFace::clearError() { setError(QString()); }

// ---- PluginFaces ----------------------------------------------------------

PluginFaces::PluginFaces(const PluginRegistry::Paths &paths, const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_reg(paths), m_bus(bus) {
    connect(&m_reg, &PluginRegistry::changed, this, &PluginFaces::rebuild);
    m_reg.watch();
    rebuild();
}

void PluginFaces::rebuild() {
    QList<QPointer<PluginFace>> keep;
    QList<PluginFace *> gone;
    for (const QPointer<PluginFace> &f : m_faces) {
        const PluginRegistry::Entry *e = f ? m_reg.find(f->pluginId()) : nullptr;
        if (f && e && e->enabled && e->manifest.version == f->manifest().version) keep << f;
        else if (f) gone << f;
    }
    for (const PluginRegistry::Entry &e : m_reg.entries()) {
        if (!e.enabled) continue;
        bool have = false;
        for (const QPointer<PluginFace> &f : keep) have |= f->pluginId() == e.manifest.id;
        if (!have) keep << QPointer<PluginFace>(new PluginFace(e.manifest, m_bus, this));
    }
    m_faces = keep;
    ++m_rev;
    emit changed();
    // QML has dropped its lists by now (changed is synchronous); the objects go after the event loop turns.
    for (PluginFace *f : gone) f->deleteLater();
}

QList<PluginFace *> PluginFaces::faces() const {
    QList<PluginFace *> out;
    for (const QPointer<PluginFace> &f : m_faces) if (f) out << f;
    return out;
}

PluginFace *PluginFaces::face(const QString &id) const {
    for (PluginFace *f : faces()) if (f->pluginId() == id) return f;
    return nullptr;
}

QVariantList PluginFaces::installed() const {
    QVariantList out;
    for (const PluginRegistry::Entry &e : m_reg.entries())
        out << QVariantMap{{QStringLiteral("id"), e.manifest.id}, {QStringLiteral("name"), e.manifest.name.isEmpty() ? e.manifest.id : e.manifest.name},
                           {QStringLiteral("version"), e.manifest.version}, {QStringLiteral("enabled"), e.enabled},
                           {QStringLiteral("switchedOn"), e.switchedOn}, {QStringLiteral("notice"), e.notice},
                           {QStringLiteral("signature"), e.manifest.signature}};
    return out;
}

QVariantList PluginFaces::deviceFaces(const QStringList &uuids, const QString &modalias) const {
    QVariantList out;
    for (PluginFace *f : faces())
        if (f->manifest().hasPoint(QStringLiteral("audio.device")) && f->matches(uuids, modalias)) out << QVariant::fromValue<QObject *>(f);
    return out;
}

QVariantList PluginFaces::settingsFaces(const QString &page) const {
    QVariantList out;
    for (PluginFace *f : faces())
        if (f->manifest().hasPoint(QStringLiteral("settings.panel")) && f->manifest().settingsPage == page) out << QVariant::fromValue<QObject *>(f);
    return out;
}

void PluginFaces::hostCall(const QString &method, const QVariantList &args, std::function<bool()> fallback) {
    // Through the host when it runs (it stops the engine first); straight on the files when it does not.
    if (!m_bus.isConnected()) { fallback(); return; }
    call(m_bus, PluginHostService::service(), PluginHostService::path(), PluginHostService::iface(), method, args, this,
         [this, fallback](const QDBusMessage &r) {
             if (r.type() != QDBusMessage::ErrorMessage) { m_reg.reload(); return; }
             if (r.errorName() == QLatin1String("org.freedesktop.DBus.Error.ServiceUnknown")) fallback();
             else emit announcement(r.errorMessage());
         });
}

void PluginFaces::setEnabled(const QString &id, bool on) {
    hostCall(QStringLiteral("SetEnabled"), {id, on}, [this, id, on] {
        QString err;
        if (!m_reg.setEnabled(id, on, &err)) emit announcement(err);
        return true;
    });
}

void PluginFaces::remove(const QString &id) {
    hostCall(QStringLiteral("Remove"), {id}, [this, id] {
        QString err;
        if (!m_reg.remove(id, &err)) emit announcement(err);
        return true;
    });
}
