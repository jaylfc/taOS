```failed
The following tests FAILED:
	49 - apps_tst_projects_canvas (Failed)
Errors while running CTest

********* Start testing of TstProjectsCanvas *********
Config: Using QtTest library 6.12.0, Qt 6.12.0 (x86_64-little_endian-lp64 shared (dynamic) release build; by GCC 11.5.0 20240719 (Red Hat 11.5.0-5)), debian 13
PASS   : TstProjectsCanvas::initTestCase()
FAIL!  : TstProjectsCanvas::elements_come_in_z_order() 'w' returned FALSE. (the Canvas tab did not load)
   Loc: [/mnt/fast/wt/lanes/exec-tsk-7y4fev/native/apps/projects/canvas/tests/tst_projects_canvas.cpp(159)]
FAIL!  : TstProjectsCanvas::an_unknown_kind_is_kept_and_labelled() 'w' returned FALSE. (the Canvas tab did not load)
   Loc: [/mnt/fast/wt/lanes/exec-tsk-7y4fev/native/apps/projects/canvas/tests/tst_projects_canvas.cpp(182)]
FAIL!  : TstProjectsCanvas::the_outline_has_every_element() 'w' returned FALSE. (the Canvas tab did not load)
   Loc: [/mnt/fast/wt/lanes/exec-tsk-7y4fev/native/apps/projects/canvas/tests/tst_projects_canvas.cpp(204)]
FAIL!  : TstProjectsCanvas::live_add_change_and_delete() 'w' returned FALSE. (the Canvas tab did not load)
   Loc: [/mnt/fast/wt/lanes/exec-tsk-7y4fev/native/apps/projects/canvas/tests/tst_projects_canvas.cpp(217)]
FAIL!  : TstProjectsCanvas::a_reconnect_fetches_again() 'w' returned FALSE. (the Canvas tab did not load)
   Loc: [/mnt/fast/wt/lanes/exec-tsk-7y4fev/native/apps/projects/canvas/tests/tst_projects_canvas.cpp(250)]
FAIL!  : TstProjectsCanvas::no_write_is_sent() 'w' returned FALSE. (the Canvas tab did not load)
   Loc: [/mnt/fast/wt/lanes/exec-tsk-7y4fev/native/apps/projects/canvas/tests/tst_projects_canvas.cpp(282)]
PASS   : TstProjectsCanvas::cleanupTestCase()
Totals: 2 passed, 6 failed, 0 skipped, 0 blacklisted, 1584ms
********* Finished testing of TstProjectsCanvas *********
```
