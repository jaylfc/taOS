// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

TaosWindow {
    id: win
    objectName: "weatherWindow"
    width: 1100
    height: 760
    minimumWidth: 320
    minimumHeight: 440
    title: qsTr("Weather")

    readonly property bool compact: Look.isCompact(width)
    property bool showDetail: false
    // On a phone the forecast comes first as soon as a place is known, once:
    // whoever went back to the list stays there.
    property bool opened: false

    function openFirst() {
        if (opened || !eng.viewing || Object.keys(eng.viewing).length === 0) return
        opened = true
        if (narrowList.searchText.length === 0) showDetail = true  // never away from under a search
    }

    WeatherEngine {
        id: eng
        objectName: "weather"
        session: Taos.session
        onChanged: win.openFirst()
    }
    Component.onCompleted: { eng.refresh(); win.openFirst() }

    // An open window does not show the weather of this morning.
    Timer {
        interval: 15 * 60 * 1000
        repeat: true
        running: win.visible
        onTriggered: eng.refresh()
    }

    function openPlace(loc) {
        if (!loc) return
        win.opened = true
        eng.openLocation(loc)
        win.showDetail = true
    }

    FocusScope {
        anchors.fill: parent
        focus: true

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 0
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 56
                visible: win.compact && win.showDetail
                color: Look.surface
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 8
                    TaosButton {
                        objectName: "backButton"
                        text: qsTr("Back")
                        accessibleName: qsTr("Back to locations")
                        variant: "ghost"
                        glyph: "chevron-left"
                        onClicked: { win.showDetail = false; narrowList.focusSearch() }
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: eng.place.length > 0 ? eng.place : qsTr("Weather")
                        font.pixelSize: Look.title
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                RowLayout {
                    anchors.fill: parent
                    spacing: 0
                    visible: !win.compact

                    Rectangle {
                        Layout.preferredWidth: Look.sideWidth
                        Layout.fillHeight: true
                        color: Look.surface

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 12
                            spacing: 10

                            TaosText {
                                text: qsTr("Weather")
                                font.pixelSize: Look.title
                                font.weight: Font.Bold
                                Accessible.role: Accessible.Heading
                                Accessible.name: text
                            }

                            PlaceList {
                                id: wideList
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                engine: eng
                                compact: false
                                onPlaceChosen: (loc) => win.openPlace(loc)
                            }
                        }
                    }

                    Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: Look.hairline }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        ForecastPane { anchors.fill: parent; engine: eng }
                    }
                }

                Item {
                    anchors.fill: parent
                    visible: win.compact

                    Rectangle {
                        anchors.fill: parent
                        visible: !win.showDetail
                        color: Look.surface
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 12
                            spacing: 10
                            TaosText {
                                text: qsTr("Weather")
                                font.pixelSize: Look.title
                                font.weight: Font.Bold
                                Accessible.role: Accessible.Heading
                                Accessible.name: text
                            }
                            PlaceList {
                                id: narrowList
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                engine: eng
                                compact: true
                                onPlaceChosen: (loc) => win.openPlace(loc)
                            }
                        }
                    }

                    ForecastPane {
                        anchors.fill: parent
                        visible: win.showDetail
                        engine: eng
                        compact: true
                    }
                }
            }
        }
    }
}
