# Preliminary Literature Review & Novelty Positioning

**Phase 0 Deliverable 2** | **Scope:** Foundations across optimization sensitivity, robust decision-making, counterfactual recourse, uncertainty quantification, process mining, supply chain resilience, and enterprise AI agents.

---

## 1. Executive Novelty Assessment (Mandatory Positioning Check)

> **Question:** *Is the proposed decision robustness radius $r^*(\mathbf{x}) = \inf \{ \|\boldsymbol{\delta}\| : a^*(\mathbf{x} + \boldsymbol{\delta}) \ne a^*(\mathbf{x}) \}$ mathematically novel?*
>
> **Honest Answer: No—the core mathematical object is well-established under several names across Operations Research, Control Theory, Explainable AI, and Adversarial ML.**

Specifically, $r^*(\mathbf{x})$ is mathematically isomorphic or directly dual to four established bodies of literature:
1. **Stability Radius & Tolerance Analysis in Optimization** (*Sotskov, Leontev & Gordeev, 1995; Chakravarti & Wagelmans, 1999; Wendell, 1985*): Measures the largest/smallest parameter perturbation around nominal coefficients preserving optimality of a given discrete or linear solution.
2. **Multiparametric Critical Regions** (*Bemporad et al., 2002*): Decomposes parameter space $\mathcal{X}$ into polyhedral critical regions $\text{CR}(a^*)$ on which optimal policy $a^*$ (or active set) is invariant; $r^*(\mathbf{x})$ is the weighted distance from $\mathbf{x}$ to $\partial \text{CR}(a^*(\mathbf{x}))$.
3. **Counterfactual Explanations for Optimization** (*Korikov, Shleyfman & Beck, 2021*, extending *Wachter et al., 2017*): Computes $\min_{\boldsymbol{\delta}} \|\boldsymbol{\delta}\|$ such that an $\arg\min$ solver changes its optimal decision from $a^*(\mathbf{x})$ to an alternative $a' \ne a^*(\mathbf{x})$.
4. **Info-Gap Robustness Horizon** (*Ben-Haim, 2006*): Evaluates the largest horizon of uncertainty under which a candidate decision remains acceptable/satisficing.
5. **Minimum Adversarial Perturbation Radius** (*Moosavi-Dezfooli et al., 2016*): Uses the exact Stage A distance-to-hyperplane formula $|J_1(\mathbf{x}) - J_2(\mathbf{x})| / \|\mathbf{w}_1 - \mathbf{w}_2\|_2$ when comparing two affine decision score functions.

### How VeritasERP Positions Its Contribution Honestly
VeritasERP does **not** claim to invent the stability radius or counterfactual optimization distance. Instead, its defensible engineering and research contribution is:
1. **Unified Synthesis & Regret-Aware Extension for ERP Disruption Mitigation:** Connecting unit-scaled/covariance-aware decision stability radii ($r^*$), feasibility-flip boundaries, $\varepsilon$-regret robustness ($r_\varepsilon^*$), and predictive uncertainty sets into a single operational verification gate (`PROCEED` / `REQUEST_INFO` / `ESCALATE` / `ABSTAIN`)—extending selective prediction (*Chow, 1970; Geifman & El-Yaniv, 2017*) from classifiers to constrained optimization pipelines.
2. **Exact-vs.-Heuristic Verification Discipline:** Explicitly contrasting certified lower bounds, exact MILP/QP stability radii, feasible adversarial upper bounds, and heuristic sensitivity estimates across deterministic, ML-predicted, and discrete-event simulated supply chain objectives.
3. **Reproducible Enterprise-Agent Benchmark:** A controlled synthetic ERP digital twin paired with authentic SAP S/4HANA schema contracts and BPI 2019 empirical process parameters to evaluate B0–B5 agent architectures under measurement error, missing data, distribution shift, and indirect prompt injection.

---

## 2. Thematic Literature Survey

### 2.1 Optimization Sensitivity Analysis, Stability Radii & Multiparametric Programming

#### Wendell (1985) — *The Tolerance Approach to Sensitivity Analysis in Linear Programming* (*Management Science*, 31(5), 564–578)
- **Problem formulation:** Compute maximum simultaneous independent percentage perturbations in LP objective or RHS coefficients preserving the current optimal basis.
- **Assumptions:** Linear program with non-degenerate optimal basis (or explicit dual degeneracy handling), independent box-scaled tolerances.
- **Methodology:** Derives closed-form simultaneous tolerance bounds from reduced costs and shadow-price/basis-inverse ratios.
- **Main results:** Moves beyond one-at-a-time sensitivity intervals to joint tolerance regions at negligible computational cost.
- **Limitations:** Basis-preservation is sufficient but not always necessary for decision preservation (when multiple bases map to the same economic action) and assumes pure LP without integer switches.
- **Relationship to VeritasERP:** Direct precursor to Stage A–C scaled box/$\ell_\infty$ robustness analysis when costs and constraints are linear.

#### Sotskov, Leontev & Gordeev (1995) — *Some Concepts of Stability Analysis in Combinatorial Optimization* (*Discrete Applied Mathematics*, 58(2), 169–190) & Chakravarti & Wagelmans (1999) — *Calculation of Stability Radii for Combinatorial Optimization Problems* (*Operations Research Letters*, 23)
- **Problem formulation:** Given an optimal solution $a^*$ of a discrete/combinatorial minimization problem with nominal cost vector $\mathbf{c}$, find the stability radius $\rho(a^*, \mathbf{c}) = \inf \{\|\boldsymbol{\delta}\| : a^* \notin \arg\min_{a \in \mathcal{A}} (\mathbf{c}+\boldsymbol{\delta})^T \mathbf{a}\}$.
- **Assumptions:** Fixed feasible set $\mathcal{A}$, linear additive objective in perturbed cost vector $\mathbf{c}$.
- **Methodology:** Polyhedral geometry and combinatorial duality analyzing min-sum and min-max problems under $\ell_1$, $\ell_2$, and $\ell_\infty$ norms.
- **Main results:** Shows exact stability radius computation can be NP-hard even when the nominal combinatorial problem is polynomially solvable, though polynomial bounds/algorithms exist for restricted perturbations or small candidate sets.
- **Limitations:** Assumes fixed constraint feasibility (only objective coefficients vary), whereas procurement disruptions also perturb constraint RHS terms (capacities, lead-time deadlines).
- **Relationship to VeritasERP:** Establishes formal complexity bounds and motivates why Stage B enumerates a structured candidate action set while Stage C explicitly separates optimality flips from feasibility flips.

#### Bemporad, Morari, Dua & Pistikopoulos (2002) — *The Explicit Linear Quadratic Regulator for Constrained Systems* (*Automatica*, 38(1), 3–20)
- **Problem formulation:** Solve parametric constrained optimization $\min_u J(u, \mathbf{x})$ as an explicit function of parameter vector $\mathbf{x} \in \mathcal{X}$.
- **Assumptions:** Quadratic/linear objective with linear inequality constraints affine in $(\mathbf{u}, \mathbf{x})$.
- **Methodology:** Multiparametric programming (mp-QP / mp-LP) partitioning $\mathcal{X}$ into convex polyhedral critical regions via active-set KKT conditions.
- **Main results:** Precomputes exact piecewise-affine optimal policy partitions $\text{CR}_k$ over parameter space.
- **Limitations:** Number of critical regions can grow exponentially in state dimension $d$ and constraint count.
- **Relationship to VeritasERP:** Rather than enumerating all critical regions globally, VeritasERP computes the **local distance from the current observed state $\mathbf{x}$ to the boundary of $\text{CR}(a^*(\mathbf{x}))$**, avoiding exponential global partitioning while preserving exactness for small action sets.

---

### 2.2 Decision-Focused Learning & Predict-Then-Optimize

#### Elmachtoub & Grigas (2022) — *Smart "Predict, Then Optimize"* (*Management Science*, 68(1), 9–26; arXiv:1710.08005)
- **Problem formulation:** Train predictor $\hat{\mathbf{c}} = f_\theta(\mathbf{z})$ for unknown linear objective coefficients fed into $w^*(\hat{\mathbf{c}}) = \arg\min_{w \in S} \hat{\mathbf{c}}^T w$, minimizing expected **SPO regret** $\mathbb{E}[\mathbf{c}^T w^*(\hat{\mathbf{c}}) - \mathbf{c}^T w^*(\mathbf{c})]$.
- **Assumptions:** Known fixed feasible polytope $S$; uncertainty restricted to linear objective vector $\mathbf{c}$.
- **Methodology:** Proposes the convex surrogate **SPO+ loss** enabling subgradient optimization without differentiating through non-smooth $\arg\min$.
- **Main results:** Establishes Fisher consistency of SPO+ under mild symmetry/continuity assumptions and shows substantial regret reductions over MSE-trained two-stage models when model misspecification exists.
- **Limitations:** Does not natively handle constraint uncertainty (e.g., unknown supplier capacities or stochastic lead times entering feasibility constraints).
- **Relationship to VeritasERP:** Directly motivates Stage E (**regret-aware robustness**): statistical error in $\hat{\mathbf{x}}$ matters only to the extent that it induces decision regret $J(a^*(\hat{\mathbf{x}}); \mathbf{x}) - J(a^*(\mathbf{x}); \mathbf{x})$.

#### Donti, Amos & Kolter (2017) — *Task-Based End-to-End Model Learning in Stochastic Optimization* (*NeurIPS 2017*) & Amos & Kolter (2017) — *OptNet* (*ICML 2017*)
- **Problem formulation:** Learn probabilistic/ML predictors end-to-end against downstream stochastic optimization cost.
- **Assumptions:** Differentiable or QP-representable optimization layer with interior/KKT regularity.
- **Methodology:** Implicit differentiation through KKT conditions of quadratic programs.
- **Main results:** Demonstrates outperformance over MLE/MSE training under capacity constraints and asymmetric inventory penalties.
- **Limitations:** Requires solving optimization problems inside every training backward pass; restricted to continuous convex layers without discrete integer switches unless relaxed.
- **Relationship to VeritasERP:** Provides a principled Phase 3/4 experimental upgrade path once baseline predict-then-optimize predictors (Section 9) are benchmarked.

#### Mandi et al. (2024) — *Decision-Focused Learning: Foundations, State of the Art, Benchmark and Future Opportunities* (*JAIR*, 81, 1623–1701; arXiv:2307.13565)
- **Problem formulation:** Comprehensive taxonomy and empirical benchmark comparing 11 DFL algorithms across 7 combinatorial/LP problem families.
- **Assumptions:** Contextual optimization setting with observable features $\mathbf{z}$ and historical ground-truth parameters $\mathbf{c}$.
- **Methodology:** Surveys analytical KKT differentiation, smoothing/perturbation gradients, surrogate losses (SPO+, NCE), and contrastive methods.
- **Main results:** Clarifies when DFL helps most (misspecified predictors, asymmetric downstream costs) vs. when accurate two-stage probabilistic predictors suffice.
- **Limitations:** Focuses on training predictors rather than runtime verification/abstention when single-instance state $\mathbf{x}$ lies near a decision boundary.
- **Relationship to VeritasERP:** Guides VeritasERP's experimental design (avoiding claims that complex DFL/GNN models always beat simple predictors) and complements DFL with runtime robustness certification.

---

### 2.3 Robust Optimization, Stochastic Programming & Info-Gap Theory

#### Bertsimas & Sim (2004) — *The Price of Robustness* (*Operations Research*, 52(1), 35–53; DOI: `10.1287/opre.1030.0065`)
- **Problem formulation:** Solve $\min_{\mathbf{y}} \mathbf{c}^T \mathbf{y}$ subject to robust satisfaction of uncertain linear constraints $\sum_j \tilde{a}_{ij} y_j \le b_i$ under budgeted uncertainty $\Gamma_i$ limiting how many coefficients deviate simultaneously.
- **Assumptions:** Independent bounded symmetric coefficient intervals $[\bar{a}_{ij} - \hat{a}_{ij}, \bar{a}_{ij} + \hat{a}_{ij}]$.
- **Methodology:** Dualizes the inner adversarial maximization over $\Gamma_i$-budgeted perturbations into a deterministic MILP/LP reformulation of the same complexity class.
- **Main results:** Quantifies the trade-off ("price of robustness") between worst-case constraint violation probability and nominal cost optimality.
- **Limitations:** Requires pre-specifying uncertainty budget $\Gamma$ and interval half-widths upfront; focuses on forward worst-case optimization rather than auditing an already-proposed action's reversal boundary.
- **Relationship to VeritasERP:** Primary forward robust MILP formulation for Section 13, complementary to inverse radius $r^*(\mathbf{x})$ diagnostics in Section 14.

#### Mohajerin Esfahani & Kuhn (2018) — *Data-Driven Distributionally Robust Optimization Using the Wasserstein Metric* (*Mathematical Programming*, 171, 115–166; arXiv:1505.05116)
- **Problem formulation:** Minimize worst-case expected cost $\sup_{\mathbb{Q} \in \mathbb{B}_\epsilon(\hat{\mathbb{P}}_N)} \mathbb{E}_{\mathbb{Q}}[h(\mathbf{y}, \boldsymbol{\xi})]$ over all distributions within Wasserstein radius $\epsilon$ of empirical sample $\hat{\mathbb{P}}_N$.
- **Assumptions:** Light-tailed true distribution; convex/piecewise-concave loss structure for tractable finite-dimensional duals.
- **Methodology:** Kantorovich duality yielding exact convex reformulations and finite-sample out-of-sample performance guarantees.
- **Main results:** Connects empirical sample size $N$ and Wasserstein radius $\epsilon(N)$ to formal probabilistic guarantees under distribution shift.
- **Limitations:** Conservative under small $N$ or high-dimensional parameter spaces without structural scaling.
- **Relationship to VeritasERP:** Theoretical anchor for future Phase 4/7 distribution-shift stress tests and covariance-aware ambiguity sets.

#### Birge & Louveaux (2011) — *Introduction to Stochastic Programming* (2nd ed., Springer) & Rockafellar & Uryasev (2000) — *Optimization of Conditional Value-at-Risk* (*Journal of Risk*, 2(3), 21–41)
- **Problem formulation:** Two-stage recourse optimization $\min_{\mathbf{y}} \mathbf{c}^T \mathbf{y} + \mathbb{E}[Q(\mathbf{y}, \boldsymbol{\xi})]$ and tail-risk minimization via $\text{CVaR}_\beta$ (Expected Shortfall).
- **Assumptions:** Known or scenario-approximated probability distribution $\mathbb{P}(\boldsymbol{\xi})$ with finite recourse scenarios.
- **Methodology:** Sample Average Approximation (SAA) and Rockafellar–Uryasev LP auxiliary variable linearization of $\text{CVaR}_\beta$.
- **Main results:** Makes tail-risk minimization linear/convex and coherent (subadditive), avoiding non-convex VaR pitfalls.
- **Limitations:** Sensitive to scenario quality and tail-event undersampling.
- **Relationship to VeritasERP:** Directly used in the Simulation & Optimization engines (Sections 12–13) and Stage E CVaR-regret metrics.

#### Ben-Haim (2006) — *Info-Gap Decision Theory: Decisions Under Severe Uncertainty* (2nd ed., Academic Press)
- **Problem formulation:** Maximize robustness $\hat{\alpha}(\mathbf{y}, r_c) = \max \{\alpha : \max_{\mathbf{u} \in \mathcal{U}(\alpha, \tilde{\mathbf{u}})} R(\mathbf{y}, \mathbf{u}) \le r_c\}$, the largest horizon of nested non-probabilistic uncertainty preserving critical cost/performance $r_c$.
- **Assumptions:** Nested family of unbounded uncertainty sets $\mathcal{U}(\alpha, \tilde{\mathbf{u}})$ around nominal estimate $\tilde{\mathbf{u}}$, without assuming known probability distributions.
- **Methodology:** Evaluates robustness curves $\hat{\alpha}(\mathbf{y}, r_c)$ across candidate policies; detects "preference reversals" where a nominally optimal policy is less robust than a slightly costlier conservative alternative.
- **Main results:** Provides a rigorous non-probabilistic robustness metric for severe Knightian uncertainty.
- **Limitations:** Local around nominal $\tilde{\mathbf{u}}$ and can ignore tail probability magnitudes when probabilistic models are actually available.
- **Relationship to VeritasERP:** Directly mirrors VeritasERP's Stage E ($\varepsilon$-regret robustness radius $r_\varepsilon^*(\mathbf{x})$ vs. cost preference reversals) and highlights the benefit of combining non-probabilistic radius analysis with calibrated probabilistic coverage.

---

### 2.4 Counterfactual Explanations, Algorithmic Recourse & Adversarial Robustness

#### Wachter, Mittelstadt & Russell (2017) — *Counterfactual Explanations Without Opening the Black Box* (*Harvard J. Law & Tech.*, 31(2); arXiv:1711.00399) & Karimi, Schölkopf & Valera (2021) — *Algorithmic Recourse: from Counterfactual Explanations to Interventions* (*ACM FAccT*, arXiv:2002.06278)
- **Problem formulation:** Find closest feature vector $\mathbf{x}' = \mathbf{x} + \boldsymbol{\delta}$ changing a classifier's output $f(\mathbf{x}') \ne f(\mathbf{x})$ (Wachter), or minimal structural causal intervention changing the outcome under causal graph $\mathcal{G}$ (Karimi et al.).
- **Assumptions:** Distance metric $d(\mathbf{x}, \mathbf{x}')$ captures meaningful change; Karimi et al. require structural causal model assumptions for real-world interventions.
- **Methodology:** Constrained optimization of weighted $\ell_1$/MAD/Euclidean distance plus decision-flip constraint.
- **Main results:** Demonstrates that feature-wise independent counterfactuals can violate causal dependencies or physical constraints.
- **Limitations:** Focused on ML classifiers rather than downstream optimization solvers.
- **Relationship to VeritasERP:** Motivates (a) Section 15 counterfactual explanations ("If supplier delay drops below $d^*$ days, waiting becomes preferable") and (b) enforcing admissible perturbation domains $\mathcal{D}(\mathbf{x})$ and coupled enterprise constraints rather than unconstrained feature tweaks.

#### Korikov, Shleyfman & Beck (2021) — *Counterfactual Explanations for Optimization-Based Decisions in the Context of the GDPR* (*IJCAI 2021*, pp. 4097–4103; DOI: `10.24963/ijcai.2021/564`)
- **Problem formulation:** Given nominal parameters $\mathbf{x}$ and solver output $a^*(\mathbf{x}) \in \arg\min_{a \in \mathcal{A}(\mathbf{x})} J(a; \mathbf{x})$, find minimum-cost parameter perturbation $\boldsymbol{\delta}$ such that a specified counterfactual decision $a'$ becomes optimal ($a' \in \arg\min J(\cdot; \mathbf{x}+\boldsymbol{\delta})$).
- **Assumptions:** Known optimization model (LP/MILP/constraint program) and deterministic objective/constraint dependence on $\mathbf{x}$.
- **Methodology:** Formulates counterfactual explanation as **inverse optimization** (specifically inverse linear/combinatorial optimization), enforcing optimality conditions for the counterfactual decision.
- **Main results:** Bridges XAI counterfactuals and inverse optimization, proving tractability for LP/certain discrete problems and exact formulations for MILP counterfactuals.
- **Limitations:** Focuses on post-hoc user explanation rather than decision reliability gating, simulation objectives, or financial regret materiality.
- **Relationship to VeritasERP:** **Closest direct methodological precedent to Stages A–C.** VeritasERP explicitly acknowledges Korikov et al. (2021) and adapts inverse-optimization counterfactual distance as a *safety and robustness certificate* combined with regret bounds, predictive uncertainty, and enterprise governance.

#### Moosavi-Dezfooli, Fawzi & Frossard (2016) — *DeepFool* (*CVPR 2016*) & Cohen, Rosenfeld & Kolter (2019) — *Certified Adversarial Robustness via Randomized Smoothing* (*ICML 2019*, arXiv:1902.02918)
- **Problem formulation:** Compute exact minimum $\ell_2$ perturbation flipping a linear/neural classifier (DeepFool) or certify a lower bound $R$ around $\mathbf{x}$ for any classifier smoothed under isotropic Gaussian noise $\mathcal{N}(0, \sigma^2 I)$ (Cohen et al.).
- **Assumptions:** Linearized local decision boundaries (DeepFool: heuristic for non-linear models) vs. Monte Carlo Clopper–Pearson lower confidence bounds on base-classifier accuracy under Gaussian smoothing (Cohen et al.: probabilistic certificate).
- **Main results:** Derives exact closed-form affine margin $|f_k(\mathbf{x}) - f_{k_0}(\mathbf{x})| / \|\mathbf{w}_k - \mathbf{w}_{k_0}\|_2$ (identical to VeritasERP Stage A!) and rigorous statistical certified radii for black-box models.
- **Limitations:** DeepFool gives only a heuristic upper bound for nonlinear boundaries; randomized smoothing converts a deterministic model into a randomized Gaussian-smoothed model.
- **Relationship to VeritasERP:** Provides the mathematical caution motivating Stage D: never conflate heuristic linearized bounds (like DeepFool steps) with mathematical lower-bound certificates!

---

### 2.5 Uncertainty Quantification & Selective Prediction

#### Guo, Pleiss, Sun & Weinberger (2017) — *On Calibration of Modern Neural Networks* (*ICML 2017*, arXiv:1706.04599) & Angelopoulos & Bates (2023) — *Conformal Prediction: A Gentle Introduction* (*Foundations and Trends in ML*, arXiv:2107.07511)
- **Problem formulation:** Ensure predicted probabilities reflect true empirical frequencies (calibration, ECE) and construct finite-sample distribution-free prediction intervals/sets $\mathcal{C}(\mathbf{z})$ satisfying $\mathbb{P}(Y \in \mathcal{C}(X)) \ge 1 - \alpha$.
- **Assumptions:** Exchangeability (for standard split conformal prediction) or weighted/time-series conformal variants under covariate/temporal shift.
- **Methodology:** Temperature scaling / isotonic calibration; split conformal quantile calibration over held-out residuals $|y_i - \hat{y}_i|$.
- **Main results:** Distribution-free coverage guarantees independent of base predictor complexity, plus clear calibration diagnostics.
- **Limitations:** Exchangeability breaks under severe supply-chain regime shifts unless adaptive conformal inference is used.
- **Relationship to VeritasERP:** Powers Section 9 predictive intervals (supplier lead times, demand spikes) which in turn define the calibrated uncertainty scale normalizing $r^*(\mathbf{x})$ in Stage F.

#### Chow (1970) — *On Optimum Recognition Error and Reject Tradeoff* (*IEEE Trans. Information Theory*) & Geifman & El-Yaniv (2017) — *Selective Classification for Deep Neural Networks* (*NeurIPS 2017*, arXiv:1705.08500)
- **Problem formulation:** Equip a decision system $(f, g)$ with a selection/abstention rule $g(\mathbf{x}) \in \{0, 1\}$ optimizing the **risk–coverage trade-off** (error rate among accepted instances vs. fraction of instances answered without abstention/escalation).
- **Assumptions:** Explicit cost of wrong decision vs. cost of abstention/human escalation (Chow's Bayes-optimal rule rejects when posterior error exceeds threshold).
- **Methodology:** Risk-coverage curves, selective risk bounds, and threshold calibration on validation data.
- **Main results:** Formalizes abstention as a first-class mathematical operation rather than an ad-hoc failure.
- **Limitations:** Classic selective prediction focuses on classification accuracy rather than constrained optimization regret.
- **Relationship to VeritasERP:** Directly underpins Stage F's selective policy (`PROCEED` vs. `REQUEST_INFO` / `ESCALATE` / `ABSTAIN`) and Section 18's **Risk–Coverage Trade-off** and **Abstention Rate** benchmark metrics!

---

### 2.6 Process Mining, Supply Chain Resilience & Enterprise AI Agents

#### van der Aalst (2016) — *Process Mining: Data Science in Action* (2nd ed., Springer), Berti, van Zelst & van der Aalst (2019/2023) — *PM4Py* (arXiv:1905.06169; DOI: `10.1016/j.simpa.2023.100556`), & BPI Challenge 2019 (*van Dongen, 4TU.ResearchData*, CC BY 4.0)
- **Problem formulation:** Discover process models (DFGs, Petri nets via Inductive Miner), measure throughput bottlenecks, and quantify conformance deviations from enterprise ERP event logs.
- **Assumptions:** Event logs capture `(case_id, activity, timestamp)` accurately; BPI Challenge 2019 captures Purchase-to-Pay (P2P) document/item events across 4 matching flows (3-way after/before GR, 2-way, consignment).
- **Methodology:** Process discovery, token-based replay / alignments, sojourn-time distributions.
- **Main results:** Empirical identification of ERP rework loops, invoice blocks, and lead-time tail delays from real multinational manufacturing data.
- **Limitations:** Real ERP event logs omit warehouse stock levels, BOM structures, supplier capacities, and unit penalty contracts—hence cannot reconstruct full ERP optimization state alone. Also, PM4Py's open-source license is **AGPL-3.0**.
- **Relationship to VeritasERP:** Used offline (ADR-0003) to extract empirical procurement bottleneck distributions and conformance anomalies from BPI 2019 to parameterize realistic digital-twin disruption scenarios without misrepresenting event logs as complete ERP snapshots.

#### Snyder et al. (2016) — *OR/MS Models for Supply Chain Disruptions: A Review* (*IIE Transactions*, 48(2), 89–109; DOI: `10.1080/0740817X.2015.1077950`) & Ivanov, Dolgui & Sokolov (2019) — *The Impact of Digital Technology and Industry 4.0 on the Ripple Effect and Supply Chain Risk Analytics* (*Int. J. Production Research*)
- **Problem formulation:** Model low-probability, high-impact supply disruptions (distinct from everyday demand noise) propagating downstream across multi-echelon networks ("ripple effect").
- **Assumptions:** Network topology links upstream suppliers to production facilities, warehouses, and customer demand.
- **Methodology:** Combines OR/MS sourcing/inventory/routing formulations (Snyder et al.) with real-time digital supply chain twins and discrete-event simulation (Ivanov et al.).
- **Main results:** Demonstrates why static expected-value planning underestimates cascading multi-tier shortages and why digital twin simulation + reactive mitigation (dual sourcing, expediting, inventory reallocation) improve resilience.
- **Limitations:** Classical OR/MS papers assume clean, error-free parameter inputs and omit LLM orchestration, untrusted-input security, and formal human-escalation gates.
- **Relationship to VeritasERP:** Forms the domain backbone of VeritasERP's Knowledge Graph ripple propagation (Section 7), Digital Twin (Section 8), and Discrete-Event Simulator (Section 12).

#### Yao et al. (2023) — *ReAct* (ICLR 2023, arXiv:2210.03629), Drouin et al. (2024) — *WorkArena* (ICML 2024, arXiv:2403.07718), Yao et al. (2024/2025) — *$\tau$-bench* (ICLR 2025, arXiv:2406.12045), & Greshake et al. (2023) — *Indirect Prompt Injection* (ACM AISec '23, arXiv:2302.12173)
- **Problem formulation:** Evaluate reliability, policy adherence ($\text{pass}^k$ consistency), multi-step tool execution, and adversarial vulnerability of LLM agents operating in enterprise software and tool-API environments.
- **Assumptions:** Agents interact with stateful APIs and external text observations containing potential policy violations or injected instructions.
- **Methodology:** Structured tool/user-simulator benchmarking ($\tau$-bench, WorkArena) and adversarial indirect injection evaluation (Greshake et al.).
- **Main results:** Even frontier LLMs suffer substantial consistency drop-offs across repeated trials ($\text{pass}^k$ in $\tau$-bench), struggle with strict policy compliance, and can be hijacked via untrusted retrieved text (Indirect Prompt Injection).
- **Limitations:** Existing agent benchmarks rarely integrate deterministic mathematical optimization and formal decision robustness verification as first-class safeguards.
- **Relationship to VeritasERP:** Directly motivates (a) replacing unconstrained ReAct loops with typed schema-bounded workflow orchestration, (b) treating SAP/supplier messages as untrusted inputs isolated from execution authority, and (c) benchmarking B1–B5 on repeated-seed reliability, unauthorized action rate, and adversarial perturbation tests.
