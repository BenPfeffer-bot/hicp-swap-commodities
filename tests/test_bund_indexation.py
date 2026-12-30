"""Indexation Bund€i de `breakeven` (plan C2) : `_ref_index` recalculé sur les fixings iice, arrondi selon les
conditions d'émission, contre chaque indice de référence et ratio d'indexation publiés par la Finanzagentur."""
import hashlib
import tomllib
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

import pandas as pd
import pytest

from src import breakeven as B

IICE = B.ROOT / "vendor" / "iice"
TERMS = tomllib.loads((IICE / "conventions" / "DBR_EI.toml").read_text())
MODES = {"Truncate": ROUND_DOWN, "HalfUp": ROUND_HALF_UP}


def first_publications() -> dict[str, pd.Series]:
    """Fixings HICPxT « final, révision 0 » par base (2015=100, 2025=100), indexés par 1er du mois."""
    f = pd.read_csv(IICE / "HICPXT_EA.csv", dtype=str)
    f = f[(f["vintage"] == "final") & (f["revision"] == "0")]
    return {b: pd.Series(g["value"].astype(float).to_numpy(), index=pd.PeriodIndex(g["ref_month"], freq="M").to_timestamp())
            for b, g in f.groupby("base")}


def rounded(x: float, rule: list[dict]) -> float:
    d = Decimal(repr(float(x)))
    for step in rule:
        d = d.quantize(Decimal(1).scaleb(-step["decimals"]), MODES[step["mode"]])
    return float(d)


def base_indices() -> dict[tuple[str, str], float]:
    out = {}
    for isin in B.BONDS:
        for b in tomllib.loads((IICE / "instruments" / f"{isin}.toml").read_text())["base_reference_index"]:
            out[isin, b["base"]] = float(b["value"])
    return out


def gaps(ref_index=B._ref_index) -> tuple[int, list[tuple]]:
    """(lignes comparées, écarts > 1e-6) entre la valeur recalculée et la valeur publiée, sur les 5 Bund€i de BONDS.

    Seules les dates après la dernière comparée peuvent manquer de fixings (fin de l'archive) : un trou au milieu casse."""
    golden = pd.concat([pd.read_csv(p, dtype={"expected": str})
                        for p in sorted((IICE / "golden" / "finanzagentur").glob("*.csv"))])
    golden = golden[golden["instrument_id"].isin(B.BONDS) | (golden["quantity"] == "ref_index")]
    fix, base = first_publications(), base_indices()
    ref_rule, ratio_rule = TERMS["ref_index_rounding"]["value"], TERMS["index_ratio_rounding"]["value"]
    n, bad, done, skipped = 0, [], [], []
    for r in golden.itertuples(index=False):
        try:
            ref = rounded(ref_index(pd.Timestamp(r.date), fix[r.base]), ref_rule)
        except KeyError:
            skipped.append(r.date)
            continue
        done.append(r.date)
        got = ref if r.quantity == "ref_index" else rounded(ref / base[r.instrument_id, r.base], ratio_rule)
        n += 1
        if abs(got - float(r.expected)) > 1e-6:
            bad.append((r.instrument_id, r.date, r.quantity, r.base, got, r.expected))
    assert not skipped or min(skipped) > max(done), f"fixings manquants avant la fin de l'archive : {sorted(skipped)[:5]}"
    return n, bad


def test_terms_match_what_breakeven_hardcodes():
    assert TERMS["index"]["value"] == "HICPXT_EA"
    assert TERMS["lag_months"]["value"] == 3 and TERMS["anchor_day"]["value"] == 1
    assert TERMS["interpolation"]["value"] == "daily_linear"
    assert TERMS["ratio_inputs"]["value"] == "rounded_ref"
    for isin, terms in B.BONDS.items():
        t = tomllib.loads((IICE / "instruments" / f"{isin}.toml").read_text())
        assert (t["maturity_date"], Decimal(t["coupon_percent"])) == (terms["maturity"], Decimal(str(terms["coupon"])))


def test_accrual_dates_match_the_issuer_terms():
    for isin, terms in B.BONDS.items():
        t = tomllib.loads((IICE / "instruments" / f"{isin}.toml").read_text())
        assert (t["dated_date"], t["first_coupon_date"]) == (terms["dated"], terms["first_coupon"])


def test_breakeven_reference_index_matches_every_published_ratio():
    n, bad = gaps()
    assert not bad, f"{len(bad)} écarts sur {n} : {bad[:10]}"
    assert n > 20_000  # 2016-03-01 → fin 2026, cinq titres plus l'indice de référence


def test_check_catches_a_one_month_lag_error():
    def lag_2_months(d, hicp):
        return B._ref_index(d + pd.DateOffset(months=1), hicp)
    assert len(gaps(lag_2_months)[1]) > 10_000


@pytest.mark.parametrize("key", list(tomllib.loads((B.ROOT / "vendor" / "SOURCES.toml").read_text())))
def test_vendored_file_matches_sources_toml(key):
    entry = tomllib.loads((B.ROOT / "vendor" / "SOURCES.toml").read_text())[key]
    assert hashlib.sha256((B.ROOT / "vendor" / entry["path"]).read_bytes()).hexdigest() == entry["sha256"]
