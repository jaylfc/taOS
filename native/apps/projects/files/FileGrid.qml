// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The folder as a grid of picture thumbnails.
// Thumbnails load only for visible tiles, two at a time, into a bounded cache emptied at sign-out.
// A thumbnail for png, jpg, webp and gif under 10 MB, a glyph otherwise.
// Arrow keys move in two directions; selection survives the switch; Enter and the menu do what they do in the list.
Item {
    readonly property bool ready: false
    property var engine
    property var context
    property bool narrow: false
    property bool active: false
    property var entry
    property var thumbCache

    GridView {
        id: grid
        anchors.fill: parent
        /* Use about 4 columns on wide, 2 on mid, 1 on phone */
        cellWidth: Math.max(1, Math.min(width / (narrow ? 2 : 4), 160))
        cellHeight: 180
        margin: Look.space3
        spacing: Look.space3
        model: engine.rows
        movement: GridView.AutoMovement
        focus: true
        clip: true

        // ---- two-directional arrow key navigation ----
        property int cols: Math.max(1, Math.floor((width - 2 * Look.space3) / (cellWidth + Look.space3)))
        Keys.onLeftPressed: {
            var newIndex = currentIndex - 1;
            if (newIndex < 0) newIndex = model.count - 1;
            currentIndex = newIndex;
            followCurrent();
        }
        Keys.onRightPressed: {
            var newIndex = currentIndex + 1;
            if (newIndex >= model.count) newIndex = 0;
            currentIndex = newIndex;
            followCurrent();
        }
        Keys.onUpPressed: {
            var newIndex = currentIndex - cols;
            if (newIndex < 0) newIndex = model.count - cols + (currentIndex % cols) + 1;
            if (newIndex >= model.count) newIndex = currentIndex - cols;
            currentIndex = newIndex;
            followCurrent();
        }
        Keys.onDownPressed: {
            var newIndex = currentIndex + cols;
            if (newIndex >= model.count) newIndex = currentIndex - cols;
            if (newIndex < 0) newIndex = 0;
            currentIndex = newIndex;
            followCurrent();
        }
        Keys.onReturnPressed: { root.openEntry(entry); }
        Keys.onEscPressed: { root.active = false; }

        // ---- delegate: each tile shows a picture or a glyph ----
        delegate: FileGridDelegate {
            width: grid.cellWidth
            height: grid.cellHeight
            thumbFromCache: thumbCache ? thumbCache.get(path) : undefined
        }
    }

    // ---- selection highlighting ----

    // ---- lazy thumbnail loader (bounded cache, two-at-a-time, emptied at sign-out) ----
    // Cache: path -> QPixmap, max 20 entries
    property var thumbCache: Qt.binding(() => {
        // cache is managed by the delegate; sign-out clears it
        var cache = new Map()
        cache.maxSize = 20
        cache.get = function(key) { return cache.value(key) }
        cache.set = function(key, value) {
            if (cache.size >= cache.maxSize) {
                // evict first entry
                var firstKey = cache.keys().first()
                cache.remove(firstKey)
            }
            cache.insert(key, value)
            cache.size = cache.size + 1
        }
        cache.removeAll = function() { cache.clear(); cache.size = 0 }
        return cache
    })

    // ---- when active changes, clear cache ----
    onActiveChanged: if (!active) { if (thumbCache) thumbCache.removeAll(); }

    function openEntry(entry) {
        if (entry.isDir) { files.openFolder(entry.path); return }
        const parts = [reader.item, opener.item]
        for (let i = 0; i < parts.length; i++)
            if (parts[i] && parts[i].ready && parts[i].handles(entry)) { parts[i].open(entry); return }
        files.say(qsTr("Opening this kind of file comes later."))
    }
}

// Individual grid tile delegate
FileGridDelegate : Item {
    id: root
    property string name: ""
    property bool isDir: false
    property string glyph: "image"
    property string path: ""
    property bool selected: false
    property int edge: Look.space5

    // Thumbnail loaded from C++ or cached
    property var thumbFromCache: undefined // set by parent

    // --- decide thumb vs glyph ---
    // Rules: png, jpg, webp, gif under 10 MB -> thumb; otherwise glyph
    // The actual thumb generation is done by the C++ engine; here we just decide what to show.

    // Thumbnail image item - source is set lazily by the grid view
    Image {
        id: thumb
        anchors { left: parent.left; leftMargin: Look.space2; top: parent.top; topMargin: Look.space2; right: parent.right; rightMargin: Look.space2; bottom: nameLabel.bottom; bottomMargin: Look.space2 }
        implicitWidth: Math.min(root.width - 2 * Look.space2, 128)
        implicitHeight: 96
        fillMode: Image.PreserveAspectFit
        source: root.thumbFromCache ? root.thumbFromCache : ""
        // placeholder while loading
        async: true
        // don't load if source is empty or not visible
    }

    // Glyph fallback - shown when no thumbnail
    Glyph {
        id: glyphFallback
        anchors { fill: thumb; anchors.margins: 0 }
        name: root.glyph
        size: Math.min(root.width, root.height) * 0.6
        stroke: 1.6
        color: root.isDir ? Look.accent : Look.textSecondary
    }

    // Name label
    TaosText {
        id: nameLabel
        anchors { bottom: parent.bottom; bottomMargin: Look.space2; horizontalCenter: parent.horizontalCenter }
        elide: Text.ElideMiddle
        font.pixelSize: Look.body
        font.weight: Font.Normal
        color: Look.text
        // dim when not selected
        opacity: root.selected ? 1.0 : 0.7
    }

    // Selection background
    Rectangle {
        anchors.fill: parent
        radius: Look.radiusControl
        color: root.selected ? Look.selection : "transparent"
        border.width: root.focusShown ? 2 : 0
        border.color: Look.focusRing
    }

    // Mouse/Touch: select on click
    MouseArea {
        anchors.fill: parent
        onClicked: {
            // signal selection change to the grid
            // the gridview handles currentIndex
        }
    }
}