// SPDX-License-Identifier: AGPL-3.0-or-later
// The order of a provider. A controller from before #5186 answers the PATCH with
// "updated" and ignores the field, so the list is read again and believed.
#include "providersengine.h"

#include "taosqt/api.h"
#include "taosqt/error.h"

using namespace Qt::StringLiterals;

namespace Taos::Apps {

void ProvidersEngine::setPriority(const QString &name, int priority)
{
    if (priority < 1 || priority > 999 || !begin(u"priority"_s, name))
        return;
    const QString silent = tr("The controller did not answer. Look again before trying once more.");
    on(Taos::Providers(client()).patch(name, {{u"priority"_s, priority}}), [=, this](const Taos::Result &r) {
        if (!r.ok()) {
            const Taos::Error::Kind k = r.error.kind();
            if (!refused(r.error))
                fail(k == Taos::Error::Network || k == Taos::Error::Server || k == Taos::Error::Decode
                         ? silent : tr("The controller did not accept this change."));
            return;
        }
        on(Taos::Providers(client()).list(), [=, this](const Taos::Result &l) {
            if (!l.ok())
                return fail(silent);
            m_providers = l.value.toArray(); // show what the controller says, not what was typed
            if (provider(name).value("priority"_L1).toInt(-1) != priority)
                return fail(tr("This controller cannot change the order yet. Update it first."));
            succeed();
        });
    });
}

} // namespace Taos::Apps
