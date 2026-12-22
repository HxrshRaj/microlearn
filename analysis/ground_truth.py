"""Estimate the simulator's TRUE XP-rule effect with a very large SIMULATED run.

The 600-learner dataset is one noisy sample; this runs the same behaviour model
on many more synthetic learners (different seed) so the experiment's estimate
can be compared with what the simulator actually encodes.

    python -m analysis.ground_truth  -> analysis/data/ground_truth.json
"""
import json

from analysis import metrics as m
from analysis import simulator as sim

N = 20000
SEED = 777


def main():
    s = sim.Simulator(seed=SEED, params={"n_learners": N})
    rows = s.run(leaderboard_ranks=False)
    path = sim.DATA_DIR / "_ground_truth_events.csv"
    sim.write_csv(rows, path, sim.CSV_COLUMNS)
    ev = m.load_events(path)
    users = m.users_table(ev)
    exp = m.pd_experiment(ev, users).set_index("exp_xp_rule")
    t, c = exp.loc["all_or_nothing"], exp.loc["partial_credit"]
    res = m.two_proportion_test(int(t.returned_d1_7), int(t.users), int(c.returned_d1_7), int(c.users))
    out = {"data_source": "simulated", "n_learners": N, "seed": SEED,
           "users_per_arm": {"all_or_nothing": int(t.users), "partial_credit": int(c.users)},
           "return_rate": {"all_or_nothing": res["p_treatment"], "partial_credit": res["p_control"]},
           "true_effect_pp": round(res["diff"] * 100, 2),
           "ci95_pp": [round(res["ci_low"] * 100, 2), round(res["ci_high"] * 100, 2)]}
    (sim.DATA_DIR / "ground_truth.json").write_text(json.dumps(out, indent=2) + "\n")
    path.unlink()
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
