import importlib.util
from pathlib import Path

from src import breakeven as B


def test_fixings_survive_first_curve_import_with_redirected_outputs(monkeypatch, tmp_path):
    monkeypatch.setattr(B, "ROOT", tmp_path)
    spec = importlib.util.spec_from_file_location("curve", Path(B.__file__).with_name("zc_curve.py"))
    curve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(curve)
    assert not curve.load_fixings(strict=True).empty
