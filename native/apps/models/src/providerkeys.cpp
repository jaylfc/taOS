// SPDX-License-Identifier: AGPL-3.0-or-later
// Replacing a key. The rules of providerchanges.cpp hold here too; in addition a
// key that other providers use is never written over unless that was asked for.
#include "providersengine.h"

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

} // namespace

void ProvidersEngine::replaceKey(const QString &name, const QString &pasted, bool everyone)
{
    const QString key = pasted.trimmed();
    const QString secret = provider(name).value("api_key_secret"_L1).toString();
    if (!begin(u"key"_s, name))
        return;
    if (key.isEmpty())
        return fail(tr("Paste the key first."));
    if (secret.isEmpty() || everyone)
        return storeKey(name, key, secret);
    // ask now who else uses the key, not the list on the screen
    on(Taos::Providers(client()).list(), [=, this](const Taos::Result &l) {
        if (!l.ok())
            return fail(tr("The controller did not answer, so it is not known who else uses this key. Nothing changed."));
        for (const QJsonValue &v : l.value.toArray()) {
            const QJsonObject p = v.toObject();
            if (p.value("name"_L1).toString() != name && p.value("api_key_secret"_L1).toString() == secret)
                return storeKey(name, key, {}); // theirs stays; this one gets its own
        }
        storeKey(name, key, secret);
    });
}

// An empty `secret` saves a key under a new name and points the provider at it.
void ProvidersEngine::storeKey(const QString &name, const QString &key, const QString &secret)
{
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

} // namespace Taos::Apps
