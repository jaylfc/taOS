// SPDX-License-Identifier: AGPL-3.0-or-later
#include "toastmanager.h"

#include <LayerShellQt/Window>
#include <QAbstractItemModel>
#include <QGuiApplication>
#include <QQuickItem>
#include <QQuickView>
#include <QQuickWindow>
#include <QScreen>
#include <cstdio>

#include "dockpresence.h"
#include "toastcontroller.h"
#include "toastmodel.h"
#include "toastsettings.h"

using namespace Qt::StringLiterals;

constexpr int kEdgeMargin = 8; // from the screen edge (or from the bar or dock, whose exclusive zones are respected)
// (sideways the stack says its own: none on a phone, where its padding alone is the distance from the screen edge)

ToastManager::ToastManager(ToastController *ctl, ToastSettings *settings, QQmlEngine *engine,
                           DockPresenceClient *dockPresence, QObject *parent)
    : QObject(parent), m_ctl(ctl), m_settings(settings), m_engine(engine), m_dockPresence(dockPresence) {}

ToastManager::~ToastManager()
{
    for (QQuickView *v : std::as_const(m_views)) {
        v->destroy();
        delete v;
    }
}

bool ToastManager::wanted(QScreen *s) const
{
    // Suppress floating toasts only while the dock pill itself is live on this output, unless the person
    // explicitly clicked "Open" in the pill to view a specific card on this output.
    const QString outKey = s ? DockPresence::outputKey(s->name()) : QString();
    if (m_dockPresence && !outKey.isEmpty() && m_dockPresence->pillPresentOn(outKey) && !m_openCards.contains(outKey))
        return false;
    return m_settings->outputs() == u"all"_s || s == QGuiApplication::primaryScreen();
}

void ToastManager::openCard(quint32 notifyId, const QString &output)
{
    auto *model = qobject_cast<ToastModel *>(m_ctl->modelObject());
    QString pinnedKey;
    if (!model || !model->pinCard(notifyId, &pinnedKey))
        return; // card not in model (expired, muted, DND, or unknown): set no override
    QScreen *target = nullptr;
    if (!output.isEmpty()) {
        for (QScreen *s : QGuiApplication::screens()) {
            if (DockPresence::outputKey(s->name()) == output || s->name() == output) {
                target = s;
                break;
            }
        }
    }
    if (!target)
        target = QGuiApplication::primaryScreen();
    if (!target)
        return;
    m_openCards.insert(DockPresence::outputKey(target->name()), pinnedKey);
    syncScreens();
    if (QQuickView *v = m_views.value(target))
        fit(v);
    m_ctl->requestFocus();
}

void ToastManager::start()
{
    connect(m_settings, &ToastSettings::changed, this, [this] { syncScreens(); applyAll(); });
    connect(m_ctl, &ToastController::keyboardChanged, this, &ToastManager::applyAll);
    if (m_dockPresence)
        connect(m_dockPresence, &DockPresenceClient::changed, this, &ToastManager::syncScreens);
    connect(qGuiApp, &QGuiApplication::screenAdded, this, &ToastManager::syncScreens);
    connect(qGuiApp, &QGuiApplication::screenRemoved, this, &ToastManager::removeScreen);
    connect(qGuiApp, &QGuiApplication::primaryScreenChanged, this, &ToastManager::syncScreens);
    // A toast arriving while the surface is unmapped: the stack lays itself out only in a shown window, so its size
    // cannot be waited for; fit() maps the surface first (see there).
    if (auto *model = qobject_cast<QAbstractItemModel *>(m_ctl->modelObject())) {
        const auto refit = [this] {
            for (QQuickView *v : std::as_const(m_views))
                fit(v);
        };
        connect(model, &QAbstractItemModel::rowsInserted, this, refit);
        connect(model, &QAbstractItemModel::modelReset, this, refit);
        if (auto *tm = qobject_cast<ToastModel *>(model)) {
            connect(tm, &ToastModel::pinnedCardClosed, this, [this](const QString &closedKey) {
                bool changed = false;
                for (auto it = m_openCards.begin(); it != m_openCards.end();) {
                    if (it.value() == closedKey) {
                        it = m_openCards.erase(it);
                        changed = true;
                    } else {
                        ++it;
                    }
                }
                if (changed)
                    syncScreens();
            });
        }
    }
    syncScreens();
}

void ToastManager::syncScreens()
{
    for (QScreen *s : QGuiApplication::screens()) {
        if (wanted(s) && !m_views.contains(s))
            addScreen(s);
        else if (!wanted(s) && m_views.contains(s))
            removeScreen(s);
    }
}

void ToastManager::addScreen(QScreen *s)
{
    auto *v = new QQuickView(m_engine, nullptr);
    v->setScreen(s);
    v->setColor(Qt::transparent);
    v->setFlag(Qt::FramelessWindowHint);
    v->setResizeMode(QQuickView::SizeRootObjectToView);
    v->setTitle(u"taos-toasts"_s);
    v->setSource(QUrl(u"qrc:/taos/toasts/qml/ToastStack.qml"_s));
    if (v->status() != QQuickView::Ready) {
        for (const auto &e : v->errors())
            fprintf(stderr, "taos-toasts: qml: %s\n", qPrintable(e.toString()));
        delete v;
        return;
    }
    m_views.insert(s, v);
    QQuickItem *root = v->rootObject();
    connect(root, &QQuickItem::implicitHeightChanged, v, [this, v] { fit(v); });
    connect(root, &QQuickItem::implicitWidthChanged, v, [this, v] { fit(v); });
    // Leaving gives the keyboard back: when the focus leaves this surface (nothing in it holds it any more) and no
    // reply is open, the surface stops asking for the keyboard.
    if (auto *win = qobject_cast<QQuickWindow *>(v)) {
        connect(win, &QQuickWindow::activeFocusItemChanged, this, [this, win] {
            if (win->activeFocusItem())
                return;
            if (auto *model = qobject_cast<ToastModel *>(m_ctl->modelObject()); model && !model->anyReplyOpen())
                m_ctl->requestKeyboard(false);
        });
    }
    fit(v);
    fprintf(stderr, "taos-toasts: toasts on output %s\n", qPrintable(s->name()));
}

void ToastManager::removeScreen(QScreen *s)
{
    QQuickView *v = m_views.take(s);
    if (!v)
        return;
    v->destroy();
    delete v;
}

LayerShellQt::Window::KeyboardInteractivity ToastManager::keyboardInteractivity() const
{
    // None unless the surface actually holds the keyboard: a reply field is open, or the keyboard way was asked for
    // (`taos-toasts focus`). A mapped surface with neither asks for nothing, so it never competes with what the
    // person is typing into (and configure() may run before show(); the state, not the map, is what counts).
    return m_ctl->keyboard() ? LayerShellQt::Window::KeyboardInteractivityOnDemand
                             : LayerShellQt::Window::KeyboardInteractivityNone;
}

void ToastManager::configure(QQuickView *v, QScreen *s)
{
    auto *w = LayerShellQt::Window::get(v);
    if (!w)
        return; // not a layer-shell platform (offscreen tests): an ordinary window
    const QString pos = m_settings->position();
    LayerShellQt::Window::Anchors a;
    a |= pos.startsWith(u"bottom"_s) ? LayerShellQt::Window::AnchorBottom : LayerShellQt::Window::AnchorTop;
    a |= pos.endsWith(u"left"_s) ? LayerShellQt::Window::AnchorLeft : LayerShellQt::Window::AnchorRight;
#ifdef TAOS_LSQ_NEW_WINDOW_API
    w->setScreen(s);
#else
    Q_UNUSED(s);
#endif
    w->setLayer(LayerShellQt::Window::LayerOverlay);
    w->setScope(u"taos-toasts"_s);
    w->setAnchors(a);
    const int side = v->rootObject() ? v->rootObject()->property("edgeMargin").toInt() : kEdgeMargin;
    w->setMargins(QMargins(side, kEdgeMargin, side, kEdgeMargin));
    w->setExclusiveZone(0); // keeps clear of the bar and the dock, reserves nothing itself
    w->setKeyboardInteractivity(keyboardInteractivity());
#ifdef TAOS_LSQ_NEW_WINDOW_API
    w->setDesiredSize(v->size());
#endif
}

void ToastManager::fit(QQuickView *v)
{
    QQuickItem *root = v->rootObject();
    QSize want(qCeil(root->implicitWidth()), qCeil(root->implicitHeight()));
    if (want.height() <= 0) {
        const auto *model = qobject_cast<QAbstractItemModel *>(m_ctl->modelObject());
        if (!model || model->rowCount() == 0) {
            if (v->isVisible())
                v->hide(); // nothing to show: no surface at all
            return;
        }
        if (v->isVisible())
            return; // shown and laying itself out: its real size follows
        // Toasts wait but the stack has no size yet: a hidden window never lays out its list. Map it one pixel
        // high (transparent, for a frame) so it does; the height that results comes back here.
        want.setHeight(1);
    }
    if (v->size() != want)
        v->resize(want);
    configure(v, m_views.key(v));
    if (!v->isVisible())
        v->show();
}

void ToastManager::applyAll()
{
    for (auto it = m_views.begin(); it != m_views.end(); ++it)
        if (it.value()->isVisible())
            configure(it.value(), it.key());
}
