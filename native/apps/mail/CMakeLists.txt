# SPDX-License-Identifier: AGPL-3.0-or-later
find_package(Qt6 6.8 REQUIRED COMPONENTS Qml Quick QuickControls2 Gui)

set(MAIL_QML Main.qml DesktopLayout.qml PhoneLayout.qml Sidebar.qml MessageList.qml ReaderPane.qml ComposeSheet.qml MailIcon.qml)
set(MAIL_CPP src/mailengine.cpp src/mailengine.h src/mailmodels.cpp src/mailmodels.h)

add_library(taos_mail_engine OBJECT ${MAIL_CPP})
target_include_directories(taos_mail_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src)
target_link_libraries(taos_mail_engine PUBLIC taosqt Qt6::Core Qt6::Gui Qt6::Qml)
set_target_properties(taos_mail_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)

taos_add_native_app(
  APP_ID my.taos.mail
  DISPLAY_NAME "Mail"
  COMMENT "Read and send email"
  CATEGORIES Office Network Email
  QML_MAIN Main.qml
  QML_FILES DesktopLayout.qml PhoneLayout.qml Sidebar.qml MessageList.qml ReaderPane.qml ComposeSheet.qml MailIcon.qml
  LIBS Qt6::Quick Qt6::QuickControls2)
taos_apps_use_common(taos-mail)
target_link_libraries(taos-mail PRIVATE taos_mail_engine)
set(TAOS_MAIL_QML ${MAIL_QML} PARENT_SCOPE)

# ---- tests -------------------------------------------------------------------------------------
find_package(Qt6 6.8 REQUIRED COMPONENTS Test)
add_executable(tst_mail tests/tst_mail.cpp)
target_link_libraries(tst_mail PRIVATE taos_mail_engine taosqt Qt6::Test Qt6::Quick Qt6::QuickControls2 Qt6::Qml)
target_include_directories(tst_mail PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${CMAKE_CURRENT_SOURCE_DIR}/../tests)
target_compile_definitions(tst_mail PRIVATE FAKE_APPS_PY="${CMAKE_CURRENT_SOURCE_DIR}/tests/fake_mail_controller.py"
                           MAIL_SRC_DIR="${CMAKE_CURRENT_SOURCE_DIR}")
taos_apps_use_common(tst_mail)
set(_abs)
foreach(f ${MAIL_QML})
  list(APPEND _abs ${CMAKE_CURRENT_SOURCE_DIR}/${f})
endforeach()
qt_add_resources(tst_mail "tst_mail_qml" PREFIX "/my.taos.mail" BASE ${CMAKE_CURRENT_SOURCE_DIR} FILES ${_abs})
add_test(NAME apps_tst_mail COMMAND ${CMAKE_COMMAND} -E env XDG_RUNTIME_DIR=${CMAKE_CURRENT_BINARY_DIR}/rt_mail
         QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software $<TARGET_FILE:tst_mail>)
set_tests_properties(apps_tst_mail PROPERTIES TIMEOUT 300)
