# CMake generated Testfile for 
# Source directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages
# Build directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test([=[apps_tst_messages]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/rt_messages" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/tst_messages")
set_tests_properties([=[apps_tst_messages]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;38;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;0;")
add_test([=[apps_tst_history]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/rt_history" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/tst_history")
set_tests_properties([=[apps_tst_history]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;48;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;0;")
add_test([=[apps_tst_inflight]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/rt_inflight" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/tst_inflight")
set_tests_properties([=[apps_tst_inflight]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;58;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;0;")
add_test([=[apps_tst_scroll]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/rt_scroll" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/tst_scroll")
set_tests_properties([=[apps_tst_scroll]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;69;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;0;")
add_test([=[apps_tst_messages_touch]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/rt_touch" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/messages/tst_messages_touch")
set_tests_properties([=[apps_tst_messages_touch]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;79;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/messages/CMakeLists.txt;0;")
