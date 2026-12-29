// SPDX-License-Identifier: AGPL-3.0-or-later
// Every change. Rules that hold throughout:
//  - a provider is changed in place (PATCH), never deleted and added again;
//  - a key that could not be saved stops the change before anything else is sent;
//  - a key this attempt saved is removed again when the change does not happen,
//    and no other key is ever written over or removed without being asked;
//  - the server's error text is never shown.
#include "providersengine.h"

#include <QDateTime>

#include "providerkinds.h"
#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

namespace {

/// The controller may or may not have done it.
bool unsure(const Taos::Error &e)
{
    return e.kind() == Taos::Error::Network || e.kind() == Taos::Error::Server || e.kind() == Taos::Error::Decode;
}

constexpr int kNameTries = 6;

} // namespace

void ProvidersEngine::apply(const QString &name, const QJsonObject &fields)
{
    for (qsizetype i = 0; i < m_providers.size(); ++i) {
        QJsonObject p = m_providers.at(i).toObject();
        if (p.value("name"_L1).toString() != name)
            continue;
        for (auto it = fields.begin(); it != fields.end(); ++it)
            p.insert(it.key(), it.value());
        m_providers.replace(i, p);
        return;
    }
}

void ProvidersEngine::drop(const QString &name)
{
    for (qsizetype i = m_providers.size() - 1; i >= 0; --i)
        if (m_providers.at(i).toObject().value("name"_L1).toString() == name)
            m_providers.removeAt(i);
    if (m_selected == name)
        m_selected.clear();
}

bool ProvidersEngine::begin(const QString &op, const QString &name)
{
    if (!client() || !admin() || !m_busy.isEmpty())
        return false;
    if (!name.isEmpty() && !row(name).value(u"editable"_s).toBool())
        return false;
    m_busy = op;
    m_actionError.clear();
    m_notice.clear();
    Q_EMIT changed();
    return true;
}

void ProvidersEngine::succeed(const QString &notice)
{
    const QString op = std::exchange(m_busy, {});
    m_notice = notice;
    Q_EMIT changed();
    if (op != u"check"_s)
        refresh();
    Q_EMIT done(op, true);
}

void ProvidersEngine::fail(const QString &why)
{
    const QString op = std::exchange(m_busy, {});
    m_actionError = why;
    Q_EMIT changed();
    refresh(); // something may have changed on the way
    Q_EMIT done(op, false);
}

bool ProvidersEngine::refused(const Taos::Error &e)
{
    if (e.kind() != Taos::Error::Forbidden)
        return false;
    m_forbidden = true; // read only from here on
    fail(tr("Only an administrator can change this."));
    return true;
}

void ProvidersEngine::patch(const QString &op, const QString &name, const QJsonObject &body)
{
    if (!begin(op, name))
        return;
    on(Taos::Providers(client()).patch(name, body), [this, name, body](const Taos::Result &r) {
        if (r.ok()) {
            apply(name, body);
            return succeed();
        }
        if (!refused(r.error))
            fail(unsure(r.error) ? tr("The controller did not answer. Look again before trying once more.")
                                 : tr("The controller did not accept this change."));
    });
}

void ProvidersEngine::setEnabled(const QString &name, bool on)
{
    patch(u"switch"_s, name, {{u"enabled"_s, on}});
}

void ProvidersEngine::setUrl(const QString &name, const QString &url)
{
    if (!url.trimmed().isEmpty())
        patch(u"address"_s, name, {{u"url"_s, url.trimmed()}});
}

void ProvidersEngine::setPriority(const QString &name, int priority)
{
    if (priority >= 1 && priority <= 999)
        patch(u"priority"_s, name, {{u"priority"_s, priority}});
}

void ProvidersEngine::setAutoManage(const QString &name, bool on)
{
    patch(u"manage"_s, name, {{u"auto_manage"_s, on}});
}

void ProvidersEngine::setKeepAlive(const QString &name, int minutes)
{
    if (minutes >= 0)
        patch(u"manage"_s, name, {{u"keep_alive_minutes"_s, minutes}});
}

void ProvidersEngine::start(const QString &name)
{
    if (!row(name).value(u"managed"_s).toBool() || !begin(u"start"_s, name))
        return;
    on(Taos::Providers(client()).start(name), [this, name](const Taos::Result &r) {
        if (r.ok()) {
            apply(name, {{u"lifecycle_state"_s, u"running"_s}});
            return succeed(tr("Started."));
        }
        if (!refused(r.error))
            fail(tr("It could not be started."));
    });
}

void ProvidersEngine::stop(const QString &name)
{
    if (!row(name).value(u"managed"_s).toBool() || !begin(u"stop"_s, name))
        return;
    on(Taos::Providers(client()).stop(name), [this, name](const Taos::Result &r) {
        if (r.ok()) {
            apply(name, {{u"lifecycle_state"_s, u"stopped"_s}});
            return succeed(tr("Stopped."));
        }
        if (!refused(r.error))
            fail(tr("It could not be stopped."));
    });
}

void ProvidersEngine::check(const QString &name)
{
    const QJsonObject p = provider(name);
    if (!begin(u"check"_s, name))
        return;
    on(Taos::Providers(client()).test(p.value("type"_L1).toString(), p.value("url"_L1).toString()),
       [this, name](const Taos::Result &r) {
           if (!r.ok()) {
               if (!refused(r.error))
                   fail(tr("The check did not run."));
               return;
           }
           QJsonObject got = r.value.toObject();
           got.insert(u"at"_s, double(QDateTime::currentMSecsSinceEpoch()));
           m_checked.insert(name, got);
           succeed();
       });
}

void ProvidersEngine::probe(const QString &type, const QString &url)
{
    if (!client() || !admin() || url.trimmed().isEmpty())
        return;
    on(Taos::Providers(client()).test(type, url.trimmed()), [this, url](const Taos::Result &r) {
        if (r.ok())
            Q_EMIT probed(url, r.value.toObject().value("reachable"_L1).toBool());
    });
}

void ProvidersEngine::saveNewKey(const QString &name, const QString &key, int attempt,
                                 std::function<void(const QString &)> then,
                                 std::function<void(const Taos::Error &)> otherwise)
{
    QString secret = u"provider-%1-key"_s.arg(name);
    if (attempt > 1)
        secret += u"-%1"_s.arg(attempt);
    on(Taos::Secrets(client()).create(secret, key, u"API key for %1 provider"_s.arg(name)),
       [=, this](const Taos::Result &r) {
           if (r.ok())
               return then(secret);
           // the name is in use, by a key that stayed behind or one of the person's own
           if (r.error.kind() == Taos::Error::Conflict && attempt < kNameTries)
               return saveNewKey(name, key, attempt + 1, then, otherwise);
           otherwise(r.error);
       });
}

void ProvidersEngine::add(const QVariantMap &fields, const QString &pasted)
{
    const QString name = fields.value(u"name"_s).toString().trimmed();
    const QString type = fields.value(u"type"_s).toString();
    QString url = fields.value(u"url"_s).toString().trimmed();
    if (url.isEmpty())
        url = kinds::defaultUrl(type);
    const QString key = pasted.trimmed();
    if (!begin(u"add"_s))
        return;
    if (name.isEmpty())
        return fail(tr("Give it a name."));
    if (name.contains(u'/'))
        return fail(tr("A name cannot contain a slash."));
    if (!provider(name).isEmpty())
        return fail(tr("That name is taken. Choose another."));
    if (url.isEmpty())
        return fail(tr("Enter the address."));
    const QJsonObject body{{u"name"_s, name}, {u"type"_s, type}, {u"url"_s, url}};
    if (key.isEmpty())
        return addProvider(body, {});
    saveNewKey(
        name, key, 1, [this, body](const QString &secret) { addProvider(body, secret); },
        [this](const Taos::Error &e) {
            if (refused(e))
                return;
            fail(e.kind() == Taos::Error::Conflict ? tr("That name is taken. Choose another.")
                                                   : tr("The key could not be saved. Nothing was added."));
        });
}

void ProvidersEngine::addProvider(const QJsonObject &fields, const QString &secret)
{
    QJsonObject body = fields;
    if (!secret.isEmpty())
        body.insert(u"api_key_secret"_s, secret);
    const QString name = body.value("name"_L1).toString();
    auto there = [this, name, body](const QString &notice) {
        if (provider(name).isEmpty()) { // a stand-in until the list comes
            QJsonObject row = body;
            row.insert(u"category"_s, kinds::isCloud(body.value("type"_L1).toString()) ? u"cloud"_s : u"local"_s);
            m_providers.append(row);
        }
        m_selected = name;
        succeed(notice);
        Q_EMIT added(name);
    };
    on(Taos::Providers(client()).add(body), [=, this](const Taos::Result &r) {
        if (r.ok()) {
            const bool found = r.value.toObject().value("models_source"_L1).toString() == u"discovered"_s;
            return there(found ? tr("Added. Models were found with it.") : tr("Added."));
        }
        if (r.error.kind() == Taos::Error::Forbidden) {
            m_forbidden = true;
            return dropNewKey(secret, tr("Only an administrator can change this."));
        }
        if (r.error.kind() == Taos::Error::Conflict)
            return dropNewKey(secret, tr("A provider with this name or this address is already there."));
        const QString why = tr("It could not be added.");
        if (!unsure(r.error))
            return dropNewKey(secret, why);
        // no clear answer: look before taking the key away from a provider that may exist
        on(Taos::Providers(client()).list(), [=, this](const Taos::Result &l) {
            if (!l.ok())
                return fail(secret.isEmpty()
                    ? tr("The controller did not answer. See whether it is in the list.")
                    : tr("The controller did not answer. See whether it is in the list. Its key is in Secrets as %1.")
                          .arg(secret));
            for (const QJsonValue &v : l.value.toArray()) {
                const QJsonObject p = v.toObject();
                if (p.value("name"_L1).toString() == name && p.value("api_key_secret"_L1).toString() == secret)
                    return there(tr("Added."));
            }
            dropNewKey(secret, why);
        });
    });
}

void ProvidersEngine::dropNewKey(const QString &secret, const QString &why)
{
    if (secret.isEmpty())
        return fail(tr("%1 Nothing was added.").arg(why));
    on(Taos::Secrets(client()).remove(secret), [this, secret, why](const Taos::Result &r) {
        fail(r.ok() ? tr("%1 Nothing was added.").arg(why)
                    : tr("%1 The key stayed in Secrets as %2.").arg(why, secret));
    });
}

void ProvidersEngine::replaceKey(const QString &name, const QString &pasted)
{
    const QString key = pasted.trimmed();
    const QString secret = provider(name).value("api_key_secret"_L1).toString();
    if (!begin(u"key"_s, name))
        return;
    if (key.isEmpty())
        return fail(tr("Paste the key first."));
    auto lost = [this](const Taos::Error &e) {
        if (refused(e))
            return;
        fail(e.kind() == Taos::Error::Conflict ? tr("This saved key cannot be changed.")
                                               : tr("The key could not be saved. Nothing changed."));
    };
    if (secret.isEmpty()) {
        saveNewKey(name, key, 1, [this, name](const QString &s) { pointAt(name, s, true); }, lost);
        return;
    }
    on(Taos::Secrets(client()).replace(secret, key), [=, this](const Taos::Result &r) {
        if (r.ok())
            return pointAt(name, secret, false);
        if (r.error.kind() != Taos::Error::NotFound)
            return lost(r.error);
        // the provider names a key that is gone: save it under that name again
        on(Taos::Secrets(client()).create(secret, key, u"API key for %1 provider"_s.arg(name)),
           [=, this](const Taos::Result &c) {
               if (c.ok())
                   return pointAt(name, secret, false);
               lost(c.error);
           });
    });
}

// Saving a secret does not make the controller look at the provider again; this PATCH does.
void ProvidersEngine::pointAt(const QString &name, const QString &secret, bool newSecret)
{
    on(Taos::Providers(client()).patch(name, {{u"api_key_secret"_s, secret}}), [=, this](const Taos::Result &r) {
        if (r.ok()) {
            apply(name, {{u"api_key_secret"_s, secret}});
            return succeed(tr("Key saved."));
        }
        if (!newSecret)
            return fail(tr("The key is saved, but the controller did not look again. Press Check now."));
        const bool forbidden = r.error.kind() == Taos::Error::Forbidden;
        m_forbidden = m_forbidden || forbidden;
        auto drop = [=, this] {
            on(Taos::Secrets(client()).remove(secret), [=, this](const Taos::Result &d) {
                fail(d.ok() ? tr("The key could not be used. Nothing changed.")
                            : tr("The key could not be used. It stayed in Secrets as %1.").arg(secret));
            });
        };
        if (!unsure(r.error))
            return drop();
        on(Taos::Providers(client()).list(), [=, this](const Taos::Result &l) {
            if (!l.ok())
                return fail(tr("The controller did not answer. The key is in Secrets as %1.").arg(secret));
            for (const QJsonValue &v : l.value.toArray())
                if (v.toObject().value("api_key_secret"_L1).toString() == secret)
                    return succeed(tr("Key saved."));
            drop();
        });
    });
}

void ProvidersEngine::remove(const QString &name, bool deleteKey)
{
    const QString secret = provider(name).value("api_key_secret"_L1).toString();
    if (!begin(u"remove"_s, name))
        return;
    on(Taos::Providers(client()).remove(name), [=, this](const Taos::Result &r) {
        if (!r.ok()) {
            if (!refused(r.error))
                fail(tr("It could not be removed."));
            return;
        }
        drop(name);
        if (!deleteKey || secret.isEmpty())
            return succeed();
        // ask now who uses the key, not the list on the screen
        on(Taos::Providers(client()).list(), [=, this](const Taos::Result &l) {
            if (!l.ok())
                return succeed(tr("Removed. The key stayed, because it could not be seen who else uses it."));
            for (const QJsonValue &v : l.value.toArray())
                if (v.toObject().value("api_key_secret"_L1).toString() == secret)
                    return succeed(tr("Removed. Another provider uses the key, so it stayed."));
            on(Taos::Secrets(client()).remove(secret), [=, this](const Taos::Result &d) {
                succeed(d.ok() || d.error.kind() == Taos::Error::NotFound
                            ? tr("Removed, and its key deleted.")
                            : tr("Removed. The key stayed in Secrets as %1.").arg(secret));
            });
        });
    });
}

} // namespace Taos::Apps
