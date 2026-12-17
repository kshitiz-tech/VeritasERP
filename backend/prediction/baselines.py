"""Baseline statistical predictors with conformal intervals and time-aware evaluation."""

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from sklearn.linear_model import LinearRegression, LogisticRegression, QuantileRegressor

from backend.prediction.schemas import (
    CalibrationMetrics,
    IntervalPrediction,
    ProbabilityPrediction,
    RegressionEvaluation,
)


def time_aware_split(
    features: NDArray[np.float64],
    targets: NDArray[np.float64],
    *,
    test_fraction: float = 0.2,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """Split chronological arrays strictly without shuffling to prevent temporal leakage."""
    if len(features) != len(targets):
        raise ValueError("features and targets must have identical length")
    if len(features) < 4:
        raise ValueError("Need at least 4 samples for time-aware split")
    if not 0.0 < test_fraction < 1.0:
        raise ValueError("test_fraction must lie strictly in (0, 1)")

    split_idx = max(1, min(len(features) - 1, round(len(features) * (1.0 - test_fraction))))
    return (
        features[:split_idx],
        features[split_idx:],
        targets[:split_idx],
        targets[split_idx:],
    )


def compute_regression_metrics(
    y_true: Sequence[float] | NDArray[np.float64],
    y_pred: Sequence[float] | NDArray[np.float64],
    lower_95: Sequence[float] | NDArray[np.float64],
    upper_95: Sequence[float] | NDArray[np.float64],
) -> RegressionEvaluation:
    """Compute MAE, RMSE, and empirical 95% interval coverage."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_pred, dtype=np.float64)
    lo = np.asarray(lower_95, dtype=np.float64)
    hi = np.asarray(upper_95, dtype=np.float64)
    if not (len(yt) == len(yp) == len(lo) == len(hi)) or len(yt) == 0:
        raise ValueError("All evaluation arrays must be non-empty and equal length")

    errors = yt - yp
    mae = float(np.mean(np.abs(errors)))
    rmse = float(np.sqrt(np.mean(errors**2)))
    covered = (yt >= lo) & (yt <= hi)
    return RegressionEvaluation(
        mae=round(mae, 6),
        rmse=round(rmse, 6),
        empirical_coverage_95=round(float(np.mean(covered)), 6),
        mean_interval_width=round(float(np.mean(hi - lo)), 6),
        n_test=len(yt),
    )


def compute_calibration_metrics(
    y_true_binary: Sequence[int] | NDArray[np.int64],
    probs: Sequence[float] | NDArray[np.float64],
    *,
    num_bins: int = 10,
) -> CalibrationMetrics:
    """Compute Brier score and Expected Calibration Error (ECE)."""
    yt = np.asarray(y_true_binary, dtype=np.float64)
    pr = np.clip(np.asarray(probs, dtype=np.float64), 0.0, 1.0)
    if len(yt) != len(pr) or len(yt) == 0:
        raise ValueError("y_true_binary and probs must be non-empty and equal length")

    brier = float(np.mean((pr - yt) ** 2))
    bin_edges = np.linspace(0.0, 1.0, num_bins + 1)
    ece = 0.0
    n = float(len(yt))
    for i in range(num_bins):
        low, high = bin_edges[i], bin_edges[i + 1]
        mask = (pr >= low) & (pr <= high) if i == num_bins - 1 else (pr >= low) & (pr < high)
        if np.any(mask):
            acc = float(np.mean(yt[mask]))
            conf = float(np.mean(pr[mask]))
            ece += (float(np.sum(mask)) / n) * abs(acc - conf)

    return CalibrationMetrics(
        brier_score=round(brier, 6),
        expected_calibration_error=round(ece, 6),
        n_test=len(yt),
    )


def _split_conformal_halfwidth(abs_residuals: NDArray[np.float64], alpha: float = 0.05) -> float:
    """Finite-sample split conformal quantile ceil((n+1)*(1-alpha))/n."""
    n = len(abs_residuals)
    if n == 0:
        return 0.0
    level = min(1.0, math.ceil((n + 1) * (1.0 - alpha)) / n)
    return float(np.quantile(abs_residuals, level, method="higher"))


class SupplierDelayPredictor:
    """Predicts supplier delivery delay distribution using OLS + conformal/quantile baselines."""

    def __init__(self, *, seed: int = 42, use_quantile_model: bool = False) -> None:
        self._seed = seed
        self._use_quantile = use_quantile_model
        self._reg: LinearRegression | None = None
        self._q_low: QuantileRegressor | None = None
        self._q_high: QuantileRegressor | None = None
        self._conformal_halfwidth: float = 0.0
        self._residual_std: float = 1.0
        self._sample_size: int = 0
        self._fallback_mean: float = 0.0

    def fit(
        self,
        features: NDArray[np.float64],
        delays_days: NDArray[np.float64],
        *,
        cal_fraction: float = 0.25,
    ) -> "SupplierDelayPredictor":
        """Fit linear baseline on early rows and calibrate intervals on chronological tail."""
        x = np.asarray(features, dtype=np.float64)
        y = np.asarray(delays_days, dtype=np.float64)
        if len(x) != len(y) or len(y) == 0:
            raise ValueError("features and delays_days must be non-empty and match in length")

        self._sample_size = len(y)
        self._fallback_mean = float(np.mean(y))
        if len(y) < 6:
            self._residual_std = float(np.std(y, ddof=1)) if len(y) > 1 else 1.0
            self._conformal_halfwidth = 1.96 * self._residual_std
            return self

        x_tr, x_cal, y_tr, y_cal = time_aware_split(x, y, test_fraction=cal_fraction)
        reg = LinearRegression()
        reg.fit(x_tr, y_tr)
        self._reg = reg

        cal_preds = reg.predict(x_cal)
        residuals = np.abs(y_cal - cal_preds)
        self._conformal_halfwidth = _split_conformal_halfwidth(residuals, alpha=0.05)
        self._residual_std = float(max(1e-6, np.std(y_cal - cal_preds, ddof=1)))

        if self._use_quantile and len(y) >= 12:
            q_lo = QuantileRegressor(quantile=0.05, alpha=0.01)
            q_hi = QuantileRegressor(quantile=0.95, alpha=0.01)
            q_lo.fit(x, y)
            q_hi.fit(x, y)
            self._q_low = q_lo
            self._q_high = q_hi
        return self

    def predict_interval(
        self, feature_row: Sequence[float] | NDArray[np.float64]
    ) -> IntervalPrediction:
        """Return point prediction, std error, and 95% interval (clamped at >= 0 days)."""
        if self._sample_size == 0:
            raise RuntimeError("SupplierDelayPredictor must be fit before calling predict_interval")
        x_row = np.asarray(feature_row, dtype=np.float64).reshape(1, -1)
        if self._reg is None:
            point = max(0.0, self._fallback_mean)
        else:
            point = max(0.0, float(self._reg.predict(x_row)[0]))

        if self._q_low is not None and self._q_high is not None:
            lo = max(0.0, float(self._q_low.predict(x_row)[0]))
            hi = max(lo, float(self._q_high.predict(x_row)[0]))
            model_name = "ols_quantile_regression"
        else:
            lo = max(0.0, point - self._conformal_halfwidth)
            hi = max(lo, point + self._conformal_halfwidth)
            model_name = "ols_split_conformal"

        return IntervalPrediction(
            point_estimate=round(point, 4),
            std_error=round(self._residual_std, 4),
            lower_95=round(lo, 4),
            upper_95=round(hi, 4),
            quantiles={
                "q05": round(lo, 4),
                "q50": round(point, 4),
                "q95": round(hi, 4),
            },
            model_name=model_name,
            sample_size=self._sample_size,
            seed=self._seed,
        )


class DemandForecaster:
    """Moving-average and linear-trend demand forecaster with empirical intervals."""

    def __init__(self, *, window: int = 5, seed: int = 42) -> None:
        if window < 2:
            raise ValueError("window must be >= 2")
        self._window = window
        self._seed = seed
        self._history: NDArray[np.float64] = np.array([], dtype=np.float64)
        self._halfwidth: float = 0.0
        self._std: float = 0.0

    def fit(self, series: Sequence[float] | NDArray[np.float64]) -> "DemandForecaster":
        arr = np.asarray(series, dtype=np.float64)
        if len(arr) < self._window + 1:
            raise ValueError(f"Need at least {self._window + 1} demand points")
        self._history = arr
        preds = [float(np.mean(arr[i - self._window : i])) for i in range(self._window, len(arr))]
        res_signed = arr[self._window :] - np.asarray(preds, dtype=np.float64)
        res = np.abs(res_signed)
        self._halfwidth = _split_conformal_halfwidth(res, alpha=0.05)
        self._std = float(np.std(res_signed, ddof=1)) if len(res) > 1 else float(np.std(arr))
        return self

    def forecast_next(self) -> IntervalPrediction:
        if len(self._history) == 0:
            raise RuntimeError("DemandForecaster must be fit before calling forecast_next")
        point = max(0.0, float(np.mean(self._history[-self._window :])))
        lo = max(0.0, point - self._halfwidth)
        hi = max(lo, point + self._halfwidth)
        return IntervalPrediction(
            point_estimate=round(point, 4),
            std_error=round(max(0.0, self._std), 4),
            lower_95=round(lo, 4),
            upper_95=round(hi, 4),
            quantiles={"q05": round(lo, 4), "q50": round(point, 4), "q95": round(hi, 4)},
            model_name=f"moving_average_{self._window}",
            sample_size=len(self._history),
            seed=self._seed,
        )


class StockoutRiskEstimator:
    """Calibrated logistic regression baseline for stockout probability."""

    def __init__(self) -> None:
        self._clf: LogisticRegression | None = None
        self._constant_prob: float | None = None
        self._sample_size: int = 0

    def fit(
        self,
        features: NDArray[np.float64],
        stockout_labels: NDArray[np.int64] | Sequence[int],
    ) -> "StockoutRiskEstimator":
        x = np.asarray(features, dtype=np.float64)
        y = np.asarray(stockout_labels, dtype=np.int64)
        if len(x) != len(y) or len(y) == 0:
            raise ValueError("features and stockout_labels must be non-empty and match in length")
        self._sample_size = len(y)
        unique_classes = np.unique(y)
        if len(unique_classes) < 2:
            # Laplace-smoothed empirical rate when historical window has one class
            self._constant_prob = float((np.sum(y) + 1.0) / (len(y) + 2.0))
            self._clf = None
            return self
        clf = LogisticRegression(max_iter=500, random_state=42)
        clf.fit(x, y)
        self._clf = clf
        self._constant_prob = None
        return self

    def predict_probability(
        self, feature_row: Sequence[float] | NDArray[np.float64]
    ) -> ProbabilityPrediction:
        if self._sample_size == 0:
            raise RuntimeError("StockoutRiskEstimator must be fit before predicting")
        x_row = np.asarray(feature_row, dtype=np.float64).reshape(1, -1)
        if self._clf is None:
            prob = float(self._constant_prob or 0.5)
        else:
            prob = float(self._clf.predict_proba(x_row)[0, 1])

        # Wilson score interval around probability with effective sample count
        n = float(self._sample_size)
        z = 1.96
        denom = 1.0 + z * z / n
        center = (prob + z * z / (2.0 * n)) / denom
        margin = (z * math.sqrt((prob * (1.0 - prob) + z * z / (4.0 * n)) / n)) / denom
        lo = max(0.0, center - margin)
        hi = min(1.0, center + margin)
        return ProbabilityPrediction(
            probability=round(prob, 6),
            lower_95=round(lo, 6),
            upper_95=round(hi, 6),
            model_name="logistic_regression_wilson",
            sample_size=self._sample_size,
        )


class ProductionDisruptionRiskModel:
    """Combines delay intervals and inventory buffer to estimate production disruption risk."""

    def estimate(
        self,
        *,
        expected_arrival: IntervalPrediction,
        schedule_buffer_days: float,
        available_inventory_units: float,
        required_units: float,
    ) -> ProbabilityPrediction:
        """Compute analytical normal-approximation probability that delay exceeds buffer & stock."""
        if available_inventory_units >= required_units:
            return ProbabilityPrediction(
                probability=0.0,
                lower_95=0.0,
                upper_95=0.0,
                model_name="buffer_inventory_coverage",
                sample_size=expected_arrival.sample_size,
            )

        sigma = max(1e-6, expected_arrival.std_error)
        # P(Arrival > schedule_buffer_days) under N(point_estimate, sigma^2)
        z_score = (schedule_buffer_days - expected_arrival.point_estimate) / sigma
        prob_late = 0.5 * math.erfc(z_score / math.sqrt(2.0))
        prob_late = min(1.0, max(0.0, prob_late))
        # Propagate 95% bounds via interval endpoints
        z_lo = (schedule_buffer_days - expected_arrival.lower_95) / sigma
        z_hi = (schedule_buffer_days - expected_arrival.upper_95) / sigma
        p_lo = min(1.0, max(0.0, 0.5 * math.erfc(z_lo / math.sqrt(2.0))))
        p_hi = min(1.0, max(0.0, 0.5 * math.erfc(z_hi / math.sqrt(2.0))))
        return ProbabilityPrediction(
            probability=round(prob_late, 6),
            lower_95=round(min(p_lo, p_hi), 6),
            upper_95=round(max(p_lo, p_hi), 6),
            model_name="gaussian_slack_exceedance",
            sample_size=expected_arrival.sample_size,
        )
