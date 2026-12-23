import pytest
from bath.config import Settings

def test_default_settings_validate():
    Settings().validate()

def test_risk_per_trade_cannot_exceed_aggregate():
    with pytest.raises(ValueError):
        Settings(risk_per_trade=0.02, max_open_risk=0.01).validate()

def test_invalid_drawdown_rejected():
    with pytest.raises(ValueError):
        Settings(max_drawdown=1.0).validate()

@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_equity_rejected(value):
    with pytest.raises(ValueError):
        Settings(initial_equity=value).validate()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_risk_limit_rejected(value):
    with pytest.raises(ValueError):
        Settings(risk_per_trade=value).validate()
