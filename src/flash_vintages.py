"""Vraies valeurs flash du HICP zone euro (headline, core, énergie) — L3-bis.

Source : communiqués « Euro indicators » d'Eurostat,
``https://ec.europa.eu/eurostat/web/products-euro-indicators/w/2-DDMMYYYY-ap`` où DDMMYYYY
est la date de publication du flash. Réutilisation autorisée (décision 2011/833/UE),
source : Eurostat.

Usage
-----
    uv run python -m src.flash_vintages fetch   # collecte polie (1 req/s), cache brut
    uv run python -m src.flash_vintages build   # → data/processed/hicp_flash_vintages.parquet
    uv run python -m src.flash_vintages check   # écart flash − final (Eurostat prc_hicp_minr)

Dates candidates : date de règle du calendrier data-macro (`rule_flash_ea`), puis ±1, ±2,
±3, +4 jours ouvrés TARGET ; pour chaque date, suffixes `-ap` puis `-bp/-cp/-dp` (si `-ap` est
un autre communiqué du même jour, ex. PIB flash). Une date fausse renvoie HTTP 200 avec une autre page (« EU Login »,
PIB…) : une page n'est acceptée que si son titre parle d'inflation de la zone euro et si
son mois de référence (cité dans le texte, sinon déduit de la date de publication) est
le mois visé.

Deux formats :
- pages anciennes (≈ 2012-2023 migrées) : seul le titre est servi (« Euro area inflation
  estimated at 2.2% ») → headline seulement, core/énergie NaN (`parse_status='title_only'`) ;
- pages récentes : texte + tableau des composantes, colonne flash suffixée « e » →
  headline, core (« energy, food, alcohol & tobacco » exclus) et énergie (`ok`).

Cache : un fichier par URL testée dans ``data/raw/eurostat_flash/`` (``<slug>.html.gz`` si
HTTP 200, ``<slug>.http<code>`` sinon) ; une URL en cache n'est jamais redemandée.
Quota : en-têtes `X-Rate-Limit-Remaining` / `Retry-After` respectés (voir `Fetcher`) ;
HTTP 403, page anti-bot ou durée > 6 h → arrêt, exit 2.
"""

from __future__ import annotations

import gzip
import re
import sys
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from src import data_macro as dm

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "eurostat_flash"
VINTAGES_PARQUET = ROOT / "data" / "processed" / "hicp_flash_vintages.parquet"
REPORT_DIR = ROOT / "data" / "work" / "data-flash"
COVERAGE_MD = REPORT_DIR / "coverage.md"
CHECK_MD = REPORT_DIR / "check.md"

URL = "https://ec.europa.eu/eurostat/web/products-euro-indicators/w/{slug}"
HEADERS = {"User-Agent": "hicp-research/0.1"}
TIMEOUT = 60
MIN_INTERVAL = 1.0           # secondes entre deux requêtes réseau (jamais de parallélisme)
BDAY_OFFSETS = [0, 1, -1, 2, -2, 3, -3, 4]   # en jours ouvrés TARGET ; +4 : flash d'octobre 2027
SUFFIXES = ["ap", "bp", "cp", "dp"]       # plusieurs communiqués le même jour (ex. PIB flash)
STOP_AFTER_MISSES = 12       # mois consécutifs introuvables (en remontant le temps) → arrêt
BACKOFF_START = 60.0         # s ; doublé à chaque attente sans Retry-After
BACKOFF_CAP = 900.0          # 15 min
MAX_HOURS = float("inf")     # plafond de durée (levé le 2026-11-30 : on suit le débit Eurostat)
FIRST_REF = pd.Timestamp("2012-01-01")  # périmètre : rien trouvé avant 2012-11 au round 1
PROGRESS_EVERY = 20          # point d'étape dans fetch.log tous les n communiqués trouvés
MAX_GAP_PP = 0.3

COLUMNS = ["ref_period", "release_date", "headline_yoy", "core_yoy", "energy_yoy",
           "source_url", "parse_status"]
SERIES = {"headline_yoy": "hicp_ea_final_headline", "core_yoy": "hicp_ea_final_core",
          "energy_yoy": "hicp_ea_final_energy"}

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}


class FetchBlocked(RuntimeError):
    """403, page anti-bot ou durée > MAX_HOURS : on s'arrête sans contourner."""


# ---------------------------------------------------------------------------
# Cache et réseau
# ---------------------------------------------------------------------------
def slug(d: pd.Timestamp, suffix: str = "ap") -> str:
    return f"2-{pd.Timestamp(d):%d%m%Y}-{suffix}"


def url_for(d: pd.Timestamp, suffix: str = "ap") -> str:
    return URL.format(slug=slug(d, suffix))


def _cached(s: str) -> tuple[bool, str | None]:
    """(en cache ?, html ou None si la réponse en cache est un échec HTTP)."""
    gz = RAW_DIR / f"{s}.html.gz"
    if gz.exists():
        return True, gzip.decompress(gz.read_bytes()).decode("utf-8", errors="replace")
    if any(RAW_DIR.glob(f"{s}.http*")):
        return True, None
    return False, None


def is_cloudflare(html: str) -> bool:
    low = html[:5000].lower()
    return "just a moment" in low or "cf-browser-verification" in low or "challenge-platform" in low


def _header_seconds(headers, name: str) -> float | None:
    """Valeur numérique d'en-tête (secondes ou date HTTP pour Retry-After) ; None si absente/illisible."""
    v = headers.get(name)
    if v is None:
        return None
    try:
        return max(0.0, float(v))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(v)
        return max(0.0, (dt - pd.Timestamp.now(tz=dt.tzinfo).to_pydatetime()).total_seconds())
    except (TypeError, ValueError):
        return None


def _log(msg: str) -> None:
    print(f"[{pd.Timestamp.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


class Fetcher:
    """Récupère une page : cache d'abord, réseau seulement si `network`.

    Quota Eurostat annoncé par en-têtes : `X-Rate-Limit-Remaining` ≤ 1 ou HTTP 429 →
    attente de `Retry-After` s'il est présent, sinon backoff 60 → 120 → 240 … s plafonné
    à 15 min, puis reprise (la requête refusée par un 429 est rejouée, jamais mise en
    cache). La fenêtre observée (épuisement → quota rétabli) est journalisée.
    `session`, `sleep`, `clock` et `log` sont injectables (tests sans réseau).
    """

    def __init__(self, network: bool, session=None, sleep=time.sleep, clock=time.monotonic, log=_log):
        self.network = network
        self.session = session if session is not None else (requests.Session() if network else None)
        self.sleep, self.clock, self.log = sleep, clock, log
        self.n_net = 0
        self.n_cache = 0
        self._last = -1e18
        self.started = clock()
        self.backoff_k = 0
        self.exhausted_at: float | None = None
        self.windows: list[float] = []
        self.quota_max: int | None = None
        self.waits: list[float] = []

    # -- quota --------------------------------------------------------------
    def _wait_seconds(self, headers) -> float:
        ra = _header_seconds(headers, "Retry-After")
        if ra is not None:
            return ra
        w = min(BACKOFF_START * 2 ** self.backoff_k, BACKOFF_CAP)
        self.backoff_k += 1
        return w

    def _pause(self, reason: str, headers) -> None:
        if self.exhausted_at is None:
            self.exhausted_at = self.clock()
        w = self._wait_seconds(headers)
        if self.clock() + w - self.started > MAX_HOURS * 3600:
            raise FetchBlocked(f"durée de collecte > {MAX_HOURS:.0f} h ({reason}, attente {w:.0f} s)")
        self.log(f"quota : {reason} → attente {w:.0f} s")
        self.waits.append(w)
        self.sleep(w)

    def _note_remaining(self, remaining: float | None) -> None:
        if remaining is None:
            return
        self.quota_max = max(int(remaining), self.quota_max or 0)
        if self.exhausted_at is not None and remaining > 1:
            win = self.clock() - self.exhausted_at
            self.windows.append(win)
            self.log(f"quota rétabli (Remaining={int(remaining)}) : fenêtre observée {win:.0f} s "
                     f"(borne haute, pas d'attente)")
            self.exhausted_at = None
            self.backoff_k = 0

    def request(self, url: str):
        """GET poli : 1 req/s, quota respecté ; renvoie la réponse finale (≠ 429)."""
        while True:
            if self.clock() - self.started > MAX_HOURS * 3600:
                raise FetchBlocked(f"durée de collecte > {MAX_HOURS:.0f} h")
            wait = MIN_INTERVAL - (self.clock() - self._last)
            if wait > 0:
                self.sleep(wait)
            self._last = self.clock()
            resp = self.session.get(url, headers=HEADERS, timeout=TIMEOUT)
            self.n_net += 1
            remaining = _header_seconds(resp.headers, "X-Rate-Limit-Remaining")
            if resp.status_code == 429 or resp.status_code >= 500:
                self._pause(f"HTTP {resp.status_code} (Remaining={remaining})", resp.headers)
                continue
            self._note_remaining(remaining)
            if resp.status_code == 403:
                raise FetchBlocked(f"HTTP 403 sur {url}")
            if remaining is not None and remaining <= 1:
                self._pause(f"Remaining={int(remaining)}", resp.headers)
            return resp

    def get(self, d: pd.Timestamp, suffix: str = "ap") -> str | None:
        s = slug(d, suffix)
        hit, html = _cached(s)
        if hit:
            self.n_cache += 1
            return html
        if not self.network:
            return None
        resp = self.request(URL.format(slug=s))
        if resp.status_code != 200:
            (RAW_DIR / f"{s}.http{resp.status_code}").write_text(resp.url + "\n")
            return None
        if is_cloudflare(resp.text):
            raise FetchBlocked(f"page anti-bot sur {s}")
        (RAW_DIR / f"{s}.html.gz").write_bytes(gzip.compress(resp.content))
        return resp.text


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
class _Text(HTMLParser):
    BLOCK = {"p", "div", "tr", "br", "li", "h1", "h2", "h3", "h4", "td", "th", "span", "title"}

    def __init__(self):
        super().__init__()
        self.out: list[str] = []
        self.skip = 0
        self.titles: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag == "title":
            self._in_title = True
            self.titles.append("")
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        if tag == "title":
            self._in_title = False
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.titles[-1] += data
        if not self.skip:
            self.out.append(data)


def _norm(s: str) -> str:
    s = s.replace("\xa0", " ").replace("−", "-").replace("‑", "-").replace("–", "-")
    return re.sub(r"[ \t]+", " ", s)


def html_lines(html: str) -> tuple[str, list[str]]:
    p = _Text()
    p.feed(html)
    title = _norm(p.titles[0]).strip() if p.titles else ""
    lines = [ln.strip() for ln in _norm("".join(p.out)).split("\n")]
    return title, [ln for ln in lines if ln]


NUM = r"-?\d+(?:[.,]\d+)?"


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def headline_from_title(title: str) -> float | None:
    m = re.search(rf"({NUM})\s?%", title)
    return _num(m.group(1)) if m else None


def is_flash_title(title: str) -> bool:
    low = title.lower()
    return "inflation" in low and "euro area" in low and "eu login" not in low


def ref_from_release_date(rd: pd.Timestamp) -> pd.Timestamp | None:
    """Flash publié fin de m (jour ≥ 24) ou début de m+1 (jour ≤ 10) ; sinon ambigu."""
    rd = pd.Timestamp(rd)
    if rd.day >= 24:
        return rd.normalize().replace(day=1)
    if rd.day <= 10:
        return (rd.normalize().replace(day=1) - pd.DateOffset(months=1))
    return None


def ref_from_text(lines: list[str]) -> pd.Timestamp | None:
    for ln in lines[:400]:
        m = re.search(r"flash estimate\s*[-:]\s*([A-Za-z]+)\s+(\d{4})", ln, re.I)
        if m and m.group(1).lower() in MONTHS:
            return pd.Timestamp(int(m.group(2)), MONTHS[m.group(1).lower()], 1)
    for ln in lines:
        m = re.search(rf"inflation is expected to be {NUM}% in ([A-Za-z]+) (\d{{4}})", ln, re.I)
        if m and m.group(1).lower() in MONTHS:
            return pd.Timestamp(int(m.group(2)), MONTHS[m.group(1).lower()], 1)
    return None


def _row_flash_value(lines: list[str], start: int, weights: bool = False) -> float | None:
    """Valeur flash du taux annuel après la ligne libellé.

    Ancien format : 1re valeur suffixée « e ». Format avec colonne « Weights » (pages récentes) :
    la 1re valeur est le poids (‰, ex. 1000.0e) → le taux annuel est l'avant-dernière valeur
    de la ligne (la dernière est le taux mensuel).
    """
    toks: list[str] = []
    for ln in lines[start + 1:start + 16]:
        if not re.fullmatch(rf"{NUM}(?:\s?e?r?)?|:", ln):
            break
        toks.append(ln)
    if weights:
        if len(toks) < 3:
            return None
        m = re.fullmatch(rf"({NUM})\s?e?r?", toks[-2])
        return _num(m.group(1)) if m else None
    for ln in toks:
        m = re.fullmatch(rf"({NUM})\s?e", ln)
        if m:
            return _num(m.group(1))
    return None


def table_values(lines: list[str]) -> dict[str, float | None]:
    """Headline / core / énergie du 1er tableau « Euro area annual inflation and its components »."""
    try:
        t0 = next(i for i, ln in enumerate(lines) if "inflation and its components" in ln.lower())
    except StopIteration:
        return {}
    out: dict[str, float | None] = {}
    weights = any(ln.lower().startswith("weights") for ln in lines[t0:t0 + 15])
    for i in range(t0, min(len(lines), t0 + 300)):
        ln = lines[i]
        low = ln.lower()
        if "headline_yoy" not in out and low == "all-items hicp":
            out["headline_yoy"] = _row_flash_value(lines, i, weights)
        elif "core_yoy" not in out and re.fullmatch(r"energy, food, alcohol (?:&|and) tobacco", low):
            out["core_yoy"] = _row_flash_value(lines, i, weights)
        elif "energy_yoy" not in out and ln == "Energy":
            out["energy_yoy"] = _row_flash_value(lines, i, weights)
        if len(out) == 3:
            break
    return out


@dataclass
class Parsed:
    valid: bool            # communiqué flash HICP EA (titre « inflation » + « euro area »)
    reason: str
    title: str = ""
    ref_period: pd.Timestamp | None = None
    headline_yoy: float = np.nan
    core_yoy: float = np.nan
    energy_yoy: float = np.nan
    parse_status: str = "fail"


def parse_page(html: str | None, release_date: pd.Timestamp) -> Parsed:
    if html is None:
        return Parsed(False, "http_error")
    title, lines = html_lines(html)
    if not is_flash_title(title):
        return Parsed(False, "not_inflation", title)
    ref_txt = ref_from_text(lines)
    ref_date = ref_from_release_date(release_date)
    ref = ref_txt or ref_date
    if ref is None:
        return Parsed(False, "ref_ambiguous", title)
    p = Parsed(True, "ok", title, ref)
    tv = table_values(lines)
    head = tv.get("headline_yoy")
    if head is None:
        head = headline_from_title(title)
    if head is None:  # 1er paragraphe
        for ln in lines:
            m = re.search(rf"inflation is (?:expected|estimated) to be ({NUM})%", ln, re.I)
            if m:
                head = _num(m.group(1))
                break
    if head is None:
        p.parse_status = "fail"
        return p
    p.headline_yoy = head
    p.core_yoy = tv.get("core_yoy") if tv.get("core_yoy") is not None else np.nan
    p.energy_yoy = tv.get("energy_yoy") if tv.get("energy_yoy") is not None else np.nan
    p.parse_status = "ok" if np.isfinite(p.core_yoy) and np.isfinite(p.energy_yoy) else "title_only"
    return p


# ---------------------------------------------------------------------------
# Résolution mois par mois
# ---------------------------------------------------------------------------
def targets() -> pd.DataFrame:
    """Mois de référence visés et date de règle (calendrier data-macro)."""
    cal = dm.load_calendar()
    t = cal[(cal["indicator"] == "hicp_ea_flash_headline") & (cal["release_date"] >= dm.FIRST_RELEASE)]
    t = t[t["ref_period"] >= FIRST_REF]
    return t[["ref_period", "release_date"]].rename(columns={"release_date": "rule_date"}) \
        .sort_values("ref_period").reset_index(drop=True)


def candidate_dates(rule_date: pd.Timestamp) -> list[pd.Timestamp]:
    """Date de règle puis ±1, ±2, ±3, +4 jours ouvrés TARGET."""
    d0 = dm.BDAY.rollforward(pd.Timestamp(rule_date))
    return [d0 + k * dm.BDAY for k in BDAY_OFFSETS]


def resolve_month(ref: pd.Timestamp, rule_date: pd.Timestamp, fetcher: Fetcher) -> dict | None:
    """1er communiqué validé comme flash du mois `ref` ; None sinon.

    Pour chaque date : suffixe `-ap`, puis `-bp`, `-cp`, `-dp` seulement si `-ap` est un
    autre communiqué publié ce jour-là (une date sans communiqué renvoie « EU Login » ou
    une erreur : les autres suffixes n'existent pas non plus).
    """
    for d in candidate_dates(rule_date):
        for suf in SUFFIXES:
            hit, _ = _cached(slug(d, suf))
            if not hit and not fetcher.network:
                break
            p = parse_page(fetcher.get(d, suf), d)
            if p.valid and p.ref_period == pd.Timestamp(ref):
                return {"ref_period": pd.Timestamp(ref), "release_date": d, "headline_yoy": p.headline_yoy,
                        "core_yoy": p.core_yoy, "energy_yoy": p.energy_yoy,
                        "source_url": url_for(d, suf), "parse_status": p.parse_status}
            if p.reason == "http_error" or "eu login" in p.title.lower() or not p.title:
                break  # pas de communiqué ce jour-là sous ce suffixe → date suivante
    return None


def projected_hours(fetcher: Fetcher, months_done: int, months_left: int) -> float | None:
    """Durée totale projetée (h) une fois une fenêtre de quota observée ; None sinon."""
    if not fetcher.windows or not fetcher.quota_max or months_done == 0:
        return None
    req_per_month = fetcher.n_net / months_done
    rate = (fetcher.quota_max + 1) / max(fetcher.windows)       # requêtes / s
    elapsed = fetcher.clock() - fetcher.started
    return (elapsed + months_left * req_per_month / rate) / 3600


def collect(network: bool) -> tuple[pd.DataFrame, Fetcher, str]:
    """Parcourt les mois (≥ FIRST_REF) du plus récent au plus ancien ; arrêt après
    STOP_AFTER_MISSES ratés. Reprenable : tout ce qui est en cache est relu sans requête."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher(network)
    rows, misses, stop = [], 0, ""
    tg = targets().iloc[::-1]
    for i, t in enumerate(tg.itertuples(index=False)):
        if network and i and i % 12 == 0:
            ph = projected_hours(fetcher, i, len(tg) - i)
            fetcher.log(f"{i}/{len(tg)} mois, {fetcher.n_net} requêtes réseau, {fetcher.n_cache} cache hits"
                        + (f", durée projetée {ph:.1f} h" if ph is not None else ""))
            if ph is not None and ph > MAX_HOURS:
                stop = f"durée projetée {ph:.1f} h > {MAX_HOURS:.0f} h (fenêtre {max(fetcher.windows):.0f} s)"
                break
        r = resolve_month(t.ref_period, t.rule_date, fetcher)
        if r is None:
            misses += 1
            rows.append({"ref_period": t.ref_period, "release_date": pd.NaT, "headline_yoy": np.nan,
                         "core_yoy": np.nan, "energy_yoy": np.nan, "source_url": "",
                         "parse_status": "not_found"})
            if network and misses >= STOP_AFTER_MISSES:  # en cache seul : rien ne coûte
                stop = (f"arrêt après {STOP_AFTER_MISSES} mois consécutifs introuvables "
                        f"(dernier testé {t.ref_period:%Y-%m})")
                break
        else:
            misses = 0
            rows.append(r)
            n_found = sum(x["parse_status"] != "not_found" for x in rows)
            if network and n_found % PROGRESS_EVERY == 0:
                fetcher.log(f"étape : {n_found} trouvés / {i + 1} mois testés / mois atteint "
                            f"{t.ref_period:%Y-%m} ({fetcher.n_net} requêtes réseau)")
    df = pd.DataFrame(rows, columns=COLUMNS).sort_values("ref_period").reset_index(drop=True)
    return df, fetcher, stop


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------
def fetch() -> None:
    _log("début de collecte")
    try:
        df, f, stop = collect(network=True)
    except FetchBlocked as exc:
        _log(f"collecte arrêtée (pas de contournement) : {exc}")
        sys.exit(2)
    found = (df["parse_status"] != "not_found").sum()
    win = (f"fenêtres de quota observées : {', '.join(f'{w:.0f}' for w in f.windows)} s ; quota max vu {f.quota_max}"
           if f.windows else f"aucune fenêtre de quota observée (quota max vu {f.quota_max})")
    _log(f"fin : {f.n_net} requêtes réseau, {f.n_cache} cache hits ; {found}/{len(df)} mois trouvés ; "
         f"{len(f.waits)} attentes ({sum(f.waits):.0f} s) ; {win}" + (f" ; {stop}" if stop else ""))


def build() -> pd.DataFrame:
    df, f, stop = collect(network=False)
    if f.n_net:
        sys.exit("build ne doit faire aucune requête réseau")
    df = df[df["parse_status"] != "not_found"].reset_index(drop=True)
    if df.empty:
        sys.exit("aucun communiqué en cache — lancer `python -m src.flash_vintages fetch`")
    if df["ref_period"].duplicated().any() or df["release_date"].duplicated().any():
        sys.exit("doublons ref_period / release_date")
    VINTAGES_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(VINTAGES_PARQUET, index=False)
    write_coverage(df, stop)
    print(f"vintages flash : {len(df)} mois → {VINTAGES_PARQUET.relative_to(ROOT)} ; "
          f"rapport → {COVERAGE_MD.relative_to(ROOT)}")
    return df


def load_vintages() -> pd.DataFrame:
    if not VINTAGES_PARQUET.exists():
        raise FileNotFoundError("hicp_flash_vintages.parquet absent — lancer `python -m src.flash_vintages build`")
    return pd.read_parquet(VINTAGES_PARQUET)


def write_coverage(df: pd.DataFrame, stop: str) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    cal = dm.load_calendar()
    lines = ["# Couverture des flashs HICP EA (communiqués Eurostat)", "",
             f"Généré par `uv run python -m src.flash_vintages build`. Source : Eurostat, Euro indicators "
             f"(`{URL.format(slug='2-DDMMYYYY-ap')}`), réutilisation autorisée (décision 2011/833/UE).", ""]
    tab_rows, firsts = [], {}
    for col, ind in [("headline_yoy", "hicp_ea_flash_headline"), ("core_yoy", "hicp_ea_flash_core"),
                     ("energy_yoy", "hicp_ea_flash_energy")]:
        exp_all = cal[(cal["indicator"] == ind) & (cal["release_date"] >= dm.FIRST_RELEASE)]
        exp = exp_all[exp_all["ref_period"] >= FIRST_REF]
        n_out = len(exp_all) - len(exp)
        got = df[df[col].notna()]
        firsts[col] = got["ref_period"].min()
        for y, g in exp.groupby(exp["ref_period"].dt.year):
            n = got["ref_period"].dt.year.eq(y).sum()
            tab_rows.append({"année": y, "série": col, "trouvés": int(n), "attendus": len(g)})
        lines.append((f"- **{col}** : {int(got['ref_period'].isin(exp['ref_period']).sum())}/{len(exp)} mois ; "
                      f"1er mois couvert : {firsts[col]:%Y-%m}" if pd.notna(firsts[col]) else
                      f"- **{col}** : 0/{len(exp)} mois")
                     + (f" ; {n_out} mois avant {FIRST_REF:%Y-%m} hors périmètre (non collectés)" if n_out else ""))
    t = pd.DataFrame(tab_rows)
    piv = t.pivot_table(index="année", columns="série", values=["trouvés", "attendus"], aggfunc="sum")
    piv = pd.DataFrame({c: piv[("trouvés", c)].fillna(0).astype(int).astype(str) + "/"
                        + piv[("attendus", c)].fillna(0).astype(int).astype(str)
                        for c in ["headline_yoy", "core_yoy", "energy_yoy"]})
    piv.index.name = "année"
    st = df["parse_status"].value_counts().to_dict()
    lines += ["", f"parse_status : {st}.", ""]
    if stop:
        lines += [f"Collecte : {stop}. Aucune recherche sur un autre site.", ""]
    log = REPORT_DIR / "fetch.log"
    if log.exists():
        last = [ln for ln in log.read_text().splitlines() if "fin :" in ln or "arrêtée" in ln]
        if last:
            lines += ["Dernière collecte (`fetch.log`) : " + last[-1], ""]
    lines += [dm.md_table(piv), "",
              "## Notes", "",
              "- `title_only` : la page migrée ne contient que le titre du communiqué (pas de corps ni de PDF lié) ; "
              "seul le headline est disponible, core/énergie = NaN, mois de référence déduit de la date "
              "(jour ≥ 24 → mois m ; jour ≤ 10 → m−1).",
              "- `ok` : page au format récent, mois de référence lu dans le texte (« Flash estimate - <mois> »), "
              "valeurs = colonne suffixée « e » du tableau des composantes ; core = « All-items excluding energy, "
              "food, alcohol & tobacco ».",
              "- Dates testées : date de règle data-macro puis ±1, ±2, ±3, +4 jours ouvrés TARGET ; suffixes "
              "`-ap`, puis `-bp/-cp/-dp` quand `-ap` est un autre communiqué du même jour.", ""]
    COVERAGE_MD.write_text("\n".join(lines) + "\n")


def final_values() -> pd.DataFrame:
    """Valeurs finales publiées (Eurostat prc_hicp_minr, cache data-macro)."""
    parts = []
    for col, name in SERIES.items():
        parts.append(dm.build_indicator(dm.IND_BY_NAME[name]).set_index("ref_period")["actual"].rename(col))
    return pd.concat(parts, axis=1)


def compare(df: pd.DataFrame | None = None) -> pd.DataFrame:
    df = load_vintages() if df is None else df
    fin = final_values()
    out = []
    for col in SERIES:
        g = df[["ref_period", "release_date", col, "source_url"]].dropna(subset=[col])
        g = g.assign(series=col, flash=g[col], final=g["ref_period"].map(fin[col]))
        out.append(g[["series", "ref_period", "release_date", "flash", "final", "source_url"]])
    c = pd.concat(out, ignore_index=True)
    c["diff"] = (c["flash"] - c["final"]).round(2)
    return c


def check() -> int:
    c = compare()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for s, g in c.groupby("series", sort=False):
        g = g.dropna(subset=["final"])
        rows.append({"série": s, "n": len(g), "% écart = 0": round(100 * (g["diff"] == 0).mean(), 1),
                     "% |écart| ≤ 0.1": round(100 * (g["diff"].abs() <= 0.1 + 1e-9).mean(), 1),
                     "max |écart|": round(g["diff"].abs().max(), 2),
                     "moy. écart": round(g["diff"].mean(), 3)})
    tab = pd.DataFrame(rows).set_index("série")
    sus = c[c["diff"].abs() > MAX_GAP_PP + 1e-9].sort_values(["series", "ref_period"])
    lines = ["# Contrôle flash − final (HICP EA)", "",
             "Final = valeur actuelle Eurostat `prc_hicp_minr` (cache data-macro, `vintage=latest`).", "",
             dm.md_table(tab), "",
             f"Mois avec |écart| > {MAX_GAP_PP} pp : {len(sus)}.", ""]
    if len(sus):
        s2 = sus.assign(ref=sus["ref_period"].dt.strftime("%Y-%m"), rel=sus["release_date"].dt.date)
        lines.append(dm.md_table(s2.set_index("series")[["ref", "rel", "flash", "final", "diff", "source_url"]]))
    CHECK_MD.write_text("\n".join(lines) + "\n")
    print(tab.to_string())
    print(f"|écart| > {MAX_GAP_PP} pp : {len(sus)} → {CHECK_MD.relative_to(ROOT)}")
    return 0


def main(argv: list[str]) -> None:
    if not argv or argv[0] not in ("fetch", "build", "check"):
        sys.exit("usage: python -m src.flash_vintages {fetch | build | check}")
    {"fetch": fetch, "build": build, "check": check}[argv[0]]()


if __name__ == "__main__":
    main(sys.argv[1:])
