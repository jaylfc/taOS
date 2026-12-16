# SPDX-License-Identifier: AGPL-3.0-or-later
# The lock screen unit test (native/kwin/lock/tests/tst_lockscreen.qml), run as CTest.
#
# The test is plain QML: qmltestrunner loads the real LockScreen.qml with a mock
# `authenticator` context object, so no compilation is needed and the same run works
# from a checkout and from CI. QT_QPA_PLATFORM=offscreen keeps it headless; the QML
# import path is passed through QML2_IMPORT_PATH when the environment sets it (CI and
# the local rootless prefix do), otherwise Qt's default discovery applies.
#
# The runner is looked up in this order: the Qt6::qmltestrunner imported target
# (a CMAKE_PREFIX_PATH build), $TAOS_QMLTESTRUNNER (environment override), then a PATH
# lookup. When none is found the test is registered with a clear skip message instead
# of failing a checkout that has no Qt tools; CI installs Qt, so CI always runs it.
find_package(Qt6 6.8 QUIET COMPONENTS QmlTools)

set(TAOS_LOCK_QML_TEST ${CMAKE_CURRENT_SOURCE_DIR}/tst_lockscreen.qml)

if(TARGET Qt6::qmltestrunner)
    set(TAOS_QMLTESTRUNNER_BIN $<TARGET_FILE:Qt6::qmltestrunner>)
elseif(DEFINED ENV{TAOS_QMLTESTRUNNER})
    set(TAOS_QMLTESTRUNNER_BIN $ENV{TAOS_QMLTESTRUNNER})
else()
    find_program(TAOS_QMLTESTRUNNER_BIN qmltestrunner)
endif()

if(TAOS_QMLTESTRUNNER_BIN)
    add_test(NAME lockscreen-unlock-order
             COMMAND ${TAOS_QMLTESTRUNNER_BIN} -input ${TAOS_LOCK_QML_TEST})
    set_tests_properties(lockscreen-unlock-order PROPERTIES
        TIMEOUT 120
        ENVIRONMENT "QT_QPA_PLATFORM=offscreen;QT_QUICK_BACKEND=software")
else()
    add_test(NAME lockscreen-unlock-order
             COMMAND ${CMAKE_COMMAND} -E echo
                     "lockscreen-unlock-order: qmltestrunner not found, Qt tools not installed, test skipped")
    set_tests_properties(lockscreen-unlock-order PROPERTIES
        TIMEOUT 60
        PASS_REGULAR_EXPRESSION "test skipped")
endif()
