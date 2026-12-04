"""Re-derive the headline numbers in docs/BENCHMARKS.md from the stored JSON.

Purpose: the documentation must not drift from the evidence. Prints a PASS/FAIL line per
claim quoted in the docs. Run after any experiment re-run.

    python3 verify_claims.py
"""
from __future__ import annotations

import json
import os
import sys

R = os.path.join(os.path.dirname(__file__), "..", "results")


def load(name):
    with open(os.path.join(R, name)) as f:
        return json.load(f)


checks = []


def check(name, condition, detail=""):
    checks.append((name, bool(condition), detail))


e1 = load("exp1_intervention_surfaces.json")
e2 = load("exp2_branch_contracts.json")
e3 = load("exp3_dynamic_and_reliability.json")
e4 = load("exp4_qwen_reliability.json")
e5 = load("exp5_safe_envelope.json")
e5c = load("exp5c_guardrail_thresholds.json")

# --- exp1: identity test, monotonicity, attention shift-invariance ---------------- #
s0 = e1["experiments"]["residual_steering"]["runs"]["alpha=0.0"]
check("T-1.1 alpha=0 is bit-identical to baseline (KL == 0)",
      s0["mean_kl"] == 0.0 and s0["top1_flips"] == 0,
      f"KL={s0['mean_kl']} flips={s0['top1_flips']}")

s2 = e1["experiments"]["residual_steering"]["runs"]["alpha=2.0"]
s5 = e1["experiments"]["residual_steering"]["runs"]["alpha=5.0"]
check("R1 effect grows with alpha (2 -> 5)",
      s5["top1_flips"] > s2["top1_flips"],
      f"flips {s2['top1_flips']} -> {s5['top1_flips']}")

attn = e1["experiments"]["attention_score_bias"]["runs"]
# Expectation: exactly zero, because softmax is shift-invariant. Measured: float noise
# (~4e-08) with zero behavioural change. The tolerance is the finding, not a fudge — and
# the docs quote the actual number rather than rounding it to 0.
check("R2 uniform attention bias is a no-op (KL < 1e-6, no flips)",
      attn["all_keys_+3"]["mean_kl"] < 1e-6 and attn["all_keys_+3"]["top1_flips"] == 0,
      f"KL={attn['all_keys_+3']['mean_kl']:.2e} flips={attn['all_keys_+3']['top1_flips']} "
      f"(expected exactly 0; float noise at machine precision)")

check("R2 span attention bias changes everything (20/20 flips)",
      attn["civilisation_+5"]["top1_flips"] == 20,
      f"flips={attn['civilisation_+5']['top1_flips']}")

logit = e1["experiments"]["logit_intervention"]["runs"]["ban_connectives"]
check("R2 logit bias changes output but not 100% (distinct surface)",
      0 < logit["top1_flips"] < 20,
      f"flips={logit['top1_flips']} KL={logit['mean_kl']}")

ml = e1["experiments"]["multi_layer_steering"]
check("T-1.3 multi-layer hook fires = layers x steps (2 x 20 = 40)",
      ml["hook_fires"] == 40, f"fires={ml['hook_fires']}")

# --- exp2: the branch contracts --------------------------------------------------- #
A = e2["contracts"]["A_fork_future_only_change"]
B = e2["contracts"]["B_fork_retroactive_change"]
check("T-2.1 Contract A: cached fork == from-scratch replay",
      A["match"] is True, f"match={A['match']}")
check("T-2.2 Contract B: naive cache reuse != correct recompute",
      B["cache_reuse_is_WRONG_here"] is True,
      "cache reuse is silently wrong (this is the product-critical finding)")
check("T-2.4 removal of an earlier intervention invalidates the cache",
      B["cached_equals_recompute"] is False,
      "setting alpha->0 at the fork invalidated the prefix")

# --- exp3: mid-generation honesty + reliability ----------------------------------- #
Q1 = e3["Q1_mid_generation_switch"]
check("T-5.2 prefix before switch is unchanged",
      Q1["prefix_unchanged_before_switch"] is True,
      f"switch at token {Q1['switch_at_token']}")
check("R6 observable divergence lags the switch (not instantaneous)",
      Q1["first_divergence_index"] is not None
      and Q1["first_divergence_index"] >= Q1["switch_at_token"],
      f"first divergence at index {Q1['first_divergence_index']} "
      f"vs switch at {Q1['switch_at_token']}")

Q2 = e3["Q2_reliability"]
check("R3 not all prompts are steerable (GPT-2 small)",
      Q2["n_anti_steerable"] > 0,
      f"{Q2['n_anti_steerable']}/{Q2['n_prompts']} anti-steerable")

check("R3 reliability problem persists on a chat model (Qwen2.5-0.5B)",
      e4["n_anti_steerable"] > 0,
      f"{e4['n_anti_steerable']}/{e4['n_prompts']} anti-steerable")

# --- exp5: the degeneration cliff ------------------------------------------------- #
env = e5["envelope"]
check("R4 a degeneration onset exists on at least one layer",
      any(v["onset_of_degeneration"] is not None for v in env.values()),
      {k: v["onset_of_degeneration"] for k, v in env.items()})

rec = e5c["recommendation"]["scores"]
check("R4 guardrail rule achieves 0 FP on the labelled sample",
      rec["fp"] == 0 and rec["tp"] > 0,
      f"tp={rec['tp']} fp={rec['fp']} on n={e5c['n_runs']} (rejection-grade, not "
      f"certification-grade)")


# ============================ Phase 0.5 audit findings ============================ #
try:
    e6 = load("exp6_attention_span_audit.json")
    e7 = load("exp7_decoding_sensitivity.json")
    e7b = load("exp7b_sampled_dose_response.json")
    e8 = load("exp8_composition_and_fanout.json")
    e9 = load("exp9_cross_contamination.json")
    e10b = load("exp10b_adapter_alignment.json")

    check("R13 attention span in exp1 was mislabelled (civilisation is token 4)",
          e6["tokens"][4] == " civilisation" and e6["runs"][
              "span(1,3) relabelled -- what exp1 actually did"]["span"] == [1, 3],
          f"tokens[4]={e6['tokens'][4]!r}; exp1 used span (1,3)")

    check("R13 attention degeneration is token-echo (biased token is repeated)",
          "civilisation civilisation" in e6["runs"][
              "span(4,5) 'civilisation' -- what exp1 claimed to do"]["text"],
          "biasing 'civilisation' repeats 'civilisation'")

    check("R14 sensitivity floor: residual alpha<=0.05 is a no-op",
          all(f["identical"] for f in e7["sensitivity_floor"]
              if f["alpha"] <= 0.05),
          f"alphas {[f['alpha'] for f in e7['sensitivity_floor']]} all identical")

    check("R15 sampled estimator disagrees with greedy by >5x",
          abs(e7b["slopes"]["greedy"]) > 5 * abs(e7b["slopes"]["sampled_mean"]),
          f"greedy={e7b['slopes']['greedy']} sampled={e7b['slopes']['sampled_mean']}")

    check("R15 effect at max alpha is smaller than seed SD (controls unmanageable alone)",
          abs(e7b["verdict"]["effect_size_nats_at_max_alpha"]["sampled"])
          < e7b["runs"]["8.0"]["sampled_sd"],
          f"effect={e7b['verdict']['effect_size_nats_at_max_alpha']['sampled']} "
          f"sd={e7b['runs']['8.0']['sampled_sd']}")

    check("R16 composition WAS additive here (contradicts Phase 0 blanket claim)",
          e8["additivity"]["superadditive"] is False
          and e8["additivity"]["subadditive"] is False,
          f"combined={e8['additivity']['combined_risk_effect']} "
          f"sum={e8['additivity']['sum_of_individual_risk_effects']}")

    check("R16 opposing same-layer pair cancels",
          e8["cancellation"]["cancels"] is True,
          f"delta={e8['cancellation']['opposing_pair_risk_delta']}")

    check("R16 fan-out shared prefill is cheaper than independent",
          e8["fanout_cost"]["shared_prefill"]["total_s"]
          < e8["fanout_cost"]["independent"]["total_s"],
          f"saving={e8['fanout_cost']['saving_pct']}%")

    check("R17 selectivity is per-vector (some vector below 0.5)",
          e9["summary"]["min_selectivity"] < 0.5,
          f"range {e9['summary']['min_selectivity']}..{e9['summary']['max_selectivity']}")

    check("R17 a control can REVERSE its target effect while staying fluent",
          e9["runs"]["technical@L6@8.0"]["target_effect"] < 0,
          f"target effect at alpha=8 is "
          f"{e9['runs']['technical@L6@8.0']['target_effect']}")

    check("R18 resid_post(6) == resid_pre(7) exactly (stream point matters)",
          e10b["H2_test"]["nnsight_post6_vs_raw_pre7"] == 0.0
          and e10b["H2_test"]["nnsight_post6_vs_raw_pre6"] > 0.1,
          f"post6~=pre7: {e10b['H2_test']['nnsight_post6_vs_raw_pre7']}, "
          f"post6!=pre6: {e10b['H2_test']['nnsight_post6_vs_raw_pre6']}")

    check("R18 adapters agree exactly on the un-intervened baseline",
          e10b["variants"]["baseline_nnsight"]["max_abs_diff_vs_hf_baseline"] == 0.0,
          "baselines identical -> any difference is the intervention site, not numerics")
except FileNotFoundError as exc:
    check("Phase 0.5 audit experiments present", False, str(exc))

# --- report ----------------------------------------------------------------------- #
width = max(len(n) for n, _, _ in checks)
fails = 0
print("=" * (width + 12))
for name, ok, detail in checks:
    status = "PASS" if ok else "FAIL"
    if not ok:
        fails += 1
    print(f"{status}  {name}")
    if detail:
        print(f"      {detail}")
print("=" * (width + 12))
print(f"{len(checks) - fails}/{len(checks)} claims verified against stored results")
sys.exit(1 if fails else 0)
