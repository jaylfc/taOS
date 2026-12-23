# SPDX-License-Identifier: AGPL-3.0-or-later
# The "Pair a new device" dialog of the desktop: the controller's pairing request, shown with its QR code.
# A library that taos-bar links, so no new process runs, and the tests exercise the code the bar runs.
find_package(Qt6 REQUIRED COMPONENTS Core Gui Qml Quick Network DBus Test)

add_library(taospairing STATIC
    src/pairingcontroller.cpp src/pairingcontroller.h
    src/lockwatch.cpp src/lockwatch.h
    src/qritem.cpp src/qritem.h
    src/dialoghost.cpp src/dialoghost.h
    src/focuskey.cpp src/focuskey.h
    ../common/session/desktopcreds.cpp ../common/session/desktopcreds.h
    ../common/qr/qrcode.cpp ../common/qr/qrcode.h)
target_include_directories(taospairing PUBLIC src ../common/session ../common/qr)
target_link_libraries(taospairing PUBLIC Qt6::Core Qt6::Gui Qt6::Quick Qt6::Qml Qt6::Network Qt6::DBus)
qt_add_resources(taospairing pairing_qml
    PREFIX /taos/pairing
    BASE ${CMAKE_CURRENT_SOURCE_DIR}
    FILES qml/PairDialog.qml qml/PairButton.qml qml/PairSwitch.qml)

# The tests never touch the desktop's session bus: the lock is faked, and the address below leads nowhere.
qt_add_executable(test_pairing tests/test_pairing.cpp tests/fakepairserver.h)
target_link_libraries(test_pairing PRIVATE taospairing taos_common Qt6::Test)
target_compile_definitions(test_pairing PRIVATE TAOS_COMMON_DIR="${TAOS_COMMON_DIR}")
add_test(NAME test_pairing COMMAND test_pairing)
set_tests_properties(test_pairing PROPERTIES
    ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software;LC_ALL=C;DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent/taos-pairing-test"
    TIMEOUT 240)
