# CMake generated Testfile for 
# Source directory: /mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/store
# Build directory: /mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/store
# 
# This file includes the relevant testing commands required for 
# testing this directory and lists subdirectories to be tested as well.
add_test([=[store_binary_has_no_owner_env]=] "sh" "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/store/../../shell/appgroups/tests/check-no-owner-env.sh" "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/build-apps/store/taos-store" "TAOS_APPGROUPS_OWNER_DIR" "TAOS_APPGROUPS_BIN")
set_tests_properties([=[store_binary_has_no_owner_env]=] PROPERTIES  _BACKTRACE_TRIPLES "/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/store/CMakeLists.txt;33;add_test;/mnt/fast/wt/lanes/exec-tsk-hmqw7s/native/apps/store/CMakeLists.txt;0;")
subdirs("core")
subdirs("tests")
