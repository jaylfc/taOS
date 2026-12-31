# SPDX-License-Identifier: AGPL-3.0-or-later
# Adds the quick settings QML files as resources (prefix /taos/quicksettings) to a target.
# CMAKE_CURRENT_FUNCTION_LIST_DIR resolves to this file's directory, so callers outside
# quicksettings/ (the intended use) get the right base and file paths.
function(taos_add_quicksettings_qml target)
    qt_add_resources(${target} ${target}_quicksettings_resources
        PREFIX /taos/quicksettings
        BASE ${CMAKE_CURRENT_FUNCTION_LIST_DIR}
        FILES
            ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/qml/QuickSettings.qml
            ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/qml/QsMain.qml
            ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/qml/QsTile.qml
            ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/qml/QsAction.qml
            ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/qml/QsGlyph.qml
            ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/qml/QsFoot.qml
            ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/qml/QsPhoneTile.qml
            ${CMAKE_CURRENT_FUNCTION_LIST_DIR}/qml/QsPhonePanel.qml)
endfunction()
