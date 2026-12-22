from analysis import send_to_amplitude as s


def test_payload_shape_and_types():
    events = s.load_events()
    assert len(events) > 20000
    e = next(x for x in events if x["event_type"] == "Question Answered")
    p = e["event_properties"]
    assert isinstance(p["correct"], bool) and isinstance(p["time_to_answer_ms"], int)
    assert p["data_source"] == "simulated"
    assert e["user_properties"]["$set"]["data_source"] == "simulated"
    assert e["user_id"].startswith("sim_user_") and len(e["user_id"]) >= 5
    assert all("" not in ev["event_properties"].values() for ev in events)
    assert len({ev["insert_id"] for ev in events}) == len(events)


def test_dry_run_sends_nothing(monkeypatch, capsys):
    monkeypatch.setattr(s, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sent!")))
    assert s.main([]) == 0
    assert "Dry run" in capsys.readouterr().out
