"""Integrity checks on the SIMULATED data and its generator."""
import hashlib
import re
from pathlib import Path

import pandas as pd
import pytest

from analysis import simulator as sim

ROOT = Path(__file__).resolve().parents[2]
CSV = ROOT / "analysis" / "data" / "simulated_events.csv"


@pytest.fixture(scope="module")
def ev():
    return pd.read_csv(CSV, dtype=str, keep_default_na=False)


def test_committed_csv_is_exactly_what_the_seeded_simulator_produces(tmp_path):
    s = sim.Simulator()
    rows = s.run()
    out = tmp_path / "e.csv"
    sim.write_csv(rows, out, sim.CSV_COLUMNS)
    committed = CSV.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(out.read_bytes()).hexdigest() == hashlib.sha256(committed).hexdigest()


def test_catalog_matches_the_apps_seed_file():
    seed = (ROOT / "server" / "db" / "seeds" / "01_lessons.js").read_text(encoding="utf-8")
    found = re.findall(r"title: '([^']+)',\s*category: '([^']+)',\s*summary: '(?:[^'\\]|\\.)*',\s*xp_reward: (\d+)", seed)
    assert [(t, c, int(x)) for t, c, x in found] == [(t, c, x) for _, t, c, x in sim.LESSONS]


def test_experiment_hash_matches_server_js():
    # Values computed by server/lib/experiments.js (node) for the same ids.
    assert sim.fnv1a("xp_rule_v1:1") == 3984999573
    assert sim.fnv1a("xp_rule_v1:42") == 2404467660
    assert [sim.assign_xp_rule(i) for i in (1, 2, 3, 42, 599)] == [
        "all_or_nothing", "partial_credit", "partial_credit", "all_or_nothing", "all_or_nothing"]


def test_js_rounding_and_xp_rules():
    assert sim.compute_xp(50, 25, "partial_credit") == 13  # JS Math.round(12.5) = 13
    assert sim.compute_xp(50, 25, "all_or_nothing") == 0
    assert sim.compute_xp(100, 25, "all_or_nothing") == 25


def test_everything_is_labelled_simulated(ev):
    assert set(ev.data_source) == {"simulated"}
    assert ev.user_id.str.match(r"^sim_user_\d{5}$").all()


def test_only_tracking_plan_events(ev):
    assert set(ev.event_type) <= {
        "Signed Up", "Logged In", "Lesson Started", "Lesson Abandoned", "Question Answered",
        "Lesson Completed", "Streak Extended", "Streak Broken", "Leaderboard Viewed"}


def test_no_pii_columns(ev):
    assert not [c for c in ev.columns if re.search(r"email|user_?name|password|ip_?addr", c)]


def test_one_signup_per_user_and_it_is_first(ev):
    ev = ev.assign(ms=ev.event_time_ms.astype("int64"))
    su = ev[ev.event_type == "Signed Up"]
    assert su.user_id.is_unique and len(su) == 600
    first = ev.sort_values("ms").groupby("user_id").head(1)
    assert (first.event_type == "Signed Up").all()


def test_xp_follows_the_users_arm(ev):
    lc = ev[ev.event_type == "Lesson Completed"]
    expected = [sim.compute_xp(int(s), int(x), r) for s, x, r in zip(lc.score, lc.lesson_xp_reward, lc.xp_rule)]
    assert list(lc.xp_earned.astype(int)) == expected
    assert (lc.xp_rule == lc.exp_xp_rule).all()


def test_streak_events_follow_the_apps_streak_rule(ev):
    ev = ev.assign(ms=ev.event_time_ms.astype("int64"), day=ev.event_time.str[:10]).sort_values(["user_id", "ms"])
    for uid, g in ev.groupby("user_id"):
        streak, longest, last = 0, 0, None
        expect = []
        for _, r in g[g.event_type == "Lesson Completed"].iterrows():
            d = pd.Timestamp(r.day).date()
            streak, longest, last, kind, prev, _gap = sim.apply_activity(streak, longest, last, d)
            if kind == "broken":
                expect.append(("Streak Broken", prev))
            if kind in ("extended", "broken"):
                expect.append(("Streak Extended", streak))
        got = [(r.event_type, int(r.previous_streak_length or r.streak_length))
               for _, r in g[g.event_type.isin(["Streak Broken", "Streak Extended"])].iterrows()]
        assert got == expect, uid


def test_completions_have_a_start_in_the_same_session(ev):
    starts = ev[ev.event_type == "Lesson Started"].groupby(["session_id", "lesson_id"]).size()
    comps = ev[ev.event_type == "Lesson Completed"].groupby(["session_id", "lesson_id"]).size()
    joined = comps.to_frame("c").join(starts.to_frame("s"), how="left").fillna(0)
    assert (joined.s >= joined.c).all()


def test_two_question_answered_per_completion(ev):
    assert (ev.event_type == "Question Answered").sum() == 2 * (ev.event_type == "Lesson Completed").sum()
