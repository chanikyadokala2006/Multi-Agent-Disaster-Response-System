from datetime import datetime


def overview(client, gov):
    return client.get("/api/overview", headers=gov).json()


def test_a_quiet_day_has_an_empty_briefing(client, gov):
    assert overview(client, gov) == {"brief": [], "decided_24h": 0, "median_decision_seconds": None}


def test_the_briefing_names_what_is_urgent_and_scarce(client, gov, flood, send_sos, plans):
    for _ in range(4):
        send_sos()
    text = [line["text"] for line in overview(client, gov)["brief"]]
    assert text[0] == "4 requests wait for a decision, covering 12 people. 4 are critical."
    assert text[1] == "4 requests need a boat and 3 of 3 are free. Decide the most urgent first."
    assert text[2] == "In a danger zone and not used by the agents: Riverbank School."


def test_the_briefing_says_how_to_free_teams(client, gov, flood, send_sos, plans):
    for _ in range(4):
        send_sos()
    for _ in range(3):
        rec = next(r for r in plans() if r["content"]["team"])
        client.post(f"/api/recommendations/{rec['id']}/decision", json={"approve": True, "accept_gaps": True}, headers=gov)
    result = overview(client, gov)
    assert any("Mark finished rescues as resolved" in line["text"] for line in result["brief"])
    assert result["decided_24h"] == 3 and result["median_decision_seconds"] >= 0


def test_only_officials_see_the_briefing(client, as_role):
    assert client.get("/api/overview", headers=as_role("medical")).status_code == 403


def test_times_say_they_are_utc(client, gov, flood):
    created = client.get("/api/situation", headers=gov).json()["disasters"][0]["created_at"]
    assert datetime.fromisoformat(created).utcoffset() is not None
