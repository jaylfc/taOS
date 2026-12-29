import json, os, subprocess, fcntl, sys
import pytest
from taos_update import session
from journalfix import record
from test_point3 import arm, guard, quiet_records
from test_confirm import desktop  # noqa
def test_judges_the_start_that_ended(cfg, server, desktop):
    arm(cfg, boot="old"); asked=[]
    def j(c, boot, cur=None): asked.append(boot); return quiet_records(boot, 0)
    session.boot_check(cfg, journal=j, boot_id="new")
    assert asked == ["old"]
def test_power_cut_never_closed(cfg, server, desktop):
    # login screen up, power cut hours later: other lines of that boot go on, greetd wrote nothing more
    arm(cfg, boot="old")
    def j(c, boot, cur=None):
        return [record("greeter_session_opened", boot_id=boot, mono=0),
                {"_COMM":"systemd","_UID":"0","MESSAGE":"x","_BOOT_ID":boot,"__MONOTONIC_TIMESTAMP":str(3*3600*10**6)}]
    session.boot_check(cfg, journal=j, boot_id="new")
    assert guard(cfg)["boots"] == 0
def test_unreadable_name_line_does_not_crash(cfg, server, desktop):
    arm(cfg, boot="old")
    session.boot_check(cfg, journal=lambda c,b,cur=None:[record("auth_failure", message=[112,255])], boot_id="new")
    assert guard(cfg)["boots"] == 1
def test_unknown_person_counts(cfg, server, desktop, monkeypatch):
    arm(cfg, boot="old"); monkeypatch.setattr(session, "_uid_to_name", lambda u: None)
    session.boot_check(cfg, journal=lambda c,b,cur=None: quiet_records(b,0), boot_id="new")
    assert guard(cfg)["boots"] == 1
def test_waits_for_a_lock_taken_the_way_dpkg_takes_it(cfg, tmp_path):
    lock = cfg.root/"var/lib/dpkg/lock-frontend"; lock.parent.mkdir(parents=True, exist_ok=True); lock.touch()
    p = subprocess.Popen([sys.executable,"-c","import fcntl,sys,time;f=open(sys.argv[1],'w');fcntl.lockf(f,fcntl.LOCK_EX);print('held',flush=True);time.sleep(30)",str(lock)],stdout=subprocess.PIPE,text=True)
    try:
        p.stdout.readline()
        with pytest.raises(session.UpdateError): session._wait_for_lock(cfg, timeout=1)
    finally: p.kill(); p.wait()
