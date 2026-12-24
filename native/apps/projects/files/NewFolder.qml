// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// New folder dialog. Validates the name (not empty, not slash, not dot),
// checks the listing for existing names, and shows a refusal in the controller's words.
C.Dialog {
    id: root
    title: qsTr("New folder")
    objectName: "newFolderDialog"
    standardButtons: C.Dialog.Cancel | C.Dialog.Ok
    onAccepted: root.accept()
    onRejected: root.reject()

    ColumnLayout {
        anchors { verticalCenter: parent.verticalCenter; horizontalCenter: parent.horizontalCenter; margins: Look.space4 }
        spacing: Look.space3

        TaosText {
            text: qsTr("Name")
            font.pixelSize: Look.body
            color: Look.textPrimary
        }

        TaosTextField {
            id: nameField
            objectName: "newFolderName"
            placeholderText: qsTr("Folder name")
            selectAllOnFocus: true
            validation: C.Validator {
                valid: nameField.text.isEmpty() || plainName(nameField.text)
                bottomText: qsTr("Invalid folder name: must not be empty, begin with '/' or be '.' or '..'")
            }
        }

        TaosText {
            id: existsWarning
            visible: false
            text: qsTr("A folder with this name already exists.")
            color: Look.error
            font.pixelSize: Look.caption
            Layout.leftMargin: Look.space2
        }
    }

    function setEngine(engine) {
        m_engine = engine
        connect(m_engine, &FilesEngine::rowsChanged, this, &NewFolder::checkExisting)
    }

    function checkExisting() {
        if (!m_engine) return
        const QString text = nameField.text.trimmed
        if (text.isEmpty()) {
            existsWarning.visible = false
            return
        }
        const QStringList names = m_engine.names()
        const bool exists = names.anyMatching(text, Qt::CaseInsensitive)
        existsWarning.visible = exists
        // Enable OK only if name is valid and doesn't already exist
        const bool valid = plainName(text) && !exists
        root.buttonBox.button(C.Dialog.Ok).enabled = valid
    }

    function accept() {
        const QString text = nameField.text.trimmed
        if (!plainName(text)) {
            // Show refusal - the plainName check already handles empty, /, ., ..
            // The route will return an error, and the UI will show it
            // But we should also check if the folder already exists
            const QStringList names = m_engine.names()
            if (names.anyMatching(text, Qt::CaseInsensitive)) {
                // Folder already exists - show refusal
                existsWarning.visible = true
                return
            }
            // Show generic refusal
            root.say(u"Invalid folder name"_s)
            return
        }
        // Check if folder already exists (race condition guard)
        if (m_engine && m_engine.names().anyMatching(text, Qt::CaseInsensitive)) {
            existsWarning.visible = true
            return
        }
        // Call the mkdir route via the engine
        m_engine.openFolder(text)
        root.accept()
    }

    property var m_engine

    function plainName(const QString &n)
    {
        return !n.isEmpty() && n != "."_L1 && n != ".."_L1 && !n.contains(u'/') && !n.contains(QChar(0));
    }
}