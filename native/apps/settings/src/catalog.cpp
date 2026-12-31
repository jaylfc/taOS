// SPDX-License-Identifier: AGPL-3.0-or-later
#include "catalog.h"

#include <algorithm>

#include <QVariantMap>

using namespace Qt::StringLiterals;

namespace TaosSettings {

void Catalog::addSection(const SectionEntry &s)
{
    m_sections.append(s);
    emit changed();
}

void Catalog::addSetting(const SettingEntry &s)
{
    m_settings.append(s);
}

QVariantList Catalog::sections() const
{
    QVariantList out;
    for (const SectionEntry &s : m_sections)
        out << QVariantMap{{u"id"_s, s.id}, {u"title"_s, s.title}, {u"icon"_s, s.icon}, {u"component"_s, s.component}, {u"groupTitle"_s, s.group}};
    return out;
}

bool Catalog::hasSection(const QString &id) const
{
    return std::any_of(m_sections.begin(), m_sections.end(), [&](const SectionEntry &s) { return s.id == id; });
}

QString Catalog::sectionTitle(const QString &id) const
{
    for (const SectionEntry &s : m_sections)
        if (s.id == id)
            return s.title;
    return {};
}

QString Catalog::component(const QString &id) const
{
    for (const SectionEntry &s : m_sections)
        if (s.id == id)
            return s.component;
    return {};
}

QString Catalog::sectionOf(const QString &settingId) const
{
    // a setting that is not shown is as unknown as one that does not exist: a jump to it goes nowhere
    if (settingId == u"desktop.shortcuts"_s && !shortcutsApply())
        return {};
    for (const SettingEntry &s : m_settings)
        if (s.id == settingId)
            return s.section;
    return {};
}

QString Catalog::title(const QString &settingId) const
{
    for (const SettingEntry &s : m_settings)
        if (s.id == settingId)
            return s.title;
    return {};
}

QString Catalog::description(const QString &settingId) const
{
    for (const SettingEntry &s : m_settings)
        if (s.id == settingId)
            return s.description;
    return {};
}

QVariantList Catalog::search(const QString &query) const
{
    const QStringList words = query.toLower().simplified().split(u' ', Qt::SkipEmptyParts);
    if (words.isEmpty())
        return {};
    struct Hit { int score; int order; QVariantMap row; };
    QList<Hit> hits;
    auto score = [&](const QString &title, const QString &rest) -> int {
        const QString t = title.toLower();
        const QString r = rest.toLower();
        int total = 0;
        for (const QString &w : words) {
            if (t.startsWith(w) || t.contains(u' ' + w))
                total += 100;
            else if (t.contains(w))
                total += 60;
            else if (r.contains(w))
                total += 20;
            else
                return -1;
        }
        return total;
    };
    int order = 0;
    const bool shortcuts = shortcutsApply();
    for (const SectionEntry &s : m_sections) {
        QStringList keywords = s.keywords;
        if (!shortcuts && s.id == u"desktop"_s)
            for (const QString &word : {tr("keyboard"), tr("shortcuts"), tr("keys")})
                keywords.removeAll(word);
        const int sc = score(s.title, keywords.join(u' '));
        if (sc >= 0)
            hits.append({sc - 1, order, QVariantMap{{u"kind"_s, u"section"_s}, {u"id"_s, s.id}, {u"section"_s, s.id},
                                                   {u"sectionTitle"_s, s.title}, {u"title"_s, s.title}, {u"description"_s, QString()}}});
        ++order;
    }
    for (const SettingEntry &s : m_settings) {
        if (!shortcuts && s.id == u"desktop.shortcuts"_s)
            continue;
        const QString st = sectionTitle(s.section);
        const int sc = score(s.title, s.description + u' ' + s.keywords.join(u' ') + u' ' + st);
        if (sc >= 0)
            hits.append({sc, order, QVariantMap{{u"kind"_s, u"setting"_s}, {u"id"_s, s.id}, {u"section"_s, s.section},
                                               {u"sectionTitle"_s, st}, {u"title"_s, s.title}, {u"description"_s, s.description}}});
        ++order;
    }
    std::stable_sort(hits.begin(), hits.end(), [](const Hit &a, const Hit &b) { return a.score != b.score ? a.score > b.score : a.order < b.order; });
    QVariantList out;
    for (const Hit &h : hits)
        out << h.row;
    return out;
}

Catalog *Catalog::withBuiltins(QObject *parent)
{
    auto *c = new Catalog(parent);
    QString group;
    const auto sec = [&](const char16_t *id, const QString &title, const char16_t *icon, const char16_t *comp, QStringList kw) {
        c->addSection({QString::fromUtf16(id), title, QString::fromUtf16(icon), QString::fromUtf16(comp), kw, group});
    };
    group = tr("This desktop");
    sec(u"appearance", tr("Appearance"), u"appearance", u"AppearancePage.qml",
        {tr("theme"), tr("dark"), tr("light"), tr("colour"), tr("color"), tr("motion"), tr("animation"), tr("wallpaper"), tr("background"), tr("palette")});
    sec(u"display", tr("Displays"), u"display", u"DisplayPage.qml",
        {tr("screen"), tr("monitor"), tr("resolution"), tr("refresh"), tr("scale"), tr("size")});
    sec(u"dock", tr("Dock"), u"dock", u"DockPage.qml", {tr("launcher"), tr("taskbar"), tr("icons")});
    sec(u"desktop", tr("Desktop and windows"), u"desktop", u"DesktopPage.qml",
        {tr("tiling"), tr("windows"), tr("workspace"), tr("keyboard"), tr("shortcuts"), tr("keys")});
    sec(u"lock", tr("Lock and screen"), u"lock", u"LockPage.qml",
        {tr("sleep"), tr("lock"), tr("password"), tr("screensaver"), tr("screen saver"), tr("idle"), tr("display off"), tr("suspend"), tr("power")});
    group = tr("Alerts");
    sec(u"notifications", tr("Notifications"), u"notifications", u"NotificationsPage.qml",
        {tr("toasts"), tr("pop-ups"), tr("popup"), tr("alerts"), tr("banners"), tr("do not disturb"), tr("focus")});
    sec(u"sound", tr("Sound"), u"sound", u"SoundPage.qml",
        {tr("audio"), tr("volume"), tr("speaker"), tr("microphone"), tr("headphones"), tr("mute")});
    group = tr("Connections");
    sec(u"network", tr("Network and Bluetooth"), u"network", u"NetworkPage.qml",
        {tr("wifi"), tr("wi-fi"), tr("internet"), tr("wireless"), tr("bluetooth"), tr("ethernet")});
    sec(u"controller", tr("Controller"), u"controller", u"ControllerPage.qml",
        {tr("main controller"), tr("server"), tr("switch"), tr("sign in"), tr("address"), tr("pi")});
    group = tr("This computer");
    sec(u"apps", tr("Apps"), u"apps", u"AppsPage.qml",
        {tr("web apps"), tr("applications"), tr("programs"), tr("install"), tr("remove"), tr("storage"), tr("sign in"), tr("pwa")});
    sec(u"defaultapps", tr("Default apps"), u"star", u"DefaultAppsPage.qml",
        {tr("default"), tr("defaults"), tr("open with"), tr("browser"), tr("viewer"), tr("mail"), tr("pdf"), tr("files"), tr("photos"), tr("music"), tr("video")});
    sec(u"gpu", tr("Graphics and memory"), u"gpu", u"GpuPage.qml",
        {tr("gpu"), tr("graphics card"), tr("vram"), tr("ram"), tr("memory limit"), tr("engine"), tr("model"), tr("app group"), tr("placement")});
    sec(u"updates", tr("Software update"), u"updates", u"UpdatesPage.qml",
        {tr("update"), tr("upgrade"), tr("new version"), tr("release"), tr("go back"), tr("roll back")});
    sec(u"about", tr("About"), u"about", u"AboutPage.qml",
        {tr("version"), tr("device"), tr("name"), tr("storage"), tr("memory"), tr("processor"), tr("hardware")});

    const auto set = [&](const char16_t *id, const char16_t *section, const QString &title, const QString &desc, QStringList kw) {
        c->addSetting({QString::fromUtf16(id), QString::fromUtf16(section), title, desc, kw});
    };
    set(u"appearance.mode", u"appearance", tr("Appearance"), tr("Dark, light, or follow the time of day."),
        {tr("dark mode"), tr("light mode"), tr("auto"), tr("night")});
    set(u"appearance.theme", u"appearance", tr("Theme"), tr("The shape of taOS and its apps: fonts, corners, buttons and layout."),
        {tr("graphite"), tr("shape"), tr("layout"), tr("fonts")});
    set(u"appearance.palette", u"appearance", tr("Palette"), tr("The colours of taOS and its apps."),
        {tr("colours"), tr("colors"), tr("accent"), tr("palette"), tr("ice"), tr("mono"), tr("warm")});
    set(u"appearance.wallpaper", u"appearance", tr("Wallpaper"), tr("The picture behind your windows and on the lock screen."),
        {tr("background"), tr("picture"), tr("desktop"), tr("lock screen")});
    set(u"appearance.wallpaperName", u"appearance", tr("taOS name on the wallpaper"), tr("Show the picture with or without the taOS name."),
        {tr("wallpaper"), tr("name"), tr("wordmark"), tr("logo"), tr("text"), tr("branding"), tr("plain")});
    set(u"appearance.lockPicture", u"appearance", tr("Lock screen picture"), tr("The picture behind the clock while the screen is locked."),
        {tr("lock screen"), tr("wallpaper"), tr("background")});
    set(u"appearance.windowButtons", u"appearance", tr("Window buttons"), tr("Which side the close, minimise and full size buttons are on."),
        {tr("close"), tr("minimise"), tr("title bar"), tr("left"), tr("right")});
    set(u"appearance.reduceMotion", u"appearance", tr("Reduce motion"), tr("Fewer animations."),
        {tr("animation"), tr("accessibility"), tr("transitions")});
    set(u"updates.version", u"updates", tr("Installed version"), tr("The version of the desktop on this computer."),
        {tr("software"), tr("release"), tr("current")});
    set(u"updates.goBack", u"updates", tr("Previous version"), tr("Undo the last update."),
        {tr("go back"), tr("undo"), tr("roll back"), tr("downgrade")});
    set(u"display.screen", u"display", tr("Screen"), tr("Resolution, refresh rate and size of what is shown."),
        {tr("resolution"), tr("monitor"), tr("native")});
    set(u"display.scale", u"display", tr("Size of text and icons"), tr("Make everything larger or smaller on this screen."),
        {tr("scale"), tr("zoom"), tr("dpi"), tr("hidpi")});
    set(u"display.refresh", u"display", tr("Refresh rate"), tr("How many times a second the screen updates."),
        {tr("hz"), tr("hertz"), tr("fps"), tr("smooth")});
    set(u"display.recommended", u"display", tr("Use recommended settings"), tr("The screen's own resolution and a comfortable size."),
        {tr("native"), tr("reset"), tr("default")});
    set(u"lock.saverStart", u"lock", tr("Start screensaver after"), tr("How long without use before the screensaver starts."),
        {tr("screensaver"), tr("screen saver"), tr("idle picture"), tr("visualiser"), tr("idle")});
    set(u"lock.saverAgents", u"lock", tr("Show my agents"), tr("Whether the screensaver shows your agents and their work."),
        {tr("screensaver"), tr("agents"), tr("privacy")});
    set(u"lock.saverLockedLevel", u"lock", tr("While locked, show"), tr("What the screensaver may show while the screen is locked."),
        {tr("screensaver"), tr("locked"), tr("privacy"), tr("readable")});
    set(u"lock.beamCpu", u"lock", tr("Processor"), tr("One orb for the whole processor, or one for each core."),
        {tr("screensaver"), tr("beams"), tr("orb"), tr("cores"), tr("cpu")});
    set(u"lock.beamGpu", u"lock", tr("Graphics cards"), tr("One orb for each graphics card."),
        {tr("screensaver"), tr("beams"), tr("orb"), tr("gpu"), tr("video card")});
    set(u"lock.beamRam", u"lock", tr("Memory (RAM)"), tr("How full this computer's memory is."),
        {tr("screensaver"), tr("beams"), tr("orb"), tr("ram"), tr("memory")});
    set(u"lock.beamDisk", u"lock", tr("Drives"), tr("How much is read and written."),
        {tr("screensaver"), tr("beams"), tr("orb"), tr("disk"), tr("ssd"), tr("storage")});
    set(u"lock.beamNet", u"lock", tr("Network"), tr("How much comes in and goes out."),
        {tr("screensaver"), tr("beams"), tr("orb"), tr("internet"), tr("traffic")});
    set(u"lock.beamCore", u"lock", tr("AI tokens a second"), tr("The light in the middle of the ball grows with what your AI models write."),
        {tr("screensaver"), tr("beams"), tr("orb"), tr("ai"), tr("tokens"), tr("model")});
    set(u"lock.displayOff", u"lock", tr("Turn display off after"), tr("How long without use before the screen turns off."),
        {tr("screen"), tr("monitor"), tr("blank"), tr("timeout"), tr("idle")});
    set(u"lock.requirePassword", u"lock", tr("Require password"), tr("How soon after the screensaver starts or the display turns off a password is needed again."),
        {tr("lock"), tr("unlock"), tr("sign in"), tr("secure")});
    set(u"lock.lockNow", u"lock", tr("Lock now"), tr("Lock the screen right away."), {tr("lock screen"), tr("secure")});
    set(u"lock.sleep", u"lock", tr("Sleep the computer after"), tr("How long without use before the computer goes to sleep."),
        {tr("suspend"), tr("power"), tr("hibernate"), tr("battery"), tr("adapter")});
    set(u"lock.sleepBattery", u"lock", tr("Sleep on battery after"), tr("Used while the computer runs on its battery."),
        {tr("suspend"), tr("power"), tr("battery")});
    set(u"lock.keepOnMedia", u"lock", tr("Keep display on while media plays"), tr("A playing video or a call stops the screen from turning off."),
        {tr("video"), tr("inhibit"), tr("movie"), tr("stream"), tr("presentation")});
    set(u"lock.dim", u"lock", tr("Dim before turning off"), tr("The screen gets darker for a moment before it turns off."),
        {tr("brightness"), tr("dimming")});
    set(u"lock.oled", u"lock", tr("OLED screen"), tr("On an OLED screen the clock, date, counts and the words at the orbs are drawn only for a moment after movement."),
        {tr("oled"), tr("burn-in"), tr("screen type")});
    set(u"dock.position", u"dock", tr("Position on screen"), tr("Bottom, left or right edge."), {tr("edge"), tr("side"), tr("bottom")});
    set(u"dock.attached", u"dock", tr("Attached to the edge"), tr("Off: the dock floats a little away from the edge."), {tr("floating"), tr("margin")});
    set(u"dock.autohide", u"dock", tr("Hide automatically"), tr("The dock slides away until you move to the edge."), {tr("auto-hide"), tr("autohide"), tr("hidden")});
    set(u"dock.minimiseIntoIcon", u"dock", tr("Minimise windows into app icon"), tr("Minimised windows share their app's icon instead of a separate item."), {tr("minimise"), tr("minimize"), tr("hide"), tr("app icon"), tr("windows")});
    set(u"dock.size", u"dock", tr("Icon size"), tr("The size of the dock and everything in it."), {tr("big"), tr("small"), tr("large")});
    set(u"dock.magnify", u"dock", tr("Magnification"), tr("Icons grow as the pointer moves over them."), {tr("zoom"), tr("hover")});
    set(u"dock.previews", u"dock", tr("Window previews"), tr("Resting on an app shows its windows."), {tr("thumbnails"), tr("hover")});
    set(u"dock.previewDelay", u"dock", tr("Preview delay"), tr("How long the pointer rests before the windows show."), {tr("speed"), tr("hover")});
    set(u"dock.previewPictures", u"dock", tr("Live pictures of the windows"), tr("Off: the previews show the app's icon and the window titles. The dock never reads the screen then."), {tr("previews"), tr("pictures"), tr("screen")});
    set(u"dock.sections", u"dock", tr("Customise the dock"), tr("Add, remove and move its sections, on the dock itself."), {tr("sections"), tr("islands"), tr("zones"), tr("widgets")});
    set(u"dock.hideInTiling", u"dock", tr("Hide in tiling mode"), tr("The dock stays out of the way on tiling workspaces."), {tr("tiling")});
    set(u"notifications.dnd", u"notifications", tr("Do Not Disturb"), tr("Nothing pops up except critical alerts. Notifications are still kept."),
        {tr("dnd"), tr("quiet"), tr("silence"), tr("focus"), tr("do not disturb")});
    set(u"notifications.position", u"notifications", tr("Where pop-ups appear"), tr("The corner of the screen notifications show in."),
        {tr("popup"), tr("toast"), tr("corner"), tr("top"), tr("bottom")});
    set(u"notifications.timeout", u"notifications", tr("How long pop-ups stay"), tr("Hover a pop-up to keep it. Critical ones stay until handled."),
        {tr("popup"), tr("seconds"), tr("duration"), tr("timeout")});
    set(u"notifications.maxVisible", u"notifications", tr("At most on screen"), tr("More wait under the last one."),
        {tr("popup"), tr("stack"), tr("count"), tr("limit")});
    set(u"notifications.outputs", u"notifications", tr("Show on"), tr("The main screen only, or every screen."),
        {tr("monitor"), tr("screen"), tr("display")});
    set(u"notifications.apps", u"notifications", tr("Apps"), tr("Choose which apps may pop up."),
        {tr("mute"), tr("allow"), tr("block"), tr("silence"), tr("app")});
    set(u"desktop.mode", u"desktop", tr("Window style"), tr("Desktop: windows float. Tiling: windows fill the screen side by side."),
        {tr("tiling"), tr("floating"), tr("workspace"), tr("layout")});
    set(u"desktop.shortcuts", u"desktop", tr("Keyboard shortcuts"), tr("The keys that control taOS."), {tr("keys"), tr("hotkeys"), tr("bindings")});
    set(u"desktop.barMenus", u"desktop", tr("App menus in the top bar"), tr("The menus of taOS apps. Off: each window keeps its own."),
        {tr("menu bar"), tr("global menu"), tr("top bar")});
    set(u"desktop.foreignMenus", u"desktop", tr("Menus of other programs too"),
        tr("Helps Qt programs up to 6.9. Qt 6.10 and newer then have no menu anywhere."),
        {tr("menu bar"), tr("global menu"), tr("qt")});
    set(u"desktop.statusIcons", u"desktop", tr("Status icons in the top bar"), tr("The small icons of running programs, before the clock."),
        {tr("tray"), tr("system tray"), tr("menu bar"), tr("top bar")});
    set(u"desktop.frame", u"desktop", tr("Window frame"), tr("Islands: buttons and tools float as separate pills. Glass frame: the window is a pane of glass around its content."),
        {tr("glass"), tr("islands"), tr("title bar"), tr("decoration"), tr("border"), tr("window buttons")});
    set(u"desktop.hide", u"desktop", tr("Hide islands on inactive windows"), tr("The islands of a window you are not using fade out. They come back when you point at them."),
        {tr("glass"), tr("islands"), tr("title bar"), tr("decoration"), tr("border"), tr("window buttons")});
    set(u"sound.output", u"sound", tr("Output"), tr("Where sound plays."), {tr("speaker"), tr("headphones"), tr("hdmi")});
    set(u"sound.volume", u"sound", tr("Volume"), tr("How loud the output is."), {tr("loud"), tr("quiet")});
    set(u"sound.mute", u"sound", tr("Mute"), tr("Silence the output."), {tr("silent")});
    set(u"sound.input", u"sound", tr("Input"), tr("Which microphone is used."), {tr("microphone"), tr("mic")});
    set(u"sound.inputVolume", u"sound", tr("Input volume"), tr("How sensitive the microphone is."), {tr("microphone"), tr("gain")});
    set(u"sound.inputMute", u"sound", tr("Mute microphone"), tr("Stop the microphone from listening."), {tr("mic")});
    set(u"sound.feedback", u"sound", tr("Play feedback when volume changes"), tr("A short sound at the new level when you change the volume with the keys, the wheel or a slider."),
        {tr("click"), tr("beep"), tr("volume sound"), tr("feedback")});
    set(u"sound.alertVolume", u"sound", tr("Alert volume"), tr("How loud alerts and system sounds are, compared with the output volume."), {tr("alerts"), tr("notification")});
    set(u"sound.theme", u"sound", tr("Sound theme"), tr("The set of system sounds in use."), {tr("sounds"), tr("freedesktop"), tr("effects")});
    set(u"sound.alert", u"sound", tr("Alert sound"), tr("The sound for notifications. Select one to hear it."), {tr("notification"), tr("beep"), tr("chime"), tr("import")});
    set(u"sound.events", u"sound", tr("Play sounds for"), tr("Choose which events make a sound."),
        {tr("screenshot"), tr("trash"), tr("error"), tr("login"), tr("device"), tr("notification")});
    set(u"sound.quiet", u"sound", tr("Stay quiet"), tr("Do Not Disturb and the lock screen."), {tr("dnd"), tr("do not disturb"), tr("lock")});
    set(u"network.wifi", u"network", tr("Wi-Fi"), tr("Turn Wi-Fi on or off and join a network."), {tr("wifi"), tr("wireless"), tr("internet"), tr("password")});
    set(u"network.ethernet", u"network", tr("Ethernet"), tr("Turn wired Ethernet on or off."), {tr("ethernet"), tr("cable"), tr("wired"), tr("lan")});
    set(u"network.status", u"network", tr("Connection"), tr("How this device is connected right now."), {tr("ethernet"), tr("cable"), tr("online")});
    set(u"network.bluetooth", u"network", tr("Bluetooth"), tr("Turn Bluetooth on or off and connect devices."), {tr("headphones"), tr("pair"), tr("keyboard"), tr("mouse")});
    set(u"controller.current", u"controller", tr("Main controller"), tr("The controller this device is signed in to."), {tr("address"), tr("server"), tr("signed in")});
    set(u"controller.switch", u"controller", tr("Switch controller"), tr("Sign in to another controller and move every app to it."), {tr("switch"), tr("sign in"), tr("address"), tr("move"), tr("pi")});
    set(u"apps.web", u"apps", tr("Web apps"), tr("Open, rename, clone, clear the data of or remove a web app."),
        {tr("youtube"), tr("website"), tr("clone"), tr("account"), tr("sign out"), tr("clear data")});
    set(u"apps.containers", u"apps", tr("Container apps"), tr("Apps installed on the controller."), {tr("docker"), tr("service"), tr("remove")});
    set(u"apps.native", u"apps", tr("taOS apps"), tr("The apps that come with taOS."), {tr("open"), tr("launch")});
    set(u"apps.plugins", u"apps", tr("Plugins"), tr("Switch off or remove the plugins you installed."), {tr("plugin"), tr("extension"), tr("add-on"), tr("airpods")});
    set(u"defaultapps.browser", u"defaultapps", tr("Web browser"), tr("The app that opens web pages and links."), {tr("default"), tr("browser"), tr("web"), tr("http"), tr("https"), tr("html")});
    set(u"defaultapps.mail", u"defaultapps", tr("Mail"), tr("The app that opens mail links."), {tr("default"), tr("mail"), tr("email")});
    set(u"defaultapps.folders", u"defaultapps", tr("Folders"), tr("The app that opens folders."), {tr("default"), tr("files"), tr("folder"), tr("file manager")});
    set(u"defaultapps.text", u"defaultapps", tr("Text files"), tr("The app that opens text files."), {tr("default"), tr("text"), tr("editor"), tr("markdown")});
    set(u"defaultapps.pictures", u"defaultapps", tr("Pictures"), tr("The app that opens pictures."), {tr("default"), tr("photos"), tr("images"), tr("pictures")});
    set(u"defaultapps.pdf", u"defaultapps", tr("PDF files"), tr("The app that opens PDF files."), {tr("default"), tr("pdf"), tr("documents")});
    set(u"defaultapps.videos", u"defaultapps", tr("Videos"), tr("The app that opens videos."), {tr("default"), tr("video"), tr("movies")});
    set(u"defaultapps.music", u"defaultapps", tr("Music"), tr("The app that opens music."), {tr("default"), tr("music"), tr("audio")});
    set(u"gpu.cards", u"gpu", tr("Graphics cards"), tr("The cards taOS can use, with how much memory each has in use."),
        {tr("gpu"), tr("vram"), tr("nvidia"), tr("amd"), tr("intel")});
    set(u"gpu.runsOn", u"gpu", tr("Runs on"), tr("Limit an app, engine or model to certain graphics cards."),
        {tr("gpu"), tr("card"), tr("placement"), tr("pin")});
    set(u"gpu.memory", u"gpu", tr("Memory limit"), tr("Cap how much memory a model or an app's app group may use."),
        {tr("ram"), tr("limit"), tr("cap"), tr("vram budget")});
    set(u"about.device", u"about", tr("Device name"), tr("The name this device has on your network."), {tr("hostname")});
    set(u"about.controller", u"about", tr("Controller"), tr("The controller this device's apps are signed in to."), {tr("server"), tr("address"), tr("signed in")});
    set(u"about.version", u"about", tr("taOS version"), tr("The version of taOS that is running."), {tr("update"), tr("release")});
    set(u"about.hardware", u"about", tr("Hardware"), tr("Processor, memory and storage."), {tr("cpu"), tr("ram"), tr("disk"), tr("gpu")});
    set(u"about.activity", u"about", tr("Activity"), tr("Open live system activity."), {tr("monitor"), tr("usage"), tr("load")});
    return c;
}

} // namespace TaosSettings
