"""A person reads who asked by name; the id that proves it stays beside it."""
import pytest

from test_decision_notification_user_scope import _mint_agent


@pytest.mark.asyncio
async def test_list_one_and_history_name_the_asker(client):
    app = client._transport.app
    cid, _token = await _mint_agent(app, ())
    admin_id = app.state.auth.find_user("admin")["id"]
    store = app.state.decision_store
    asked = await store.create(from_agent=cid, question="Go?", type="approve_deny", user_id=admin_id)
    free = await store.create(from_agent="@agent", question="And you?", type="approve_deny", user_id=admin_id)

    items = (await client.get("/api/decisions")).json()["items"]
    shown = {d["id"]: (d["from_agent"], d["from_name"]) for d in items}
    assert shown[asked["id"]] == (cid, "@taOS-dev")
    assert shown[free["id"]] == ("@agent", "@agent")

    one = (await client.get(f"/api/decisions/{asked['id']}")).json()
    history = (await client.get(f"/api/decisions/{asked['id']}/history")).json()["items"]
    assert one["from_name"] == history[0]["from_name"] == "@taOS-dev"
