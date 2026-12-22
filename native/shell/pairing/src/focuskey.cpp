// SPDX-License-Identifier: AGPL-3.0-or-later
#include "focuskey.h"

#include <QDBusMessage>
#include <QDBusMetaType>

using namespace Qt::StringLiterals;

namespace Taos::Pairing {

namespace {
const auto kService = u"org.kde.kglobalaccel"_s;
const auto kComponent = u"taos_pairing"_s;
const auto kAction = u"focus"_s;
constexpr uint kSetPresent = 2; // KGlobalAccel: the action is live now
} // namespace

FocusKey::FocusKey(const QDBusConnection &bus, QObject *parent) : QObject(parent), m_bus(bus) {}

void FocusKey::start()
{
    qDBusRegisterMetaType<QList<int>>();
    const QStringList id{kComponent, kAction, u"taOS pairing"_s, u"Use the keyboard in the pairing window"_s};
    const auto call = [this](const QString &method, const QVariantList &args) {
        QDBusMessage m = QDBusMessage::createMethodCall(kService, u"/kglobalaccel"_s, u"org.kde.KGlobalAccel"_s, method);
        m.setArguments(args);
        m_bus.send(m); // no answer is needed; without the service there is simply no key
    };
    call(u"doRegister"_s, {id});
    const QList<int> keys{int((Qt::MetaModifier | Qt::AltModifier).toInt() | Qt::Key_P)};
    call(u"setShortcut"_s, {id, QVariant::fromValue(keys), kSetPresent});
    m_bus.connect(kService, u"/component/"_s + kComponent, u"org.kde.kglobalaccel.Component"_s,
                  u"globalShortcutPressed"_s, this, SLOT(onPressed(QString, QString, qlonglong)));
}

void FocusKey::onPressed(const QString &component, const QString &action, qlonglong)
{
    if (component == kComponent && action == kAction)
        Q_EMIT pressed();
}

} // namespace Taos::Pairing
