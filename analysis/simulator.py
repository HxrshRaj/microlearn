"""SIMULATED learner traffic for MicroLearn.

Everything this module produces is synthetic. Every row carries
``data_source = "simulated"`` and every user id starts with ``sim_user_`` so it
can never be mistaken for, or collide with, a real learner.

What is realistic about it: it uses the app's real lesson catalog (ids, titles,
categories, XP rewards from server/db/seeds/01_lessons.js), the app's real
event names and properties (docs/analytics/tracking-plan.md), the app's real
streak rule (a port of server/lib/streak.js) and the app's real experiment
assignment hash (a port of server/lib/experiments.js).

What is *made up* (and therefore what any "finding" from this data is really
measuring) is the behaviour model below: the parameters in ``PARAMS``. Any
analysis of this data recovers these assumptions; it says nothing about real
MicroLearn users. That is the point of it: a known ground truth to check the
Amplitude setup, the SQL and the Python against each other.

Usage:
    python -m analysis.simulator            # writes analysis/data/*.csv
"""
from __future__ import annotations

import csv
import hashlib
import math
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).resolve().parent / "data"
SEED = 20261222

# Real catalog, in seed order (=> Postgres ids 1..15, question ids 2i-1, 2i).
# tests/test_simulator.py checks this against server/db/seeds/01_lessons.js.
LESSONS = [
    (1, "Reading a Wiring Diagram", "Diagnostics", 25),
    (2, "Torque Spec Fundamentals", "Service Basics", 20),
    (3, "Customer Communication Basics", "Service Advisor", 15),
    (4, "Brake System Basics", "Safety", 20),
    (5, "Understanding OBD-II Codes", "Diagnostics", 25),
    (6, "Battery and Charging System Checks", "Electrical Systems", 20),
    (7, "Tire Wear Patterns", "Diagnostics", 20),
    (8, "Shop Safety Fundamentals", "Safety", 15),
    (9, "Fluid Types and Intervals", "Service Basics", 20),
    (10, "Reading a Repair Order", "Service Advisor", 15),
    (11, "Basic Hand Tool Care", "Tools & Equipment", 15),
    (12, "Understanding Warranty Claims", "Shop Management", 20),
    (13, "Electrical Circuit Fundamentals", "Electrical Systems", 25),
    (14, "Handling Customer Complaints", "Service Advisor", 15),
    (15, "Preventive Maintenance Scheduling", "Service Basics", 20),
]
# Simulator assumption: a lesson's XP reward is a proxy for its difficulty.
DIFFICULTY_BY_XP = {15: "easy", 20: "medium", 25: "hard"}

# ---------------------------------------------------------------- assumptions
# These ARE the "findings". Change them and the analysis results change.
PARAMS = {
    "n_learners": 600,
    "first_cohort_monday": date(2026, 10, 19),
    "weekly_signup_weights": [50, 60, 65, 70, 75, 85, 95, 100],  # 8 weekly cohorts, growing
    "observation_end": date(2026, 12, 20),  # last simulated day (inclusive, UTC)
    "p_start_day0": 0.84,
    "motivation_beta": (2.2, 2.8),  # per-learner base daily return probability
    "decay_days_range": (10, 40),  # per-learner motivation half-life-ish (e-folding) in days
    "streak_bonus": 0.12,  # extra return probability while holding a 2+ day streak
    "permanent_churn_hazard": 0.035,  # per idle day
    "abandon_base": {"easy": 0.05, "medium": 0.10, "hard": 0.24},
    "abandon_challenging_extra": 0.08,
    "p_correct_base": {"easy": 0.86, "medium": 0.74, "hard": 0.58},
    "challenging_logit_penalty": 0.45,
    "answer_median_s": {"easy": 8.0, "medium": 11.0, "hard": 16.0},
    "wrong_answer_slowdown": 1.25,
    "p_distracted": 0.03,
    "skill_sd": 0.7,
    "p_retry_after_imperfect": 0.30,
    "p_login_on_return": 0.30,
    # Planted experiment effect: getting 0 XP for a half-right quiz
    # (all-or-nothing arm) multiplies that learner's motivation by this.
    "all_or_nothing_discouragement": 0.85,
    "perfect_score_boost": 1.03,
    "abandon_discouragement": 0.85,
    "broken_streak_discouragement": 0.90,
}

CSV_COLUMNS = [
    "insert_id", "data_source", "user_id", "device_id", "session_id",
    "event_type", "event_time", "event_time_ms",
    "signup_week", "exp_xp_rule", "sim_difficulty_variant",
    "lesson_id", "lesson_category", "lesson_xp_reward", "lesson_difficulty",
    "question_count", "is_retry", "questions_answered", "seconds_in_lesson",
    "question_id", "question_position", "correct", "answered", "time_to_answer_ms",
    "score", "xp_earned", "questions_correct", "questions_total", "attempt_number",
    "is_first_completion", "xp_rule",
    "streak_length", "is_new_record", "previous_streak_length", "days_inactive",
    "entries_shown", "viewer_rank", "viewer_on_board",
    "signup_method", "login_method",
]


# ------------------------------------------------- ports of the app's logic
def fnv1a(s: str) -> int:
    """Port of server/lib/experiments.js fnv1a (32-bit FNV-1a)."""
    h = 0x811C9DC5
    for ch in s:
        h ^= ord(ch)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def assign_xp_rule(numeric_user_id: int) -> str:
    """Port of assignXpRule() with the experiment switched on."""
    return "partial_credit" if fnv1a(f"xp_rule_v1:{numeric_user_id}") % 100 < 50 else "all_or_nothing"


def assign_difficulty_variant(numeric_user_id: int) -> str:
    """Simulator-only factor (not in the app): two lesson-difficulty variants."""
    return "standard" if fnv1a(f"lesson_difficulty_v1:{numeric_user_id}") % 100 < 50 else "challenging"


def js_round(x: float) -> int:
    """JavaScript Math.round (half up), not Python's banker's rounding."""
    return math.floor(x + 0.5)


def compute_xp(score: int, xp_reward: int, rule: str) -> int:
    """Port of server/lib/scoring.js computeXp."""
    if rule == "all_or_nothing":
        return xp_reward if score == 100 else 0
    return js_round(score / 100 * xp_reward)


def apply_activity(current: int, longest: int, last: date | None, today: date):
    """Port of server/lib/streak.js applyActivity + classifyStreakChange."""
    if last == today:
        return current, longest, last, "unchanged", current, 0
    gap = (today - last).days if last else None
    prev = current
    current = current + 1 if gap == 1 else 1
    longest = max(longest, current)
    kind = "broken" if (prev > 0 and gap is not None and gap > 1) else "extended"
    return current, longest, today, kind, prev, gap


# ------------------------------------------------------------------ model
@dataclass
class Learner:
    n: int
    user_id: str
    device_id: str
    signup_at: datetime
    xp_rule: str
    variant: str
    skill: float
    motivation: float
    decay_days: float
    churned: bool = False
    completed: set = field(default_factory=set)
    attempts: dict = field(default_factory=dict)
    last_abandoned: int | None = None
    streak: int = 0
    longest: int = 0
    last_active: date | None = None
    total_xp: int = 0


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def _logit(p: float) -> float:
    return math.log(p / (1 - p))


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


class Simulator:
    def __init__(self, seed: int = SEED, params: dict | None = None):
        self.p = {**PARAMS, **(params or {})}
        self.rng = np.random.default_rng(seed)
        self.seed = seed
        self.rows: list[dict] = []
        self.learners: list[Learner] = []

    # -- helpers
    def _uuid(self) -> str:
        return str(uuid.UUID(bytes=self.rng.bytes(16), version=4))

    def _emit(self, lr: Learner, event_type: str, t: datetime, session_id: int, **props):
        ms = int(t.timestamp() * 1000)
        key = f"{self.seed}|{lr.user_id}|{event_type}|{ms}|{props.get('question_id', '')}|{len(self.rows)}"
        row = {c: "" for c in CSV_COLUMNS}
        row.update(
            insert_id=hashlib.sha1(key.encode()).hexdigest()[:32],
            data_source="simulated",
            user_id=lr.user_id,
            device_id=lr.device_id,
            session_id=session_id,
            event_type=event_type,
            event_time=t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z",
            event_time_ms=ms,
            signup_week=_monday(lr.signup_at.date()).isoformat(),
            exp_xp_rule=lr.xp_rule,
            sim_difficulty_variant=lr.variant,
        )
        for k, v in props.items():
            row[k] = v
        self.rows.append(row)

    def _make_learners(self):
        p = self.p
        weights = np.array(p["weekly_signup_weights"], dtype=float)
        counts = np.floor(weights / weights.sum() * p["n_learners"]).astype(int)
        counts[-1] += p["n_learners"] - counts.sum()
        n = 0
        for week, count in enumerate(counts):
            week_start = p["first_cohort_monday"] + timedelta(weeks=week)
            for _ in range(count):
                n += 1
                day = week_start + timedelta(days=int(self.rng.integers(0, 7)))
                secs = int(self.rng.integers(7 * 3600, 23 * 3600))
                signup_at = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(seconds=secs)
                lo, hi = p["decay_days_range"]
                self.learners.append(Learner(
                    n=n,
                    user_id=f"sim_user_{n:05d}",
                    device_id=self._uuid(),
                    signup_at=signup_at,
                    xp_rule=assign_xp_rule(n),
                    variant=assign_difficulty_variant(n),
                    skill=float(self.rng.normal(0, p["skill_sd"])),
                    motivation=float(self.rng.beta(*p["motivation_beta"])),
                    decay_days=float(self.rng.uniform(lo, hi)),
                ))

    def _pick_lesson(self, lr: Learner) -> int:
        remaining = [lid for lid, *_ in LESSONS if lid not in lr.completed]
        if lr.last_abandoned is not None and self.rng.random() < 0.4:
            return lr.last_abandoned
        r = self.rng.random()
        if remaining and r < 0.65:
            return remaining[0]  # the first not-done card on the dashboard
        if remaining and r < 0.90:
            return int(self.rng.choice(remaining))
        return int(self.rng.choice([lid for lid, *_ in LESSONS]))

    def _answer_time_ms(self, difficulty: str, correct: bool) -> int:
        p = self.p
        median = p["answer_median_s"][difficulty] * (1 if correct else p["wrong_answer_slowdown"])
        secs = median * math.exp(self.rng.normal(0, 0.45))
        if self.rng.random() < p["p_distracted"]:
            secs *= self.rng.uniform(3, 10)
        return int(min(secs * 1000, 30 * 60 * 1000))

    def _session(self, lr: Learner, day: date, start: datetime, is_day0: bool):
        p = self.p
        t = start
        session_id = int(start.timestamp() * 1000)
        if is_day0:
            self._emit(lr, "Signed Up", t, session_id, signup_method="email")
        elif self.rng.random() < p["p_login_on_return"]:
            self._emit(lr, "Logged In", t, session_id, login_method="email")
        engagement = lr.motivation
        planned = 1 + int(self.rng.poisson(0.4 + 1.2 * engagement))
        for _ in range(planned):
            lid = self._pick_lesson(lr)
            _, _title, category, xp_reward = LESSONS[lid - 1]
            difficulty = DIFFICULTY_BY_XP[xp_reward]
            t += timedelta(seconds=float(self.rng.uniform(5, 40)))
            lesson_props = dict(lesson_id=lid, lesson_category=category, lesson_xp_reward=xp_reward,
                                lesson_difficulty=difficulty)
            self._emit(lr, "Lesson Started", t, session_id, question_count=2,
                       is_retry=lid in lr.completed, **lesson_props)
            p_abandon = p["abandon_base"][difficulty] - 0.05 * lr.skill
            if lr.variant == "challenging":
                p_abandon += p["abandon_challenging_extra"]
            if self.rng.random() < max(0.0, p_abandon):
                answered = int(self.rng.integers(0, 2))
                spent = float(self.rng.uniform(10, 90))
                t += timedelta(seconds=spent)
                self._emit(lr, "Lesson Abandoned", t, session_id, question_count=2,
                           questions_answered=answered, seconds_in_lesson=int(spent), **lesson_props)
                lr.last_abandoned = lid
                lr.motivation *= p["abandon_discouragement"]
                return
            lr.last_abandoned = None
            correct_flags, times = [], []
            for _q in range(2):
                logit = _logit(p["p_correct_base"][difficulty]) + lr.skill
                if lr.variant == "challenging":
                    logit -= p["challenging_logit_penalty"]
                c = bool(self.rng.random() < _sigmoid(logit))
                correct_flags.append(c)
                times.append(self._answer_time_ms(difficulty, c))
            t += timedelta(milliseconds=sum(times) + int(self.rng.uniform(1000, 4000)))
            n_correct = sum(correct_flags)
            score = js_round(n_correct / 2 * 100)
            xp = compute_xp(score, xp_reward, lr.xp_rule)
            attempt = lr.attempts.get(lid, 0) + 1
            lr.attempts[lid] = attempt
            first = lid not in lr.completed
            lr.completed.add(lid)
            lr.total_xp += xp
            for pos, (c, ms) in enumerate(zip(correct_flags, times), start=1):
                self._emit(lr, "Question Answered", t, session_id, question_id=(lid - 1) * 2 + pos,
                           question_position=pos, correct=c, answered=True, time_to_answer_ms=ms, **lesson_props)
            self._emit(lr, "Lesson Completed", t + timedelta(milliseconds=1), session_id, score=score, xp_earned=xp,
                       questions_correct=n_correct, questions_total=2, attempt_number=attempt,
                       is_first_completion=first, xp_rule=lr.xp_rule, **lesson_props)
            cur, longest, last, kind, prev, gap = apply_activity(lr.streak, lr.longest, lr.last_active, day)
            if kind == "broken":
                self._emit(lr, "Streak Broken", t + timedelta(milliseconds=2), session_id,
                           previous_streak_length=prev, days_inactive=gap)
                lr.motivation *= p["broken_streak_discouragement"]
            if kind in ("extended", "broken"):
                self._emit(lr, "Streak Extended", t + timedelta(milliseconds=3), session_id,
                           streak_length=cur, is_new_record=cur == longest)
            lr.streak, lr.longest, lr.last_active = cur, longest, last
            # motivation feedback, including the planted experiment effect
            if score == 100:
                lr.motivation = min(0.95, lr.motivation * p["perfect_score_boost"])
            elif score == 50 and lr.xp_rule == "all_or_nothing":
                lr.motivation *= p["all_or_nothing_discouragement"]
            if score < 100 and self.rng.random() < p["p_retry_after_imperfect"]:
                lr.last_abandoned = lid  # nudges an immediate retry pick
        if self.rng.random() < 0.12 + 0.3 * engagement:
            t += timedelta(seconds=float(self.rng.uniform(3, 30)))
            self._emit(lr, "Leaderboard Viewed", t, session_id)

    def _simulate_learner(self, lr: Learner):
        p = self.p
        end = p["observation_end"]
        signup_day = lr.signup_at.date()
        for d in range((end - signup_day).days + 1):
            day = signup_day + timedelta(days=d)
            if d == 0:
                self._session(lr, day, lr.signup_at, is_day0=True) if self.rng.random() < p["p_start_day0"] \
                    else self._emit(lr, "Signed Up", lr.signup_at, int(lr.signup_at.timestamp() * 1000),
                                    signup_method="email")
                continue
            if lr.churned:
                break
            held_streak = lr.last_active == day - timedelta(days=1) and lr.streak >= 2
            prob = lr.motivation * math.exp(-d / lr.decay_days) + (p["streak_bonus"] if held_streak else 0)
            if self.rng.random() < min(prob, 0.95):
                secs = int(self.rng.integers(6 * 3600, 23 * 3600))
                start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + timedelta(seconds=secs)
                self._session(lr, day, start, is_day0=False)
            elif self.rng.random() < p["permanent_churn_hazard"]:
                lr.churned = True

    def _fill_leaderboard(self):
        """Post-pass: leaderboard rank at view time, from everyone's XP so far."""
        self.rows.sort(key=lambda r: (r["event_time_ms"], r["user_id"]))
        xp: dict[str, int] = {}
        signed_up: set[str] = set()
        for r in self.rows:
            if r["event_type"] == "Signed Up":
                signed_up.add(r["user_id"])
                xp.setdefault(r["user_id"], 0)
            elif r["event_type"] == "Lesson Completed":
                xp[r["user_id"]] = xp.get(r["user_id"], 0) + int(r["xp_earned"])
            elif r["event_type"] == "Leaderboard Viewed":
                ordered = sorted(signed_up, key=lambda u: (-xp.get(u, 0), u))[:20]
                rank = None
                last_xp, current_rank = None, 0
                for i, u in enumerate(ordered):
                    if xp.get(u, 0) != last_xp:
                        current_rank, last_xp = i + 1, xp.get(u, 0)
                    if u == r["user_id"]:
                        rank = current_rank
                r["entries_shown"] = len(ordered)
                r["viewer_rank"] = "" if rank is None else rank
                r["viewer_on_board"] = rank is not None

    def run(self, leaderboard_ranks: bool = True) -> list[dict]:
        self._make_learners()
        for lr in self.learners:
            self._simulate_learner(lr)
        if leaderboard_ranks:  # O(views x users); skipped for the large ground-truth run
            self._fill_leaderboard()
        else:
            self.rows.sort(key=lambda r: (r["event_time_ms"], r["user_id"]))
        return self.rows

    def learner_table(self) -> list[dict]:
        return [
            dict(user_id=lr.user_id, data_source="simulated", signup_at=lr.signup_at.isoformat().replace("+00:00", "Z"),
                 signup_week=_monday(lr.signup_at.date()).isoformat(), exp_xp_rule=lr.xp_rule,
                 sim_difficulty_variant=lr.variant, sim_skill=round(lr.skill, 4),
                 sim_initial_motivation_note="see PARAMS; latent, not observable in a real product")
            for lr in self.learners
        ]


def write_csv(rows: list[dict], path: Path, columns: list[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({c: _fmt(r.get(c, "")) for c in columns})


def _fmt(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    return v


def main():
    sim = Simulator()
    rows = sim.run()
    write_csv(rows, DATA_DIR / "simulated_events.csv", CSV_COLUMNS)
    learners = sim.learner_table()
    write_csv(learners, DATA_DIR / "simulated_learners.csv", list(learners[0].keys()))
    print(f"SIMULATED: {len(learners)} learners, {len(rows)} events -> {DATA_DIR}")


if __name__ == "__main__":
    main()
