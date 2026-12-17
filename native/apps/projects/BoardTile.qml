// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A card tile wired to the board engine: open it, move it (menu or drag), see who holds it. The model roles of
// CardModel arrive as the required properties.
CardTile {
    id: tile
    required cardId
    required title
    required status
    required priority
    required priorityName
    required labels
    required holder
    required age
    required held
    required strikes
    required strikeStep
    required pending
    required pendingText
    required errorText
    required blocked
    required isNew
    required comments
    required preview
    property var engine
    property string cursorId: ""
    property bool sheetMode: false
    signal menuAt(string id, var item)
    signal dragBegin(string id, point scenePos)
    signal dragMove(point scenePos)
    signal dragEnd(point scenePos)
    signal cursorTo(string id)

    holderName: engine && engine.currentUserId !== "" && engine.currentUserId === holder ? qsTr("You") : holder
    holderIsMe: engine && engine.currentUserId !== "" && engine.currentUserId === holder
    selected: engine && engine.selectedCardId === cardId
    cursor: cursorId === cardId
    compact: sheetMode
    showPreview: !sheetMode && preview !== ""
    objectName: "tile-" + cardId

    onActivated: { tile.cursorTo(cardId); engine.selectCard(cardId) }
    onMenuRequested: tile.menuAt(cardId, tile)
    onLongPressed: if (sheetMode) tile.menuAt(cardId, tile)

    DragHandler {
        id: dh
        enabled: !tile.sheetMode && tile.engine && tile.engine.actionsEnabled && !tile.pending
        target: null
        cursorShape: Qt.ClosedHandCursor
        onActiveChanged: {
            tile.dragging = active
            if (active) tile.dragBegin(tile.cardId, centroid.scenePosition)
            else tile.dragEnd(centroid.scenePosition)
        }
        onCentroidChanged: if (active) tile.dragMove(centroid.scenePosition)
    }
}
