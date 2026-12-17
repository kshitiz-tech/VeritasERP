# Mathematical Formulation: Procurement Mitigation & Decision Robustness

**Phase 0 Deliverable 3** | **Purpose:** Provide exact, unit-consistent mathematical formulations for the initial procurement disruption decision problem (Section 13) and all six stages (A–F) of the decision robustness framework (Section 14), written with step-by-step derivations suitable for technical defense and test-oracle verification.

---

## 1. Enterprise State, Decision Space & Procurement Optimization Problem

### 1.1 Observable State Vector vs. Latent Ground Truth
In VeritasERP's digital twin, let $\mathbf{x}^{\text{true}} \in \mathbb{R}^d_{\text{full}}$ denote the hidden simulator ground truth and $\mathbf{x} \in \mathcal{X} \subseteq \mathbb{R}^d$ denote the **observable enterprise state** accessible to predictors, optimizers, and agents. Observations may contain:
- **Measurement noise** (e.g., inventory record discrepancy $\hat{I}_w = I_w^{\text{true}} + \eta_I$),
- **Estimated disruption parameters** (e.g., predicted supplier delay $\hat{\tau}_1$ in days with predictive covariance $\Sigma$),
- **Missing fields** (represented explicitly via a completeness mask $\mathbf{m} \in \{0, 1\}^d$, never silently filled with unrecorded defaults).

For the mathematical derivations below, let $\mathbf{x} \in \mathbb{R}^d$ collect the uncertain numerical state parameters governing a procurement disruption event (for example: primary supplier delay $\Delta \tau_1$ [days], backup unit price surcharge $\Delta p_2$ [USD/unit], daily late-delivery penalty rate $\pi$ [USD/day], target production demand $D$ [units], and usable safety stock $I$ [units]).

### 1.2 Enterprise Decision Formulation (Two Coupled Views)

We distinguish **two complementary decision representations**:

#### View 1: Constrained Mixed-Integer Linear Program (MILP) — Optimal Allocation Engine
Given affected material(s) $m \in \mathcal{M}$, eligible suppliers $s \in \mathcal{S}_m$, warehouses $w \in \mathcal{W}$, and affected production/sales demand orders $k \in \mathcal{K}$:

**Decision Variables:**
- $q_{m,s,w} \ge 0$: order quantity allocated to supplier $s$ delivered to warehouse $w$ [units]
- $y_s \in \{0, 1\}$: binary indicator whether supplier $s$ is selected (incurs switching/PO fee $K_s$ if $s \ne s_{\text{incumbent}}$)
- $z_s \in \{0, 1\}$: binary indicator whether supplier $s$'s shipment is expedited (reduces lead time from $\tau_s$ to $\tau_s^{\text{exp}}$)
- $u_{m,w,w'} \ge 0$: stock redistribution transfer of material $m$ from warehouse $w$ to $w'$ [units]
- $L_k \ge 0$: delivery tardiness [days] of downstream order $k$ past due date $T_k^{\text{due}}$
- $v_k \ge 0$: unfulfilled demand shortfall [units] of order $k$

**Objective Function $J(\mathbf{a}; \mathbf{x})$ [USD]:**
$$
\begin{aligned}
J(\mathbf{a}; \mathbf{x}) &= \underbrace{\sum_{m,s,w} \big(p_{m,s}(\mathbf{x}) + e_{m,s} z_s\big)\, q_{m,s,w}}_{\text{Procurement + Expediting}} + \underbrace{\sum_{m,s,w} c_{s,w}^{\text{ship}}(\mathbf{x})\, q_{m,s,w} + \sum_{m,w,w'} c_{m,w,w'}^{\text{tr}}\, u_{m,w,w'}}_{\text{Transportation + Redistribution}} \\
&\quad + \underbrace{\sum_{m,w} h_{m,w}\, \bar{I}_{m,w}(\mathbf{a}, \mathbf{x})}_{\text{Inventory Holding}} + \underbrace{\sum_{k \in \mathcal{K}} \big(\psi_k L_k + \pi_k(\mathbf{x}) L_k + \gamma_k v_k\big)}_{\text{Production Disruption + Late Penalties + Shortfall}} + \underbrace{\sum_{s \ne s_0} K_s y_s}_{\text{Supplier Switching Cost}}
\end{aligned}
$$
*(Note: To keep $z_s q_{m,s,w}$ strictly linear in an MILP, split order quantities into normal vs. expedited variables $q^{\text{norm}}_{m,s,w}, q^{\text{exp}}_{m,s,w} \ge 0$ linked to $y_s, z_s$ with $q^{\text{norm}} \le \overline{q}_s (1 - z_s)$ and $q^{\text{exp}} \le \overline{q}_s z_s$.)*

**Operational Constraints:**
1. **Material Demand / BOM Balance:** Available warehouse stock + inbound transfers + procured quantities meet order BOM requirements (or pay shortfall $\gamma_k v_k$ if soft, $v_k = 0$ if hard).
2. **Supplier Capacity & MOQ:** $\underline{q}_{m,s} y_s \le \sum_w (q^{\text{norm}}_{m,s,w} + q^{\text{exp}}_{m,s,w}) \le \overline{q}_{m,s} y_s$.
3. **Warehouse Capacity:** $I_{m,w} + \sum_s q_{m,s,w} + \sum_{w'} u_{m,w',w} - \sum_{w'} u_{m,w,w'} \le C_w$.
4. **Effective Arrival & Lateness Linearization:** If order $k$ relies on supplier $s$ ($y_{s,k} = 1$), arrival time $\tau^{\text{eff}}_s = \tau_s(\mathbf{x})(1-z_s) + \tau_s^{\text{exp}}(\mathbf{x}) z_s$ gives $L_k \ge \tau^{\text{eff}}_s - T_k^{\text{due}} - M(1 - y_{s,k})$ and $L_k \le L_k^{\max}$ (if hard SLA deadline exists).
5. **Budget Cap & Eligibility:** Total cash outlay $\le B_{\max}$, and $y_s = 0$ if supplier $s$ fails compliance/quality eligibility.

#### View 2: Finite Candidate Mitigation Set $\mathcal{A} = \{a_1, \dots, a_M\}$ — Strategy & Robustness Analysis
For interpretable strategy comparison, simulation, and exact/convex pairwise robustness certification, mitigation strategies generated from the enterprise graph + MILP templates form a finite action catalog:
- $a_{\text{wait}}$: Retain incumbent PO and absorb delay.
- $a_{\text{expedite}}$: Expedite incumbent supplier shipment (air/priority freight).
- $a_{\text{switch}}$: Cancel/bypass delayed PO portion and source from qualified backup supplier $s_2$.
- $a_{\text{split}}$: Split procurement across $s_1$ and $s_2$ (or partial inventory transfer + smaller backup PO) respecting MOQs.
- $a_{\text{reschedule}}$: Reallocate warehouse substitute stock and reschedule downstream production sequence.

Each $a \in \mathcal{A}$ has a parameterized cost function $J(a; \mathbf{x})$ and feasibility constraints $g_j(a; \mathbf{x}) \le 0$ ($j = 1, \dots, m_a$), defining feasible set $\mathcal{A}_{\text{feas}}(\mathbf{x}) = \{a \in \mathcal{A} : g_j(a; \mathbf{x}) \le 0 \; \forall j\}$ and optimal decision:
$$a^*(\mathbf{x}) \in \arg\min_{a \in \mathcal{A}_{\text{feas}}(\mathbf{x})} J(a; \mathbf{x})$$
with deterministic tie-breaking by canonical action priority order (and explicit reporting whenever $|\arg\min| > 1$).

---

## 2. Unit-Consistent Perturbation Norms & Admissible Domains

### 2.1 Why Unscaled Euclidean Norms Are Invalid
Suppose $\mathbf{x} = (\Delta \tau_1\text{ [days]},\; \Delta p_2\text{ [USD/unit]},\; D\text{ [units]})^T$. An unscaled Euclidean norm $\|\boldsymbol{\delta}\|_2 = \sqrt{\delta_\tau^2 + \delta_p^2 + \delta_D^2}$ adds $\text{days}^2 + (\text{USD/unit})^2 + \text{units}^2$, which is **physically meaningless** and **scale-variant**: expressing $\Delta \tau_1$ in hours instead of days scales $\delta_\tau$ by $24$, arbitrarily altering which parameter dominates the robustness radius.

### 2.2 Standardized, Weighted & Covariance-Aware Norms
Define an invertible scaling matrix $S \in \mathbb{R}^{d \times d}$ mapping physical perturbations $\boldsymbol{\delta}$ into **dimensionless standardized coordinates** $\tilde{\boldsymbol{\delta}} = S \boldsymbol{\delta}$:
1. **Diagonal Reference Scaling:** $S = \text{diag}(1/s_1, \dots, 1/s_d)$ where $s_i > 0$ carries the exact physical units of $x_i$ (e.g., forecast standard error $\hat{\sigma}_i$, conformal half-width, or domain tolerance scale). Then:
   $$\|\boldsymbol{\delta}\|_{S, p} := \|S \boldsymbol{\delta}\|_p \quad (p \in \{1, 2, \infty\})$$
   For $p=2$, let $W := S^T S \succ 0$, giving weighted inner-product norm $\|\boldsymbol{\delta}\|_W = \sqrt{\boldsymbol{\delta}^T W \boldsymbol{\delta}}$.
2. **Covariance-Aware (Mahalanobis) Norm:** When the prediction engine estimates a positive-definite residual covariance matrix $\Sigma \succ 0$ across uncertain parameters:
   $$W = \Sigma^{-1}, \qquad \|\boldsymbol{\delta}\|_{\Sigma^{-1}} = \sqrt{\boldsymbol{\delta}^T \Sigma^{-1} \boldsymbol{\delta}}$$
   **Statistical Calibration Link:** Under $\boldsymbol{\delta} \sim \mathcal{N}(\mathbf{0}, \Sigma)$, $\|\boldsymbol{\delta}\|_{\Sigma^{-1}}^2 \sim \chi^2_d$, so an exact radius $r^*(\mathbf{x})$ immediately implies that perturbations smaller than $r^*(\mathbf{x})$ occur with probability $F_{\chi^2_d}((r^*(\mathbf{x}))^2)$ (or Chebyshev lower bound $1 - d/(r^*(\mathbf{x}))^2$ for arbitrary finite-covariance distributions!).

### 2.3 Admissible Perturbation Domain $\mathcal{D}(\mathbf{x})$
Physical laws and known contract constants forbid nonsensical perturbations (e.g., negative lead times or negative inventory). Define:
$$\mathcal{D}(\mathbf{x}) := \left\{ \boldsymbol{\delta} \in \mathbb{R}^d : \mathbf{x} + \boldsymbol{\delta} \in \mathcal{X}_{\text{adm}},\; \delta_i = 0 \;\forall i \in \mathcal{I}_{\text{exact}},\; \underline{\delta}_i \le \delta_i \le \overline{\delta}_i \right\}$$
where $\mathcal{I}_{\text{exact}}$ indexes known deterministic parameters (e.g., contractual MOQ or fixed fee).

### 2.4 Formal Definition of the Decision Robustness Radius
$$r^*(\mathbf{x}) := \inf \left\{ \|\boldsymbol{\delta}\| : \boldsymbol{\delta} \in \mathcal{D}(\mathbf{x}) \text{ and } a^*(\mathbf{x} + \boldsymbol{\delta}) \ne a^*(\mathbf{x}) \right\}$$
with $\inf \emptyset = +\infty$ (decision invariant across $\mathcal{D}(\mathbf{x})$) and $a^*(\mathbf{x} + \boldsymbol{\delta}) = \bot$ if $\mathcal{A}_{\text{feas}}(\mathbf{x} + \boldsymbol{\delta}) = \emptyset$.

---

## 3. Step-by-Step Robustness Framework (Stages A–F)

### Stage A: Analytical Baseline (Two Affine Actions)
Let $a_1, a_2$ have affine costs over unconstrained domain $\mathcal{D}(\mathbf{x}) = \mathbb{R}^d$:
$$J_1(\mathbf{x}) = \mathbf{w}_1^T \mathbf{x} + b_1, \qquad J_2(\mathbf{x}) = \mathbf{w}_2^T \mathbf{x} + b_2$$
Assume $J_1(\mathbf{x}) < J_2(\mathbf{x})$ so $a^*(\mathbf{x}) = a_1$. Define $\Delta \mathbf{w} := \mathbf{w}_1 - \mathbf{w}_2$ and $\Delta J(\mathbf{x}) := J_1(\mathbf{x}) - J_2(\mathbf{x}) < 0$.
To overturn or tie $a_1$, we require:
$$J_2(\mathbf{x} + \boldsymbol{\delta}) \le J_1(\mathbf{x} + \boldsymbol{\delta}) \iff \Delta \mathbf{w}^T \boldsymbol{\delta} \ge J_2(\mathbf{x}) - J_1(\mathbf{x}) = |\Delta J(\mathbf{x})|$$
*(Subtlety: If tie-breaking strictly retains $a_1$ on $J_1 = J_2$, the strict reversal set $\{\Delta \mathbf{w}^T \boldsymbol{\delta} > |\Delta J(\mathbf{x})|\}$ is open, yet its infimum distance equals the closed half-space minimum distance whenever $\Delta \mathbf{w} \ne \mathbf{0}$, approached arbitrarily closely by $(1 + \eta)\boldsymbol{\delta}^*$ as $\eta \downarrow 0$.)*

**Derivation under weighted $\ell_2$ norm $\|\boldsymbol{\delta}\|_W = \sqrt{\boldsymbol{\delta}^T W \boldsymbol{\delta}}$ ($W \succ 0$):**
Substitute $\tilde{\boldsymbol{\delta}} = W^{1/2}\boldsymbol{\delta}$ so $\|\boldsymbol{\delta}\|_W = \|\tilde{\boldsymbol{\delta}}\|_2$ and $\Delta \mathbf{w}^T \boldsymbol{\delta} = (W^{-1/2} \Delta \mathbf{w})^T \tilde{\boldsymbol{\delta}}$. By Cauchy–Schwarz:
$$|\Delta J(\mathbf{x})| \le (W^{-1/2}\Delta \mathbf{w})^T \tilde{\boldsymbol{\delta}} \le \|W^{-1/2}\Delta \mathbf{w}\|_2 \, \|\tilde{\boldsymbol{\delta}}\|_2 = \|\Delta \mathbf{w}\|_{W^{-1}} \, \|\boldsymbol{\delta}\|_W$$
where $\|\Delta \mathbf{w}\|_{W^{-1}} = \sqrt{\Delta \mathbf{w}^T W^{-1} \Delta \mathbf{w}}$. Dividing gives the lower bound, attained at equality when $\tilde{\boldsymbol{\delta}}$ is positively aligned with $W^{-1/2}\Delta \mathbf{w}$:
$$r^*_W(\mathbf{x}) = \frac{|J_1(\mathbf{x}) - J_2(\mathbf{x})|}{\sqrt{(\mathbf{w}_1 - \mathbf{w}_2)^T W^{-1} (\mathbf{w}_1 - \mathbf{w}_2)}}, \qquad \boldsymbol{\delta}^*_W = \frac{J_2(\mathbf{x}) - J_1(\mathbf{x})}{(\mathbf{w}_1 - \mathbf{w}_2)^T W^{-1} (\mathbf{w}_1 - \mathbf{w}_2)} W^{-1}(\mathbf{w}_1 - \mathbf{w}_2)$$
When $W = I$ (already standardized coordinates), this specializes identically to:
$$r^*_2(\mathbf{x}) = \frac{|J_1(\mathbf{x}) - J_2(\mathbf{x})|}{\|\mathbf{w}_1 - \mathbf{w}_2\|_2}$$
More generally, for scaled $\ell_p$ norm $\|S \boldsymbol{\delta}\|_p$, Hölder's inequality with dual exponent $q = p/(p-1)$ gives:
$$r^*_{S, p}(\mathbf{x}) = \frac{|J_1(\mathbf{x}) - J_2(\mathbf{x})|}{\|S^{-T}(\mathbf{w}_1 - \mathbf{w}_2)\|_q}$$

**Mandatory Stage A Degenerate / Boundary Cases:**
1. **Exact Tie ($J_1(\mathbf{x}) = J_2(\mathbf{x})$) with $\Delta \mathbf{w} \ne \mathbf{0}$:** Margin is zero, so $r^*(\mathbf{x}) = 0$.
2. **Parallel Cost Functions ($\mathbf{w}_1 = \mathbf{w}_2$, $b_1 \ne b_2$):** $\Delta J(\mathbf{x}+\boldsymbol{\delta}) = b_1 - b_2 \ne 0$ everywhere; boundary is unreachable and $r^*(\mathbf{x}) = +\infty$.
3. **Identical Cost Functions ($\mathbf{w}_1 = \mathbf{w}_2$ and $b_1 = b_2$):** Indistinguishable everywhere; fixed deterministic tie-breaker keeps $a_1$ ($r^* = +\infty$), flagged as `DEGENERATE_IDENTICAL_COST`.
4. **Restricted Polyhedral Domain $\mathcal{D}(\mathbf{x})$:** If $\max_{\boldsymbol{\delta} \in \mathcal{D}(\mathbf{x})} \Delta \mathbf{w}^T \boldsymbol{\delta} < |\Delta J(\mathbf{x})|$, the boundary is unreachable inside $\mathcal{D}(\mathbf{x})$ and $r^*(\mathbf{x}) = +\infty$.

---

### Stage B: Multiple Candidate Actions (Pairwise Boundaries & Nearest Rival)
For $\mathcal{A} = \{a_1, \dots, a_M\}$ (ignoring feasibility changes first) with nominal winner $a^* = a^*(\mathbf{x})$, $a^*$ loses optimality iff **at least one** competing action $a_k \ne a^*$ beats $a^*$:
$$r^*(\mathbf{x}) = \min_{a_k \in \mathcal{A} \setminus \{a^*\}} r_{\text{pair}}(a^* \to a_k; \mathbf{x})$$
The minimizing index $k^* = \arg\min_{k \ne a^*} r_{\text{pair}}(a^* \to a_k; \mathbf{x})$ identifies the **closest rival action** and produces an exact counterfactual perturbation $\boldsymbol{\delta}^*$ explaining what change flips $a^*$ to $a_{k^*}$.

---

### Stage C: Constrained Robustness (Optimality vs. Feasibility Flips)
When each action $a \in \mathcal{A}$ has state-dependent feasibility constraints $g_j(a; \mathbf{x} + \boldsymbol{\delta}) \le 0$ ($j=1,\dots,m_a$), $a^*(\mathbf{x}+\boldsymbol{\delta}) \ne a^*$ can occur via **three distinct mechanisms**:
1. **Mutual-Feasibility Optimality Flip:** Both $a^*$ and some $a_k$ are feasible at $\mathbf{x} + \boldsymbol{\delta}$ and $J(a_k; \mathbf{x}+\boldsymbol{\delta}) \le J(a^*; \mathbf{x}+\boldsymbol{\delta})$.
2. **Infeasibility of $a^*$:** $\boldsymbol{\delta} \in \mathcal{D}(\mathbf{x})$ violates at least one constraint $g_j(a^*; \mathbf{x}+\boldsymbol{\delta}) > 0$ (switching either to another feasible $a_k$ or to $\bot$, total infeasibility):
   $$r_{\text{infeas}}(a^*) = \min_{j=1,\dots,m_{a^*}} \inf \left\{ \|\boldsymbol{\delta}\| : \boldsymbol{\delta} \in \mathcal{D}(\mathbf{x}), \; g_j(a^*; \mathbf{x}+\boldsymbol{\delta}) > 0 \right\}$$
3. **Activation of a Nominally Infeasible Rival $a_k \notin \mathcal{A}_{\text{feas}}(\mathbf{x})$:** A cheaper action blocked under $\mathbf{x}$ becomes feasible under $\mathbf{x}+\boldsymbol{\delta}$ ($g_j(a_k; \mathbf{x}+\boldsymbol{\delta}) \le 0 \;\forall j$) and satisfies $J(a_k; \mathbf{x}+\boldsymbol{\delta}) \le J(a^*; \mathbf{x}+\boldsymbol{\delta})$.

Therefore, the exact constrained robustness radius is:
$$r^*_{\text{con}}(\mathbf{x}) = \min \left\{ r_{\text{infeas}}(a^*), \;\; \min_{a_k \ne a^*} r_{\text{win}}(a_k) \right\}$$
where $r_{\text{win}}(a_k) = \inf \{ \|\boldsymbol{\delta}\| : \boldsymbol{\delta} \in \mathcal{D}(\mathbf{x}),\; g_j(a_k; \mathbf{x}+\boldsymbol{\delta}) \le 0 \;\forall j,\; J(a_k; \mathbf{x}+\boldsymbol{\delta}) \le J(a^*; \mathbf{x}+\boldsymbol{\delta}) \}$ (also checking when $a^*$ loses feasibility and $a_k$ becomes optimal). When $J$ and $g_j$ are affine in $\boldsymbol{\delta}$ and $\|\cdot\| = \|\cdot\|_W$, every $r_{\text{win}}(a_k)$ and single-constraint exit subproblem is a **strictly convex QP** (or LP under $\ell_1$/$\ell_\infty$)!

---

### Stage D: Nonlinear, Piecewise-Affine & Simulation-Based Objectives
Real procurement models introduce nonlinearities:
- **Hinge lateness penalties:** $L_k(\mathbf{x}) = \max(0, \tau^{\text{eff}}(\mathbf{x}) - T_k^{\text{due}})$ (piecewise affine!)
- **Stochastic/SimPy objectives:** $\hat{J}_{\text{sim}}(a; \mathbf{x})$ estimated via Monte Carlo with Common Random Numbers (CRN).

We enforce strict epistemic tagging on every returned robustness quantity:

| Certificate Class | How Computed | Mathematical Guarantee | Allowed Claims |
| :--- | :--- | :--- | :--- |
| **`EXACT`** | Analytical Stage A/B formula, convex QP/LP (Stage C), or exact MILP / hinge-regime enumeration over PWA models | Exact global $r^*(\mathbf{x})$ within numerical tolerance ($\sim 10^{-8}$) | "Exact robustness radius under model $(J, g, \mathcal{D})$." |
| **`CERTIFIED_LOWER_BOUND`** | Global Lipschitz constants ($r_{\text{LB}} = \Delta J / (L_k + L_{a^*})$) or Interval Bound Propagation (IBP) over monotonic cost terms | Guaranteed $r_{\text{LB}} \le r^*(\mathbf{x})$: no perturbation inside ball $\{\|\boldsymbol{\delta}\| < r_{\text{LB}}\}$ flips decision | "Certified safe up to radius $r_{\text{LB}}$." |
| **`FEASIBLE_UPPER_BOUND`** | Adversarial optimization (e.g., SLSQP/CMA-ES/Nelder-Mead) or Sobol/Monte Carlo sampling where $\mathbf{x} + \hat{\boldsymbol{\delta}}$ is **verified** to flip $a^*$ | Guaranteed $r_{\text{UB}} = \|\hat{\boldsymbol{\delta}}\| \ge r^*(\mathbf{x})$ via constructive counterexample | "Constructive counterexample at distance $r_{\text{UB}}$ reverses decision." |
| **`HEURISTIC_ESTIMATE`** | Local Jacobian/finite-difference linearization around $\mathbf{x}$ without global verification | **No formal upper or lower guarantee** for nonlinear/noisy objectives | "Local sensitivity estimate; not a mathematical certificate." |

---

### Stage E: Regret-Aware Robustness
An action flip with negligible cost difference is operationally harmless, whereas a feasibility cliff can cause huge financial loss. Define realized regret of retaining $a^* = a^*(\mathbf{x})$ when true state is $\mathbf{x} + \boldsymbol{\delta}$:
$$\text{Regret}(a^*; \mathbf{x} + \boldsymbol{\delta}) := \begin{cases} J(a^*; \mathbf{x}+\boldsymbol{\delta}) - \min_{a \in \mathcal{A}_{\text{feas}}(\mathbf{x}+\boldsymbol{\delta})} J(a; \mathbf{x}+\boldsymbol{\delta}) & \text{if } a^* \in \mathcal{A}_{\text{feas}}(\mathbf{x}+\boldsymbol{\delta}) \\ +\infty & \text{otherwise (or } C_{\text{fallback}} - J_{\min}\text{)} \end{cases}$$
Given a materiality threshold $\varepsilon \ge 0$ (e.g., $\varepsilon = \max(\$500,\; 0.02 \cdot J(a^*; \mathbf{x}))$), define the **$\varepsilon$-regret robustness radius**:
$$r^*_\varepsilon(\mathbf{x}) := \inf \left\{ \|\boldsymbol{\delta}\| : \boldsymbol{\delta} \in \mathcal{D}(\mathbf{x}) \text{ and } \big(a^* \notin \mathcal{A}_{\text{feas}}(\mathbf{x}+\boldsymbol{\delta}) \;\lor\; \text{Regret}(a^*; \mathbf{x}+\boldsymbol{\delta}) > \varepsilon \big) \right\}$$
Properties:
1. $r^*_0(\mathbf{x}) = r^*(\mathbf{x})$ (up to tie-sets).
2. $r^*_\varepsilon(\mathbf{x})$ is monotonically non-decreasing in $\varepsilon$.
3. Pairwise affine bound shift: if $\Delta J(\mathbf{x}) < 0$ and $a^*$ stays feasible, $J(a^*; \mathbf{x}+\boldsymbol{\delta}) - J(a_k; \mathbf{x}+\boldsymbol{\delta}) > \varepsilon \iff \Delta \mathbf{w}^T \boldsymbol{\delta} > |\Delta J(\mathbf{x})| + \varepsilon$, cleanly shifting the Stage A/B numerator from $|\Delta J|$ to $|\Delta J| + \varepsilon$!

Combined with predictive distribution $\boldsymbol{\delta} \sim \hat{P}(\cdot \mid \mathbf{x})$, VeritasERP also computes **Expected Regret** $\mathbb{E}[\text{Regret}(a^*; \mathbf{x}+\boldsymbol{\delta})]$ and **Tail Regret** $\text{CVaR}_{0.95}(\text{Regret})$.

---

### Stage F: Selective Verification Policy
Let:
- $\tilde{r}_\varepsilon := r_{\varepsilon, \text{LB}}(\mathbf{x})$ (certified lower bound or exact $r^*_\varepsilon$ in Mahalanobis/standardized units; if only heuristic exists, degrade confidence explicitly),
- $c(\mathbf{x}) \in [0, 1]$: weighted completeness of decision-critical fields,
- $\text{CVaR}_{0.95}(\text{Regret})$: tail regret from simulation/uncertainty sampling,
- $\text{VOI}_i$: sensitivity reduction / radius expansion attainable by verifying missing or high-variance field $x_i$ (using directional weight $|[\boldsymbol{\delta}^*]_i|$ on the minimum-norm boundary perturbation!).

**Decision Verdict Mapping (Non-Arbitrary, Calibrated on Development Scenarios, Audited on Held-Out Scenarios):**
1. **`RECALCULATE`**: Solver terminated suboptimally / exceeded time budget, or ERP state snapshot is stale beyond TTL.
2. **`ABSTAIN`**: $\mathcal{A}_{\text{feas}}(\mathbf{x}) = \emptyset$, OR $c(\mathbf{x}) < c_{\min}$ with non-recoverable critical fields, OR $\text{CVaR}_{0.95}(\text{Regret}) > R_{\text{abort}}$.
3. **`REQUEST_INFORMATION`**: $r^*_\varepsilon(\mathbf{x}) < \tau_{\text{info}}$ AND an uncertain/imputed field $i$ accounts for $> \theta_{\text{dom}}$ of $\|\boldsymbol{\delta}^*\|$ (querying ERP/supplier for exact $x_i$ can resolve ambiguity before committing capital).
4. **`ESCALATE_HUMAN`**: Action involves consequential write / high financial exposure ($J(a^*) > B_{\text{auto}}$ or supplier switch/SLA breach) OR $r^*_\varepsilon(\mathbf{x}) < \tau_{\text{safe}}$ (decision reversible inside predictive noise band) OR certificate status is `HEURISTIC_ESTIMATE` only.
5. **`PROCEED_WITH_APPROVAL`** (or `PROCEED_LOW_RISK` in simulation): High completeness ($c \ge c_{\min}$), certified/exact $\tilde{r}_\varepsilon \ge \tau_{\text{safe}}$, bounded $\text{CVaR}_{0.95}(\text{Regret}) \le R_{\text{safe}}$, and policy/RBAC checks passed (still requiring explicit human authorization for `SAP_LIVE` writes).

---

## 4. Study Checklist for Collaborator (Math Foundations)

Before implementing Phases 3–4 together, these mathematical concepts directly power the codebase:
1. **Cauchy–Schwarz & Dual Norms ($\ell_1, \ell_2, \ell_\infty$, weighted $W \succ 0$):** Why $r^*_{S, p}$ flips between primal norm $p$ and dual norm $q$, and why Mahalanobis norm connects to $\chi^2_d$ confidence ellipsoids.
2. **Convex Quadratic Programming & KKT Conditions:** Why Stage C constrained robustness reduces to independent convex QPs per competing action/constraint.
3. **Mixed-Integer Linear Programming (Big-$M$ formulations):** How fixed switching fees, MOQs, and hinge penalties $\max(0, \cdot)$ linearize cleanly without nonlinear solvers.
4. **Rockafellar–Uryasev CVaR Linearization & Common Random Numbers (CRN):** Variance reduction in Monte Carlo comparison of mitigation policies.
5. **Split Conformal Prediction & Risk–Coverage Curves:** Turning prediction residuals into distribution-free intervals and evaluating abstention policies fairly.
