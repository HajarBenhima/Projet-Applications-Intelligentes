"""Tests des statistiques (ADR 026) sur un jeu de données dont les résultats sont calculés à la main.

Jeu de données (enregistré comme le ferait le pipeline, via `recording`, puis validé via `alerts`) :

| Session | Zone (EPI obligatoires)  | Début (UTC)      | Personnes | Conf. | Non conf. | Incert. |
|---------|--------------------------|------------------|-----------|-------|-----------|---------|
| S1      | chantier (casque, gilet) | 20/12 10:00      | 5         | 3     | 2         | 0       |
| S2      | chantier (casque, gilet) | 21/12 10:00      | 4         | 1     | 2         | 1       |
| S3      | entrepot (gilet)         | 21/12 14:00      | 6         | 5     | 1         | 0       |
| S4      | chantier                 | en cours         | —         | —     | —         | —       |  (exclue)

| Alerte | Session, personne | EPI signalé | Décision                                  | EPI effectif | Heure (UTC) |
|--------|-------------------|-------------|-------------------------------------------|--------------|-------------|
| A1     | S1, P1            | casque      | confirmée                                 | casque       | 20/12 10:00 |
| A2     | S1, P1            | gilet       | confirmée (même personne, même instant que A1) | gilet        | 20/12 10:00 |
| A3     | S1, P2            | casque      | rejetée (EPI porté non détecté)           | casque       | 20/12 10:00 |
| A4     | S2, P1            | casque      | corrigée → gilet                          | gilet        | 21/12 23:30 |
| A5     | S2, P2            | casque      | en attente                                | casque       | 21/12 23:30 |
| A6     | S2, P3            | gilet       | en attente                                | gilet        | 21/12 23:30 |
| A7     | S3, P1            | gilet       | confirmée                                 | gilet        | 21/12 14:00 |
| A8     | S3, P2            | gilet       | confirmée puis rejetée (autre)            | gilet        | 21/12 14:00 |

Base PostgreSQL temporaire (tests/pg_fixtures.py) : ignorés si PostgreSQL n'est pas joignable.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pg_fixtures import alembic_config, db, db_url, engine  # noqa: F401  (fixtures pytest)

from src.api import main
from src.api.routes import auth as auth_routes
from src.business import alerts, auth, recording, stats
from src.business.db import get_db
from src.business.models import User

SECRET = "cle-de-test-" + "x" * 40
PASSWORD = "mot-de-passe-test"
ALL = stats.StatsFilters()


def utc(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setenv("SAFETY_SECRET_KEY", SECRET)
    monkeypatch.delenv("SAFETY_TIMEZONE", raising=False)
    monkeypatch.setattr(auth_routes, "FAILED_LOGIN_DELAY_S", 0)
    gensalt = auth.bcrypt.gensalt
    monkeypatch.setattr(auth.bcrypt, "gensalt", lambda: gensalt(rounds=4))


@pytest.fixture
def hse(db):
    user = User(username="hse1", password_hash=auth.hash_password(PASSWORD), role="hse")
    db.add_all([user, User(username="admin1", password_hash=auth.hash_password(PASSWORD), role="admin")])
    db.flush()
    return user


def session(db, zone_id, start, counts=None):
    sid = str(uuid.uuid4())
    recording.start_session(sid, "video", zone_id, start, db=db)
    if counts:
        persons, compliant, non_compliant, uncertain = counts
        recording.finish_session({"session_id": sid, "ended_at": start + timedelta(minutes=5), "n_frames": 100,
                                  "n_persons": persons, "n_compliant": compliant, "n_non_compliant": non_compliant,
                                  "n_uncertain": uncertain, "n_alerts": 0}, db=db)
    return sid


def alert(db, sid, zone_id, track_id, ppe, when):
    aid = str(uuid.uuid4())
    recording.record_alert({"alert_id": aid, "session_id": sid, "zone_id": zone_id, "track_id": track_id,
                            "ppe": ppe, "confidence": 0.9, "timestamp": when.isoformat(), "frame_idx": 1,
                            "video_time_s": 1.0, "evidence_path": f"data/evidence/{sid}/{aid}.jpg",
                            "status": "pending"}, db=db)
    return aid


@pytest.fixture
def data(db, hse):
    s1 = session(db, "chantier", utc(20, 10), (5, 3, 2, 0))
    s2 = session(db, "chantier", utc(21, 10), (4, 1, 2, 1))
    s3 = session(db, "entrepot", utc(21, 14), (6, 5, 1, 0))
    session(db, "chantier", utc(22, 9))                                       # S4 : en cours, exclue
    t1, t2, t3 = utc(20, 10, 0) + timedelta(seconds=5), utc(21, 23, 30), utc(21, 14) + timedelta(seconds=5)
    ids = {
        "A1": alert(db, s1, "chantier", 1, "helmet", t1), "A2": alert(db, s1, "chantier", 1, "vest", t1),
        "A3": alert(db, s1, "chantier", 2, "helmet", t1), "A4": alert(db, s2, "chantier", 1, "helmet", t2),
        "A5": alert(db, s2, "chantier", 2, "helmet", t2), "A6": alert(db, s2, "chantier", 3, "vest", t2),
        "A7": alert(db, s3, "entrepot", 1, "vest", t3), "A8": alert(db, s3, "entrepot", 2, "vest", t3),
    }
    alerts.validate_alert(db, ids["A1"], hse, "confirmed")
    alerts.validate_alert(db, ids["A2"], hse, "confirmed")
    alerts.validate_alert(db, ids["A3"], hse, "rejected", reject_reason="ppe_worn_not_detected")
    alerts.validate_alert(db, ids["A4"], hse, "corrected", corrected_ppe="vest")
    alerts.validate_alert(db, ids["A7"], hse, "confirmed")
    alerts.validate_alert(db, ids["A8"], hse, "confirmed")
    alerts.validate_alert(db, ids["A8"], hse, "rejected", reject_reason="other", comment="Gilet sous la veste")
    return {"s1": s1, "s2": s2, "s3": s3, **ids}


# --- Indicateurs, sans filtre -------------------------------------------------------------------


def test_personnes_et_taux_global(db, data):
    assert stats.people_summary(db, ALL) == {
        "sessions": 3, "persons": 15, "compliant": 9, "non_compliant": 5, "uncertain": 1,
        "compliance_rate": round(9 / 14, 4),          # incertains exclus du taux
    }


def test_alertes_par_statut(db, data):
    # 4 alertes validées (A1, A2, A4, A7) concernant 3 personnes : S1-P1 (casque + gilet au même instant), S2-P1, S3-P1
    assert stats.alert_counts(db, ALL) == {"pending": 2, "confirmed": 3, "corrected": 1, "rejected": 2,
                                           "total": 8, "validated": 4, "persons_validated": 3}


def test_personne_sans_casque_ni_gilet_compte_une_fois(db, data):
    # A1 (casque) et A2 (gilet) : même personne, même instant → 2 alertes, 1 personne
    f = stats.StatsFilters(zone_id="chantier", end=utc(21, 0))
    counts = stats.alert_counts(db, f)
    assert (counts["validated"], counts["persons_validated"]) == (2, 1)
    assert stats.people_summary(db, f)["non_compliant"] == 2        # résumé de session : personnes, pas alertes


def test_epi_les_plus_manquants(db, data):
    # gilet : A2, A4 (corrigée), A7 validées + A6 en attente ; casque : A1 validée + A5 en attente
    assert stats.missing_ppe(db, ALL) == [{"ppe": "vest", "validated": 3, "pending": 1},
                                          {"ppe": "helmet", "validated": 1, "pending": 1}]


def test_taux_de_non_conformite_par_epi(db, data):
    by_ppe = {r["ppe"]: r for r in stats.ppe_non_compliance(db, ALL)}
    # casque obligatoire seulement sur le chantier : S1 + S2 = 9 personnes ; 1 personne (S1, P1)
    assert by_ppe["helmet"] == {"ppe": "helmet", "persons_with_alert": 1, "persons_analysed": 9,
                                "non_compliance_rate": round(1 / 9, 4)}
    # gilet obligatoire partout : 15 personnes ; 3 personnes différentes (A2, A4 corrigée, A7)
    assert by_ppe["vest"] == {"ppe": "vest", "persons_with_alert": 3, "persons_analysed": 15,
                              "non_compliance_rate": 0.2}


def test_une_personne_avec_deux_alertes_compte_une_fois(db, data, hse):
    # P1 de S1 a déjà une alerte casque (A1) ; une seconde alerte casque validée ne change rien
    extra = alert(db, data["s1"], "chantier", 1, "helmet", utc(20, 10, 1))
    alerts.validate_alert(db, extra, hse, "confirmed")
    helmet = next(r for r in stats.ppe_non_compliance(db, ALL) if r["ppe"] == "helmet")
    assert helmet["persons_with_alert"] == 1


def test_fausses_alertes_par_motif_et_zone(db, data):
    # A8 : confirmée puis rejetée → compte avec le motif de la dernière décision
    assert stats.false_alerts(db, ALL) == [
        {"reject_reason": "other", "zone_id": "entrepot", "count": 1},
        {"reject_reason": "ppe_worn_not_detected", "zone_id": "chantier", "count": 1},
    ]


def test_evolution_par_jour_au_maroc(db, data):
    # Le Maroc est à UTC+0 depuis le 20/09/2026 : A4, A5, A6 (23:30 UTC le 21/12) restent le 21/12
    assert stats.alerts_per_day(db, ALL) == [
        {"day": "2026-12-20", "total": 3, "validated": 2, "pending": 0, "rejected": 1},
        {"day": "2026-12-21", "total": 5, "validated": 2, "pending": 2, "rejected": 1},
    ]


def test_evolution_par_jour_regles_historiques_du_maroc(db, data):
    # Avant le 20/09/2026, le Maroc était à UTC+1 : 23:30 UTC le 10/07 = 00:30 le 11/07.
    # Vérifie que la base de fuseaux à jour (paquet tzdata) est utilisée, pas celle du système ou de PostgreSQL.
    alert(db, data["s1"], "chantier", 9, "helmet", datetime(2026, 7, 10, 23, 30, tzinfo=timezone.utc))
    assert stats.alerts_per_day(db, ALL)[0] == {"day": "2026-07-11", "total": 1, "validated": 0, "pending": 1,
                                                 "rejected": 0}


def test_evolution_par_jour_fuseau_reglable(db, data, monkeypatch):
    monkeypatch.setenv("SAFETY_TIMEZONE", "Europe/Paris")       # UTC+1 en hiver
    assert [(d["day"], d["total"]) for d in stats.alerts_per_day(db, ALL)] == [
        ("2026-12-20", 3), ("2026-12-21", 2), ("2026-12-22", 3)]


def test_comparaison_des_zones(db, data):
    assert stats.per_zone(db, ALL) == [
        {"zone_id": "chantier", "name": "Chantier - gros oeuvre", "persons": 9, "compliant": 4, "non_compliant": 4,
         "uncertain": 1, "compliance_rate": 0.5, "alerts_total": 6, "alerts_validated": 3, "alerts_pending": 2},
        {"zone_id": "entrepot", "name": "Entrepôt logistique", "persons": 6, "compliant": 5, "non_compliant": 1,
         "uncertain": 0, "compliance_rate": round(5 / 6, 4), "alerts_total": 2, "alerts_validated": 1,
         "alerts_pending": 0},
    ]


# --- Filtres ------------------------------------------------------------------------------------


def test_filtre_zone(db, data):
    f = stats.StatsFilters(zone_id="entrepot")
    assert stats.people_summary(db, f)["persons"] == 6
    assert stats.alert_counts(db, f)["total"] == 2
    assert [z["zone_id"] for z in stats.per_zone(db, f)] == ["entrepot"]


def test_filtre_epi_seulement_sur_les_alertes(db, data):
    f = stats.StatsFilters(ppe="helmet")
    assert stats.alert_counts(db, f)["total"] == 3                 # A1, A3, A5 (A4 corrigée en gilet : exclue)
    assert stats.alert_counts(db, f)["persons_validated"] == 1      # seule A1 est validée pour le casque
    assert stats.missing_ppe(db, f) == [{"ppe": "helmet", "validated": 1, "pending": 1}]
    assert [r["ppe"] for r in stats.ppe_non_compliance(db, f)] == ["helmet"]
    assert stats.people_summary(db, f)["persons"] == 15             # résumés de session : non filtrés par EPI


def test_filtre_periode(db, data):
    f = stats.StatsFilters(start=utc(21, 0))
    assert stats.people_summary(db, f)["persons"] == 10             # S2 + S3
    assert stats.alert_counts(db, f)["total"] == 5                  # A4 à A8
    f = stats.StatsFilters(start=utc(21, 0), end=utc(21, 12))
    assert stats.people_summary(db, f)["sessions"] == 1             # S2 seulement
    assert stats.alert_counts(db, f)["total"] == 0                  # alertes de S2 à 23:30, hors période


def test_sans_donnees(db):
    assert stats.people_summary(db, ALL)["compliance_rate"] is None
    assert stats.missing_ppe(db, ALL) == [{"ppe": "helmet", "validated": 0, "pending": 0},
                                          {"ppe": "vest", "validated": 0, "pending": 0}]
    assert stats.per_zone(db, ALL) == [] and stats.alerts_per_day(db, ALL) == []


# --- Route /api/stats ---------------------------------------------------------------------------


@pytest.fixture
def client(db):
    main.app.dependency_overrides[get_db] = lambda: db
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def login(client, username):
    assert client.post("/api/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200


def test_route_dashboard(client, data):
    assert client.get("/api/stats").status_code == 401
    login(client, "admin1")
    assert client.get("/api/stats").status_code == 403                   # réservé au HSE
    login(client, "hse1")
    body = client.get("/api/stats").json()
    assert body["people"]["persons"] == 15 and body["alerts"]["validated"] == 4 and body["alerts"]["persons_validated"] == 3
    assert body["missing_ppe"][0]["ppe"] == "vest" and body["timezone"] == "Africa/Casablanca"
    assert len(body["per_zone"]) == 2 and len(body["alerts_per_day"]) == 2
    filtered = client.get("/api/stats", params={"zone_id": "chantier", "ppe": "helmet"}).json()
    assert filtered["filters"] == {"start": None, "end": None, "zone_id": "chantier", "ppe": "helmet"}
    assert filtered["alerts"]["total"] == 3


def test_route_parametres_invalides(client, data):
    login(client, "hse1")
    assert client.get("/api/stats?ppe=gloves").status_code == 422
    assert client.get("/api/stats?start=hier").status_code == 422
    assert client.get("/api/stats", params={"start": "2026-12-22T00:00:00Z", "end": "2026-12-21T00:00:00Z"}).status_code == 422
