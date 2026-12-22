"""Flat, dashboard-ready extracts of the SIMULATED MicroLearn data for a free BI tool
(Looker Studio or Tableau Public). Every table has a data_source = "simulated" column.

    python -m analysis.bi_export   -> analysis/data/bi/*.csv
"""
from pathlib import Path

import pandas as pd

from analysis import metrics as m
from analysis.simulator import LESSONS

OUT = Path(__file__).resolve().parent / "data" / "bi"


def main():
    ev = m.load_events()
    users = m.users_table(ev)
    con = m.connect()
    OUT.mkdir(parents=True, exist_ok=True)
    lc = ev[ev.event_type == "Lesson Completed"]

    daily = pd.DataFrame({
        "signups": ev[ev.event_type == "Signed Up"].groupby("event_date").size(),
        "active_learners": lc.groupby("event_date").user_id.nunique(),
        "lessons_completed": lc.groupby("event_date").size(),
        "xp_earned": lc.groupby("event_date").xp_earned.sum(),
        "lessons_abandoned": ev[ev.event_type == "Lesson Abandoned"].groupby("event_date").size(),
    }).fillna(0).astype(int).rename_axis("date").reset_index()
    daily["date"] = daily["date"].dt.strftime("%Y-%m-%d")

    funnel = m.sql_funnel(con, by_cohort=True)
    funnel["signup_week"] = pd.to_datetime(funnel.signup_week).dt.strftime("%Y-%m-%d")
    funnel = funnel.melt(id_vars="signup_week", var_name="step", value_name="users")
    funnel["step_order"] = funnel.step.map({s: i + 1 for i, s in enumerate(m.FUNNEL_STEPS)})

    weekly = m.sql_weekly_retention(con)
    weekly["signup_week"] = pd.to_datetime(weekly.signup_week).dt.strftime("%Y-%m-%d")
    nday = m.sql_nday_retention(con)

    lessons = m.sql_lesson_dropoff(con)
    lessons["title"] = lessons.lesson_id.map({i: t for i, t, *_ in LESSONS})
    lessons["category"] = lessons.lesson_id.map({i: c for i, _t, c, _x in LESSONS})

    a = m.pd_active_days_14(ev, users).reset_index()
    learners = users.merge(a[["user_id", "active_days", "completions"]], on="user_id", how="left")
    learners = learners.rename(columns={"active_days": "active_days_first_14", "completions": "completions_first_14"})
    for c in ("active_days_first_14", "completions_first_14"):  # blank = fewer than 14 days observed
        learners[c] = learners[c].astype("Int64")
    learners["signup_date"] = learners.signup_date.dt.strftime("%Y-%m-%d")
    learners = learners.drop(columns=["signup_ts"])

    tables = {"daily_activity": daily, "funnel_by_cohort": funnel, "retention_weekly_cohorts": weekly,
              "retention_nday": nday, "lesson_stats": lessons, "learners": learners}
    for name, df in tables.items():
        df.insert(0, "data_source", "simulated")
        df.to_csv(OUT / f"{name}.csv", index=False, lineterminator="\n")
        print(f"{name}: {len(df)} rows")


if __name__ == "__main__":
    main()
