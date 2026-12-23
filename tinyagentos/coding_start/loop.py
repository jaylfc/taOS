"""Fetches orders for this place, has them carried out and answers.

One thread asks. It is the only one that takes orders in, so they are noted in the
order in which the controller gave them. Ends and everything else are carried out
apart from each other: ending never waits behind a start. Answers are sent by a
thread of their own until the controller has them.

Only two things count as a refusal: the controller, known by its certificate, says
exactly ``place_dropped``, or there is no credential file that can be used. After
ten minutes of one of them the sessions without checks are ended. No answer, or any
other, ends nothing.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
import queue
import re
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path

from tinyagentos.coding_start.controller import Line, NoAnswer, NotUsable
from tinyagentos.coding_start.launch import BOOT
from tinyagentos.coding_start.orders import NotAccepted, read_private
from tinyagentos.coding_start.runs import person_services
from tinyagentos.coding_start.service import Service

logger = logging.getLogger(__name__)

VERSION = "1"
NEXT, ANSWER = "/api/session-place/v1/next", "/api/session-place/v1/answer"
POLL_S = 40.0  # the controller answers after 25
ANSWER_S = 15.0
LOOK_S = 5.0  # so often the credential file is looked at while waiting
LONGEST_S = 60.0
REFUSED_S = 600.0
LOCK_S = 10.0  # so long another program is waited for
MISSES = 3  # and so often without a usable file: it may just be being replaced
UNUSED_EVERY_S = 60.0
_MOST_ANSWERS = 200
_MOST_ENDED = 100
_ID = re.compile(r"[0-9a-f]{32}")
_WHY = ("refused", "other-owner", "unused", "services", "machine")
_now = time.monotonic  # replaced in tests


def _keep(path: Path, data: dict) -> bool:
    """Replace a private file of ours as a whole."""
    part = path.with_name(f".{path.name}.{secrets.token_hex(6)}")
    try:
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(data, f)
            os.rename(part, path)
        except BaseException:
            os.unlink(part)
            raise
    except OSError as exc:
        logger.error("%s cannot be written: %s", path, exc)
        return False
    return True


class Loop:
    """``service_for(place, owner)`` makes the service, ``read_line()`` reads the
    credential file, ``post(line, path, body, timeout)`` asks the controller."""

    def __init__(self, state: Path, *, service_for: Callable[[str, str], Service], read_line: Callable[[], Line],
                 post: Callable[[Line, str, dict, float], tuple[int, dict | None]]):
        self._state = state
        self._make, self._read_line, self._post = service_for, read_line, post
        self._lock, self._is_alone = None, False
        self._ran: dict | None = None  # what ran at the last look, since which start of the machine and services
        self._not_noted = False  # the pair is in use, but what ran before may not all have ended
        self._line: Line | None = None
        self._service: Service | None = None
        self._pair: dict | None = None  # whom the service is for; None: only to end what is found
        self._ends: queue.Queue = queue.Queue()
        self._others: queue.Queue = queue.Queue()
        self._guard = threading.Lock()  # for the two below
        self._answers: dict[str, tuple[Service, dict]] = {}
        self._ended: dict[str, str] = self._read_ended()  # what was ended without an order, and why
        self._to_send = threading.Event()
        self._refused_since: dict[str, float] = {}  # "dropped" and "file", each on its own
        self._misses = 0
        self._back_off = 1.0
        self._said = ""
        self._looked_at_unused, self._answers_wait = _now(), 1.0
        self.stop = threading.Event()

    def _trouble(self, text: str) -> None:
        """Once in the journal, not at every turn."""
        if text != self._said:
            self._said = text
            if text:
                logger.warning("%s", text)

    # -- alone or not ----------------------------------------------------------

    def _service_for(self, place: str, owner: str) -> Service:
        service = self._make(place, owner)
        service.alone = lambda: self._is_alone
        return service

    def _try_lock(self) -> bool:
        """Only the program that took a start in knows that it is on its way. Any
        session of this person can hold the lock, so nothing waits for it: without
        it we say "unknown" where another program may know more. It goes with the
        process that holds it."""
        if self._is_alone:
            return True
        try:
            if self._lock is None:
                self._state.mkdir(mode=0o700, parents=True, exist_ok=True)  # the very first start
                self._lock = os.fdopen(os.open(self._state / "running", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600), "rb")
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._is_alone = True
        except OSError:
            pass
        return self._is_alone

    def let_go(self) -> None:
        self._is_alone = False
        if self._lock is not None:
            self._lock.close()
            self._lock = None

    # -- what is kept ----------------------------------------------------------

    def _read_ended(self) -> dict[str, str]:
        try:
            rows = read_private(self._state / "ended.json")
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in list(rows.items())[-_MOST_ENDED:] if _ID.fullmatch(k) and v in _WHY}

    def _note_ended(self, ids: list[str], why: str) -> None:
        if not ids:
            return
        logger.warning("ended without an order (%s): %s", why, ", ".join(ids))
        with self._guard:
            self._ended = dict(list({**self._ended, **{i: why for i in ids}}.items())[-_MOST_ENDED:])
            _keep(self._state / "ended.json", self._ended)

    def _told(self, sent: dict[str, str]) -> None:
        if sent:
            with self._guard:
                self._ended = {k: v for k, v in self._ended.items() if sent.get(k) != v}
                _keep(self._state / "ended.json", self._ended)

    # -- who we are ------------------------------------------------------------

    def _take_up(self, line: Line) -> bool:
        """Use this credential file. First everything started under another place or
        owner ends, whether or not any controller can be reached. Sessions of which
        nobody can say whose they are count as another one's. False: not yet."""
        pair = {"place": line.place, "owner": line.owner}
        if self._pair == pair:
            self._line = line
            return True
        self._line = None  # nothing is asked for until this is through
        service = self._service_for(line.place, line.owner)
        note = self._state / "pair.json"
        try:
            before = read_private(note)
        except (OSError, ValueError):
            before = None
        if before != pair or self._pair is not None:
            # Away first: with the old note left, a way back to that owner would end nothing.
            try:
                note.unlink(missing_ok=True)
            except OSError as exc:
                logger.error("%s cannot be removed: %s", note, exc)
            sure = True
            for old in (self._service, service):  # the old one may have a start on its way
                if old is None:
                    continue
                ran, how = old.end_everything()
                self._note_ended(ran, "other-owner")
                if how == "still-running":
                    self._trouble("sessions of another place or owner cannot be ended yet")
                    return False
                sure = sure and how == "ended"
            # If it is not written we go on: ending has to work. Started again
            # without it, everything is ended once more.
            self._not_noted = not (sure and _keep(note, pair))
            if not sure:
                logger.warning("it is not certain that every session of another place or owner ended")
        with self._guard:
            self._answers.clear()
            self._service, self._pair, self._line = service, pair, line
        return True

    # -- asking ----------------------------------------------------------------

    def turn(self) -> float:
        """Look at the file, ask once. How long to wait before the next turn."""
        self._try_lock()
        try:
            line = self._read_line()
        except (FileNotFoundError, NotUsable) as exc:
            self._trouble(f"no credential that can be used: {exc}")
            self._line_missing()
            self._misses += 1
            self._refused("file", self._misses >= MISSES)
            return LOOK_S
        self._misses = 0
        self._refused_since.pop("file", None)
        if line != self._line:
            if not self._take_up(line):
                return LOOK_S
            self._back_off = 1.0
        # Only here are starts taken in, so none can come while we look.
        if self._not_noted and self._service.nothing_left():
            self._not_noted = not _keep(self._state / "pair.json", self._pair)
        runs, sure = self._service.seen()
        running = [r["id"] for r in runs]
        if sure:  # one that is only not seen is not gone
            self._look_for_restart(set(running))
        with self._guard:
            ended = dict(self._ended)
        body = {"running": running[:500], "version": VERSION,
                **({"ended": [{"id": i, "why": why} for i, why in ended.items()]} if ended else {})}
        began = _now()
        try:
            status, got = self._post(line, NEXT, body, POLL_S)
        except (NoAnswer, NotUsable) as exc:
            self._trouble(f"the controller did not answer: {exc}")
            return self._later()
        if status == 204 or (status == 200 and got is not None):
            self._refused_since.clear()
            self._back_off = 1.0
            self._trouble("")
            self._told(ended)
            if status == 200:
                return 0.0 if self._take(got) else 1.0
            return 0.0 if _now() - began > 1 else 1.0  # it is there to wait, not to be asked in a circle
        if status == 401 and got == {"error": "place_dropped"}:
            self._trouble("the controller has dropped this place")
            return REFUSED_S if self._refused("dropped") else LONGEST_S
        self._trouble(f"the controller answered {status}")
        return LONGEST_S if status == 409 else self._later()

    def _look_for_restart(self, running: set[str]) -> None:
        """Why sessions are gone that nobody here ended. Only words for the owner:
        taOS uses them for a session it still believes to run."""
        note, before = self._state / "ran.json", self._ran
        if before is None:  # we were started: the note is from the program before us
            try:
                before = read_private(note)
            except (OSError, ValueError):
                before = {}
        now = {"boot": BOOT, "services": person_services(), "ids": sorted(running)[:_MOST_ENDED]}
        ids = before.get("ids")
        gone = [i for i in ids if isinstance(i, str) and _ID.fullmatch(i) and i not in running] if isinstance(ids, list) else []
        if before.get("boot") != BOOT:
            self._note_ended(gone, "machine")
        elif before.get("services") != now["services"]:
            self._note_ended(gone, "services")
        if now != self._ran:
            _keep(note, now)
        self._ran = now

    def _later(self) -> float:
        wait, self._back_off = self._back_off, min(self._back_off * 2, LONGEST_S)
        return wait

    def _line_missing(self) -> None:
        """After a restart without a file the sessions have to be found all the same."""
        if self._service is None:
            self._service = self._service_for("-", "-")

    def _refused(self, how: str, sure: bool = True) -> bool:
        """True once it has lasted long enough, and what it ends is ended."""
        now = _now()
        if now - self._refused_since.setdefault(how, now) < REFUSED_S or not sure:
            return False
        ended, all_of_them = self._service.end_unchecked()
        self._note_ended(ended, "refused")
        return all_of_them

    def _take(self, got: dict) -> bool:
        """True if there was an order that is good."""
        body, signature = got.get("order"), got.get("signature")
        if not isinstance(body, str) or not isinstance(signature, str):
            logger.warning("an answer without an order")
            return False
        try:
            order = self._service.take(body, signature)
        except NotAccepted as exc:
            logger.warning("an order is not carried out: %s", exc)
            self._answer_refused(body, exc)
            return False
        (self._ends if order["kind"] in ("end", "end-all") else self._others).put((self._service, order))
        return True

    def _answer_refused(self, body: str, why: NotAccepted) -> None:
        try:
            order_id = json.loads(body)["id"]
        except (ValueError, KeyError, TypeError, RecursionError):
            return
        if isinstance(order_id, str) and _ID.fullmatch(order_id):
            self._answer(self._service, order_id, {"result": "refused", "error": str(why)})

    # -- carrying out ----------------------------------------------------------

    def carry_out(self, orders: queue.Queue, timeout: float) -> bool:
        """One order from this queue, if one comes in time."""
        try:
            service, order = orders.get(timeout=timeout)
        except queue.Empty:
            return False
        try:
            got = service.carry_out(order)
        except NotAccepted as exc:
            got = {"result": "refused", "error": str(exc)}
        except Exception:
            logger.exception("an order failed")
            got = {"result": "unknown", "error": "it failed at the machine"}
        self._answer(service, order["id"], got)
        return True

    def _answer(self, service: Service, order_id: str, got: dict) -> None:
        with self._guard:
            if service is not self._service:
                return  # the controller's line for it is another one's now
            self._answers[order_id] = (service, got)
            while len(self._answers) > _MOST_ANSWERS:
                self._answers.pop(next(iter(self._answers)))
        self._to_send.set()

    def send_answers(self) -> bool:
        """Each once. False if the controller has not got all of them."""
        self._to_send.clear()
        with self._guard:
            waiting, line, present = list(self._answers.items()), self._line, self._service
        if line is None:
            return not waiting
        for order_id, (service, got) in waiting:
            if service is not present:  # for the one before; never for this one
                with self._guard:
                    self._answers.pop(order_id, None)
                continue
            try:
                status, _ = self._post(line, ANSWER, {"id": order_id, "answer": got}, ANSWER_S)
            except (NoAnswer, NotUsable):
                return False
            if status == 400:
                logger.warning("the controller does not take the answer to %s", order_id)
            if status not in (200, 400, 404):  # 404: no such order there; both will not change
                return False
            with self._guard:
                self._answers.pop(order_id, None)
        return True

    # -- the threads -----------------------------------------------------------

    def _for_ever(self, name: str, step: Callable[[], None]) -> None:
        def run() -> None:
            while not self.stop.is_set():
                try:
                    step()
                except Exception:
                    logger.exception("%s failed, going on", name)
                    self.stop.wait(LOOK_S)
        threading.Thread(target=run, name=name, daemon=True).start()

    def _ends_step(self) -> None:
        if self.carry_out(self._ends, 1.0):
            return
        if _now() - self._looked_at_unused >= UNUSED_EVERY_S and (service := self._service) is not None:
            self._looked_at_unused = _now()
            self._note_ended(service.end_unused(), "unused")

    def _answers_step(self) -> None:
        self._to_send.wait(LOOK_S)
        self._to_send.clear()  # before looking, so that nothing new is missed
        with self._guard:
            if not self._answers:
                return
        if self.send_answers():
            self._answers_wait = 1.0
        else:
            self.stop.wait(self._answers_wait)
            self._answers_wait = min(self._answers_wait * 2, 30.0)

    def rest(self, seconds: float) -> None:
        """Wait, but not on when another credential file appears."""
        until = _now() + seconds
        while (left := until - _now()) > 0 and not self.stop.wait(min(left, LOOK_S)):
            try:
                if self._read_line() != self._line:
                    return
            except (FileNotFoundError, NotUsable):
                if self._line is not None and seconds > LOOK_S:
                    return  # it went away: that counts from now on

    def run(self) -> None:
        until = _now() + LOCK_S
        while not self._try_lock() and not self.stop.is_set():
            if _now() >= until:
                logger.warning("another program may serve this place too; going on, but saying \"unknown\" where it may know more")
                break
            self.stop.wait(0.5)
        try:
            self._serve()
        finally:
            self.let_go()

    def _serve(self) -> None:
        self._for_ever("ending", self._ends_step)
        self._for_ever("starting", lambda: self.carry_out(self._others, 1.0))
        self._for_ever("answering", self._answers_step)
        while not self.stop.is_set():
            try:
                wait = self.turn()
            except Exception:
                logger.exception("asking failed, going on")
                wait = LONGEST_S
            if wait:
                self.rest(wait)
