"""Euro area flash HICP surprise against the German breakeven, over a window of a few days.

    uv run python -m src.surprise_breakeven prepare --forecasts CSV --sums FILE... --reference PARQUET --out DIR \\
        --expected-events N_10Y N_5Y --expected-sd LOW HIGH
    uv run python -m src.surprise_breakeven measure --out DIR --manifest-sha256 SHA --real-slope

The forecasts are not provided. --forecasts is a CSV with one row per month and the columns of COLUMNS:
month (its first day), forecast_date and release_date, all written YYYY-MM-DD without a time; forecast and published,
annual inflation in % of the same index.

`prepare` freezes the event list and the prices in two separate files and never joins them. `measure` is the only
step that does: it needs --real-slope and the hash of the frozen manifest, and refuses to run twice.

Dates are calendar days in Frankfurt (one Bundesbank price per day, around noon, exact minute unknown).
Surprise in percentage points of annual inflation; price change in bp of the annually compounded breakeven.
This is an association over several days, not the effect of the release and not a tradable return.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests
from statsmodels.tsa.stattools import acf

from src import breakeven as B
from src.data_macro import BDAY

BENCHMARK = {"10y": 10.0, "5y": 20.0}  # bp per point: 100 / maturity, a convention
COLUMNS = ["month", "forecast_date", "release_date", "forecast", "published"]
FIRST_RELEASE_START = "2021-03-01"
MIN_CONTROL_EVENTS = 50
MAX_SLOPE_GAP = 1.0       # bp per point, revised against first-release seasonality
ROUNDING = 1e-9           # so that a gap of exactly MAX_SLOPE_GAP passes
MAX_REFERENCE_GAP = 0.1   # bp, be_zc against the earlier build
PRICES = ["be_zc", "be_zc_first", "be_ns"]


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_sums(paths: list[Path], sums: list[Path]) -> None:
    """Compare by file name: the lists were written from other folders."""
    known = {Path(name).name: digest for f in sums for digest, name in
             (line.split(maxsplit=1) for line in Path(f).read_text().splitlines())}
    bad = [Path(p).name for p in paths if known.get(Path(p).name) != sha256(p)]
    if bad:
        raise SystemExit(f"sha256 différent ou absent des listes : {bad}")


# ---------------------------------------------------------------- events
def window(forecast_date: pd.Series, release_date: pd.Series, days: pd.DatetimeIndex) -> tuple[pd.Series, pd.Series]:
    """Last day of `days` strictly before the forecast, first one strictly after the release.

    `days`: sorted days with a Bundesbank curve. It skips a few TARGET days."""
    before, after = days.searchsorted(forecast_date) - 1, days.searchsorted(release_date, side="right")
    if (before < 0).any() or (after == len(days)).any():
        raise SystemExit("une fenêtre sort de la période couverte par la courbe")
    return pd.Series(days[before], forecast_date.index), pd.Series(days[after], release_date.index)


def moved_bounds(ev: pd.DataFrame) -> pd.Series:
    """Events with a bound on another day than the TARGET calendar gives, for lack of a Bundesbank curve."""
    return ((ev["entry"] != ev["forecast_date"].map(lambda d: d - BDAY))
            | (ev["exit"] != ev["release_date"].map(lambda d: d + BDAY)))


def read_forecasts(path: Path) -> pd.DataFrame:
    """The forecast file, one row per month. Dates are read as text: a guessed type would shift them silently."""
    dates, numbers = COLUMNS[:3], COLUMNS[3:]
    f = pd.read_csv(path, dtype=str)
    missing = [c for c in COLUMNS if c not in f]
    if missing:
        raise SystemExit(f"prévisions : colonnes manquantes {missing}")
    for c in dates:
        day = pd.to_datetime(f[c].where(f[c].str.fullmatch(r"\d{4}-\d{2}-\d{2}", na=False)), format="%Y-%m-%d", errors="coerce")
        if day.isna().any():
            raise SystemExit(f"prévisions : {c} doit être un jour AAAA-MM-JJ, sans heure")
        f[c] = day
    for c in numbers:
        f[c] = pd.to_numeric(f[c], errors="coerce").astype(float)
    if not np.isfinite(f[numbers].to_numpy()).all():
        raise SystemExit("prévisions : valeur absente ou non numérique")
    if (f["month"].dt.day != 1).any():
        raise SystemExit("prévisions : month doit être le premier jour du mois")
    if f["month"].duplicated().any():
        raise SystemExit("prévisions : mois en double")
    if not (f["forecast_date"] < f["release_date"]).all():
        raise SystemExit("prévisions : une prévision ne précède pas la publication")
    return f[COLUMNS]


def build_events(forecasts: pd.DataFrame, days: pd.DatetimeIndex) -> pd.DataFrame:
    """One event per row of `read_forecasts`: surprise = published - forecast, with its window."""
    ev = forecasts.sort_values("month", ignore_index=True)
    ev["surprise"] = ev["published"] - ev["forecast"]
    ev["entry"], ev["exit"] = window(ev["forecast_date"], ev["release_date"], days)
    ev["in_5y"] = ev["entry"] >= B.L1_TENORS[5]
    return ev[["month", "forecast_date", "release_date", "entry", "exit", "in_5y", "surprise"]]


def check_events(ev: pd.DataFrame, expected: dict) -> None:
    """`expected`: events per tenor and range of the surprise's standard deviation, set before any measure."""
    n = {"10y": len(ev), "5y": int(ev["in_5y"].sum())}
    if n != expected["events"]:
        raise SystemExit(f"événements : {n}, attendu {expected['events']}")
    sd, (low, high) = ev["surprise"].std(ddof=1), expected["surprise_sd"]
    if not low <= sd <= high:
        raise SystemExit(f"écart-type de la surprise : {sd:.4f}, attendu entre {low} et {high}")
    if (ev["entry"].iloc[1:].to_numpy() < ev["exit"].iloc[:-1].to_numpy()).any():
        raise SystemExit("des fenêtres se chevauchent")


# ---------------------------------------------------------------- prices
def two_seasonalities(bl: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """be_zc and be_zc_first: same quotes, pairs and interpolation; only the seasonal factors change."""
    be = B.interpolate_tenors(bl, dates)[["date", "tenor", "be_zc"]]
    first = B.interpolate_tenors(bl.assign(b_sa=bl["b_sa_control"]), dates)[["date", "tenor", "be_zc"]]
    return be.merge(first.rename(columns={"be_zc": "be_zc_first"}), on=["date", "tenor"], validate="one_to_one")


def curve_days(raw: dict[str, pd.DataFrame]) -> pd.DatetimeIndex:
    dates = pd.DatetimeIndex(raw["bbk_sv"]["date"]).sort_values()
    return dates[dates >= B.OUT_START]


def build_prices(raw: dict[str, pd.DataFrame], dates: pd.DatetimeIndex) -> pd.DataFrame:
    be = two_seasonalities(B.bond_level(raw, lag_control=True), dates)
    ns = B.build_ns(raw, dates, verbose=False)[0]
    return be.merge(ns[["date", "tenor", "be_ns"]], on=["date", "tenor"], validate="one_to_one")


def at_bounds(ev: pd.DataFrame, prices: pd.DataFrame, tenor: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Events of this tenor, with their prices on the entry and exit days; NaN where a price is missing."""
    ev = ev if tenor == "10y" else ev[ev["in_5y"]]
    px = prices[prices["tenor"] == tenor].set_index("date")[PRICES]
    entry, exit_ = (px.reindex(ev[c]).set_axis(ev.index) for c in ("entry", "exit"))
    if entry["be_zc"].isna().any() or exit_["be_zc"].isna().any():
        raise SystemExit(f"{tenor} : borne sans prix be_zc")
    return ev, entry, exit_


# ---------------------------------------------------------------- regression and fixed readings
class NotEstimable(ValueError):
    """No usable slope: the surprise has no spread, or the inference is not finite."""


def fit(surprise, change) -> dict:
    """OLS of the change on the surprise; HC3 errors, Student with n - 2 degrees of freedom, 97.5 % interval."""
    x = np.column_stack([np.ones(len(surprise)), surprise])
    if len(x) < 3 or np.linalg.matrix_rank(x) < 2:
        raise NotEstimable
    r = sm.OLS(np.asarray(change), x).fit(cov_type="HC3", use_t=True)
    lo, hi = r.conf_int(alpha=0.025)[1]
    if not np.isfinite([r.params[1], r.bse[1], r.pvalues[1], lo, hi]).all():
        raise NotEstimable
    return {"n": int(r.nobs), "alpha": float(r.params[0]), "beta": float(r.params[1]), "se": float(r.bse[1]),
            "p": float(r.pvalues[1]), "lo": float(lo), "hi": float(hi), "resid_ar1": float(acf(r.resid, nlags=1)[1])}


def holm(p) -> list[float]:
    return multipletests(p, method="holm")[1].tolist()


def detection(beta: float, p_holm: float) -> str:
    if p_holm >= 0.05:
        return "pas d'association détectée"
    return "association détectée, " + ("signe attendu (β > 0)" if beta > 0 else "signe contraire (β < 0)")


def size(lo: float, hi: float, benchmark: float) -> str:
    if hi < benchmark:
        return "au-dessous du repère"
    return "au-dessus du repère" if lo > benchmark else "non départagé du repère"


def add_readings(fits: dict[str, dict]) -> dict[str, dict]:
    """Holm over the tenors, then the two fixed sentences."""
    return {t: {**r, "p_holm": p, "benchmark": BENCHMARK[t], "detection": detection(r["beta"], p),
                "size": size(r["lo"], r["hi"], BENCHMARK[t])}
            for (t, r), p in zip(fits.items(), holm([r["p"] for r in fits.values()]))}


def analyze(ev: pd.DataFrame, prices: pd.DataFrame) -> dict:
    results, apart = {}, {}
    for tenor in BENCHMARK:
        e, entry, exit_ = at_bounds(ev, prices, tenor)
        s, change = e["surprise"], 100 * (exit_ - entry)
        try:
            r = fit(s, change["be_zc"])
        except NotEstimable:
            raise SystemExit(f"{tenor} : pente principale non estimable") from None
        kept = ~moved_bounds(e)
        try:
            if apart is not None:
                apart[tenor] = fit(s[kept], change.loc[kept, "be_zc"])
        except NotEstimable:
            apart = None  # both tenors are needed for Holm

        def slope(col: str, keep: pd.Series) -> float | None:
            try:
                return fit(s[keep], change.loc[keep, col])["beta"]
            except NotEstimable:
                return None

        def same_sign(beta: float, other: float = r["beta"]) -> bool:
            return bool(np.sign(beta) == np.sign(other))

        mentions = []
        common = (e["entry"] >= FIRST_RELEASE_START) & change["be_zc_first"].notna()
        seasonal = {"n": int(common.sum()), "beta": None, "beta_first": None}
        if seasonal["n"] >= MIN_CONTROL_EVENTS:
            seasonal |= {"beta": slope("be_zc", common), "beta_first": slope("be_zc_first", common)}
        if seasonal["beta"] is None or seasonal["beta_first"] is None:
            mentions.append("contrôle de saisonnalité indisponible")
        elif (not same_sign(seasonal["beta"], seasonal["beta_first"])
              or abs(seasonal["beta"] - seasonal["beta_first"]) > MAX_SLOPE_GAP + ROUNDING):
            mentions.append("dépend de la saisonnalité révisée")

        calm_months = ~e["month"].dt.year.isin([2021, 2022])
        calm = {"n": int(calm_months.sum()), "beta": slope("be_zc", calm_months)}
        if calm["beta"] is None:
            mentions.append("contrôle sans 2021-2022 indisponible")
        elif not same_sign(calm["beta"]):
            mentions.append("porté par 2021-2022")

        has_ns = change["be_ns"].notna()
        ns = {"n": int(has_ns.sum()), "beta": slope("be_ns", has_ns) if has_ns.all() else None}
        if ns["beta"] is None:
            mentions.append("contrôle be_ns indisponible")
        elif not same_sign(ns["beta"]):
            mentions.append("dépend de la construction")

        results[tenor] = {**r, "controls": {"saisonnalite": seasonal, "sans_2021_2022": calm, "be_ns": ns},
                          "mentions": mentions, "status": "non retenu" if mentions else "retenu, exploratoire"}
    results = add_readings(results)
    if apart is not None:  # information only: never changes the main reading or its status
        apart = add_readings(apart)
        for tenor, r in apart.items():
            r["same_reading"] = all(r[k] == results[tenor][k] for k in ("detection", "size"))
    return {"note": "Avant mars 2021, le contrôle de saisonnalité n'existe pas.", "results": results,
            "without_moved_bounds": apart}


# ---------------------------------------------------------------- freeze, then measure once
def _commit() -> str:
    def git(*a):
        return subprocess.run(["git", *a], cwd=B.ROOT, capture_output=True, text=True, check=True).stdout.strip()
    return git("rev-parse", "HEAD") + ("-dirty" if git("status", "--porcelain", "--", "src", "vendor") else "")


def write_frozen(out: Path, ev: pd.DataFrame, prices: pd.DataFrame, checks: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    ev.to_csv(out / "events.csv", index=False)
    prices.to_csv(out / "prices.csv", index=False)
    manifest = {"commit": _commit(), "sha256": {f: sha256(out / f) for f in ("events.csv", "prices.csv")}, **checks}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")


def cmd_prepare(forecasts: Path, sums: list[Path], reference: Path, out: Path, expected_events: list[int],
                expected_sd: list[float]) -> int:
    check_sums([forecasts, *B.RAW_FILES.values(), reference], sums)
    raw = B._load_raw()
    days = curve_days(raw)
    ev = build_events(read_forecasts(forecasts), days)
    expected = {"events": dict(zip(BENCHMARK, expected_events)), "surprise_sd": expected_sd}
    check_events(ev, expected)
    prices = build_prices(raw, days)
    old = pd.read_parquet(reference)[["date", "tenor", *(c for c in PRICES if c != "be_zc_first")]]
    checks = {"expected": expected, "sd_surprise": ev["surprise"].std(ddof=1), "tenors": {}}
    for tenor in BENCHMARK:
        e, entry, exit_ = at_bounds(ev, prices, tenor)
        _, *before = at_bounds(ev, old.assign(be_zc_first=np.nan), tenor)
        gap = 100 * pd.concat([entry - before[0], exit_ - before[1]]).abs()
        px = prices[prices["tenor"] == tenor].set_index("date")
        first = 100 * (px["be_zc_first"] - px["be_zc"]).abs().dropna()
        both = entry.notna() & exit_.notna()
        checks["tenors"][tenor] = {
            "events": len(e), "moved_bounds": e.loc[moved_bounds(e), "month"].dt.strftime("%Y-%m").tolist(),
            "be_ns_events": int(both["be_ns"].sum()),
            "first_release_events": int((both["be_zc_first"] & (e["entry"] >= FIRST_RELEASE_START)).sum()),
            "events_since_first_release_start": int((e["entry"] >= FIRST_RELEASE_START).sum()),
            "max_gap_to_reference_bp": {"be_zc": gap["be_zc"].max(), "be_ns": gap["be_ns"].max()},
            "first_release_gap": {"max_bp": None, "dates": 0} if first.empty else {
                "max_bp": first.max(), "date": str(first.idxmax().date()), "dates": len(first),
                "from": str(first.index.min().date()), "to": str(first.index.max().date())}}
        if not gap["be_zc"].max() <= MAX_REFERENCE_GAP:
            raise SystemExit(f"{tenor} : be_zc s'écarte de {gap['be_zc'].max():.3f} pb de la référence")
    write_frozen(out, ev, prices, checks)
    print((out / "manifest.json").read_text() + f"manifest.json : {sha256(out / 'manifest.json')}")
    return 0


def cmd_measure(out: Path, manifest_sha256: str, real_slope: bool) -> int:
    if not real_slope:
        raise SystemExit("refus : une vraie pente demande --real-slope")
    result = out / "result.json"
    if result.exists():
        raise SystemExit(f"refus : {result} existe déjà, un seul calcul est prévu")

    def verified(name: str, digest: str) -> bytes:
        data = (out / name).read_bytes()  # read once: the checked bytes are the ones used
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"refus : {name} n'est pas le fichier relu")
        return data

    manifest = json.loads(verified("manifest.json", manifest_sha256))
    events, prices = (io.BytesIO(verified(f, manifest["sha256"][f])) for f in ("events.csv", "prices.csv"))
    commit = _commit()
    if commit != manifest["commit"] or commit.endswith("-dirty"):
        raise SystemExit(f"refus : commit {commit}, manifeste figé sur {manifest['commit']}")
    ev = pd.read_csv(events, parse_dates=[*COLUMNS[:3], "entry", "exit"])
    check_events(ev, manifest["expected"])
    px = pd.read_csv(prices, parse_dates=["date"])

    head = {"commit": commit, "manifest_sha256": manifest_sha256}
    try:
        with result.open("x") as f:  # claimed before any slope; stays if the run crashes
            f.write(json.dumps({"status": "commencé", **head}, ensure_ascii=False) + "\n")
    except FileExistsError:
        raise SystemExit(f"refus : {result} existe déjà, un seul calcul est prévu") from None
    text = json.dumps({"status": "terminé", **head, **analyze(ev, px)}, indent=2, ensure_ascii=False)
    result.write_text(text + "\n")
    print(text + f"\nresult.json : {sha256(result)}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.surprise_breakeven")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--forecasts", type=Path, required=True)
    p.add_argument("--sums", type=Path, nargs="+", required=True)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--expected-events", type=int, nargs=2, required=True, metavar=("N_10Y", "N_5Y"))
    p.add_argument("--expected-sd", type=float, nargs=2, required=True, metavar=("LOW", "HIGH"))
    m = sub.add_parser("measure", allow_abbrev=False)  # no shortcut to the single run
    m.add_argument("--out", type=Path, required=True)
    m.add_argument("--manifest-sha256", required=True)
    m.add_argument("--real-slope", action="store_true")
    args = vars(ap.parse_args(argv))
    return {"prepare": cmd_prepare, "measure": cmd_measure}[args.pop("cmd")](**args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
