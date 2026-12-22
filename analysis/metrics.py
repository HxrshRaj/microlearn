"""Product metrics on the SIMULATED MicroLearn event log, computed two ways.

* ``sql_*`` functions run the queries in ``analysis/sql/`` on DuckDB.
* ``pd_*`` functions re-implement the same definitions in pandas, independently.

tests/test_metrics.py asserts the two agree; the notebook reports both. The
same definitions are what to configure in Amplitude (see
docs/analytics/amplitude-setup.md) so the dashboard can be checked against them.
"""
from __future__ import annotations

import math
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
SQL_DIR = HERE / "sql"
DEFAULT_CSV = HERE / "data" / "simulated_events.csv"
END = date(2026, 12, 20)
MAX_DAY = 28
MAX_WEEK = 8


# ----------------------------------------------------------------- loading
def load_events(csv: Path = DEFAULT_CSV) -> pd.DataFrame:
    df = pd.read_csv(csv, dtype=str, keep_default_na=False)
    df["event_ts"] = pd.to_datetime(df["event_time"], utc=True).dt.tz_localize(None)
    df["event_date"] = df["event_ts"].dt.normalize()
    for col in ["lesson_id", "lesson_xp_reward", "question_id", "time_to_answer_ms", "score", "xp_earned",
                "streak_length", "questions_answered"]:
        df[col] = pd.to_numeric(df[col].replace("", np.nan))
    for col in ["correct", "is_first_completion"]:
        df[col] = df[col].map({"true": True, "false": False})
    return df


def users_table(ev: pd.DataFrame, end: date = END) -> pd.DataFrame:
    su = ev[ev.event_type == "Signed Up"].groupby("user_id").agg(
        signup_ts=("event_ts", "min"), signup_date=("event_date", "min"),
        signup_week=("signup_week", "first"), exp_xp_rule=("exp_xp_rule", "first"),
        sim_difficulty_variant=("sim_difficulty_variant", "first"),
    ).reset_index()
    su["days_observed"] = (pd.Timestamp(end) - su["signup_date"]).dt.days
    return su


def connect(csv: Path = DEFAULT_CSV, end: date = END) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    sql = (SQL_DIR / "00_events.sql").read_text()
    con.execute(sql.replace("{csv}", str(csv).replace("\\", "/")).replace("{end}", end.isoformat()))
    return con


def run_sql(con, name: str, end: date = END, **fmt) -> pd.DataFrame:
    sql = (SQL_DIR / name).read_text().replace("{end}", end.isoformat())
    for k, v in fmt.items():
        sql = sql.replace("{" + k + "}", str(v))
    return con.execute(sql).df()


# ------------------------------------------------------------------ funnel
FUNNEL_STEPS = ["signed_up", "lesson_started", "first_lesson_completed", "streak_3_day"]


def sql_funnel(con, by_cohort: bool = False) -> pd.DataFrame:
    if by_cohort:
        return run_sql(con, "01_funnel.sql", group_cols="signup_week,", group_by="GROUP BY signup_week ORDER BY signup_week")
    return run_sql(con, "01_funnel.sql", group_cols="", group_by="")


def pd_funnel_per_user(ev: pd.DataFrame, users: pd.DataFrame) -> pd.DataFrame:
    base = users[users.days_observed >= 14].set_index("user_id")
    window_end = base["signup_ts"] + pd.Timedelta(days=14)
    e = ev[ev.user_id.isin(base.index)].copy()
    e["window_end"] = e.user_id.map(window_end)
    e["signup_ts"] = e.user_id.map(base["signup_ts"])
    e = e[(e.event_ts >= e.signup_ts) & (e.event_ts <= e.window_end)]

    def first_after(mask: pd.Series, after: pd.Series) -> pd.Series:
        cand = e[mask].copy()
        cand["after"] = cand.user_id.map(after)
        cand = cand[cand.after.notna() & (cand.event_ts >= cand.after)]
        return cand.groupby("user_id").event_ts.min()

    t1 = base["signup_ts"]
    t2 = first_after(e.event_type == "Lesson Started", t1)
    t3 = first_after((e.event_type == "Lesson Completed") & (e.is_first_completion == True), t2)  # noqa: E712
    t4 = first_after((e.event_type == "Streak Extended") & (e.streak_length >= 3), t3)
    out = pd.DataFrame(index=base.index)
    out["signup_week"] = base["signup_week"]
    out["lesson_started"] = out.index.isin(t2.index)
    out["first_lesson_completed"] = out.index.isin(t3.index)
    out["streak_3_day"] = out.index.isin(t4.index)
    return out


def pd_funnel(ev, users, by_cohort=False) -> pd.DataFrame:
    pu = pd_funnel_per_user(ev, users)
    agg = dict(signed_up=("lesson_started", "size"), lesson_started=("lesson_started", "sum"),
               first_lesson_completed=("first_lesson_completed", "sum"), streak_3_day=("streak_3_day", "sum"))
    if by_cohort:
        return pu.groupby("signup_week").agg(**agg).reset_index().sort_values("signup_week").reset_index(drop=True)
    return pd.DataFrame([{
        "signed_up": len(pu),
        "lesson_started": int(pu.lesson_started.sum()),
        "first_lesson_completed": int(pu.first_lesson_completed.sum()),
        "streak_3_day": int(pu.streak_3_day.sum()),
    }])


def funnel_conversion(f: pd.Series) -> pd.DataFrame:
    """Step-to-step and overall conversion / drop-off for one funnel row."""
    rows = []
    for i, step in enumerate(FUNNEL_STEPS):
        n = int(f[step])
        prev = int(f[FUNNEL_STEPS[i - 1]]) if i else n
        rows.append(dict(step=step, users=n,
                         conversion_from_previous=round(n / prev, 4) if prev else math.nan,
                         drop_off_from_previous=prev - n,
                         conversion_from_start=round(n / int(f[FUNNEL_STEPS[0]]), 4)))
    return pd.DataFrame(rows)


# --------------------------------------------------------------- retention
def sql_nday_retention(con, max_day: int = MAX_DAY) -> pd.DataFrame:
    return run_sql(con, "02_nday_retention.sql", max_day=max_day)


def pd_nday_retention(ev, users, max_day: int = MAX_DAY) -> pd.DataFrame:
    lc = ev[ev.event_type == "Lesson Completed"][["user_id", "event_date"]].drop_duplicates()
    lc = lc.merge(users[["user_id", "signup_date"]], on="user_id")
    lc["day_n"] = (lc.event_date - lc.signup_date).dt.days
    active = lc[["user_id", "day_n"]].drop_duplicates()
    rows = []
    for n in range(max_day + 1):
        elig = users[users.days_observed >= n].user_id
        ret = active[(active.day_n == n) & active.user_id.isin(elig)].user_id.nunique()
        rows.append(dict(day_n=n, eligible_users=len(elig), retained_users=ret, retention=round(ret / len(elig), 4)))
    return pd.DataFrame(rows)


def sql_weekly_retention(con, max_week: int = MAX_WEEK) -> pd.DataFrame:
    return run_sql(con, "03_weekly_cohort_retention.sql", max_week=max_week)


def pd_weekly_retention(ev, users, max_week: int = MAX_WEEK) -> pd.DataFrame:
    lc = ev[ev.event_type == "Lesson Completed"][["user_id", "event_date"]].drop_duplicates()
    lc = lc.merge(users[["user_id", "signup_date"]], on="user_id")
    lc["week_k"] = (lc.event_date - lc.signup_date).dt.days // 7
    active = lc[["user_id", "week_k"]].drop_duplicates()
    rows = []
    for k in range(max_week + 1):
        elig = users[users.days_observed >= 7 * k + 6]
        retained = set(active[active.week_k == k].user_id)
        for wk, g in elig.groupby("signup_week"):
            r = int(g.user_id.isin(retained).sum())
            rows.append(dict(signup_week=wk, week_k=k, eligible_users=len(g), retained_users=r,
                             retention=round(r / len(g), 4)))
    return pd.DataFrame(rows).sort_values(["signup_week", "week_k"]).reset_index(drop=True)


# --------------------------------------------------------------- behaviour
def sql_time_to_answer(con) -> pd.DataFrame:
    return run_sql(con, "04_time_to_answer.sql")


def pd_time_to_answer(ev) -> pd.DataFrame:
    qa = ev[(ev.event_type == "Question Answered") & ev.time_to_answer_ms.notna()]
    g = qa.groupby(["lesson_difficulty", "correct"]).time_to_answer_ms
    out = pd.DataFrame({
        "answers": g.size(),
        "p25_s": (g.quantile(0.25) / 1000).round(2),
        "median_s": (g.quantile(0.50) / 1000).round(2),
        "p90_s": (g.quantile(0.90) / 1000).round(2),
    }).reset_index()
    return out.sort_values(["lesson_difficulty", "correct"]).reset_index(drop=True)


def sql_lesson_dropoff(con) -> pd.DataFrame:
    return run_sql(con, "05_lesson_dropoff.sql")


def pd_lesson_dropoff(ev, users, end: date = END) -> pd.DataFrame:
    le = ev[ev.lesson_id.notna()]
    g = le.groupby("lesson_id")
    out = pd.DataFrame({
        "difficulty": g.lesson_difficulty.first(),
        "started": g.apply(lambda x: (x.event_type == "Lesson Started").sum(), include_groups=False),
        "abandoned": g.apply(lambda x: (x.event_type == "Lesson Abandoned").sum(), include_groups=False),
        "completed": g.apply(lambda x: (x.event_type == "Lesson Completed").sum(), include_groups=False),
        "mean_score": g.apply(lambda x: x.loc[x.event_type == "Lesson Completed", "score"].mean(), include_groups=False),
    })
    out["abandon_rate"] = (out.abandoned / out.started).round(4)
    out["mean_score"] = out.mean_score.round(2)
    last = le.sort_values("event_ts").groupby("user_id").agg(last_lesson_id=("lesson_id", "last"),
                                                             last_date=("event_date", "max"))
    last = last.join(users.set_index("user_id").days_observed)
    churned = last[(last.days_observed >= 14) & (last.last_date <= pd.Timestamp(end) - pd.Timedelta(days=7))]
    out["churned_after"] = churned.groupby("last_lesson_id").size().reindex(out.index).fillna(0).astype(int)
    out = out.reset_index().rename(columns={"index": "lesson_id"})
    out["lesson_id"] = out.lesson_id.astype(int)
    return out[["lesson_id", "difficulty", "started", "abandoned", "completed", "abandon_rate", "mean_score",
                "churned_after"]]


def sql_power_users(con) -> pd.DataFrame:
    return run_sql(con, "06_power_users.sql")


def pd_active_days_14(ev, users) -> pd.DataFrame:
    base = users[users.days_observed >= 14][["user_id", "signup_date"]]
    lc = ev[ev.event_type == "Lesson Completed"].merge(base, on="user_id")
    lc = lc[((lc.event_date - lc.signup_date).dt.days).between(0, 13)]
    act = lc.groupby("user_id").agg(active_days=("event_date", "nunique"), completions=("event_type", "size"))
    return base.set_index("user_id").join(act).fillna({"active_days": 0, "completions": 0}).astype(
        {"active_days": int, "completions": int})


def pd_power_users(ev, users) -> pd.DataFrame:
    a = pd_active_days_14(ev, users)
    seg = pd.cut(a.active_days, [-1, 0, 2, 6, 14],
                 labels=["inactive (0 days)", "casual (1-2 days)", "regular (3-6 days)", "power (7+ days)"])
    out = a.groupby(seg, observed=False).agg(users=("active_days", "size"), completions=("completions", "sum"))
    out = out.reset_index().rename(columns={"active_days": "segment"})
    out["segment"] = out.segment.astype(str)
    return out.iloc[::-1].reset_index(drop=True)


# -------------------------------------------------------------- experiment
def sql_experiment(con) -> pd.DataFrame:
    return run_sql(con, "07_experiment.sql")


def pd_experiment(ev, users) -> pd.DataFrame:
    base = users[users.days_observed >= 7][["user_id", "signup_date", "exp_xp_rule"]]
    lc = ev[ev.event_type == "Lesson Completed"].merge(base, on="user_id")
    returned = set(lc[((lc.event_date - lc.signup_date).dt.days).between(1, 7)].user_id)
    base = base.assign(returned=base.user_id.isin(returned))
    out = base.groupby("exp_xp_rule").agg(users=("returned", "size"), returned_d1_7=("returned", "sum")).reset_index()
    out["return_rate"] = (out.returned_d1_7 / out.users).round(4)
    return out.sort_values("exp_xp_rule", ascending=False).reset_index(drop=True)


def sql_experiment_secondary(con) -> pd.DataFrame:
    return run_sql(con, "08_experiment_secondary.sql")


def two_proportion_test(x_t: int, n_t: int, x_c: int, n_c: int, alpha: float = 0.05) -> dict:
    """Treatment - control difference with a Wald CI and a pooled two-sided z-test."""
    p_t, p_c = x_t / n_t, x_c / n_c
    diff = p_t - p_c
    se = math.sqrt(p_t * (1 - p_t) / n_t + p_c * (1 - p_c) / n_c)
    z_crit = stats.norm.ppf(1 - alpha / 2)
    p_pool = (x_t + x_c) / (n_t + n_c)
    se_pool = math.sqrt(p_pool * (1 - p_pool) * (1 / n_t + 1 / n_c))
    z = diff / se_pool
    return dict(p_treatment=p_t, p_control=p_c, diff=diff, ci_low=diff - z_crit * se, ci_high=diff + z_crit * se,
                z=z, p_value=2 * (1 - stats.norm.cdf(abs(z))), relative_lift=diff / p_c if p_c else math.nan)


def sample_ratio_check(n_t: int, n_c: int) -> dict:
    chi2, p = stats.chisquare([n_t, n_c])
    return dict(chi2=float(chi2), p_value=float(p))


def power_table(p0: float = 0.40, alpha: float = 0.05, power: float = 0.80) -> pd.DataFrame:
    from statsmodels.stats.power import NormalIndPower
    from statsmodels.stats.proportion import proportion_effectsize
    solver = NormalIndPower()
    rows = []
    for d in (0.05, 0.10):
        n = solver.solve_power(proportion_effectsize(p0, p0 - d), power=power, alpha=alpha, ratio=1)
        rows.append(dict(effect_pp=d * 100, users_per_arm=math.ceil(n)))
    return pd.DataFrame(rows)
