"""Prévisions proxy et surprises des publications macro (spec L3).

Usage
-----
    uv run python -m src.surprise build     # → data/processed/releases.parquet
    uv run python -m src.surprise summary   # → .team/reports/data-macro/summary.md

Règle anti look-ahead : `proxy_forecast` ne voit que les lignes d'historique dont
``release_date < release_date`` de la publication prévue (inégalité stricte). Toute la
troncature passe par `information_set`, seul point d'accès à l'historique.

- Indicateurs mensuels : AR(p) avec constante, p ∈ [1, 12] choisi par BIC sur un
  échantillon commun, estimé par MCO en fenêtre croissante sur le dernier segment
  contigu de l'historique publié ; prévision itérée à h pas (h = écart en mois entre la
  dernière période connue et la période cible). Historique < 36 obs ou prévision non
  finie → marche aléatoire (dernière valeur publiée).
- Décisions BCE : proxy = dernier niveau du taux de dépôt en vigueur avant la réunion.
- surprise = actual − proxy_forecast ; surprise_z = surprise / écart-type (ddof=1) des
  surprises des publications strictement antérieures, si ≥ 24 ; NaN sinon (et si σ = 0).
- Flashs HICP EA (L3-bis) : quand le communiqué flash Eurostat est trouvé
  (`data/processed/hicp_flash_vintages.parquet`, module `src.flash_vintages`), la ligne
  `hicp_ea_flash_{headline,core,energy}` prend la valeur flash (`vintage='flash'`) et la
  date exacte du communiqué (`date_source='exact'`) ; sinon elle reste inchangée
  (valeur finale, date de règle, `vintage='latest'`). L'historique du proxy de ces
  indicateurs est le calendrier ainsi corrigé (`load_calendar`).
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src import data_macro as dm

ROOT = Path(__file__).resolve().parents[1]
RELEASES_PARQUET = ROOT / "data" / "processed" / "releases.parquet"
FLASH_VINTAGES_PARQUET = ROOT / "data" / "processed" / "hicp_flash_vintages.parquet"
FLASH_COLUMNS = {"hicp_ea_flash_headline": "headline_yoy", "hicp_ea_flash_core": "core_yoy",
                 "hicp_ea_flash_energy": "energy_yoy"}
SUMMARY_MD = dm.REPORT_DIR / "summary.md"

PMAX = 12
MIN_AR_OBS = 36
MIN_Z_OBS = 24

COLUMNS = ["release_date", "indicator", "ref_period", "actual", "proxy_forecast", "surprise",
           "surprise_z", "date_source", "vintage", "unit", "proxy_model", "n_hist"]

REVISION_BIAS = {
    "hicp": "HICP non CVS quasi jamais révisé hors changement de base/ECOICOP : biais faible ; flashs EA : valeur flash du communiqué quand trouvé (`vintage=flash`), sinon valeur finale (écart flash/final typiquement ±0,1 pt) ; flashs nationaux = valeur finale.",
    "ppi": "PPI révisé sur les 1-3 mois suivants (valeur latest) : biais modéré.",
    "bcs": "Séries BCS CVS révisées à chaque ré-estimation saisonnière (valeur latest) : biais faible à modéré.",
    "us": "Aucun : 1re publication ALFRED.",
    "ecb": "Aucun : niveau décidé.",
}


def _bias_key(ind: str) -> str:
    if ind.startswith("hicp"):
        return "hicp"
    if ind.startswith("ppi"):
        return "ppi"
    if ind.startswith(("esi", "bcs")):
        return "bcs"
    if ind.startswith("us_"):
        return "us"
    return "ecb"


# ---------------------------------------------------------------------------
# Information set et modèles
# ---------------------------------------------------------------------------
def information_set(history: pd.DataFrame, release_date: pd.Timestamp) -> pd.DataFrame:
    """Lignes publiées strictement avant `release_date` (seul filtre temporel du module)."""
    return history[history["release_date"] < pd.Timestamp(release_date)]


def _ols(y: np.ndarray, p: int, start: int) -> tuple[np.ndarray, float, int]:
    """AR(p) + constante sur y[start:] ; renvoie (coefs, rss, n_eff)."""
    n = len(y)
    Y = y[start:]
    X = np.column_stack([np.ones(n - start)] + [y[start - k:n - k] for k in range(1, p + 1)])
    beta, *_ = np.linalg.lstsq(X, Y, rcond=None)
    resid = Y - X @ beta
    return beta, float(resid @ resid), len(Y)


def ar_bic_forecast(y: np.ndarray, h: int, pmax: int = PMAX) -> tuple[float, int]:
    """Prévision à h pas d'un AR(p) MCO, p choisi par BIC sur l'échantillon commun y[pmax:]."""
    pmax = int(min(pmax, max(1, len(y) // 4)))
    best_p, best_bic = 1, np.inf
    for p in range(1, pmax + 1):
        _, rss, n_eff = _ols(y, p, pmax)
        bic = n_eff * np.log(max(rss, 1e-300) / n_eff) + (p + 1) * np.log(n_eff)
        if bic < best_bic:
            best_p, best_bic = p, bic
    beta, _, _ = _ols(y, best_p, best_p)
    path = list(y[-best_p:])
    for _ in range(h):
        lags = path[::-1][:best_p]
        path.append(beta[0] + float(np.dot(beta[1:], lags)))
    return float(path[-1]), best_p


MAX_GAP_FILL = 2  # mois manquants comblés par interpolation linéaire (ex. US CPI oct.-nov. 2025)


def _contiguous_tail(s: pd.Series) -> pd.Series:
    """Dernier segment mensuel sans trou d'une série indexée par ref_period (début de mois).

    Les trous ≤ MAX_GAP_FILL mois *internes* à l'information disponible sont comblés par
    interpolation linéaire entre deux valeurs déjà publiées (pas de look-ahead).
    """
    full = s.reindex(pd.date_range(s.index[0], s.index[-1], freq="MS"))
    gaps = full.isna().groupby(full.notna().cumsum()).transform("sum")
    fill = full.interpolate(limit_area="inside")
    s = full.where(full.notna() | (gaps > MAX_GAP_FILL), fill).dropna()
    idx = s.index
    months = idx.year * 12 + idx.month
    breaks = np.where(np.diff(months) != 1)[0]
    return s.iloc[breaks[-1] + 1:] if len(breaks) else s


def proxy_forecast(history: pd.DataFrame, release_date, target_ref, method: str = "ar") -> dict:
    """Prévision proxy de la publication (`target_ref`, `release_date`).

    history : colonnes ref_period, release_date, value. Seules les lignes avec
    release_date < `release_date` sont utilisées.
    """
    info = information_set(history, release_date)
    if info.empty:
        return {"proxy_forecast": np.nan, "proxy_model": "none", "n_hist": 0}
    if method == "prev":
        last = info.sort_values(["release_date", "ref_period"]).iloc[-1]
        return {"proxy_forecast": float(last["value"]), "proxy_model": "prev", "n_hist": len(info)}

    s = (info.sort_values(["ref_period", "release_date"])
             .drop_duplicates("ref_period", keep="last")
             .set_index("ref_period")["value"].astype(float))
    target = pd.Timestamp(target_ref)
    s = s[s.index < target]
    if s.empty:
        return {"proxy_forecast": np.nan, "proxy_model": "none", "n_hist": 0}
    s = _contiguous_tail(s)
    last = s.index[-1]
    h = (target.year - last.year) * 12 + (target.month - last.month)
    rw = {"proxy_forecast": float(s.iloc[-1]), "proxy_model": "rw", "n_hist": len(s)}
    if len(s) < MIN_AR_OBS:
        return rw
    try:
        f, p = ar_bic_forecast(s.to_numpy(), h)
    except np.linalg.LinAlgError:
        return rw
    if not np.isfinite(f):
        return rw
    return {"proxy_forecast": f, "proxy_model": f"ar{p}", "n_hist": len(s)}


def apply_flash_vintages(cal: pd.DataFrame, fv: pd.DataFrame) -> pd.DataFrame:
    """Substitue valeur flash + date exacte du communiqué aux lignes flash HICP EA trouvées."""
    cal = cal.copy()
    fv = fv[fv["release_date"].notna()].set_index("ref_period")
    for ind, col in FLASH_COLUMNS.items():
        vals = fv[col].dropna()
        hit = (cal["indicator"] == ind) & cal["ref_period"].isin(vals.index)
        refs = cal.loc[hit, "ref_period"]
        cal.loc[hit, "actual"] = refs.map(vals).to_numpy()
        cal.loc[hit, "release_date"] = refs.map(fv["release_date"]).to_numpy()
        cal.loc[hit, "date_source"] = "exact"
        cal.loc[hit, "vintage"] = "flash"
    return cal


def load_calendar() -> pd.DataFrame:
    """Calendrier data-macro corrigé des vintages flash HICP EA (si disponibles)."""
    cal = dm.load_calendar()
    if FLASH_VINTAGES_PARQUET.exists():
        cal = apply_flash_vintages(cal, pd.read_parquet(FLASH_VINTAGES_PARQUET))
    return cal


def method_for(indicator: str) -> str:
    return "prev" if dm.IND_BY_NAME[indicator].kind == "ecb_decision" else "ar"


def add_surprise_z(df: pd.DataFrame) -> pd.DataFrame:
    """surprise_z par indicateur, σ des surprises de publications strictement antérieures."""
    out = []
    for _, g in df.groupby("indicator", sort=False):
        g = g.sort_values(["release_date", "ref_period"]).copy()
        z = np.full(len(g), np.nan)
        rel = g["release_date"].to_numpy()
        sur = g["surprise"].to_numpy()
        for i in range(len(g)):
            past = sur[(rel < rel[i]) & np.isfinite(sur)]
            if len(past) >= MIN_Z_OBS and np.isfinite(sur[i]):
                sd = past.std(ddof=1)
                if sd > 0:
                    z[i] = sur[i] / sd
        g["surprise_z"] = z
        out.append(g)
    return pd.concat(out, ignore_index=True)


def build() -> pd.DataFrame:
    cal = load_calendar()
    rows = []
    for ind in dm.INDICATORS:
        hist = dm.history_for(cal, ind.name)
        method = method_for(ind.name)
        sub = cal[(cal["indicator"] == ind.name) & (cal["release_date"] >= dm.FIRST_RELEASE)]
        for r in sub.itertuples(index=False):
            pf = proxy_forecast(hist, r.release_date, r.ref_period, method)
            rows.append({**r._asdict(), **pf})
    df = pd.DataFrame(rows)
    df["surprise"] = df["actual"] - df["proxy_forecast"]
    df = add_surprise_z(df)
    df = df[COLUMNS].sort_values(["release_date", "indicator"]).reset_index(drop=True)
    if df.duplicated(["indicator", "ref_period"]).any():
        sys.exit("doublons (indicator, ref_period)")
    RELEASES_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(RELEASES_PARQUET, index=False)
    print(f"releases: {len(df)} lignes, {df['indicator'].nunique()} indicateurs → "
          f"{RELEASES_PARQUET.relative_to(ROOT)}")
    return df


def summary() -> None:
    if not RELEASES_PARQUET.exists():
        sys.exit("releases.parquet absent — lancer `python -m src.surprise build`")
    df = pd.read_parquet(RELEASES_PARQUET)
    g = df.groupby("indicator")
    tab = pd.DataFrame({
        "n": g.size(),
        "1re release": g["release_date"].min().dt.date,
        "dernière release": g["release_date"].max().dt.date,
        "unité": g["unit"].first(),
        "σ surprise": g["surprise"].std().round(3),
        "% exact": (g["date_source"].apply(lambda s: (s == "exact").mean()) * 100).round(1),
        "% rule": (g["date_source"].apply(lambda s: (s == "rule").mean()) * 100).round(1),
        "% AR": (g["proxy_model"].apply(lambda s: s.str.startswith("ar").mean()) * 100).round(1),
        "% RW": (g["proxy_model"].apply(lambda s: (s == "rw").mean()) * 100).round(1),
        "vintage": g["vintage"].apply(lambda s: ", ".join(f"{k} {v:.0%}" for k, v in s.value_counts(normalize=True).items())),
        "biais de révision": [REVISION_BIAS[_bias_key(i)] for i in g.size().index],
    })
    rw_only = [i for i, v in tab["% RW"].items() if v > 0]
    lines = [
        "# Surprises macro — résumé (L3)",
        "",
        f"`data/processed/releases.parquet` : {len(df)} publications, {df['indicator'].nunique()} indicateurs, "
        f"{df['release_date'].min().date()} → {df['release_date'].max().date()}.",
        "",
        dm.md_table(tab),
        "",
        "## Méthode",
        "",
        "- `proxy_forecast` : AR(p) + constante, p ∈ [1, 12] par BIC, MCO en fenêtre croissante sur les seules valeurs publiées strictement avant `release_date` ; BCE : taux de dépôt en vigueur avant la réunion.",
        f"- Trous ≤ {MAX_GAP_FILL} mois dans l'historique publié comblés par interpolation linéaire entre valeurs déjà publiées (US CPI : oct. 2025 jamais publié, nov. 2025 sans m/m). Marche aléatoire si < {MIN_AR_OBS} obs contiguës (début d'historique) ou prévision non finie. Indicateurs concernés (au moins une publication) : {', '.join(rw_only) or 'aucun'}.",
        f"- `surprise_z` = surprise / σ(surprises antérieures), NaN tant que < {MIN_Z_OBS} surprises passées ou σ = 0 (BCE en début d'échantillon).",
        "- Historique des séries Eurostat = valeurs actuelles (`vintage=latest`) datées à leur date de 1re publication : le proxy voit des valeurs passées éventuellement révisées (biais de révision, pas de look-ahead calendaire).",
        "- US CPI : variation m/m CVS calculée dans la vintage de 1re publication (ALFRED), historique du proxy = série des 1res publications.",
        "",
        "## Biais et limites",
        "",
        "- Flashs HICP EA : `actual` = valeur flash du communiqué Eurostat quand il est trouvé (`vintage=flash`, date exacte ; voir `.team/reports/data-flash/coverage.md`), sinon valeur finale (`vintage=latest`). Flashs nationaux : valeur finale, la surprise mesure l'écart AR vs inflation finale.",
        "- Proxy AR ≠ consensus de marché (Bloomberg/Reuters non disponibles) : la surprise contient une part prévisible par les économistes ; l'event study (L5) doit en tenir compte.",
        "- Dates `rule` : ±1-2 jours ouvrés (voir `calendar.md`).",
        "- HICP national = HICP Eurostat (pas l'IPC national, chiffre souvent mis en avant pour DE/FR).",
    ]
    SUMMARY_MD.write_text("\n".join(lines) + "\n")
    print(f"résumé → {SUMMARY_MD.relative_to(ROOT)}")


def main(argv: list[str]) -> None:
    if not argv or argv[0] not in ("build", "summary"):
        sys.exit("usage: python -m src.surprise {build | summary}")
    build() if argv[0] == "build" else summary()


if __name__ == "__main__":
    main(sys.argv[1:])
