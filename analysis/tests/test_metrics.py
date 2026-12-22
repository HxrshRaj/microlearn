"""SQL (DuckDB) and pandas implementations must give identical numbers."""
import pandas as pd
import pandas.testing as pdt
import pytest

from analysis import metrics as m


@pytest.fixture(scope="module")
def data():
    ev = m.load_events()
    users = m.users_table(ev)
    con = m.connect()
    return ev, users, con


def _norm(df, sort):
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_bool_dtype(df[c]) or df[c].dtype == object or str(df[c].dtype).startswith("str"):
            df[c] = df[c].astype(str)
        elif pd.api.types.is_numeric_dtype(df[c]):
            df[c] = df[c].astype(float)
    return df.sort_values(sort).reset_index(drop=True)


def test_users_and_labels(data):
    ev, users, _ = data
    assert len(users) == 600
    assert set(ev.data_source) == {"simulated"}
    assert ev.user_id.str.startswith("sim_user_").all()


def test_funnel_matches(data):
    ev, users, con = data
    pdt.assert_frame_equal(_norm(m.sql_funnel(con), ["signed_up"]), _norm(m.pd_funnel(ev, users), ["signed_up"]))


def test_funnel_by_cohort_matches(data):
    ev, users, con = data
    s = m.sql_funnel(con, by_cohort=True)
    s["signup_week"] = pd.to_datetime(s.signup_week).dt.strftime("%Y-%m-%d")
    pdt.assert_frame_equal(_norm(s, ["signup_week"]), _norm(m.pd_funnel(ev, users, by_cohort=True), ["signup_week"]))


def test_funnel_is_monotone(data):
    _, _, con = data
    f = m.sql_funnel(con).iloc[0]
    vals = [f[s] for s in m.FUNNEL_STEPS]
    assert vals == sorted(vals, reverse=True)


def test_nday_retention_matches(data):
    ev, users, con = data
    pdt.assert_frame_equal(_norm(m.sql_nday_retention(con), ["day_n"]), _norm(m.pd_nday_retention(ev, users), ["day_n"]))


def test_weekly_retention_matches(data):
    ev, users, con = data
    s = m.sql_weekly_retention(con)
    s["signup_week"] = pd.to_datetime(s.signup_week).dt.strftime("%Y-%m-%d")
    pdt.assert_frame_equal(_norm(s, ["signup_week", "week_k"]), _norm(m.pd_weekly_retention(ev, users), ["signup_week", "week_k"]))


def test_time_to_answer_matches(data):
    ev, _, con = data
    pdt.assert_frame_equal(_norm(m.sql_time_to_answer(con), ["lesson_difficulty", "correct"]),
                           _norm(m.pd_time_to_answer(ev), ["lesson_difficulty", "correct"]))


def test_lesson_dropoff_matches(data):
    ev, users, con = data
    pdt.assert_frame_equal(_norm(m.sql_lesson_dropoff(con), ["lesson_id"]),
                           _norm(m.pd_lesson_dropoff(ev, users), ["lesson_id"]))


def test_power_users_matches(data):
    ev, users, con = data
    pdt.assert_frame_equal(_norm(m.sql_power_users(con), ["segment"]), _norm(m.pd_power_users(ev, users), ["segment"]))


def test_experiment_matches(data):
    ev, users, con = data
    pdt.assert_frame_equal(_norm(m.sql_experiment(con), ["exp_xp_rule"]), _norm(m.pd_experiment(ev, users), ["exp_xp_rule"]))


def test_two_proportion_test_against_statsmodels():
    from statsmodels.stats.proportion import proportions_ztest
    r = m.two_proportion_test(120, 300, 140, 310)
    z, p = proportions_ztest([120, 140], [300, 310])
    assert r["z"] == pytest.approx(z)
    assert r["p_value"] == pytest.approx(p)
    assert r["ci_low"] < r["diff"] < r["ci_high"]
