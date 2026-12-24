# CMake generated Testfile for 
# Source directory: /mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests
# Build directory: /mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/cluster/tests
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test([=[apps_tst_cluster_logic]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/cluster/tests/rt_tst_cluster_logic" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/cluster/tests/tst_cluster_logic")
set_tests_properties([=[apps_tst_cluster_logic]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;19;add_test;/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;25;taos_cluster_test;/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;0;")
add_test([=[apps_tst_cluster_ui]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/cluster/tests/rt_tst_cluster_ui" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/cluster/tests/tst_cluster_ui")
set_tests_properties([=[apps_tst_cluster_ui]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;19;add_test;/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;25;taos_cluster_test;/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;0;")
add_test([=[apps_tst_cluster_touch]=] "/usr/bin/cmake" "-E" "env" "XDG_RUNTIME_DIR=/mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/cluster/tests/rt_tst_cluster_touch" "QT_QPA_PLATFORM=offscreen" "QT_QUICK_BACKEND=software" "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/cluster/tests/tst_cluster_touch")
set_tests_properties([=[apps_tst_cluster_touch]=] PROPERTIES  TIMEOUT "300" _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;19;add_test;/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;25;taos_cluster_test;/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/cluster/tests/CMakeLists.txt;0;")
