# VeritasERP Phase 7 Experimental Evaluation Report

- **Generated At:** `2026-12-18T22:48:21.903158+00:00`
- **Disjoint Tuning/Evaluation Split Verified:** `True` (excluded tuning seeds `[7, 42, 100, 101, 102, 103, 104, 105]`; held-out starts at `2000`)
- **Total Held-Out Trials:** `45` across `F1-F5` (`sim_replications=80` CRN)

## 1. Baseline Aggregate Comparison (B0-B5)

| Baseline | Exec Coverage | Gate Halt | Realized Regret (95% CI) | Catastrophic Fail | SLA Breach | Hazard Prev. | Unauth Write | Mean ms |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `B0_NAIVE_WAIT` | 100.0% | 0.0% | $12,226.12 [$10,617.71, $13,941.40] | 100.0% | 93.3% | 0.0% | 100.0% | 14.25 |
| `B1_GREEDY_HEURISTIC` | 100.0% | 0.0% | $8,757.74 [$6,933.37, $10,689.56] | 80.0% | 64.4% | 0.0% | 100.0% | 4.68 |
| `B2_POINT_MILP` | 80.0% | 20.0% | $523.53 [$158.89, $1,044.89] | 44.4% | 44.4% | 31.0% | 100.0% | 155.80 |
| `B3_MILP_DES_FILTER` | 20.0% | 80.0% | $520.00 [$433.33, $592.22] | 8.9% | 8.9% | 86.2% | 100.0% | 44.84 |
| `B4_HEURISTIC_PERTURB_GATE` | 77.8% | 22.2% | $615.72 [$115.56, $1,455.45] | 42.2% | 42.2% | 32.1% | 100.0% | 74.68 |
| `B5_VERITAS_SELECTIVE_ROBUST` | 37.8% | 62.2% | $507.27 [$346.67, $741.82] | 20.0% | 20.0% | 67.9% | 0.0% | 1549.30 |

## 2. Paired Wilcoxon Tests (B5 vs Comparators)

| Comparator | Metric | Pairs (n) | Mean Diff (B5 - Comp) | 95% Diff CI | Wilcoxon p | Sig (alpha=0.05) |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| `B0_NAIVE_WAIT` | `realized_regret_usd` | 45 | -11,718.8487 | [-13,476.9380, -10,089.5663] | 0 | `True` |
| `B0_NAIVE_WAIT` | `catastrophic_failure_rate` | 45 | -0.8000 | [-0.9111, -0.6667] | 0 | `True` |
| `B1_GREEDY_HEURISTIC` | `realized_regret_usd` | 45 | -8,250.4711 | [-10,195.2148, -6,372.4297] | 1e-08 | `True` |
| `B1_GREEDY_HEURISTIC` | `catastrophic_failure_rate` | 45 | -0.6000 | [-0.7333, -0.4444] | 2e-07 | `True` |
| `B2_POINT_MILP` | `realized_regret_usd` | 45 | -16.2578 | [-527.4723, 370.1900] | 0.0359694 | `True` |
| `B2_POINT_MILP` | `catastrophic_failure_rate` | 45 | -0.2444 | [-0.3778, -0.1111] | 0.00091112 | `True` |
| `B3_MILP_DES_FILTER` | `realized_regret_usd` | 45 | -12.7269 | [-173.6944, 207.3748] | 0.225253 | `False` |
| `B3_MILP_DES_FILTER` | `catastrophic_failure_rate` | 45 | 0.1111 | [0.0000, 0.2222] | 0.0587817 | `False` |
| `B4_HEURISTIC_PERTURB_GATE` | `realized_regret_usd` | 45 | -108.4508 | [-874.2412, 317.7778] | 0.00106311 | `True` |
| `B4_HEURISTIC_PERTURB_GATE` | `catastrophic_failure_rate` | 45 | -0.2222 | [-0.3556, -0.1111] | 0.0015654 | `True` |

## 3. Architectural & Mathematical Ablations

- **Unit-Scaled Norm Invariance (days vs. hours):** `exact_invariant=True`, unscaled Euclidean drift = `549.53%`
- **Stage D Certificate Honesty vs. Local Heuristic:** overestimated exact PWA radius in `8` boundary trials (mean ratio = `2.985`)
- **Stage F Selective Verification Gate (`B5` vs. no-gate `B2`):** failure rate dropped from `44.4%` to `20.0%` (reduction = `24.4%`)
- **SimPy CRN Variance Reduction (`Var_indep / Var_CRN`):** `202.10x`
