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


def test_load_dotenv_reads_values_without_overriding_process_env(tmp_path, monkeypatch):
    from bath.config import load_dotenv
    monkeypatch.delenv("BATH_TEST_DOTENV", raising=False)
    monkeypatch.setenv("BATH_EXISTING", "process-value")
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nBATH_TEST_DOTENV='file-value'\nBATH_EXISTING=file-value\n",
        encoding="utf-8",
    )
    load_dotenv(str(env_file))
    import os
    assert os.environ["BATH_TEST_DOTENV"] == "file-value"
    assert os.environ["BATH_EXISTING"] == "process-value"
