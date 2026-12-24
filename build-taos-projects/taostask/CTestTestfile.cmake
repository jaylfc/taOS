# CMake generated Testfile for 
# Source directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask
# Build directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/taostask
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test([=[apps_tst_taostask_logic]=] "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/taostask/tst_taostask_logic")
set_tests_properties([=[apps_tst_taostask_logic]=] PROPERTIES  TIMEOUT "120" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask/CMakeLists.txt;14;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask/CMakeLists.txt;0;")
add_test([=[apps_tst_taostask_engine]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/taostask/rt_engine" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/taostask/tst_taostask_engine")
set_tests_properties([=[apps_tst_taostask_engine]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask/CMakeLists.txt;38;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask/CMakeLists.txt;0;")
add_test([=[apps_tst_taostask_ui]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/taostask/rt_ui" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/taostask/tst_taostask_ui")
set_tests_properties([=[apps_tst_taostask_ui]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask/CMakeLists.txt;98;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask/CMakeLists.txt;0;")
add_test([=[apps_tst_taostask_touch]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/taostask/rt_touch" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/taostask/tst_taostask_touch")
set_tests_properties([=[apps_tst_taostask_touch]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask/CMakeLists.txt;118;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/taostask/CMakeLists.txt;0;")
