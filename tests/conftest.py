from pathlib import Path
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def original_dotenv_loader():
    from order_support_agent import config

    return config._load_dotenv


@pytest.fixture(autouse=True)
def disable_local_dotenv_for_tests(monkeypatch, original_dotenv_loader):
    from assessment_agent import panel
    from order_support_agent import config

    monkeypatch.setattr(config, "_load_dotenv", lambda: None)
    monkeypatch.setattr(panel, "_load_dotenv", lambda: None)
