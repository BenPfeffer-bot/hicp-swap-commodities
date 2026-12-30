"""Fiche inflation du matin : points morts, portage, saisonnalité et prochains fixings, à une date de référence.

Rien n'y entre qui soit publié après cette date ; une source en retard sur le dernier jour TARGET clos est marquée.
Conventions (disponibilité des sources, portage) : `docs/assumptions.md`, section « Fiche du matin ».
Usage : python -m src.daily_sheet [--asof 2026-12-22 | 2026-12-22T08:00] [--refresh]
        (date seule = fin de ce jour à Paris ; sans --asof, maintenant ; --refresh actualise les sources)
"""
from __future__ import annotations

import argparse
import sys
import tomllib
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from src import breakeven as B
from src import linker_rv as L
from src import zc_curve as Z

PARIS = "Europe/Paris"
CALENDAR = Z.VENDOR / "iice" / "HICPXT_EA_calendar.csv"
ESTR_KEY = "B.EU000A2X2A25.WT"  # €STR, moyenne pondérée des volumes (%)
FILES = {**{k: B.RAW_FILES[k] for k in ("linkers", "bbk_sv", "ecb_sv")}, "estr": B.NOMINAL_DIR / "ecb_estr.parquet"}
# Heure de Paris de publication le jour TARGET suivant ; 0 = servi dès minuit (Bundesbank).
HOUR = {"linkers": 0, "bbk_sv": 0, "ecb_sv": 12, "estr": 8}
# A cached ECB date has six validated curve parameters or one €STR value. Linker quotes can lack REN or KCP.
SKIP_IF_CURRENT = {"ecb_sv", "estr"}
COLUMNS = ["bloc", "element", "valeur", "unite", "z", "signal", "date", "source", "mention"]
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
          "décembre")
PRICES = "Bundesbank BBSSY, BBSIS"
FIXINGS = "Eurostat HICPxT (HICPXT_EA.csv)"
OLD_BASE, NEW_BASE = "2015=100", "2025=100"
UNCHECKED = "prix non contrôlé : rendement publié absent"


def last_due(asof: pd.Timestamp, hour: int = 0) -> pd.Timestamp:
    """Dernier jour TARGET dont la donnée est parue à `asof`, si elle paraît le jour TARGET suivant à `hour`."""
    today = asof.tz_localize(None).normalize()
    closed = today - B._TARGET_DAY
    if hour == 0 or (B._TARGET_DAY.is_on_offset(today) and asof.hour >= hour):
        return closed
    return closed - B._TARGET_DAY


def late(d: pd.Timestamp, asof: pd.Timestamp, source: str) -> str:
    """Mention de retard d'une donnée du jour d, vide si d est le dernier jour TARGET clos."""
    closed = last_due(asof)
    if d >= closed:
        return ""
    normal = f" (délai normal : publié le jour ouvré suivant à {HOUR[source]} h)" if d >= last_due(asof, HOUR[source]) else ""
    return f"EN RETARD : dernière donnée {d.date()}, attendue {closed.date()}{normal}"


def note(*parts: str) -> str:
    return " ; ".join(p for p in parts if p)


def published_fixings(asof: pd.Timestamp, path: Path = Z.FIXINGS) -> tuple[pd.Series, pd.DataFrame]:
    """(fixings parus à asof sur une seule base, leur ligne d'origine : base, value, at, usable = 1er jour de prix qui les compte).
    Avant le premier fixing 2026, la base 2015 d'origine ; ensuite le raccord de `zc_curve.load_fixings`.
    ValueError si un mois manque entre le premier et le dernier paru : la copie est abîmée.
    Sans `published_on`, un mois m est réputé paru le 1er de m+2, comme dans `breakeven.last_known_month`."""
    f = pd.read_csv(path, dtype=str)
    f = f[(f["vintage"] == "final") & (f["revision"] == "0")]
    f["month"] = pd.to_datetime(f["ref_month"], format="%Y-%m")
    f = f[(f["base"] == "2025=100") == (f["month"] >= Z.REBASE_MONTH)].set_index("month").sort_index()
    rule = pd.Series(f.index + pd.DateOffset(months=2), index=f.index).dt.tz_localize(PARIS)
    f["at"] = pd.to_datetime(f["published_on"], utc=True).dt.tz_convert(PARIS).fillna(rule)
    day = f["at"].dt.tz_localize(None).dt.normalize()
    # Heure de relevé des prix inconnue : un fixing daté ne compte pas pour les prix du jour de sa parution.
    f["usable"] = day.where(f["published_on"].isna(), day.map(lambda x: x + B._TARGET_DAY))
    f = f.loc[f["at"] <= asof, ["base", "value", "at", "usable"]]
    holes = pd.date_range(f.index[0], f.index[-1], freq="MS").difference(f.index)
    if len(holes):
        raise ValueError(f"{path.name} : mois manquants dans l'historique : {', '.join(holes.strftime('%Y-%m'))}")
    if f.index[-1] < Z.REBASE_MONTH:
        return f["value"].astype(float), f
    fix = Z.load_fixings(path)
    return fix[fix.index.isin(f.index)], f


def known_month(d: pd.Timestamp, origin: pd.DataFrame) -> pd.Timestamp:
    """Dernier mois connu pour un prix du jour d, d'après `usable` ; un mois absent d'`origin` suit la règle du 1er de m+2."""
    last, prudent = origin.index[origin["usable"] <= d].max(), B.last_known_month(d)
    return last if prudent in origin.index else max(last, prudent)


def load_calendar(path: Path = CALENDAR) -> pd.DataFrame:
    c = pd.read_csv(path, comment="#", dtype=str)
    if set(c["tz"]) != {"UTC"}:
        raise ValueError(f"{path.name} : fuseau autre que UTC")
    return pd.DataFrame({"month": pd.to_datetime(c["ref_month"], format="%Y-%m"), "release": c["release"],
                         "at": pd.to_datetime(c["release_date"] + " " + c["release_time"], utc=True)
                         .dt.tz_convert(PARIS)}).sort_values("at", ignore_index=True)


def why_missing(month: pd.Timestamp, cal: pd.DataFrame, asof: pd.Timestamp) -> str:
    at = cal.loc[(cal["month"] == month) & (cal["release"] == "final"), "at"]
    if at.empty:
        return f"fixing {month:%Y-%m} absent"
    if at.iloc[0] > asof:
        return f"fixing {month:%Y-%m} pas encore publié (prévu le {at.iloc[0].date()})"
    return f"fixing {month:%Y-%m} paru le {at.iloc[0].date()} mais absent de la copie locale"


@cache
def base_indices(isin: str) -> dict[str, float]:
    """Indice de base publié du titre, par base."""
    t = tomllib.loads((Z.VENDOR / "iice" / "instruments" / f"{isin}.toml").read_text())
    return {b["base"]: float(b["value"]) for b in t["base_reference_index"]}


@cache
def rebased_on() -> pd.Timestamp:
    """Première date indexée en base 2025 chez l'émetteur."""
    t = tomllib.loads((Z.VENDOR / "iice" / "conventions" / "DBR_EI.toml").read_text())
    return next(pd.Timestamp(s["effective_from"]) for s in t["rebasing_rule"]["switches"] if s["to_base"] == NEW_BASE)


def issuer_fixings(origin: pd.DataFrame, asof: pd.Timestamp, path: Path = Z.FIXINGS) -> tuple[pd.Series, pd.Series]:
    """(base 2025, base 2015) : fixings parus à `asof` (`origin` de `published_fixings`), sans raccord, valeurs vides ôtées.

    Décembre 2025 est dans les deux : les dates de mars 2026 le lisent en base 2025. S'il y porte une date de parution, elle
    compte ; sans date, il ne sert qu'avec janvier 2026, donc pas avant la parution de ce premier mois en base 2025."""
    new, old = (origin.loc[origin["base"] == b, "value"].astype(float) for b in (NEW_BASE, OLD_BASE))
    december = Z.REBASE_MONTH - pd.DateOffset(months=1)
    if december in origin.index:
        f = pd.read_csv(path, dtype=str)
        f = f[(f["vintage"] == "final") & (f["revision"] == "0") & (f["base"] == NEW_BASE) & (f["ref_month"] == f"{december:%Y-%m}")]
        f = f[f["published_on"].isna() | (pd.to_datetime(f["published_on"], utc=True) <= asof)]
        new = pd.concat([pd.Series(f["value"].astype(float).to_numpy(), index=[december] * len(f)), new])
    return new.dropna(), old.dropna()


def carry(isin: str, trade: pd.Timestamp, clean: float, rate: float, fix: pd.Series,
          old: pd.Series | None = None) -> tuple[float, float, pd.Timestamp]:
    """(portage en bp de rendement réel, portage en prix, horizon) à un mois, financé à `rate` (%, act/360).

    `fix`, `old` : fixings en base 2025 et en base 2015 (`issuer_fixings`), la seconde pour les dates d'avant le 02/03/2026.
    Sans `old`, `fix` doit être dans une seule base sur les mois lus : ValueError s'ils vont de 2025 à 2026.
    Prix pour 100 de nominal, indexation ramenée à 1 au règlement. KeyError(mois) si un fixing manque."""
    s = B._settle(trade)
    h = B._TARGET_DAY.rollforward(s + pd.DateOffset(months=1))
    accrued_s, accrued_h = B._bond_cf(isin, s)[2], B._bond_cf(isin, h)[2]
    dates, _ = B._schedule(s, pd.Timestamp(B.BONDS[isin]["maturity"]))

    def ratio(d: pd.Timestamp) -> float:  # coefficient d'indexation, dans la base en vigueur à d
        if old is None:
            return B._ref_index(d, fix)
        base, level = (OLD_BASE, old) if d < rebased_on() else (NEW_BASE, fix)
        return B._ref_index(d, level) / base_indices(isin)[base]

    def index(d: pd.Timestamp) -> float:
        return ratio(d) / ratio(s)

    def grow(d: pd.Timestamp) -> float:  # financement de d à l'horizon
        return 1 + rate / 100 * (h - d).days / 360

    coupons = sum(B.BONDS[isin]["coupon"] * index(d) * grow(d) for d in dates if d <= h)
    owed = (clean + accrued_s) * grow(s) - coupons
    forward = owed / index(h) - accrued_h
    # Après les lectures : un fixing absent reste une KeyError. s lit dès s − 3 mois, h jusqu'à h − 2 mois.
    if old is None and s - pd.DateOffset(months=3) < Z.REBASE_MONTH <= h - pd.DateOffset(months=2):
        raise ValueError("fixings de 2025 et 2026 dans une seule série : passer les deux bases de issuer_fixings")
    bp = 100 * (B.isma_yield(isin, h, forward) - B.isma_yield(isin, s, clean))
    return bp, (clean + accrued_h) * index(h) - owed, h


def sheet(asof: pd.Timestamp, raw: dict[str, pd.DataFrame], fixings: Path = Z.FIXINGS,
          calendar: Path = CALENDAR) -> pd.DataFrame:
    """Fiche à `asof` (avec fuseau) : colonnes COLUMNS ; `valeur` vide = raison dans `mention`."""
    if asof.tzinfo is None:
        raise ValueError("asof sans fuseau : attendu une heure de Paris")
    asof = asof.tz_convert(PARIS)
    raw = {k: raw[k][raw[k]["date"] <= last_due(asof, h)] for k, h in HOUR.items()}
    fix, origin = published_fixings(asof, fixings)
    cal = load_calendar(calendar)
    # Mois manquants à NaN : `adjust` lit le fixing L et lèverait une erreur ; b_sa n'a besoin que de la saisonnalité.
    months = pd.date_range(fix.index[0], max(fix.index[-1], B.last_known_month(asof.tz_localize(None))), freq="MS")
    raw["hicpxt"] = pd.DataFrame({"month": months, "hicpxt": fix.reindex(months).to_numpy()})

    def known(x: pd.Timestamp) -> pd.Timestamp:  # niveaux affichés
        return known_month(x, origin)

    @cache
    def cautious(x: pd.Timestamp) -> pd.Timestamp:  # historique, z et λ : 1er de m+2, ou plus tard si la parution l'est
        return min(B.last_known_month(x), known(x))

    bl = B.bond_level(raw, cautious)
    if bl.empty:
        raise ValueError(f"aucune cotation Bund€i avec courbe nominale avant {asof}")
    rows: list[dict] = []

    def add(bloc: str, element: str, valeur: float, unite: str, date: pd.Timestamp, source: str, mention: str = "", **kw):
        rows.append({"bloc": bloc, "element": element, "valeur": valeur, "unite": unite, "date": date,
                     "source": source, "mention": mention, **kw})

    def seasonal_gap(d: pd.Timestamp) -> str:
        m = known(d)
        return "" if m in fix.index else f"saisonnalité sans ce mois : {why_missing(m, cal, asof)}"

    alive = [i for i, (_, last) in B._bond_lives(bl).items() if last >= last_due(asof)]
    d = bl["date"].max()
    e = raw["ecb_sv"].loc[raw["ecb_sv"]["date"].isin(bl["date"]), "date"].max()  # NaT sans date commune
    shown = {d, e, *bl[bl["isin"].isin(alive)].groupby("isin")["date"].max(), *Z.cash_pillars(bl)["date"].tail(1)} - {pd.NaT}
    today = B.bond_level({**raw, "linkers": raw["linkers"][raw["linkers"]["date"].isin(shown)]}, known)
    level = pd.concat([bl[~bl["date"].isin(shown)], today], ignore_index=True)
    bonds = level[level["isin"].isin(alive)].sort_values("date").groupby("isin").tail(1).sort_values("resid_y")

    no_yield = level["ren"].isna()  # titres retenus par les courbes : mêmes filtres que `build_ns`

    def unchecked(v: float, missing: bool) -> str:
        return UNCHECKED if missing and np.isfinite(v) else ""

    label = {i: f"Bund€i {B.BONDS[i]['maturity'][:4]} {i}" for i in alive}

    # 1. points morts
    screen = L.rv(bl).set_index(["date", "isin"])["z"]
    for r in bonds.itertuples(index=False):
        z = screen.get((r.date, r.isin), np.nan)
        level_m, signal_m = known(r.date), cautious(r.date)
        months_used = "" if level_m == signal_m else f"niveau avec {level_m:%Y-%m}, signal avec {signal_m:%Y-%m}"
        add("points morts", label[r.isin], r.b_sa, "% continu", r.date, PRICES,
            note(late(r.date, asof, "linkers"), unchecked(r.b_sa, pd.isna(r.ren)), seasonal_gap(r.date),
                 months_used if np.isfinite(z) else "signal indisponible"),
            z=z, signal=L.signal(z) or "neutre" if np.isfinite(z) else "")
    ns = B.build_ns(raw, pd.DatetimeIndex([d, e]).dropna().unique(), verbose=False, known=cautious,
                    known_out=known)[0].set_index(["date", "tenor"])
    no_fit = "vide : moins de 3 titres, maturité hors des titres cotés ou ajustement rejeté"
    for T in sorted(B.L1_TENORS):
        v = ns.loc[(d, f"{T}y"), "be_ns"]
        add("points morts", f"courbe ajustée {T} ans", v, "% annuel", d, PRICES,
            note(late(d, asof, "bbk_sv"), unchecked(v, no_yield[level["date"] == d].any()), seasonal_gap(d), "" if np.isfinite(v) else no_fit))
    for T in sorted(B.L1_TENORS):
        v = np.nan if pd.isna(e) else ns.loc[(e, f"{T}y"), "be_ns_ecb"]
        add("points morts", f"courbe ajustée {T} ans, nominal BCE", v, "% annuel", e, "BCE YC, Bundesbank BBSSY",
            "vide : aucune date commune à la courbe BCE et aux cotations" if pd.isna(e)
            else note(late(e, asof, "ecb_sv"), unchecked(v, no_yield[level["date"] == e].any()), seasonal_gap(e), "" if np.isfinite(v) else no_fit))
    cp = Z.cash_pillars(level).tail(1)
    # Même interpolation sur 1 (rendement absent) ou 0 : poids des prix non contrôlés dans chaque pilier.
    weight = Z.cash_pillars(level.assign(b_sa=no_yield.astype(float).where(level["b_sa"].notna()))).tail(1)
    d = cp["date"].iloc[0] if len(cp) else d
    zc = Z.build(cp, fix, known=known).set_index("series_id")["value"]
    needed = pd.date_range(B.last_known_month(d) - pd.DateOffset(months=1), known(d), freq="MS")
    gaps = [why_missing(m, cal, asof) for m in needed if m not in fix.index]
    for p in Z.PILLARS:
        v = zc.get(f"zc_synth_hicpxt_{p}y", np.nan)
        reason = "" if np.isfinite(v) else "vide : " + (", ".join(gaps) or "piliers ou saisonnalité incomplets")
        flat = "extrapolé à plat, hors des titres cotés" if zc.get(f"extrap_synth_hicpxt_{p}y") == 1 else ""
        add("points morts", f"pilier ZC synthétique {p} ans", v, "% annuel", d, f"{PRICES} ; {FIXINGS}",
            note(late(d, asof, "linkers"), unchecked(v, (weight[p] > 0).any()), reason, flat))

    # 2. portage
    clean = raw["linkers"][raw["linkers"]["item"] == "KCP"].set_index(["date", "isin"])["value"]
    rate = raw["estr"].sort_values("date").tail(1)
    issued = issuer_fixings(origin, asof, fixings)
    for r in bonds.itertuples(index=False):
        bp, detail = np.nan, "vide : aucun taux €STR"
        if len(rate):
            r_pct, r_day = rate["value"].iloc[0], rate["date"].iloc[0]
            stale = late(r_day, asof, "estr")
            try:
                bp, price, h = carry(r.isin, r.date, clean[r.date, r.isin], r_pct, *issued)
                detail = note(f"en prix {price:+.3f}, horizon {h.date()}, €STR {r_pct:.3f} % du {r_day.date()}",
                              stale and f"€STR {stale}")
            except KeyError as ex:
                m = ex.args[0]
                detail = "vide : " + (f"fixing {m:%Y-%m} indisponible dans la base de l'émetteur" if m in origin.index
                                      else why_missing(m, cal, asof))
        add("portage 1 mois", label[r.isin], bp, "bp de rendement réel", r.date,
            f"{PRICES} ; {FIXINGS} ; €STR BCE (approxime le repo)", note(late(r.date, asof, "linkers"), unchecked(bp, pd.isna(r.ren)), detail))

    # 3. saisonnalité
    d = bl["date"].max()
    used = fix[:known(d)].index[-1]
    lns = 100 * B.seasonal_logs(fix, used)
    for name, v in ((f"facteur de {MONTHS[asof.month - 1]}", lns[asof.month]),
                    (f"variation de {MONTHS[asof.month - 1]}", lns[asof.month] - lns[(asof.month - 2) % 12 + 1])):
        add("saisonnalité", name, v, "% (log)", origin.loc[used, "at"], FIXINGS,
            note(f"5 ans de variations jusqu'à {used:%Y-%m}", seasonal_gap(d)))
    for r in bonds.itertuples(index=False):
        add("saisonnalité", f"effet sur {label[r.isin]}", 100 * (r.b_sa - r.b_raw), "bp de point mort", r.date,
            f"{PRICES} ; {FIXINGS}", note(late(r.date, asof, "linkers"), seasonal_gap(r.date)))

    # 4. fixings
    last, o = origin.index[-1], origin.iloc[-1]
    out = cal[(cal["release"] == "final") & (cal["at"] <= asof) & (cal["month"] > last)]
    add("fixings", f"dernier HICPxT définitif, {last:%Y-%m}", float(o["value"]), f"indice, base {o['base']}", o["at"], FIXINGS,
        note(*(f"EN RETARD : {why_missing(m, cal, asof)}" for m in out["month"])))
    for r in cal[cal["at"] > asof].head(3).itertuples(index=False):
        kind = "définitif" if r.release == "final" else "flash"
        add("fixings", f"prochain {kind}, {r.month:%Y-%m}", (r.at.date() - asof.date()).days, "jours", r.at,
            "Eurostat (HICPXT_EA_calendar.csv)", f"parution prévue à {r.at:%H:%M} (Paris)")
    t = pd.DataFrame(rows).reindex(columns=COLUMNS)
    t["date"] = [x if pd.isna(x) or x.tzinfo else x.tz_localize(PARIS) for x in t["date"]]
    return t


def _validate_estr(rates: pd.DataFrame) -> None:
    if "date" not in rates or rates["date"].isna().any() or rates["date"].duplicated().any():
        raise RuntimeError("€STR : date absente ou en double")
    if "value" not in rates or not np.isfinite(rates["value"].to_numpy()).all():
        raise RuntimeError("€STR : taux absent ou non fini")


def _fetch_estr() -> pd.DataFrame:
    df = B._ecb_csv(f"https://data-api.ecb.europa.eu/service/data/EST/{ESTR_KEY}", detail="dataonly")
    rates = pd.DataFrame({"date": pd.to_datetime(df["TIME_PERIOD"]), "value": df["OBS_VALUE"].astype(float)}).dropna()
    _validate_estr(rates)
    return rates


def load_raw(refresh: bool = False, asof: pd.Timestamp | None = None) -> dict[str, pd.DataFrame]:
    """Avec refresh, télécharger les sources Bundesbank et les sources BCE en retard à asof."""
    asof = parse_asof(None) if asof is None else asof.tz_convert(PARIS)
    fetchers = {"linkers": B._fetch_linkers, "bbk_sv": B._fetch_bbk_sv, "ecb_sv": B._fetch_ecb_sv, "estr": _fetch_estr}
    raw = {}
    for name, path in FILES.items():
        if path.exists():
            if not refresh:
                raw[name] = pd.read_parquet(path)
                continue
            try:
                cached = pd.read_parquet(path)
                if name == "estr":
                    _validate_estr(cached)
            except (OSError, ValueError, RuntimeError):
                cached = None
            if cached is not None and not cached.empty and "date" in cached:
                raw[name] = cached
                if name in SKIP_IF_CURRENT and (cached["date"] == last_due(asof, HOUR[name])).any():
                    continue
        try:
            df = fetchers[name]()
            if df.empty:
                raise RuntimeError("téléchargement vide")
            path.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(path, index=False)
            raw[name] = df
        except (requests.RequestException, RuntimeError) as e:
            if name not in raw:
                raise RuntimeError(f"{name} : ni téléchargement ({type(e).__name__}) ni cache") from e
            print(f"{name} : téléchargement échoué ({type(e).__name__}), cache conservé", file=sys.stderr)
    return raw


def parse_asof(text: str | None) -> pd.Timestamp:
    if text is None:
        return pd.Timestamp.now(PARIS)
    t = pd.Timestamp(text)
    if len(text) == 10:  # date seule : tout ce qui est paru avant minuit, minuit exclu
        t += pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
    return t.tz_localize(PARIS) if t.tzinfo is None else t.tz_convert(PARIS)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.daily_sheet", description="Fiche inflation du matin.")
    ap.add_argument("--asof", type=parse_asof, default=None, help="AAAA-MM-JJ (fin du jour) ou AAAA-MM-JJTHH:MM, Paris")
    ap.add_argument("--refresh", action="store_true", help="actualise les sources sauf celles de la BCE déjà à jour")
    a = ap.parse_args(argv)
    asof = a.asof or parse_asof(None)
    try:
        t = sheet(asof, load_raw(refresh=a.refresh, asof=asof))
    except (RuntimeError, ValueError) as e:
        print(f"erreur : {e}", file=sys.stderr)
        return 1
    print(f"Fiche inflation arrêtée au {asof:%Y-%m-%d %H:%M %Z} ; dernier jour TARGET clos : {last_due(asof).date()}")
    for bloc, g in t.groupby("bloc", sort=False):
        empty = [c for c in ("z", "signal") if g[c].isna().all()]
        g = g.drop(columns=["bloc", *empty]).assign(date=["" if pd.isna(x) else f"{x:%Y-%m-%d}" for x in g["date"]])
        print(f"\n## {bloc}\n" + g.to_string(index=False, na_rep="", float_format=lambda v: f"{v:.3f}"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
