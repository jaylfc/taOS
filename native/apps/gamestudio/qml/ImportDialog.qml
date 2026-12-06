// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Dialogs

// The system's file chooser, loaded only when the person asks for it.
FileDialog {
    signal picked(url file)
    title: qsTr("Choose a file to import")
    nameFilters: [qsTr("Images, models and sounds (*.png *.jpg *.jpeg *.webp *.svg *.glb *.gltf *.obj *.fbx *.blend *.ogg *.wav *.mp3 *.flac)"), qsTr("All files (*)")]
    onAccepted: picked(selectedFile)
}
