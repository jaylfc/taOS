"""A refused redeem must not use up the owner's ticket."""
from tinyagentos.shortcuts.tickets import JtiTracker, mint_ticket, validate_ticket



def _create_user_with_caps(auth, username, caps):
    if not auth.is_configured():
        auth.setup_user("admin", "Admin", "", "adminpass")
    code = auth.add_user_invite(username, "admin")
    auth.complete_invite(username, code, username, "", "testpass1")
    data = auth._read_users()
    for u in data["users"]:
        if u.get("username") == username:
            u["capabilities"] = list(caps)
    auth._write_users(data)
    return auth.create_session(user_id=auth.find_user(username)["id"], long_lived=True)

SIGNING_KEY = b"test-signing-key-32-bytes-padded"
WORKER_URL = "http://127.0.0.1:6969"


def test_validate_without_consume_leaves_jti_unused():
    tracker = JtiTracker()
    ticket, token = mint_ticket("a", 0, "container-terminal", SIGNING_KEY, WORKER_URL)
    validate_ticket(token, signing_key=SIGNING_KEY, tracker=tracker, consume=False)
    assert not tracker.seen(ticket.jti)
    validate_ticket(token, signing_key=SIGNING_KEY, tracker=tracker)
    assert tracker.seen(ticket.jti)


def test_other_users_attempt_does_not_burn_the_ticket(app, test_client, patch_worker_signing_key):
    auth = app.state.auth
    alice = _create_user_with_caps(auth, "alice", ["shell"])
    bob = _create_user_with_caps(auth, "bob", ["shell"])
    alice_id = auth.find_user("alice")["id"]
    _, token = mint_ticket(
        "agent-1", 0, "container-terminal", SIGNING_KEY, WORKER_URL, user_id=alice_id,
    )

    r = test_client.get(f"/redeem?t={token}", headers={"Cookie": f"taos_session={bob}"}, follow_redirects=False)
    assert r.status_code == 403

    r = test_client.get(f"/redeem?t={token}", headers={"Cookie": f"taos_session={alice}"}, follow_redirects=False)
    assert r.status_code == 302, r.text

    r = test_client.get(f"/redeem?t={token}", headers={"Cookie": f"taos_session={alice}"}, follow_redirects=False)
    assert r.status_code == 401
