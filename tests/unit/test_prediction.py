"""Unit tests for statistical prediction baselines, conformal intervals, and calibration."""

import numpy as np
import pytest
from backend.prediction import (
    DemandForecaster,
    ProductionDisruptionRiskModel,
    StockoutRiskEstimator,
    SupplierDelayPredictor,
    compute_calibration_metrics,
    compute_regression_metrics,
    time_aware_split,
)


@pytest.mark.unit
def test_time_aware_split_preserves_chronological_order() -> None:
    x = np.arange(20, dtype=np.float64).reshape(-1, 1)
    y = np.arange(20, dtype=np.float64) * 2.0
    x_tr, x_te, y_tr, y_te = time_aware_split(x, y, test_fraction=0.25)

    assert len(x_tr) == 15
    assert len(x_te) == 5
    assert float(x_tr[-1, 0]) < float(x_te[0, 0])
    assert float(y_tr[-1]) < float(y_te[0])


@pytest.mark.unit
def test_supplier_delay_predictor_split_conformal_and_quantile_coverage() -> None:
    rng = np.random.default_rng(42)
    n = 120
    x = rng.uniform(0.0, 10.0, size=(n, 2))
    noise = rng.normal(0.0, 0.8, size=n)
    y = np.maximum(0.0, 2.0 + 0.7 * x[:, 0] + 0.3 * x[:, 1] + noise)

    x_tr, x_te, y_tr, y_te = time_aware_split(x, y, test_fraction=0.25)
    pred_conf = SupplierDelayPredictor(seed=42, use_quantile_model=False).fit(x_tr, y_tr)
    pred_q = SupplierDelayPredictor(seed=42, use_quantile_model=True).fit(x_tr, y_tr)

    preds, lowers, uppers = [], [], []
    for row in x_te:
        out = pred_conf.predict_interval(row)
        assert out.lower_95 <= out.point_estimate <= out.upper_95
        preds.append(out.point_estimate)
        lowers.append(out.lower_95)
        uppers.append(out.upper_95)

    eval_res = compute_regression_metrics(y_te, preds, lowers, uppers)
    assert eval_res.mae < 1.2
    assert eval_res.empirical_coverage_95 >= 0.85

    q_out = pred_q.predict_interval(x_te[0])
    assert q_out.model_name == "ols_quantile_regression"
    assert q_out.lower_95 <= q_out.upper_95


@pytest.mark.unit
def test_demand_forecaster_stockout_calibration_and_disruption_risk() -> None:
    rng = np.random.default_rng(7)
    demand_series = 100.0 + rng.normal(0.0, 4.0, size=30)
    forecaster = DemandForecaster(window=5, seed=7).fit(demand_series)
    fc = forecaster.forecast_next()
    assert 85.0 <= fc.point_estimate <= 115.0
    assert fc.lower_95 < fc.upper_95

    # Calibrated stockout classifier
    x = rng.normal(0.0, 1.0, size=(200, 2))
    logits = 1.8 * x[:, 0] - 0.9 * x[:, 1]
    probs_true = 1.0 / (1.0 + np.exp(-logits))
    y_bin = (rng.random(200) < probs_true).astype(np.int64)

    x_tr, x_te, y_tr, y_te = time_aware_split(x, y_bin.astype(np.float64), test_fraction=0.3)
    est = StockoutRiskEstimator().fit(x_tr, y_tr.astype(np.int64))
    pred_probs = [est.predict_probability(row).probability for row in x_te]
    cal = compute_calibration_metrics(y_te.astype(np.int64), pred_probs, num_bins=5)
    assert cal.brier_score < 0.25
    assert cal.expected_calibration_error < 0.2

    # Single-class degenerate fallback
    mono_est = StockoutRiskEstimator().fit(x_tr[:5], np.zeros(5, dtype=np.int64))
    mono_p = mono_est.predict_probability(x_te[0])
    assert 0.0 < mono_p.probability < 0.5

    # Disruption risk model: full inventory covers demand -> 0 risk
    risk_model = ProductionDisruptionRiskModel()
    delay_fit = SupplierDelayPredictor(seed=1).fit(x_tr[:4], np.array([6.0, 7.0, 8.0, 9.0]))
    delay_iv = delay_fit.predict_interval(x_te[0])
    zero_risk = risk_model.estimate(
        expected_arrival=delay_iv,
        schedule_buffer_days=4.0,
        available_inventory_units=100.0,
        required_units=80.0,
    )
    assert zero_risk.probability == 0.0

    high_risk = risk_model.estimate(
        expected_arrival=delay_iv,
        schedule_buffer_days=3.0,
        available_inventory_units=20.0,
        required_units=100.0,
    )
    assert high_risk.probability > 0.8
