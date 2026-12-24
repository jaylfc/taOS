# CMake generated Testfile for 
# Source directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/setup
# Build directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/setup
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test([=[setup_logic]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/setup/rt_tst_setup" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/setup/tst_setup")
set_tests_properties([=[setup_logic]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/setup/CMakeLists.txt;43;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/setup/CMakeLists.txt;0;")
add_test([=[setup_account]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/setup/rt_tst_account" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/setup/tst_account")
set_tests_properties([=[setup_account]=] PROPERTIES  TIMEOUT "200" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/setup/CMakeLists.txt;53;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/setup/CMakeLists.txt;0;")
add_test([=[setup_touch]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/setup/rt_touch" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/setup/tst_setup_touch")
set_tests_properties([=[setup_touch]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/setup/CMakeLists.txt;65;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/setup/CMakeLists.txt;0;")
