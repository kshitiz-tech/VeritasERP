"""Typed prediction schemas with explicit intervals and calibration diagnostics."""

from pydantic import Field, model_validator

from backend.domain.common import VeritasModel


class IntervalPrediction(VeritasModel):
    """Predictive distribution summary with point estimate, spread, and 95% interval."""

    point_estimate: float
    std_error: float = Field(ge=0.0)
    lower_95: float
    upper_95: float
    quantiles: dict[str, float] = Field(default_factory=dict)
    model_name: str = Field(min_length=1, max_length=64)
    sample_size: int = Field(ge=1)
    seed: int = 0

    @model_validator(mode="after")
    def validate_bounds(self) -> "IntervalPrediction":
        if self.lower_95 > self.upper_95:
            raise ValueError("lower_95 must be <= upper_95")
        return self


class ProbabilityPrediction(VeritasModel):
    """Calibrated binary risk probability with Wilson/bootstrap confidence bounds."""

    probability: float = Field(ge=0.0, le=1.0)
    lower_95: float = Field(ge=0.0, le=1.0)
    upper_95: float = Field(ge=0.0, le=1.0)
    model_name: str = Field(min_length=1, max_length=64)
    sample_size: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_bounds(self) -> "ProbabilityPrediction":
        if self.lower_95 > self.upper_95:
            raise ValueError("lower_95 must be <= upper_95")
        return self


class RegressionEvaluation(VeritasModel):
    """Out-of-sample accuracy and uncertainty interval coverage metrics."""

    mae: float = Field(ge=0.0)
    rmse: float = Field(ge=0.0)
    empirical_coverage_95: float = Field(ge=0.0, le=1.0)
    mean_interval_width: float = Field(ge=0.0)
    n_test: int = Field(ge=1)


class CalibrationMetrics(VeritasModel):
    """Probability calibration diagnostics for binary risk estimators."""

    brier_score: float = Field(ge=0.0, le=1.0)
    expected_calibration_error: float = Field(ge=0.0, le=1.0)
    n_test: int = Field(ge=1)
