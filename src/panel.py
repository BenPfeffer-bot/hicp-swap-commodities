"""Panel journalier (L4) : jours ouvrés TARGET, features datées ≤ t.

Usage : uv run python -m src.panel build

Règles de timing (décisions du 2026-11-30) :
- point mort et prix = relevé du jour t (heures : `docs/assumptions.md`, « Panel et look-ahead ») ;
  Δbe(t) = be(t) − be(t−1) (jours ouvrés TARGET consécutifs) ;
- une publication à release_date = t est datée t, même si elle sort après le prix Bundesbank de t (CPI américain,
  décision BCE) ; publication un jour non ouvré TARGET → rattachée au jour ouvré TARGET suivant ;
- prix : dernière observation à une date ≤ t, forward-fill limité à 3 jours ouvrés TARGET, NaN au-delà ;
- point mort : jamais forward-fillé (NaN si la paire de titres encadrante n'est pas cotée).

`build_panel(end=T)` n'utilise que les données datées ≤ T : le panel tronqué à T est identique aux
lignes ≤ T du panel complet (testé dans tests/test_panel.py).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.easter import easter

from src.data_market import ROLL_SERIES, frozen_missing
from src.schema import PANEL, check_frame

ROOT = Path(__file__).resolve().parents[1]
BE_PATH = ROOT / "data/processed/breakeven.parquet"
REL_PATH = ROOT / "data/processed/releases.parquet"
MKT_DIR = ROOT / "data/raw/market"
PANEL_PATH = ROOT / "data/processed/panel.parquet"
REPORT_DIR = ROOT / "data/work/stats"

FFILL_LIMIT = 3  # jours ouvrés TARGET
CAL_START = pd.Timestamp("2000-01-03")  # calcul des features avant le début du panel (rendements du 1er jour)

# nom de colonne -> fichier data/raw/market/<fichier>.parquet
PRICES = {
    "brent": "brent",            # DCOILBRENTEU (référence, sans roll)
    "brent_fut": "brent_futures",  # BZ=F (contrôle, roll non ajusté)
    "wti": "wti",
    "ttf": "ttf",                # TTF=F, depuis 2017-10-23, roll non ajusté
    "wheat": "wheat",
    "copper": "copper",
    "gold": "gold",
    "eurusd": "eurusd_ecb",      # fixing BCE, vers 14:10 à Francfort (USD par EUR)
}
RATES = {"us_be10y": "us_be10y", "us_be5y": "us_be5y"}  # en %, FRED T10YIE / T5YIE
TENORS = ("10y", "5y")
CTRL_PATH = ROOT / "data/processed/controls.parquet"
# contrôles (src/data_controls.py) : clé -> (type, préfixe). "rate" : niveau + Δ en bp ; "level" : niveau + Δ ;
# "price" : log-niveau + rendement log. Séries after_bbk décalées d'un jour ouvré TARGET (_l1).
CONTROLS = {
    "us_be10y": "rate", "us_be5y": "rate", "vix": "level", "eurusd_ny": "price", "wti": "price",
    "de_nom10y": "rate", "de_nom5y": "rate",
}


# ---------------------------------------------------------------------------
# Calendrier TARGET
# ---------------------------------------------------------------------------
def target_holidays(y0: int = 1999, y1: int = 2035) -> list[pd.Timestamp]:
    hol = []
    for y in range(y0, y1 + 1):
        e = pd.Timestamp(easter(y))
        hol += [pd.Timestamp(y, 1, 1), e - pd.Timedelta(days=2), e + pd.Timedelta(days=1),
                pd.Timestamp(y, 5, 1), pd.Timestamp(y, 12, 25), pd.Timestamp(y, 12, 26)]
    return hol


def target_days(start, end) -> pd.DatetimeIndex:
    bday = pd.offsets.CustomBusinessDay(holidays=target_holidays())
    return pd.date_range(pd.Timestamp(start), pd.Timestamp(end), freq=bday, name="date").as_unit("ns")


def next_target_day(dates: pd.Series, cal: pd.DatetimeIndex) -> pd.Series:
    """Premier jour ouvré TARGET ≥ date (NaT si au-delà du calendrier)."""
    pos = cal.searchsorted(pd.DatetimeIndex(dates).as_unit("ns"), side="left")
    out = pd.Series(pd.NaT, index=dates.index, dtype="datetime64[ns]")
    ok = pos < len(cal)
    out[ok] = cal[pos[ok]]
    return out


# ---------------------------------------------------------------------------
# Chargement (tronqué à end)
# ---------------------------------------------------------------------------
def _load_price(name: str, end: pd.Timestamp) -> pd.Series:
    path = MKT_DIR / f"{name}.parquet"
    if name in ROLL_SERIES and not path.exists():
        raise frozen_missing(path)
    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"]).dt.as_unit("ns")
    s = df.loc[df["date"] <= end].groupby("date")["value"].last().sort_index()
    return s.astype(float)


def align_ffill(s: pd.Series, cal: pd.DatetimeIndex, limit: int = FFILL_LIMIT) -> pd.Series:
    """Valeur au jour TARGET d = dernière observation datée ≤ d, si elle a ≤ `limit` jours TARGET d'âge.

    Une observation un jour non ouvré TARGET (marché US ouvert le lundi de Pâques…) est utilisée au
    jour TARGET suivant, avec un âge d'un jour.
    """
    s = s.dropna()
    s = s[s.index <= cal[-1]]
    if s.empty:
        return pd.Series(np.nan, index=cal)
    # position du dernier jour TARGET ≤ date d'observation (−1 si avant le calendrier)
    obs_pos = cal.searchsorted(s.index, side="right") - 1
    # pour chaque jour TARGET : indice de la dernière observation datée ≤ ce jour
    last_obs = np.searchsorted(s.index.values, cal.values, side="right") - 1
    vals = np.full(len(cal), np.nan)
    has = last_obs >= 0
    idx = last_obs[has]
    age = np.arange(len(cal))[has] - obs_pos[idx]
    v = s.values[idx]
    v[age > limit] = np.nan
    vals[has] = v
    return pd.Series(vals, index=cal)


def load_breakeven(end: pd.Timestamp) -> pd.DataFrame:
    b = pd.read_parquet(BE_PATH)
    b["date"] = pd.to_datetime(b["date"]).dt.as_unit("ns")
    b = b.loc[b["date"] <= end]
    out = {}
    for t in TENORS:
        g = b.loc[b["tenor"] == t].set_index("date").sort_index()
        out[f"be_{t}"] = g["be_zc"]
        out[f"be_lag_{t}"] = g["be_zc_lag"]
        if "lag_first_release" in g:
            out[f"lag_first_release_{t}"] = g["lag_first_release"].astype("boolean").where(g["be_zc_lag"].notna())
        out[f"be_ecb_{t}"] = g["be_zc_ecb"]
        out[f"be_gap_{t}"] = g["bracket_gap_y"]
        # L8 : point mort sur courbe réelle Nelson-Siegel ajustée (si breakeven l'a produit)
        if "be_ns" in g:
            out[f"be_ns_{t}"] = g["be_ns"]
        if "be_ns_ecb" in g:
            out[f"be_ns_ecb_{t}"] = g["be_ns_ecb"]
    return pd.DataFrame(out)


def load_controls(end: pd.Timestamp) -> pd.DataFrame:
    if not CTRL_PATH.exists():
        return pd.DataFrame(columns=["date", "series", "value", "after_bbk"])
    c = pd.read_parquet(CTRL_PATH)
    c["date"] = pd.to_datetime(c["date"]).dt.as_unit("ns")
    return c.loc[c["date"] <= end]


def load_releases(end: pd.Timestamp) -> pd.DataFrame:
    r = pd.read_parquet(REL_PATH)
    r["release_date"] = pd.to_datetime(r["release_date"]).dt.as_unit("ns")
    return r.loc[r["release_date"] <= end].copy()


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------
def build_panel(end=None) -> pd.DataFrame:
    """Panel journalier ; avec `end`, seules les données datées ≤ end sont lues."""
    be = load_breakeven(pd.Timestamp(end) if end is not None else pd.Timestamp.max)
    # fin = T si donné (jours TARGET ≤ T, même si le point mort manque ce jour-là),
    # sinon dernier jour avec un point mort
    end = be.dropna(how="all").index.max() if end is None else pd.Timestamp(end)
    first = be[[f"be_{t}" for t in TENORS]].dropna(how="all").index.min()

    cal = target_days(CAL_START, end)  # calendrier long pour les rendements du 1er jour du panel
    cols: dict[str, pd.Series] = {}

    # point mort : pas de forward-fill ; les jours non TARGET éventuels sont ignorés
    be = be.reindex(cal)
    for t in TENORS:
        for c in ("be", "be_lag", "be_ecb", "be_gap"):
            cols[f"{c}_{t}"] = be[f"{c}_{t}"]
        cols[f"dbe_{t}"] = be[f"be_{t}"].diff() * 100.0  # bp
        cols[f"dbe_lag_{t}"] = be[f"be_lag_{t}"].diff() * 100.0
        if f"lag_first_release_{t}" in be:
            recovered = be[f"lag_first_release_{t}"]
            cols[f"lag_first_release_{t}"] = recovered
            cols[f"dlag_first_release_{t}"] = (recovered | recovered.shift(1)).where(cols[f"dbe_lag_{t}"].notna())
        cols[f"dbe_ecb_{t}"] = be[f"be_ecb_{t}"].diff() * 100.0
        for c in ("be_ns", "be_ns_ecb"):
            if f"{c}_{t}" in be:
                cols[f"{c}_{t}"] = be[f"{c}_{t}"]
                cols[f"d{c}_{t}"] = be[f"{c}_{t}"].diff() * 100.0

    # prix : log-niveaux et rendements log (en log, pas en %)
    for col, fname in PRICES.items():
        p = align_ffill(_load_price(fname, end), cal)
        lp = np.log(p.where(p > 0))  # WTI négatif (2020-04-20) → NaN
        cols[f"lp_{col}"] = lp
        cols[f"r_{col}"] = lp.diff()
    for col, fname in RATES.items():
        x = align_ffill(_load_price(fname, end), cal)
        cols[col] = x
        cols[f"d_{col}"] = x.diff() * 100.0  # bp

    # contrôles : séries after_bbk décalées d'un jour ouvré TARGET (valeur à t = dernière valeur datée ≤ t−1) ;
    # taux nominaux DE (Bundesbank, même heure que le point mort par hypothèse) contemporains, sans forward-fill
    ctrl = load_controls(end)
    for key, kind in CONTROLS.items():
        g = ctrl.loc[ctrl["series"] == key]
        if g.empty:
            continue
        s = g.set_index("date")["value"].sort_index().astype(float)
        after = bool(g["after_bbk"].iloc[0])
        x = align_ffill(s, cal) if after else align_ffill(s, cal, limit=0)
        sfx = "_l1" if after else ""
        if after:
            x = x.shift(1)
        if kind == "price":
            lx = np.log(x.where(x > 0))
            cols[f"lp_{key}{sfx}"] = lx
            cols[f"r_{key}{sfx}"] = lx.diff()
        else:
            cols[f"{key}{sfx}"] = x
            cols[f"d_{key}{sfx}"] = x.diff() * (100.0 if kind == "rate" else 1.0)

    # publications : rattachées au 1er jour TARGET ≥ release_date
    rel = load_releases(end)
    rel["day"] = next_target_day(rel["release_date"], cal)
    rel = rel.dropna(subset=["day"])
    for ind in sorted(rel["indicator"].unique()):
        g = rel.loc[rel["indicator"] == ind]
        dummy = pd.Series(0, index=cal, dtype="int8")
        sz = pd.Series(0.0, index=cal)
        gg = g.groupby("day").agg(z=("surprise_z", "last"))
        dummy.loc[gg.index] = 1
        sz.loc[gg.index] = gg["z"].fillna(0.0).values  # z NaN (début d'historique) → 0
        cols[f"rel_{ind}"] = dummy
        cols[f"surp_z_{ind}"] = sz

    panel = pd.DataFrame(cols, index=cal)
    panel = panel.loc[(panel.index >= first) & (panel.index <= end)]
    panel.index.name = "date"
    return panel


def column_groups(panel: pd.DataFrame) -> dict[str, list[str]]:
    groups = {
        "point mort (%, relevé du jour t)": [c for c in panel if c.startswith(("be_",))],
        "lag récupéré sur premières publications": [c for c in panel if c.startswith("lag_first_release_")],
        "variation utilisant un lag récupéré": [c for c in panel if c.startswith("dlag_first_release_")],
        "Δ point mort (bp, t−1→t)": [c for c in panel if c.startswith("dbe_")],
        "log-prix (ffill ≤ 3 j)": [c for c in panel if c.startswith("lp_")],
        "rendements log (t−1→t)": [c for c in panel if c.startswith("r_")],
        "points morts US (%, Δ en bp ; _l1 = décalé d'1 jour TARGET)": [c for c in panel if c.startswith(("us_be", "d_us_be"))],
        "contrôles (VIX en points, taux nominaux DE en %, Δ en bp)": [c for c in panel if c.startswith(("vix", "d_vix", "de_nom", "d_de_nom"))],
        "dummies de publication": [c for c in panel if c.startswith("rel_")],
        "surprise_z le jour de publication (0 sinon)": [c for c in panel if c.startswith("surp_z_")],
    }
    return groups


def write_report(panel: pd.DataFrame) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Panel journalier (L4)",
        "",
        f"`{PANEL_PATH.relative_to(ROOT)}` : {len(panel)} jours ouvrés TARGET, "
        f"{panel.index.min().date()} → {panel.index.max().date()}, {panel.shape[1]} colonnes.",
        "",
        "## Colonnes",
        "",
    ]
    for g, cs in column_groups(panel).items():
        lines.append(f"- **{g}** : " + ", ".join(f"`{c}`" for c in cs))
    lines += ["", "## Couverture", "", "| colonne | 1re date | dernière date | n non-NaN | % NaN (sur sa fenêtre) |",
              "|---|---|---|---|---|"]
    for c in panel.columns:
        if c.startswith(("rel_", "surp_z_")):
            continue
        s = panel[c].dropna()
        if s.empty:
            lines.append(f"| `{c}` | – | – | 0 | – |")
            continue
        w = panel.loc[s.index.min():s.index.max(), c]
        lines.append(f"| `{c}` | {s.index.min().date()} | {s.index.max().date()} | {len(s)} | "
                     f"{100 * w.isna().mean():.1f} % |")
    lines += ["", "| indicateur | nb jours de publication dans le panel |", "|---|---|"]
    for c in panel.columns:
        if c.startswith("rel_"):
            lines.append(f"| `{c[4:]}` | {int(panel[c].sum())} |")
    lines += [
        "",
        "## Règles",
        "",
        "- Index : jours ouvrés TARGET (hors week-ends, 1/1, Vendredi saint, lundi de Pâques, 1/5, 25/12, 26/12), "
        "à partir du 1er jour où un point mort existe.",
        "- `be_*` = `be_zc` (Svensson Bundesbank, saisonnalité corrigée) ; `be_lag_*` = avec ajustement du lag "
        "d'indexation ; `be_ecb_*` = contrôle sur la courbe BCE ; `be_gap_*` = écart (ans) entre les titres encadrants. "
        "Jamais forward-fillés.",
        "- `dbe_*` = be(t) − be(t−1) en bp ; NaN si l'un des deux jours manque.",
        "- `lag_first_release_*` vaut vrai si le niveau du jour a été récupéré grâce aux premières publications. "
        "`dlag_first_release_*` vaut vrai si le niveau du jour ou celui du jour TARGET précédent a été récupéré. "
        "Chaque étiquette est absente quand la valeur correspondante manque.",
        "- **Les champs `be_lag_*`, `dbe_lag_*`, `lag_first_release_*` et `dlag_first_release_*` sont exclus des tests prédictifs.** "
        "La saisonnalité reste calculée sur la série révisée. Sur l'échantillon arrêté au 2026-12-23, "
        "l'écart absolu maximal avec les premières publications atteint 1,843 pb à 10 ans, au-delà du seuil de 1 pb.",
        "- Prix : dernière observation datée ≤ t, forward-fill ≤ 3 jours ouvrés TARGET ; un prix coté un jour non "
        "TARGET sert au jour TARGET suivant. `lp_wti` NaN le 2020-04-20 (prix négatif). `r_*` = rendements log "
        "(non winsorisés : la winsorisation du TTF se fait dans l'analyse, car des quantiles plein échantillon "
        "seraient du look-ahead dans le panel).",
        "- Publications : `rel_<ind>` = 1 le 1er jour TARGET ≥ `release_date` (IPCH d'Eurostat, 11 h à Luxembourg : avant midi, "
        "mais l'heure exacte du prix Bundesbank est inconnue ; CPI américain, 8 h 30 à New York, et décision BCE : après le prix "
        "du jour t) ; `surp_z_<ind>` = `surprise_z` ce jour-là, 0 sinon (et 0 si `surprise_z` "
        "est NaN en début d'historique).",
        "- Heures de relevé (`docs/assumptions.md`) : les points morts US (FRED) sont relevés après la Bundesbank, les futures "
        "Yahoo (BZ=F, TTF=F, ZW=F, HG=F, GC=F) sont supposés l'être : en contemporain, une partie de r(t) peut être "
        "postérieure au be(t).",
        "- Contrôles (`src/data_controls.py`, `controls.parquet`) : les séries de New York (points morts US "
        "T5YIE/T10YIE, EURUSD DEXUSEU midi NY, VIX ; WTI DCOILWTICO par hypothèse) entrent décalées d'un jour ouvré TARGET (`*_l1` : "
        "valeur à t = dernière valeur datée ≤ t−1, ffill ≤ 3 jours) ; `d_vix_l1` en points. `de_nom10y`/`de_nom5y` = "
        "zéro-coupon Svensson Bundesbank (même heure que le point mort par hypothèse), contemporains, sans forward-fill. "
        "VSTOXX absent (pas de source gratuite claire) : VIX. `us_be*`/`d_us_be*` sans `_l1` = contemporains (v1), "
        "relevés après la Bundesbank.",
        "- `be_ns_*` (si présent) = point mort sur courbe réelle Nelson-Siegel ajustée (L8), `be_ns_ecb_*` = idem "
        "sur courbe nominale BCE ; jamais forward-fillés.",
        "- **ML : les features `*_flash` sont interdites** (`actual` = valeur finale, publiée ~2 semaines après le flash).",
    ]
    path = REPORT_DIR / "panel.md"
    path.write_text("\n".join(lines) + "\n")
    return path


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "build"
    if cmd != "build":
        print(f"commande inconnue : {cmd} (attendu : build)", file=sys.stderr)
        return 2
    panel = build_panel()
    check_frame(panel, PANEL)
    PANEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    panel.to_parquet(PANEL_PATH)
    rep = write_report(panel)
    print(f"{PANEL_PATH.relative_to(ROOT)} : {panel.shape[0]} lignes × {panel.shape[1]} colonnes, "
          f"{panel.index.min().date()} → {panel.index.max().date()} ; rapport {rep.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
