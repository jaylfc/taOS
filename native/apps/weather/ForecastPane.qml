// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos.Data 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

Flickable {
    id: pane
    property var engine: null
    property bool compact: false
    readonly property int dayWidth: compact ? 52 : 64
    readonly property int tempWidth: compact ? 38 : 48
    // on the smallest screens the icon speaks for itself (the row still says it to a screen reader)
    readonly property bool roomForWords: width >= 350
    clip: true
    contentWidth: width
    contentHeight: body.implicitHeight + 32
    boundsBehavior: Flickable.StopAtBounds

    ScrollBar.vertical: TaosScrollBar { orientationName: "vertical" }

    ColumnLayout {
        id: body
        width: Math.min(parent.width - 32, 860)
        x: Math.max(16, (parent.width - width) / 2)
        y: 16
        spacing: Look.space4

        TaosText {
            objectName: "placeLabel"
            visible: !pane.compact
            Layout.fillWidth: true
            text: pane.engine && pane.engine.place.length > 0 ? pane.engine.place : qsTr("Weather")
            font.pixelSize: Look.display
            font.weight: Font.Bold
            wrapMode: Text.Wrap
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            TaosText {
                visible: !!(pane.engine && pane.engine.home && pane.engine.home.name && pane.engine.viewing
                         && pane.engine.home.latitude === pane.engine.viewing.latitude
                         && pane.engine.home.longitude === pane.engine.viewing.longitude)
                text: qsTr("Home")
                color: Look.textSecondary
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "setHomeButton"
                visible: pane.engine && pane.engine.viewing && Object.keys(pane.engine.viewing).length > 0
                         && !(pane.engine.home && pane.engine.home.latitude === pane.engine.viewing.latitude
                              && pane.engine.home.longitude === pane.engine.viewing.longitude)
                text: qsTr("Set as home")
                accessibleName: qsTr("Set as home")
                onClicked: if (pane.engine) pane.engine.setAsHome(pane.engine.viewing)
            }
        }

        TaosText {
            objectName: "statusLoading"
            visible: pane.engine && pane.engine.loading && !pane.engine.available
            text: qsTr("Loading forecast...")
            color: Look.textSecondary
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        TaosText {
            objectName: "statusEmpty"
            visible: pane.engine && !pane.engine.loading && !pane.engine.available && pane.engine.errorText.length === 0
            text: qsTr("Search for a location to see the weather.")
            color: Look.textSecondary
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        TaosText {
            objectName: "statusSignedOut"
            visible: pane.engine && !pane.engine.signedIn
            text: qsTr("Signed out. Your place and units are kept on this computer.")
            color: Look.textSecondary
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        TaosText {
            objectName: "prefsError"
            visible: pane.engine && pane.engine.prefsError.length > 0
            text: pane.engine ? pane.engine.prefsError : ""
            color: Look.danger
            wrapMode: Text.Wrap
            Layout.fillWidth: true
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }

        Rectangle {
            visible: pane.engine && pane.engine.errorText.length > 0 && !pane.engine.loading
            Layout.fillWidth: true
            radius: Look.radiusCard
            color: Look.surface
            implicitHeight: errCol.implicitHeight + 24
            ColumnLayout {
                id: errCol
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8
                TaosText {
                    objectName: "statusError"
                    Layout.fillWidth: true
                    text: pane.engine ? pane.engine.errorText : ""
                    color: Look.danger
                    wrapMode: Text.Wrap
                }
                TaosButton {
                    objectName: "retryButton"
                    text: qsTr("Try again")
                    accessibleName: qsTr("Try again")
                    onClicked: if (pane.engine) pane.engine.retry()
                }
            }
        }

        TaosText {
            objectName: "statusOffline"
            visible: pane.engine && pane.engine.offline && pane.engine.available
            text: pane.engine && pane.engine.fetchedText.length > 0 ? pane.engine.fetchedText : qsTr("Offline")
            color: Look.textSecondary
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }

        Rectangle {
            visible: pane.engine && pane.engine.available
            Layout.fillWidth: true
            radius: Look.radiusCard
            color: Look.surface
            implicitHeight: currentCol.implicitHeight + 32

            ColumnLayout {
                id: currentCol
                anchors.fill: parent
                anchors.margins: 16
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12
                    WeatherIcon {
                        objectName: "currentIcon"
                        size: 56
                        color: Look.text
                        name: pane.engine && pane.engine.current ? pane.engine.weatherIcon(pane.engine.current.weatherCode || 0, pane.engine.current.isDay) : "cloudy"
                    }
                    TaosText {
                        objectName: "tempValue"
                        text: pane.engine && pane.engine.current ? pane.engine.displayTemp(pane.engine.current.temperature || 0) : ""
                        font.pixelSize: 56
                        color: Look.text
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        TaosText { text: pane.engine ? pane.engine.condition : ""; color: Look.text; font.pixelSize: Look.title; wrapMode: Text.Wrap; Layout.fillWidth: true }
                        TaosText { text: pane.engine && pane.engine.current ? qsTr("Feels like %1").arg(pane.engine.displayTemp(pane.engine.current.feelsLike || 0)) : ""; color: Look.textSecondary; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    }
                }
                Flow {
                    objectName: "currentDetails"
                    Layout.fillWidth: true
                    spacing: 16
                    TaosText { text: pane.engine && pane.engine.current ? qsTr("Humidity %1%").arg(pane.engine.current.humidity) : ""; color: Look.textSecondary }
                    TaosText {
                        objectName: "windValue"
                        text: pane.engine && pane.engine.current ? qsTr("Wind %1 %2 %3").arg(pane.engine.displayWind(pane.engine.current.windSpeed || 0)).arg(pane.engine.windUnitLabel()).arg(pane.engine.windDirectionLabel(pane.engine.current.windDirection || 0)) : ""
                        color: Look.textSecondary
                        Accessible.name: pane.engine && pane.engine.current ? qsTr("Wind %1 %2, direction %3").arg(pane.engine.displayWind(pane.engine.current.windSpeed || 0)).arg(pane.engine.windUnitLabel()).arg(pane.engine.windDirectionLabel(pane.engine.current.windDirection || 0)) : ""
                    }
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 8
            TaosText { text: qsTr("Units"); color: Look.textSecondary; font.pixelSize: Look.small }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Segmented {
                    objectName: "tempUnitSegment"
                    pill: true
                    accessibleName: qsTr("Temperature unit")
                    currentId: pane.engine ? pane.engine.tempUnit : "C"
                    model: [
                        { id: "C", text: "°C" },
                        { id: "F", text: "°F" }
                    ]
                    onActivated: (id) => { if (pane.engine && pane.engine.tempUnit !== id) pane.engine.toggleTempUnit() }
                }
                Segmented {
                    objectName: "windUnitSegment"
                    pill: true
                    accessibleName: qsTr("Wind speed unit")
                    currentId: pane.engine ? pane.engine.windUnit : "kmh"
                    model: [
                        { id: "kmh", text: qsTr("km/h") },
                        { id: "mph", text: qsTr("mph") }
                    ]
                    onActivated: (id) => { if (pane.engine && pane.engine.windUnit !== id) pane.engine.toggleWindUnit() }
                }
            }
        }

        TaosText {
            visible: pane.engine && pane.engine.daily.length > 0
            text: qsTr("7-day forecast")
            font.pixelSize: Look.heading
            font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 12
            Layout.rightMargin: 12
            spacing: 8
            visible: pane.engine && pane.engine.daily.length > 0
            TaosText { Layout.preferredWidth: pane.dayWidth; text: qsTr("Day"); color: Look.textSecondary; font.pixelSize: Look.small; Accessible.ignored: true }
            Item { implicitWidth: 18; implicitHeight: 1 }
            TaosText { Layout.fillWidth: true; Layout.minimumWidth: 0; text: pane.roomForWords ? qsTr("Conditions") : ""; color: Look.textSecondary; font.pixelSize: Look.small; Accessible.ignored: true }
            TaosText { objectName: "lowHead"; Layout.preferredWidth: pane.tempWidth; text: qsTr("Low"); color: Look.textSecondary; font.pixelSize: Look.small; horizontalAlignment: Text.AlignRight; Accessible.ignored: true }
            TaosText { objectName: "highHead"; Layout.preferredWidth: pane.tempWidth; text: qsTr("High"); color: Look.textSecondary; font.pixelSize: Look.small; horizontalAlignment: Text.AlignRight; Accessible.ignored: true }
            TaosText { Layout.preferredWidth: 56; text: qsTr("Rain"); color: Look.textSecondary; font.pixelSize: Look.small; horizontalAlignment: Text.AlignRight; Accessible.role: Accessible.StaticText; Accessible.name: qsTr("Rain") }
        }

        ColumnLayout {
            objectName: "dailyList"
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: pane.engine ? pane.engine.daily : []
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true
                    implicitHeight: 48
                    radius: Look.radiusControl
                    color: Look.surface
                    Accessible.role: Accessible.ListItem
                    Accessible.name: {
                        if (!pane.engine) return ""
                        const day = pane.engine.dayLabel(modelData.date || "", index)
                        const cond = pane.engine.conditionLabel(modelData.weatherCode || 0)
                        const low = pane.engine.displayTemp(modelData.tempMin || 0)
                        const high = pane.engine.displayTemp(modelData.tempMax || 0)
                        const rain = (modelData.precipitation || 0) > 0 ? qsTr(", rain %1 millimetres").arg(Number(modelData.precipitation).toFixed(1)) : ""
                        return qsTr("%1, %2, Lowest %3, Highest %4%5").arg(day).arg(cond).arg(low).arg(high).arg(rain)
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 12
                        anchors.rightMargin: 12
                        spacing: 8
                        TaosText { Layout.preferredWidth: pane.dayWidth; text: pane.engine ? pane.engine.dayLabel(modelData.date || "", index) : ""; color: Look.text; Accessible.ignored: true }
                        WeatherIcon {
                            objectName: "dailyIcon" + index
                            size: 18
                            color: Look.textSecondary
                            name: pane.engine ? pane.engine.weatherIcon(modelData.weatherCode || 0, true) : "cloudy"
                        }
                        TaosText {
                            objectName: "dailyWords" + index
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            text: pane.engine && pane.roomForWords ? pane.engine.conditionLabel(modelData.weatherCode || 0) : ""
                            color: Look.textSecondary
                            elide: Text.ElideRight
                            Accessible.ignored: true
                        }
                        TaosText { objectName: "dailyLow" + index; text: pane.engine ? pane.engine.displayTemp(modelData.tempMin || 0) : ""; color: Look.textSecondary; Layout.preferredWidth: pane.tempWidth; horizontalAlignment: Text.AlignRight; Accessible.ignored: true }
                        TaosText { objectName: "dailyHigh" + index; text: pane.engine ? pane.engine.displayTemp(modelData.tempMax || 0) : ""; color: Look.text; Layout.preferredWidth: pane.tempWidth; horizontalAlignment: Text.AlignRight; Accessible.ignored: true }
                        TaosText { text: (modelData.precipitation || 0) > 0 ? qsTr("%1 mm").arg(Number(modelData.precipitation).toFixed(1)) : ""; color: Look.textSecondary; Layout.preferredWidth: 56; horizontalAlignment: Text.AlignRight; Accessible.ignored: true }
                    }
                }
            }
        }

        Item { Layout.fillHeight: true; Layout.minimumHeight: 8 }
    }
}
