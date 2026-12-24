# CMake generated Testfile for 
# Source directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests
# Build directory: /mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/agents/tests
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test([=[apps_tst_agents_logic]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/agents/tests/rt_tst_agents_logic" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/agents/tests/tst_agents_logic")
set_tests_properties([=[apps_tst_agents_logic]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;19;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;25;taos_agents_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;0;")
add_test([=[apps_tst_agents_ui]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/agents/tests/rt_tst_agents_ui" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/agents/tests/tst_agents_ui")
set_tests_properties([=[apps_tst_agents_ui]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;19;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;25;taos_agents_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;0;")
add_test([=[apps_tst_agents_touch]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/agents/tests/rt_tst_agents_touch" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-iya7fw/build-taos-projects/agents/tests/tst_agents_touch")
set_tests_properties([=[apps_tst_agents_touch]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;19;add_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;25;taos_agents_test;/mnt/fast/wt/lanes/exec-tsk-iya7fw/native/apps/agents/tests/CMakeLists.txt;0;")
