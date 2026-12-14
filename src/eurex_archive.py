"""Archive quotidienne, en ajout seul, des données publiques qui s'effacent : Eurex ne garde que ≈ 53 séances de
settlements et les paniers des contrats cotés, BBSSY ne garde que les titres vivants.

Une séance = un dossier `<racine>/<AAAA-MM-JJ>/` avec les réponses brutes des sources, telles que servies :
- `eurex_cf.csv` : table Eurex des titres livrables et facteurs de conversion (tous contrats) ;
- `eurex_settle_<contrat>.json` : statistiques Eurex de la séance (settlement `dSettle` par livraison), pour Schatz,
  Bobl, Bund, Buxl, Euro-OAT (FOAT), Euro-BTP long (FBTP) et court (FBTS), Euro-Bono (FBON) ;
- `bbssy.csv` : prix clean, sale et rendement BBSSY (`D.KCP+KDP+REN.EUR...A`) des WINDOW derniers jours ;
- `estr.csv` : €STR des WINDOW derniers jours (publié le jour ouvré suivant).
`<racine>/manifest.csv` : une ligne par fichier (séance, fichier, sha256, octets, fetched_at UTC), jamais réécrite.
Un fichier déjà au manifeste n'est ni retéléchargé ni réécrit ; les fichiers archivés sont en lecture seule.
Racine : $HSC_ARCHIVE_DIR, sinon ~/Data/hsc-archive (hors de tout worktree git).

Usage : python -m src.eurex_archive {daily|check|verify}
- daily  : archive la dernière séance Eurex, plus les settlements des séances encore servies et absentes ; code 1 et
           source nommée si une source échoue (les autres sont gardées, une relance ne reprend que le manquant).
- check  : facteurs de conversion de la dernière table archivée recalculés à 1e-6 (formules Eurex).
- verify : sha256 de chaque fichier contre le manifeste.
Protocole du test qui lira cette archive : `docs/rfq-hedge-real-futures.md`.
"""
from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import sys
from pathlib import Path

import pandas as pd

from src import breakeven as B
from src import bund_futures as F
from src.panel import target_holidays

ROOT_ENV = "HSC_ARCHIVE_DIR"
# identifiants de l'API eurex.com, lus dans le champ productId des pages produit (2026-12-14)
PRODUCTS = {**F.PRODUCTS, "FOAT": 34684, "FBTP": 34680, "FBTS": 42076, "FBON": 34690}
SEMI = {"FBTP", "FBTS"}   # BTP : coupon semestriel, formule Eurex propre
BBSSY_KEY = "D.KCP+KDP+REN.EUR...A"
WINDOW = 10               # jours calendaires de BBSSY et d'€STR par séance : couvre un week-end long et un jour manqué
COLS = ["session", "file", "sha256", "bytes", "fetched_at"]
HOLIDAYS = frozenset(target_holidays(1999, 2080))


def root() -> Path:
    return Path(os.environ.get(ROOT_ENV) or Path.home() / "Data" / "hsc-archive")


def manifest(r: Path) -> pd.DataFrame:
    p = r / "manifest.csv"
    if not p.exists():
        return pd.DataFrame(columns=COLS)
    m = pd.read_csv(p, dtype={"session": str, "sha256": str})
    # ligne coupée par une coupure de courant : ignorée, son fichier sera revérifié et réenregistré
    return m[m["fetched_at"].notna() & (m["sha256"].str.len() == 64)]


def _fsync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _store(r: Path, session: str, name: str, data: bytes) -> str | None:
    """Écrit le fichier s'il n'existe pas (lien atomique, jamais d'écrasement) puis sa ligne de manifeste."""
    p = r / session / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():  # arrêt entre l'écriture et le manifeste : même contenu = on l'enregistre, sinon on refuse
        if _sha(p.read_bytes()) != _sha(data):
            return "existe déjà avec un autre contenu, non réécrit"
    else:
        tmp = p.with_name(f".{name}.{os.getpid()}.tmp")
        try:
            tmp.write_bytes(data)
            _fsync(tmp)  # sur disque avant d'être visible : jamais de fichier archivé tronqué
            os.link(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
    p.chmod(0o444)
    m = r / "manifest.csv"
    line = f"{session},{name},{_sha(data)},{len(data)},{pd.Timestamp.now(tz='UTC').isoformat(timespec='seconds')}\n"
    head = m.read_bytes()[-1:] if m.exists() else b""
    with open(m, "a") as f:
        f.write((",".join(COLS) + "\n" if not head else "" if head == b"\n" else "\n") + line)
        f.flush()
        os.fsync(f.fileno())
    return None


def archive(r: Path, session: str, fetchers: dict) -> list[str]:
    """Archive chaque fichier absent du manifeste pour cette séance ; rend les échecs « fichier : raison »."""
    done = set(manifest(r).query("session == @session")["file"])
    failed = []
    for name, fetch in fetchers.items():
        if name in done:
            continue
        try:
            err = _store(r, session, name, fetch())
        except Exception as e:  # toute source ou écriture en échec est nommée, les autres continuent
            err = f"{type(e).__name__} {e}"
        if err:
            failed.append(f"{name} : {err}")
    return failed


# ---------------------------------------------------------------- sources
def _bytes(url: str, params: dict | None = None, headers: dict | None = None) -> bytes:
    r = B._get(url, params, headers)
    r.raise_for_status()
    return r.content


def _stats(contract: str, day: pd.Timestamp) -> bytes:
    return _bytes(F.STATS.format(pid=PRODUCTS[contract]), {"filtertype": "overview", "busdate": day.strftime("%Y%m%d")})


def check_settle(raw: bytes) -> bytes:
    if not any(x.get("dSettle") for x in json.loads(raw)["dataRows"]):
        raise ValueError("aucun settlement dans la réponse")
    return raw


def _check_cf(raw: bytes) -> bytes:
    if missing := set(PRODUCTS) - set(F.factors(io.BytesIO(raw))["contract"]):
        raise ValueError(f"contrats absents de la table : {sorted(missing)}")
    return raw


def _check_csv(raw: bytes) -> bytes:
    if b"TIME_PERIOD" not in raw.split(b"\n", 1)[0] or raw.count(b"\n") < 2:
        raise ValueError("réponse sans observation")
    return raw


def sessions() -> list[pd.Timestamp]:
    """Séances qu'Eurex sert encore (≈ 53), la plus récente d'abord."""
    if not (days := json.loads(_stats("FGBL", pd.Timestamp.today()))["header"]["tradingDates"]):
        raise ValueError("aucune séance servie")
    return sorted((pd.to_datetime(d, format="%d-%m-%Y %H:%M").normalize() for d in days), reverse=True)


def settles(session: pd.Timestamp) -> dict:
    return {f"eurex_settle_{k}.json": (lambda k=k: check_settle(_stats(k, session))) for k in PRODUCTS}


def snapshot(session: pd.Timestamp) -> dict:
    start = (pd.Timestamp.today() - pd.Timedelta(days=WINDOW)).strftime("%Y-%m-%d")
    sdmx = {"Accept": "application/vnd.sdmx.data+csv;version=1.0.0"}
    return {"eurex_cf.csv": lambda: _check_cf(_bytes(F.CF_CSV)), **settles(session),
            "bbssy.csv": lambda: _check_csv(_bytes(B.BBK.format(flow="BBSSY", key=BBSSY_KEY), {"startPeriod": start}, sdmx)),
            "estr.csv": lambda: _check_csv(_bytes(F.ESTR, {"format": "csvdata", "startPeriod": start}))}


# ---------------------------------------------------------------- facteurs de conversion
def _delay(d: pd.Timestamp, holidays) -> int:
    """Jours entre la date de paiement prévue et la date de valeur effective (jour ouvré TARGET suivant)."""
    v = d
    while v.weekday() >= 5 or v in holidays:
        v += pd.Timedelta(days=1)
    return (v - d).days


def conversion_factor_semi(c: float, mat: pd.Timestamp, dd: pd.Timestamp, nc: float, holidays=HOLIDAYS) -> float:
    """Formule Eurex « Conversion factor calculation for Euro-BTP Futures bonds » (coupon semestriel, cf = 2) :
    https://www.eurex.com/resource/blob/4611856/57b04210c9b57af0dacc099ae9e61cdc/data/conversion-factor-calculation-FBTP-bonds.pdf
    Chaque flux est actualisé jusqu'à sa date de valeur effective (report si la date prévue est un jour férié)."""
    # shortcut: premier coupon supposé régulier (LCD = NCD − 1 période) ; un BTP dont le premier coupon tombe après la
    # livraison demande le début des intérêts, absent de BBSSY : `check` le montre par un écart, coder alors la date.
    k = 0
    while mat - pd.DateOffset(months=6 * (k + 1)) > dd:
        k += 1
    ncd = mat - pd.DateOffset(months=6 * k)
    n1, n2 = ncd - pd.DateOffset(months=6), ncd - pd.DateOffset(months=12)
    de = (n1 - dd).days
    act1 = (ncd - n1).days if de < 0 else (n1 - n2).days
    v = 1 + nc / 100

    def disc(i: int, d: pd.Timestamp) -> float:  # exposant i / cf + delay / (cf × jours de la période)
        return v ** -(i / 2 + _delay(d, holidays) / (2 * (d + pd.DateOffset(months=6) - d).days))

    # dates prévues comptées depuis l'échéance : une échéance au 31/08 garde ses coupons au 31/08 et au 28-29/02
    flows = sum(c / 200 * disc(i, mat - pd.DateOffset(months=6 * (k - i))) for i in range(k + 1)) + disc(k, mat)
    return v ** -((1 + de / act1) / 2) * flows - round(c / 200 * -de / act1, 7)


def factor(contract: str, c: float, mat: pd.Timestamp, dd: pd.Timestamp, irregular: tuple | None = None) -> float:
    """Coupon notionnel 6 % pour FOAT, FBTP, FBTS et FBON (spécifications de contrat Eurex), 4 % pour le Buxl."""
    if contract in SEMI:
        return conversion_factor_semi(c, mat, dd, 6.0)
    return F.conversion_factor(c, mat, dd, F.notional(contract), irregular)


def bbssy_prices(path: Path) -> pd.DataFrame:
    """date, isin, clean, dirty depuis un `bbssy.csv` archivé (comme `bund_futures fetch`)."""
    raw = pd.read_csv(path, sep=";", dtype=str, encoding="utf-8-sig")
    raw["OBS_VALUE"] = pd.to_numeric(raw["OBS_VALUE"], errors="coerce")
    px = raw.dropna(subset=["OBS_VALUE"]).pivot_table(index=["TIME_PERIOD", "BBK_SEIS_ISIN"], columns="BBK_SEIS_ITEM",
                                                      values="OBS_VALUE").reset_index()
    return pd.DataFrame({"date": pd.to_datetime(px["TIME_PERIOD"]), "isin": px["BBK_SEIS_ISIN"], "clean": px["KCP"],
                         "dirty": px["KDP"]})


# ---------------------------------------------------------------- commandes
def cmd_daily() -> int:
    r = root()
    r.mkdir(parents=True, exist_ok=True)
    with open(r / ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"échec : une autre exécution tient {r / '.lock'}", file=sys.stderr)
            return 1
        try:
            ss = sessions()
        except Exception as e:
            print(f"échec : liste des séances Eurex ({type(e).__name__} {e})", file=sys.stderr)
            return 1
        n0, failed = len(manifest(r)), []
        for s, fetchers in [(ss[0], snapshot(ss[0]))] + [(s, settles(s)) for s in ss[1:]]:
            failed += [f"{s.date()} {x}" for x in archive(r, str(s.date()), fetchers)]
    m = manifest(r)
    print(f"séance {ss[0].date()} ; {len(m) - n0} fichier(s) ajouté(s) ; archive {r} : {len(m)} fichiers, "
          f"{m['session'].nunique()} séances ({m['session'].min()} → {m['session'].max()})")
    for x in failed:
        print(f"échec : {x}", file=sys.stderr)
    return 1 if failed else 0


def cmd_check() -> int:
    """Facteurs de la dernière table archivée, contrats archivés, contre la formule Eurex de chaque contrat."""
    r = root()
    m = manifest(r)
    if (cf := m[m["file"] == "eurex_cf.csv"]).empty:
        print(f"aucune table de facteurs dans {r} — lancer `python -m src.eurex_archive daily`", file=sys.stderr)
        return 1
    s = cf["session"].max()
    fx = F.factors(r / s / "eurex_cf.csv")
    fx = fx[fx["contract"].isin(PRODUCTS)].copy()
    px = m[m["file"] == "bbssy.csv"]["session"]
    # premiers coupons irréguliers des Bund lus dans le couru BBSSY (aucun prix BBSSY pour OAT, BTP, Bono)
    st = F.starts(fx, bbssy_prices(r / px.max() / "bbssy.csv")) if len(px) else {}
    fx["mine"] = [factor(x.contract, x.coupon, x.maturity, x.delivery, st.get(x.isin)) for x in fx.itertuples()]
    fx["err"] = (fx["mine"] - fx["cf"]).abs()
    print(f"Table Eurex de la séance {s}, recalculée :")
    print(fx.groupby("contract")["err"].agg(n="size", max_err="max", ok=lambda e: (e < 1e-6).sum()).to_string())
    if (bad := fx[fx["err"] >= 1e-6]).size:
        print(bad[["contract", "delivery", "isin", "coupon", "maturity", "cf", "mine", "err"]].to_string(index=False))
    return 0 if fx["err"].max() < 1e-6 else 1


def cmd_verify() -> int:
    r = root()
    m = manifest(r)
    bad = [f"{x.session}/{x.file}" for x in m.itertuples()
           if not (p := r / x.session / x.file).exists() or _sha(p.read_bytes()) != x.sha256]
    print(f"{len(m) - len(bad)}/{len(m)} fichiers conformes au manifeste de {r}")
    for b in bad:
        print(f"différent ou absent : {b}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    cmds = {"daily": cmd_daily, "check": cmd_check, "verify": cmd_verify}
    if sys.argv[1:] not in [[c] for c in cmds]:
        print(f"usage: python -m src.eurex_archive {{{'|'.join(cmds)}}}", file=sys.stderr)
        sys.exit(2)
    sys.exit(cmds[sys.argv[1]]())
