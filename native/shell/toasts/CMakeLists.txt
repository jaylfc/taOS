# SPDX-License-Identifier: AGPL-3.0-or-later
# taos-toasts: the toast surface of the session (interactive notification popups). The logic (settings, model,
# the taos-notifyd link, the CLI) is a static library so the tests link the very code the binary runs.
find_package(Qt6 REQUIRED COMPONENTS Core Gui DBus Quick Qml Test)

# Headless DND/muted-app filter rules (no QtQuick/QtGui) so daemons like taos-pilld can reuse decide() and ToastSettings.
add_library(taostoasts_rules STATIC
    src/toast.cpp src/toast.h
    src/toastsettings.cpp src/toastsettings.h)
target_include_directories(taostoasts_rules PUBLIC src ../common)
target_link_libraries(taostoasts_rules PUBLIC Qt6::Core)
set_target_properties(taostoasts_rules PROPERTIES POSITION_INDEPENDENT_CODE ON)

add_library(taostoasts_core STATIC
    src/toastmodel.cpp src/toastmodel.h
    src/notifydlink.cpp src/notifydlink.h
    src/toastcli.cpp src/toastcli.h
    src/toastcontroller.cpp src/toastcontroller.h)
target_include_directories(taostoasts_core PUBLIC src)
target_link_libraries(taostoasts_core PUBLIC taostoasts_rules taos_common taos_iconwatch Qt6::Core Qt6::Gui Qt6::DBus Qt6::Quick Qt6::Qml)
target_compile_definitions(taostoasts_core PUBLIC TAOS_TOASTS_VERSION="${PROJECT_VERSION}")

qt_add_executable(taos-toasts src/main.cpp src/toastmanager.cpp src/toastmanager.h src/toastipc.cpp src/toastipc.h)
qt_add_resources(taos-toasts toasts_resources
    PREFIX /taos/toasts
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES qml/ToastStack.qml qml/Toast.qml qml/ToastPanel.qml qml/ToastButton.qml qml/ReplyField.qml
        qml/ToastGlyph.qml qml/ToastPicture.qml qml/ToastActions.qml)
target_link_libraries(taos-toasts PRIVATE taostoasts_core LayerShellQt::Interface)
install(TARGETS taos-toasts RUNTIME DESTINATION bin)

function(taos_toasts_test name)
    qt_add_executable(${name} tests/${name}.cpp)
    target_link_libraries(${name} PRIVATE taostoasts_core Qt6::Test ${ARGN})
    target_compile_definitions(${name} PRIVATE TAOS_TOASTS_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml")
    add_test(NAME ${name} COMMAND ${name})
    # never a real session bus: the D-Bus tests start their own daemon
    set_tests_properties(${name} PROPERTIES
        ENVIRONMENT "QT_QPA_PLATFORM=offscreen;LC_ALL=C;DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent/taos-toasts-test"
        TIMEOUT 120)
endfunction()
taos_toasts_test(test_toastsettings)
taos_toasts_test(test_toastmodel)
taos_toasts_test(test_toastqml)
taos_toasts_test(test_toastlook)
taos_toasts_test(test_toasts_e2e taosnotifyd_core)
# The surface manager itself (real QML from the resources, as the binary loads it; not layer-shell offscreen).
taos_toasts_test(test_toastmanager LayerShellQt::Interface)
target_sources(test_toastmanager PRIVATE src/toastmanager.cpp src/toastmanager.h)
qt_add_resources(test_toastmanager toasts_test_resources
    PREFIX /taos/toasts
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES qml/ToastStack.qml qml/Toast.qml qml/ToastPanel.qml qml/ToastButton.qml qml/ReplyField.qml
        qml/ToastGlyph.qml qml/ToastPicture.qml qml/ToastActions.qml)

# Dev tool: renders toasts over the wallpaper offscreen, for screenshots (tests/toastshot.cpp).
qt_add_executable(toastshot tests/toastshot.cpp)
target_link_libraries(toastshot PRIVATE taostoasts_core Qt6::Quick Qt6::Qml)
target_compile_definitions(toastshot PRIVATE TAOS_TOASTS_QML_DIR="${CMAKE_CURRENT_SOURCE_DIR}/qml"
    TAOS_TOASTS_TESTS_DIR="${CMAKE_CURRENT_SOURCE_DIR}/tests" TAOS_TOASTS_ICONS="${CMAKE_CURRENT_SOURCE_DIR}/../../apps/icons")
