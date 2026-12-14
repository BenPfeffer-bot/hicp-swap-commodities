"""Archive quotidienne Eurex, BBSSY et €STR : ajout seul, idempotente, sha256 par fichier ; facteurs de conversion des
futures OAT, BTP et Bono contre la table Eurex. Aucun accès réseau : les sources sont des fonctions factices."""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src import bund_futures as F
from src import eurex_archive as A

# Table Eurex « Deliverable Bonds and Conversion Factors » téléchargée le 2026-12-14 (toutes les lignes).
CF_CSV = Path(__file__).parent / "fixtures" / "eurex_cf_20261214.csv"

# BBSSY au 2026-12-11, format SDMX-CSV réduit aux colonnes lues : les quatre Bund dans leur premier coupon long
# (mêmes prix que tests/test_bund_futures.py), dont le couru publié donne le début des intérêts.
BBSSY = "﻿DATAFLOW;BBK_SEIS_ITEM;BBK_SEIS_ISIN;TIME_PERIOD;OBS_VALUE\n" + "".join(
    f"BBK:BBSSY(1.0);{item};{isin};2026-12-11;{v}\n"
    for isin, kcp, kdp in [("DE000BU2Z064", 98.370, 101.0714), ("DE000BU2Z072", 98.910, 100.2086),
                           ("DE000BU25075", 99.710, 100.8621), ("DE000BU22155", 100.065, 100.6239)]
    for item, v in (("KCP", kcp), ("KDP", kdp)))


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv(A.ROOT_ENV, str(tmp_path / "archive"))
    return A.root()


def sources(calls, **over):
    """Fausses sources : chaque appel est compté ; `over` remplace le contenu d'un fichier."""
    def make(name, data):
        def fetch():
            calls.append(name)
            if isinstance(data, Exception):
                raise data
            return data
        return fetch
    files = {"eurex_cf.csv": CF_CSV.read_bytes(), "bbssy.csv": BBSSY.encode(), "estr.csv": b"TIME_PERIOD,OBS_VALUE\n",
             **{f"eurex_settle_{k}.json": b'{"dataRows": []}' for k in A.PRODUCTS}, **over}
    return {n: make(n, d) for n, d in files.items()}


def test_root_defaults_outside_the_repo_and_follows_the_env_var(monkeypatch, tmp_path):
    monkeypatch.delenv(A.ROOT_ENV, raising=False)
    assert A.root() == Path.home() / "Data" / "hsc-archive"
    monkeypatch.setenv(A.ROOT_ENV, str(tmp_path))
    assert A.root() == tmp_path


def test_manifest_holds_the_sha256_of_every_stored_file(root):
    assert A.archive(root, "2026-12-11", sources([])) == []
    m = A.manifest(root)
    assert len(m) == 3 + len(A.PRODUCTS) and set(m["session"]) == {"2026-12-11"}
    for r in m.itertuples():
        data = (root / r.session / r.file).read_bytes()
        assert r.sha256 == hashlib.sha256(data).hexdigest() and r.bytes == len(data)
    assert A.cmd_verify() == 0


def test_rerunning_the_same_session_fetches_and_writes_nothing(root):
    A.archive(root, "2026-12-11", sources([]))
    before = (root / "manifest.csv").read_bytes()
    calls = []
    assert A.archive(root, "2026-12-11", sources(calls, **{"eurex_cf.csv": b"autre contenu"})) == []
    assert calls == [] and (root / "manifest.csv").read_bytes() == before
    assert (root / "2026-12-11" / "eurex_cf.csv").read_bytes() == CF_CSV.read_bytes()


def test_a_past_file_is_never_rewritten(root):
    # fichier présent sans ligne de manifeste (arrêt brutal entre l'écriture et le manifeste), contenu différent
    p = root / "2026-12-11" / "estr.csv"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"ancien")
    failed = A.archive(root, "2026-12-11", sources([]))
    assert failed == ["estr.csv : existe déjà avec un autre contenu, non réécrit"]
    assert p.read_bytes() == b"ancien" and "estr.csv" not in set(A.manifest(root)["file"])
    stored = root / "2026-12-11" / "bbssy.csv"
    with pytest.raises(PermissionError):
        stored.write_bytes(b"x")  # les fichiers archivés sont en lecture seule


def test_same_bytes_left_by_an_interrupted_run_are_recorded_not_refetched_twice(root):
    p = root / "2026-12-11" / "estr.csv"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"TIME_PERIOD,OBS_VALUE\n")
    assert A.archive(root, "2026-12-11", sources([])) == []
    assert (A.manifest(root)["file"] == "estr.csv").sum() == 1


def test_a_failing_source_is_named_and_the_others_are_kept(root):
    failed = A.archive(root, "2026-12-11", sources([], **{"bbssy.csv": ConnectionError("503")}))
    assert failed == ["bbssy.csv : ConnectionError 503"]
    assert "bbssy.csv" not in set(A.manifest(root)["file"]) and len(A.manifest(root)) == 2 + len(A.PRODUCTS)
    calls = []
    assert A.archive(root, "2026-12-11", sources(calls)) == [] and calls == ["bbssy.csv"]  # relance : le manquant seul


def test_a_failing_write_is_named_and_leaves_no_temporary_file(root, monkeypatch):
    def full(*a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(A.os, "link", full)
    failed = A.archive(root, "2026-12-11", sources([]))
    assert len(failed) == 3 + len(A.PRODUCTS) and failed[0].startswith("eurex_cf.csv : OSError")
    assert not list((root / "2026-12-11").iterdir()) and A.manifest(root).empty


def test_a_manifest_line_cut_by_a_power_loss_does_not_break_the_archive(root):
    A.archive(root, "2026-12-11", sources([]))
    m = root / "manifest.csv"
    m.write_bytes(m.read_bytes() + b"2026-12-12,estr.csv,ab")  # ajout interrompu, sans fin de ligne
    assert A.archive(root, "2026-12-12", sources([])) == []
    assert set(A.manifest(root).query("session == '2026-12-12'")["file"]) >= {"estr.csv"}
    assert A.cmd_verify() == 0


def test_daily_exits_non_zero_and_names_the_failed_source(root, monkeypatch, capsys):
    s = pd.Timestamp("2026-12-11")
    monkeypatch.setattr(A, "sessions", lambda: [s])
    monkeypatch.setattr(A, "snapshot", lambda d: sources([], **{"eurex_settle_FBTP.json": TimeoutError("lent")}))
    assert A.cmd_daily() == 1
    assert "eurex_settle_FBTP.json : TimeoutError lent" in capsys.readouterr().err


def test_daily_backfills_settlements_of_every_session_eurex_still_serves(root, monkeypatch):
    s = [pd.Timestamp("2026-12-11"), pd.Timestamp("2026-12-10"), pd.Timestamp("2026-12-09")]
    monkeypatch.setattr(A, "sessions", lambda: s)
    monkeypatch.setattr(A, "snapshot", lambda d: sources([]))
    monkeypatch.setattr(A, "settles", lambda d: {n: f for n, f in sources([]).items() if n.startswith("eurex_settle")})
    assert A.cmd_daily() == 0
    m = A.manifest(root)
    assert m.groupby("session").size().to_dict() == {"2026-12-09": 8, "2026-12-10": 8, "2026-12-11": 11}
    before = (root / "manifest.csv").read_bytes()
    assert A.cmd_daily() == 0 and (root / "manifest.csv").read_bytes() == before


def test_settlement_without_any_dsettle_is_a_failure():
    with pytest.raises(ValueError, match="aucun settlement"):
        A.check_settle(b'{"header": {}, "dataRows": [{"date": "20270308", "dSettle": null}]}')


def test_new_contracts_conversion_factors_equal_eurex_to_1e6():
    fx = F.factors(CF_CSV)
    fx = fx[fx["contract"].isin(["FOAT", "FBTP", "FBTS", "FBON"])]
    assert fx.groupby("contract").size().to_dict() == {"FBON": 7, "FBTP": 17, "FBTS": 28, "FOAT": 4}
    err = np.abs(np.array([A.factor(r.contract, r.coupon, r.maturity, r.delivery) for r in fx.itertuples()])
                 - fx["cf"].to_numpy())
    assert err.max() < 1e-6, fx.assign(err=err).sort_values("err").tail(5)


def test_btp_factor_needs_the_payment_delay_of_a_coupon_on_a_holiday():
    # 3,8 % 01/07/2036 : coupon du 01/01/2036 (férié TARGET) payé le 02/01 ; sans ce report l'écart est de 2e-6
    c, mat, dd = 3.8, pd.Timestamp("2036-07-01"), pd.Timestamp("2027-03-10")
    assert abs(A.factor("FBTP", c, mat, dd) - 0.850266) < 1e-6
    assert abs(A.conversion_factor_semi(c, mat, dd, 6.0, holidays=[]) - 0.850266) > 1e-6


def test_check_recomputes_every_archived_factor(root, capsys):
    A.archive(root, "2026-12-11", sources([]))
    assert A.cmd_check() == 0
    out = capsys.readouterr().out
    assert all(k in out for k in A.PRODUCTS)


def test_check_fails_on_a_wrong_factor(root):
    bad = CF_CSV.read_text().replace("0.861778", "0.861800").encode()  # FBTP H27, IT0005729931
    A.archive(root, "2026-12-11", sources([], **{"eurex_cf.csv": bad}))
    assert A.cmd_check() == 1


def test_verify_fails_when_an_archived_file_changed(root):
    A.archive(root, "2026-12-11", sources([]))
    p = root / "2026-12-11" / "estr.csv"
    p.chmod(0o644)
    p.write_bytes(b"modifie")
    assert A.cmd_verify() == 1
