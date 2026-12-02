"""Tests L3 — releases.parquet : anti look-ahead du proxy, unicité, surprise_z.

(a) `proxy_forecast` recalculé avec l'historique tronqué à `release_date − 1 jour` égale
    la valeur stockée ; injecter des données futures (valeurs à ≥ release_date modifiées,
    fausse publication de la période cible le jour même) ne change rien ; et la même
    vérification détecte bien une implémentation volontairement fuyante (méta-test).
(b) pas de doublon (indicator, ref_period).
(c) surprise_z NaN tant que < 24 surprises passées.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from src import data_macro as dm
from src import surprise as sp

N_PER_INDICATOR = 25
SEED = 20261130


@pytest.fixture(scope="module")
def releases() -> pd.DataFrame:
    if not sp.RELEASES_PARQUET.exists():
        pytest.fail("releases.parquet absent — lancer `uv run python -m src.surprise build`")
    return pd.read_parquet(sp.RELEASES_PARQUET)


@pytest.fixture(scope="module")
def calendar() -> pd.DataFrame:
    """Calendrier utilisé par le build (vintages flash HICP EA substituées)."""
    return sp.load_calendar()


@pytest.fixture(scope="module")
def histories(calendar) -> dict[str, pd.DataFrame]:
    return {i.name: dm.history_for(calendar, i.name) for i in dm.INDICATORS}


@pytest.fixture(scope="module")
def sample(releases) -> pd.DataFrame:
    """Échantillon par indicateur : tirages aléatoires + 3 dernières publications."""
    parts = []
    for _, g in releases.groupby("indicator"):
        g = g.sort_values("release_date")
        k = min(N_PER_INDICATOR, len(g))
        parts.append(g.sample(k, random_state=SEED))
        parts.append(g.tail(3))
    return pd.concat(parts).drop_duplicates(["indicator", "ref_period"])


def truncate(history: pd.DataFrame, release_date) -> pd.DataFrame:
    """Données disponibles au plus tard à release_date − 1 jour."""
    return history[history["release_date"] <= pd.Timestamp(release_date) - pd.Timedelta(days=1)]


def inject_future(history: pd.DataFrame, release_date, target_ref) -> pd.DataFrame:
    """Corrompt tout ce qui est publié à ou après release_date et ajoute deux fausses
    publications datées de release_date : la valeur cible elle-même, et une révision de la
    dernière période déjà connue (seule une fuite temporelle peut la faire entrer, le
    filtre sur ref_period ne la bloque pas)."""
    rd, tgt = pd.Timestamp(release_date), pd.Timestamp(target_ref)
    h = history.copy()
    fut = h["release_date"] >= rd
    h.loc[fut, "value"] = h.loc[fut, "value"] * 3.0 + 50.0
    prev_ref = h.loc[h["ref_period"] < tgt, "ref_period"].max()
    fake = pd.DataFrame({"ref_period": [tgt, prev_ref], "release_date": [rd, rd],
                         "value": [999.0, 777.0]})
    return pd.concat([h, fake], ignore_index=True)


def check_no_lookahead(forecaster, history, release_date, target_ref, method) -> float:
    """Lève AssertionError si `forecaster` dépend de données publiées à ≥ release_date."""
    ref = forecaster(truncate(history, release_date), release_date, target_ref, method)["proxy_forecast"]
    leaked = forecaster(inject_future(history, release_date, target_ref), release_date, target_ref,
                        method)["proxy_forecast"]
    np.testing.assert_allclose(leaked, ref, rtol=0, atol=1e-10, equal_nan=True)
    return ref


# --- (a) anti look-ahead -----------------------------------------------------------
def test_stored_proxy_equals_truncated_recompute(sample, histories):
    """La valeur stockée = recalcul sur l'historique tronqué à release_date − 1 jour."""
    bad = []
    for r in sample.itertuples(index=False):
        hist = histories[r.indicator]
        f = sp.proxy_forecast(truncate(hist, r.release_date), r.release_date, r.ref_period,
                              sp.method_for(r.indicator))["proxy_forecast"]
        if not np.isclose(f, r.proxy_forecast, rtol=0, atol=1e-10, equal_nan=True):
            bad.append((r.indicator, r.ref_period.date(), r.proxy_forecast, f))
    assert not bad, f"{len(bad)} proxy ≠ recalcul tronqué, ex. {bad[:5]}"


def test_future_injection_does_not_change_proxy(sample, histories):
    for r in sample.itertuples(index=False):
        check_no_lookahead(sp.proxy_forecast, histories[r.indicator], r.release_date,
                           r.ref_period, sp.method_for(r.indicator))


def _leaky_proxy(history, release_date, target_ref, method="ar"):
    """Implémentation fautive : inclut les données publiées le jour même (<=)."""
    shifted = history.assign(release_date=history["release_date"] - pd.Timedelta(days=1))
    return sp.proxy_forecast(shifted, release_date, target_ref, method)


@pytest.mark.parametrize("indicator", ["hicp_ea_flash_headline", "us_cpi_headline_mom",
                                       "esi_ea", "ecb_dfr_decision"])
def test_check_detects_leaky_forecaster(releases, histories, indicator):
    """Méta-test : la vérification (a) échoue si l'on injecte volontairement une donnée future."""
    r = releases[releases["indicator"] == indicator].sort_values("release_date").iloc[-1]
    with pytest.raises(AssertionError):
        check_no_lookahead(_leaky_proxy, histories[indicator], r["release_date"],
                           r["ref_period"], sp.method_for(indicator))


def test_stored_value_check_detects_leak(releases, histories):
    """Méta-test : un `proxy_forecast` stocké par un build fuyant (données publiées le jour
    même incluses) est rejeté par la comparaison avec le recalcul tronqué."""
    for ind in ["hicp_ea_final_headline", "us_cpi_core_mom", "ppi_ea", "ecb_dfr_decision"]:
        r = releases[releases["indicator"] == ind].sort_values("release_date").iloc[-1]
        hist = inject_future(histories[ind], r["release_date"], r["ref_period"])
        method = sp.method_for(ind)
        stored_leaky = _leaky_proxy(hist, r["release_date"], r["ref_period"], method)["proxy_forecast"]
        recomputed = sp.proxy_forecast(truncate(hist, r["release_date"]), r["release_date"],
                                       r["ref_period"], method)["proxy_forecast"]
        assert not np.isclose(stored_leaky, recomputed, atol=1e-10), ind


def test_information_set_is_strict():
    h = pd.DataFrame({"ref_period": pd.to_datetime(["2020-01-01", "2020-02-01"]),
                      "release_date": pd.to_datetime(["2020-02-17", "2020-03-17"]),
                      "value": [1.0, 2.0]})
    assert list(sp.information_set(h, "2020-03-17")["value"]) == [1.0]
    assert list(sp.information_set(h, "2020-03-18")["value"]) == [1.0, 2.0]


# --- (b) unicité et schéma -----------------------------------------------------------
def test_no_duplicate_indicator_ref_period(releases):
    assert not releases.duplicated(["indicator", "ref_period"]).any()


def test_columns_and_domains(releases):
    expected = {"release_date", "indicator", "ref_period", "actual", "proxy_forecast",
                "surprise", "surprise_z", "date_source", "vintage"}
    assert expected <= set(releases.columns)
    assert set(releases["date_source"]) <= {"exact", "rule"}
    assert set(releases["vintage"]) <= {"latest", "first_release", "flash"}
    assert releases["release_date"].notna().all()
    assert (releases["release_date"] <= pd.Timestamp(date.today())).all()
    np.testing.assert_allclose(releases["surprise"], releases["actual"] - releases["proxy_forecast"],
                               equal_nan=True)


def test_release_after_reference_period(releases):
    """Une publication mensuelle tombe au plus tôt pendant son mois de référence."""
    m = releases[releases["indicator"] != "ecb_dfr_decision"]
    assert (m["release_date"] >= m["ref_period"]).all()


def test_minimum_indicators_present(releases):
    assert set(i.name for i in dm.INDICATORS) == set(releases["indicator"])


# --- (c) surprise_z ------------------------------------------------------------------
def test_surprise_z_nan_before_24_past_surprises(releases):
    for ind, g in releases.groupby("indicator"):
        g = g.sort_values("release_date")
        rel = g["release_date"].to_numpy()
        sur = g["surprise"].to_numpy()
        n_past = np.array([np.isfinite(sur[rel < d]).sum() for d in rel])
        z = g["surprise_z"].to_numpy()
        assert np.isnan(z[n_past < sp.MIN_Z_OBS]).all(), ind
        assert np.isfinite(z[n_past >= sp.MIN_Z_OBS]).any(), ind


def test_surprise_z_uses_only_past(releases):
    g = releases[releases["indicator"] == "hicp_ea_final_headline"].sort_values("release_date")
    i = len(g) - 1
    past = g["surprise"].iloc[:i]
    expected = g["surprise"].iloc[i] / past[np.isfinite(past)].std(ddof=1)
    assert np.isclose(g["surprise_z"].iloc[i], expected)
