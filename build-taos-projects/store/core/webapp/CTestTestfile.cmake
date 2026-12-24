# CMake generated Testfile for 
# Source directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/native/shell/webapp
# Build directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/store/core/webapp
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test([=[webapp_core]=] "/usr/bin/cmake" "-E" "env" "QT_QPA_PLATFORM=offscreen" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/store/core/webapp/tst_webapp")
set_tests_properties([=[webapp_core]=] PROPERTIES  TIMEOUT "120" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/shell/webapp/CMakeLists.txt;32;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/shell/webapp/CMakeLists.txt;0;")
