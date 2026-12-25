from __future__ import annotations



import pytest

from tests.test_activity_reviews import rig, _post  # noqa: F401,F811

def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _reviewer_node(nodes):
    return next((n for n in nodes if n["id"] == "reviewer"), None)


def _model_node(nodes, model_id):
    return next((n for n in nodes if n["id"] == model_id), None)


# ---- model-pulse separation tests ----

@pytest.mark.asyncio
async def test_measured_and_reported_answer_give_one_answer(rig):
    """a measured and a reported answer of the same model give '1 answer in the last hour'
    and the provider of the measured one in the line 'from'."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Model answer measured (by="") - directly record with detail
    rig.app.state.activity_feed.record("answer", rig.cid, "model:claude-sonnet-4-6", detail="claude")
    # Model answer reported (by="reviewer") - directly record with detail
    rig.app.state.activity_feed.record("answer", rig.cid, "model:claude-sonnet-4-6", by="reviewer", detail="other")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    model_node = _model_node(nodes, "model:claude-sonnet-4-6")
    assert model_node is not None, f"Expected model node, got nodes: {nodes}"
    facts = model_node["facts"]
    count_fact = [f for f in facts if f["label"] == ""]
    assert len(count_fact) == 1, f"Expected 1 count fact, got {count_fact}"
    assert "1 answer" in count_fact[0]["value"], f"Expected '1 answer' in {count_fact[0]['value']}"
    # The "from" fact should show the measured provider
    from_facts = [f for f in facts if f["label"] == "from"]
    assert len(from_facts) == 1, f"Expected 1 'from' fact, got {from_facts}"
    assert from_facts[0]["value"] == "claude", f"Expected 'claude' in from fact, got {from_facts[0]['value']}"


@pytest.mark.asyncio
async def test_only_reported_answers_still_count(rig):
    """only reported answers still count."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Only reported answers
    for _ in range(3):
        rig.app.state.activity_feed.record("answer", rig.cid, "model:claude-sonnet-4-6", by="reviewer")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    model_node = _model_node(nodes, "model:claude-sonnet-4-6")
    assert model_node is not None, f"Expected model node, got nodes: {nodes}"
    facts = model_node["facts"]
    count_fact = [f for f in facts if f["label"] == ""]
    assert len(count_fact) == 1, f"Expected 1 count fact, got {count_fact}"
    assert "3 answers" in count_fact[0]["value"], f"Expected '3 answers' in {count_fact[0]['value']}"


@pytest.mark.asyncio
async def test_done_with_review_r1_then_r2_no_result_then_result(rig):
    """asked with review r1, asked with review r2, done pass with review r1: no Result shown;
    then done block with review r2: Result is 'Changes needed'."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Asked with review r1
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer", about="r1")
    # Asked with review r2
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer", about="r2")
    # Done with review r1 - about="r1" is NOT the newest asked (r2), so no Result
    rig.app.state.activity_feed.record("answer", rig.cid, "reviewer", detail="pass", about="r1", by="")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    reviewer = _reviewer_node(nodes)
    assert reviewer is not None
    facts = reviewer["facts"]
    has_result = any(f["label"] == "Result" for f in facts)
    assert not has_result, f"Expected no Result, got facts: {facts}"
    # Done with review r2 - about="r2" IS the newest asked, so Result should show
    rig.app.state.activity_feed.record("answer", rig.cid, "reviewer", detail="block", about="r2", by="")
    data2 = await rig.news(device, data)
    nodes2 = data2["nodes"]
    reviewer2 = _reviewer_node(nodes2)
    assert reviewer2 is not None
    facts2 = reviewer2["facts"]
    has_result2 = any(f["label"] == "Result" for f in facts2)
    assert has_result2, f"Expected Result, got facts: {facts2}"
    result_fact = next(f for f in facts2 if f["label"] == "Result")
    assert result_fact["value"] == "Changes needed", f"Expected 'Changes needed', got {result_fact['value']}"


@pytest.mark.asyncio
async def test_model_step_after_review_r2_gives_no_model(rig):
    """a model step with review r1 after asked with review r2 gives no Model."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Asked with review r2
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer", about="r2")
    # Model step with review r1 - about="r1" is not the newest asked (r2), so no Model
    rig.app.state.activity_feed.record("request", rig.cid, "model:claude-sonnet-4-6", about="r1", by="reviewer")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    reviewer = _reviewer_node(nodes)
    assert reviewer is not None
    facts = reviewer["facts"]
    has_model = any(f["label"] == "Model" for f in facts)
    assert not has_model, f"Expected no Model, got facts: {facts}"


@pytest.mark.asyncio
async def test_no_id_keeps_working_as_before(rig):
    """the same four steps without any id give Last, Result and Model as before."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Four steps without review id
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer")
    rig.app.state.activity_feed.record("request", rig.cid, "model:claude-sonnet-4-6", by="reviewer")
    rig.app.state.activity_feed.record("answer", rig.cid, "model:claude-sonnet-4-6", by="reviewer")
    rig.app.state.activity_feed.record("answer", rig.cid, "reviewer", detail="pass")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    reviewer = _reviewer_node(nodes)
    assert reviewer is not None
    facts = reviewer["facts"]
    has_last = any(f["label"] == "Last" for f in facts)
    has_result = any(f["label"] == "Result" for f in facts)
    has_model = any(f["label"] == "Model" for f in facts)
    assert has_last, "Expected Last fact"
    assert has_result, "Expected Result fact"
    assert has_model, "Expected Model fact"


@pytest.mark.asyncio
async def test_review_id_validation_gives_422(rig):
    """a review that is empty, 65 characters long, has a space or a newline gives 422."""
    # Empty review via route
    assert (await _post(rig, {"step": "asked", "review": ""})).status_code == 422
    # 65 chars via route
    assert (await _post(rig, {"step": "asked", "review": "a" * 65})).status_code == 422
    # Space via route
    assert (await _post(rig, {"step": "asked", "review": "has space"})).status_code == 422
    # Newline via route
    assert (await _post(rig, {"step": "asked", "review": "has\nnewline"})).status_code == 422


@pytest.mark.asyncio
async def test_review_id_not_sent_to_device(rig):
    """the answer to the device does not contain the text of the id anywhere."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer", about="r1")
    data = await rig.news(device, start)
    pulses = data["pulses"]
    for p in pulses:
        pulse_str = str(p)
        assert "r1" not in pulse_str, f"Review id r1 should not appear in pulse: {pulse_str}"
