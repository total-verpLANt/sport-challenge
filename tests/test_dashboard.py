"""Integration tests for the dashboard route."""
import re
from datetime import date, timedelta

import pytest

from app.models.activity import Activity
from app.models.challenge import Challenge, ChallengeParticipation
from app.models.sick_period import SickPeriod
from app.models.user import User
from app.services.weekly_summary import get_challenge_summary


def _create_challenge_with_participation(db, user_id, status="accepted"):
    today = date.today()
    challenge = Challenge(
        name="Dashboard Test Challenge",
        start_date=today - timedelta(days=7),
        end_date=today + timedelta(days=30),
        penalty_per_miss=5.0,
        bailout_fee=25.0,
        created_by_id=user_id,
    )
    db.session.add(challenge)
    db.session.commit()

    participation = ChallengeParticipation(
        user_id=user_id,
        challenge_id=challenge.id,
        status=status,
    )
    db.session.add(participation)
    db.session.commit()
    return challenge, participation


def _create_and_login(client, db, email="test@test.com", password="testpass123", is_admin=False):
    user = User(email=email, is_approved=True)
    if is_admin:
        user.role = "admin"
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    client.post("/auth/login", data={"email": email, "password": password})
    return user


def test_dashboard_requires_login(client, db):
    resp = client.get("/dashboard/", follow_redirects=False)
    assert resp.status_code == 302
    assert "/auth/login" in resp.headers["Location"]


def test_dashboard_no_challenge(client, db):
    _create_and_login(client, db, email="nodash@test.com")
    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    assert b"keine aktive Challenge" in resp.data or b"Challenge" in resp.data


def test_dashboard_with_challenge(client, app, db):
    """Verify the weekly_summary service correctly aggregates challenge data."""
    today = date.today()

    # Create admin user
    admin = User(email="admin@test.com", is_approved=True, role="admin")
    admin.set_password("pass123")
    db.session.add(admin)
    db.session.commit()

    challenge = Challenge(
        name="Active Dashboard Challenge",
        start_date=today - timedelta(days=7),
        end_date=today + timedelta(days=25),
        penalty_per_miss=5.0,
        bailout_fee=25.0,
        created_by_id=admin.id,
    )
    db.session.add(challenge)
    db.session.commit()

    # Add a second participant
    participant = User(email="participant@test.com", is_approved=True)
    participant.set_password("pass123")
    db.session.add(participant)
    db.session.commit()

    participation_admin = ChallengeParticipation(
        user_id=admin.id,
        challenge_id=challenge.id,
        status="accepted",
        weekly_goal=3,
    )
    participation_p = ChallengeParticipation(
        user_id=participant.id,
        challenge_id=challenge.id,
        status="accepted",
        weekly_goal=3,
    )
    db.session.add_all([participation_admin, participation_p])

    # Add an activity for the participant
    activity = Activity(
        user_id=participant.id,
        challenge_id=challenge.id,
        activity_date=today,
        duration_minutes=45,
        sport_type="running",
        source="manual",
    )
    db.session.add(activity)
    db.session.commit()

    # Verify the summary service includes both participants
    with app.app_context():
        summary = get_challenge_summary(challenge)

    assert summary is not None
    assert summary["challenge"].name == "Active Dashboard Challenge"
    emails = {p["user"].email for p in summary["participants"]}
    assert "participant@test.com" in emails
    assert "admin@test.com" in emails

    # HTTP test: log in as participant and verify dashboard renders
    client.post("/auth/login", data={"email": "participant@test.com", "password": "pass123"})
    resp = client.get("/dashboard/", follow_redirects=False)
    assert resp.status_code == 200


def test_user_activities_as_participant(client, db):
    today = date.today()

    # User A with challenge
    user_a = _create_and_login(client, db, email="ua_part@test.com")
    challenge = Challenge(
        name="Part Test Challenge",
        start_date=today - timedelta(days=7),
        end_date=today + timedelta(days=30),
        penalty_per_miss=5.0,
        bailout_fee=25.0,
        created_by_id=user_a.id,
    )
    db.session.add(challenge)
    db.session.commit()

    participation_a = ChallengeParticipation(
        user_id=user_a.id,
        challenge_id=challenge.id,
        status="accepted",
    )
    db.session.add(participation_a)

    # Create activity for User A
    activity = Activity(
        user_id=user_a.id,
        challenge_id=challenge.id,
        activity_date=today,
        duration_minutes=45,
        sport_type="running",
        source="manual",
    )
    db.session.add(activity)
    db.session.commit()

    # User B joins same challenge
    client.post("/auth/logout")
    user_b = User(email="ub_part@test.com", is_approved=True)
    user_b.set_password("testpass123")
    db.session.add(user_b)
    db.session.commit()
    participation_b = ChallengeParticipation(
        user_id=user_b.id,
        challenge_id=challenge.id,
        status="accepted",
    )
    db.session.add(participation_b)
    db.session.commit()
    client.post("/auth/login", data={"email": "ub_part@test.com", "password": "testpass123"})

    resp = client.get(f"/challenge-activities/user/{user_a.id}", follow_redirects=False)
    assert resp.status_code == 200
    assert b"ua_part" in resp.data


def test_user_activities_as_non_participant(client, db):
    today = date.today()

    # User A with challenge
    user_a = _create_and_login(client, db, email="ua_npart@test.com")
    challenge = Challenge(
        name="NonPart Test Challenge",
        start_date=today - timedelta(days=7),
        end_date=today + timedelta(days=30),
        penalty_per_miss=5.0,
        bailout_fee=25.0,
        created_by_id=user_a.id,
    )
    db.session.add(challenge)
    db.session.commit()

    participation_a = ChallengeParticipation(
        user_id=user_a.id,
        challenge_id=challenge.id,
        status="accepted",
    )
    db.session.add(participation_a)
    db.session.commit()

    # User B has NO participation
    client.post("/auth/logout")
    user_b = User(email="ub_npart@test.com", is_approved=True)
    user_b.set_password("testpass123")
    db.session.add(user_b)
    db.session.commit()
    client.post("/auth/login", data={"email": "ub_npart@test.com", "password": "testpass123"})

    resp = client.get(f"/challenge-activities/user/{user_a.id}", follow_redirects=False)
    assert resp.status_code == 302


# ---------------------------------------------------------------------------
# New tests: Social-Media-Timeline, Feed, Likes, Leaderboard (Wave 4 / I-06)
# ---------------------------------------------------------------------------


def test_dashboard_top5_only(client, db):
    """Dashboard Leaderboard zeigt höchstens 5 User-Links ([:5]-Slice)."""
    user = _create_and_login(client, db, "lead@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    from app.extensions import db as _db
    from app.models.challenge import ChallengeParticipation
    from app.models.user import User

    for i in range(6):
        u = User(email=f"extra{i}@test.com", is_approved=True)
        u.set_password("pw")
        _db.session.add(u)
        _db.session.flush()
        p = ChallengeParticipation(
            user_id=u.id, challenge_id=challenge.id, status="accepted"
        )
        _db.session.add(p)
    _db.session.commit()

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    html = resp.data.decode()
    user_links = html.count('href="/challenge-activities/user/')
    assert user_links <= 5, f"Expected <=5 user links, got {user_links}"


def test_dashboard_two_active_challenges_two_boards(client, db):
    """Zwei gleichzeitig aktive Challenges → zwei Top-5-Blöcke + zwei Spendentöpfe."""
    today = date.today()
    user = _create_and_login(client, db, "twoboards@test.com", "pw")

    for name in ("Alpha Challenge", "Beta Challenge"):
        c = Challenge(
            name=name,
            start_date=today - timedelta(days=7),
            end_date=today + timedelta(days=30),
            penalty_per_miss=5.0,
            bailout_fee=25.0,
            created_by_id=user.id,
        )
        db.session.add(c)
        db.session.commit()
        db.session.add(
            ChallengeParticipation(
                user_id=user.id, challenge_id=c.id, status="accepted", weekly_goal=3
            )
        )
        db.session.commit()

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    html = resp.data.decode()
    assert "Alpha Challenge" in html
    assert "Beta Challenge" in html
    # Zwei Spendentöpfe (ein Block je aktiver Challenge)
    assert html.count("Spendentopf") == 2


def test_dashboard_finished_challenge_shows_closing_card(client, db):
    """Beendete Challenge (kein aktives) → Abschluss-Karte mit Leaderboard-Link."""
    today = date.today()
    user = _create_and_login(client, db, "finished@test.com", "pw")

    c = Challenge(
        name="Vergangene Challenge",
        start_date=today - timedelta(days=30),
        end_date=today - timedelta(days=3),  # vor RECENT_FINISHED_DAYS-Fenster
        penalty_per_miss=5.0,
        bailout_fee=25.0,
        created_by_id=user.id,
    )
    db.session.add(c)
    db.session.commit()
    db.session.add(
        ChallengeParticipation(
            user_id=user.id, challenge_id=c.id, status="accepted", weekly_goal=3
        )
    )
    db.session.commit()

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    html = resp.data.decode()
    assert "Abgeschlossen" in html
    assert f"/dashboard/leaderboard/{c.public_id}" in html


def test_leaderboard_full_shows_all_participants(client, db):
    """GET /dashboard/leaderboard zeigt alle Teilnehmer ohne Slice."""
    user = _create_and_login(client, db, "leadfull@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    from app.extensions import db as _db
    from app.models.challenge import ChallengeParticipation
    from app.models.user import User

    for i in range(6):
        u = User(email=f"fullex{i}@test.com", is_approved=True)
        u.set_password("pw")
        _db.session.add(u)
        _db.session.flush()
        p = ChallengeParticipation(
            user_id=u.id, challenge_id=challenge.id, status="accepted"
        )
        _db.session.add(p)
    _db.session.commit()

    resp = client.get("/dashboard/leaderboard")
    assert resp.status_code == 200
    html = resp.data.decode()
    user_links = html.count('href="/challenge-activities/user/')
    assert user_links >= 7, f"Expected >=7 user links, got {user_links}"


def test_dashboard_and_leaderboard_show_absence_dates_in_each_week(client, db):
    user = _create_and_login(client, db)
    challenge, _ = _create_challenge_with_participation(db, user.id)
    today = date.today()
    first_monday = today - timedelta(days=today.weekday(), weeks=2)
    challenge.start_date = first_monday
    friday = first_monday + timedelta(days=4)
    sunday = first_monday + timedelta(days=6)
    monday = first_monday + timedelta(days=7)
    tuesday = first_monday + timedelta(days=8)
    thursday = first_monday + timedelta(days=10)
    for start, end in ((thursday, thursday), (friday, tuesday)):
        db.session.add(SickPeriod(
            user_id=user.id,
            challenge_id=challenge.id,
            start_date=start,
            end_date=end,
        ))
    db.session.commit()

    for path in ("/dashboard/", f"/dashboard/leaderboard/{challenge.public_id}"):
        response = client.get(path)
        assert response.status_code == 200
        cells = re.findall(
            r'<td[^>]+title="Abwesend">(.*?)</td>', response.text, re.DOTALL
        )
        assert len(cells) == 2
        dates_in_cells = [
            re.findall(r'<span class="d-block small text-nowrap">(.*?)</span>', cell)
            for cell in cells
        ]
        assert dates_in_cells == [
            [f"{friday:%d.%m.}–{sunday:%d.%m.}"],
            [f"{monday:%d.%m.}–{tuesday:%d.%m.}", f"{thursday:%d.%m.}"],
        ]


def test_leaderboard_by_public_id_visible_to_non_participant(client, db):
    """GET /dashboard/leaderboard/<public_id> ist für JEDEN eingeloggten User sichtbar.

    'Alle sehen alles': auch ein Nicht-Teilnehmer erhält 200, kein 403/404.
    """
    owner = _create_and_login(client, db, "lb_owner@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, owner.id)
    public_id = str(challenge.public_id)

    # Outsider ohne Teilnahme
    client.post("/auth/logout")
    outsider = User(email="lb_outsider@test.com", is_approved=True)
    outsider.set_password("pw")
    db.session.add(outsider)
    db.session.commit()
    client.post("/auth/login", data={"email": "lb_outsider@test.com", "password": "pw"})

    resp = client.get(f"/dashboard/leaderboard/{public_id}")
    assert resp.status_code == 200
    assert challenge.name.encode() in resp.data


def test_leaderboard_by_public_id_invalid_uuid_404(client, db):
    """Ungültige public_id → 404."""
    _create_and_login(client, db, "lb_bad@test.com", "pw")
    resp = client.get("/dashboard/leaderboard/not-a-uuid")
    assert resp.status_code == 404


def test_leaderboard_by_public_id_unknown_404(client, db):
    """Unbekannte (gültige) UUID → 404."""
    import uuid as _uuid

    _create_and_login(client, db, "lb_unknown@test.com", "pw")
    resp = client.get(f"/dashboard/leaderboard/{_uuid.uuid4()}")
    assert resp.status_code == 404


def test_navbar_leaderboard_dropdown_lists_challenges(client, db):
    """Die Navbar zeigt ein Leaderboard-Dropdown mit allen Challenges."""
    user = _create_and_login(client, db, "navdrop@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    html = resp.data.decode()
    assert "dropdown-toggle" in html
    # Dropdown-Eintrag verlinkt auf das Challenge-Leaderboard
    assert f"/dashboard/leaderboard/{challenge.public_id}" in html
    assert challenge.name in html


def test_leaderboard_shows_statistics_section(client, db):
    """Die Leaderboard-Seite zeigt unterhalb des Spendentopfs die Statistik-Karten."""
    import datetime

    from app.extensions import db as _db
    from app.models.activity import Activity

    user = _create_and_login(client, db, "statsview@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)
    _db.session.add(Activity(
        user_id=user.id, challenge_id=challenge.id,
        activity_date=datetime.date.today(), duration_minutes=60,
        sport_type="Laufen", source="manual",
    ))
    _db.session.commit()

    resp = client.get(f"/dashboard/leaderboard/{challenge.public_id}")
    assert resp.status_code == 200
    html = resp.data.decode()
    assert "Statistiken" in html
    assert "Meiste Zeit aktiv" in html
    assert "Vielseitigster Sportler" in html


def test_feed_returns_json(client, db):
    """GET /dashboard/feed?challenge_id=X&page=0 liefert JSON mit activities und has_more."""
    import datetime

    from app.extensions import db as _db
    from app.models.activity import Activity

    user = _create_and_login(client, db, "feeduser@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    activity = Activity(
        user_id=user.id,
        challenge_id=challenge.id,
        activity_date=datetime.date.today(),
        duration_minutes=45,
        sport_type="Laufen",
        source="manual",
    )
    _db.session.add(activity)
    _db.session.commit()

    resp = client.get("/dashboard/feed?page=0")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "items" in data
    assert "has_more" in data
    assert len(data["items"]) == 1
    assert data["items"][0]["type"] == "activity"
    assert data["items"][0]["sport_type"] == "Laufen"
    # Globaler Feed trägt das Challenge-Label
    assert data["items"][0]["challenge_name"] == challenge.name


def test_feed_global_shows_other_challenges(client, db):
    """Der Feed zeigt Aktivitäten ALLER Challenges, auch fremder (alle sehen alles)."""
    import datetime

    from app.extensions import db as _db
    from app.models.activity import Activity
    from app.models.user import User

    # User A legt Challenge + Activity an
    user_a = _create_and_login(client, db, "feed_a@test.com", "pw")
    challenge_a, _ = _create_challenge_with_participation(db, user_a.id)
    _db.session.add(Activity(
        user_id=user_a.id, challenge_id=challenge_a.id,
        activity_date=datetime.date.today(), duration_minutes=42,
        sport_type="Klettern", source="manual",
    ))
    _db.session.commit()

    # User B ohne Teilnahme an challenge_a sieht die Aktivität trotzdem
    client.post("/auth/logout")
    user_b = User(email="feed_b@test.com", is_approved=True)
    user_b.set_password("pw")
    _db.session.add(user_b)
    _db.session.commit()
    client.post("/auth/login", data={"email": "feed_b@test.com", "password": "pw"})

    resp = client.get("/dashboard/feed?page=0")
    assert resp.status_code == 200
    items = resp.get_json()["items"]
    sports = {it.get("sport_type") for it in items if it["type"] == "activity"}
    assert "Klettern" in sports
    labels = {it.get("challenge_name") for it in items}
    assert challenge_a.name in labels


def test_feed_pagination(client, db):
    """Feed liefert max. 10 Einträge pro Seite und korrektes has_more."""
    import datetime

    from app.extensions import db as _db
    from app.models.activity import Activity

    user = _create_and_login(client, db, "feedpage@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    for i in range(12):
        a = Activity(
            user_id=user.id,
            challenge_id=challenge.id,
            activity_date=datetime.date.today(),
            duration_minutes=30 + i,
            sport_type="Radfahren",
            source="manual",
        )
        _db.session.add(a)
    _db.session.commit()

    resp0 = client.get("/dashboard/feed?page=0")
    assert resp0.status_code == 200
    data0 = resp0.get_json()
    assert len(data0["items"]) == 10
    assert data0["has_more"] is True

    resp1 = client.get("/dashboard/feed?page=1")
    assert resp1.status_code == 200
    data1 = resp1.get_json()
    assert len(data1["items"]) == 2
    assert data1["has_more"] is False


def test_like_toggle_adds_like(client, db):
    """POST /dashboard/activities/<id>/like erstellt einen Like und gibt {liked:true, count:1} zurück."""
    import datetime

    from app.extensions import db as _db
    from app.models.activity import Activity, ActivityLike

    user = _create_and_login(client, db, "likeuser@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    activity = Activity(
        user_id=user.id,
        challenge_id=challenge.id,
        activity_date=datetime.date.today(),
        duration_minutes=30,
        sport_type="Radfahren",
        source="manual",
    )
    _db.session.add(activity)
    _db.session.commit()

    resp = client.post(
        f"/dashboard/activities/{activity.id}/like",
        headers={"X-CSRFToken": "test"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["liked"] is True
    assert data["count"] == 1

    like = _db.session.execute(
        _db.select(ActivityLike).where(ActivityLike.activity_id == activity.id)
    ).scalars().first()
    assert like is not None
    assert like.user_id == user.id


def test_like_toggle_removes_like(client, db):
    """Doppelter POST auf like-Route entfernt den Like wieder (Toggle)."""
    import datetime

    from app.extensions import db as _db
    from app.models.activity import Activity, ActivityLike

    user = _create_and_login(client, db, "unlike@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    activity = Activity(
        user_id=user.id,
        challenge_id=challenge.id,
        activity_date=datetime.date.today(),
        duration_minutes=30,
        sport_type="Schwimmen",
        source="manual",
    )
    _db.session.add(activity)
    _db.session.commit()

    # Like direkt in DB eintragen
    existing_like = ActivityLike(activity_id=activity.id, user_id=user.id)
    _db.session.add(existing_like)
    _db.session.commit()

    resp = client.post(
        f"/dashboard/activities/{activity.id}/like",
        headers={"X-CSRFToken": "test"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["liked"] is False
    assert data["count"] == 0

    like = _db.session.execute(
        _db.select(ActivityLike).where(ActivityLike.activity_id == activity.id)
    ).scalars().first()
    assert like is None


def test_like_allowed_for_non_participant(client, db):
    """Jeder eingeloggte Nutzer darf liken – auch ohne Teilnahme (alle sehen alles)."""
    import datetime

    from app.extensions import db as _db
    from app.models.activity import Activity
    from app.models.user import User

    # User A legt Challenge + Activity an
    user_a = _create_and_login(client, db, "likeown@test.com", "pw")
    challenge_a, _ = _create_challenge_with_participation(db, user_a.id)

    activity = Activity(
        user_id=user_a.id,
        challenge_id=challenge_a.id,
        activity_date=datetime.date.today(),
        duration_minutes=40,
        sport_type="Yoga",
        source="manual",
    )
    _db.session.add(activity)
    _db.session.commit()

    # User B ohne Teilnahme an challenge_a
    client.post("/auth/logout")
    user_b = User(email="likenope@test.com", is_approved=True)
    user_b.set_password("pw")
    _db.session.add(user_b)
    _db.session.commit()
    client.post("/auth/login", data={"email": "likenope@test.com", "password": "pw"})

    resp = client.post(
        f"/dashboard/activities/{activity.id}/like",
        headers={"X-CSRFToken": "test"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["liked"] is True
    assert data["count"] == 1


def _create_sick_period(db, user_id, challenge_id, reason=None, days=2):
    from app.models.sick_period import SickPeriod
    today = date.today()
    sp = SickPeriod(
        user_id=user_id,
        challenge_id=challenge_id,
        start_date=today,
        end_date=today + timedelta(days=days),
        reason=reason,
    )
    db.session.add(sp)
    db.session.commit()
    return sp


def test_feed_includes_absence(client, db):
    """Eine Abwesenheit erscheint als absence-Item im Feed (mit Grund, ohne Spruch)."""
    user = _create_and_login(client, db, "absfeed@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)
    _create_sick_period(db, user.id, challenge.id, reason="Urlaub auf Malle")

    resp = client.get("/dashboard/feed?page=0")
    assert resp.status_code == 200
    items = resp.get_json()["items"]
    absences = [it for it in items if it["type"] == "absence"]
    assert len(absences) == 1
    assert absences[0]["reason"] == "Urlaub auf Malle"
    assert "quote" not in absences[0]
    assert absences[0]["like_url"].endswith(f"/sick-periods/{absences[0]['id']}/like")


def test_like_sick_period_toggle(client, db):
    """Like-Toggle auf eine Abwesenheit: hinzufügen und wieder entfernen."""
    user = _create_and_login(client, db, "abslike@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, user.id)
    sp = _create_sick_period(db, user.id, challenge.id)

    r1 = client.post(f"/dashboard/sick-periods/{sp.id}/like", headers={"X-CSRFToken": "test"})
    assert r1.status_code == 200
    d1 = r1.get_json()
    assert d1["liked"] is True and d1["count"] == 1

    r2 = client.post(f"/dashboard/sick-periods/{sp.id}/like", headers={"X-CSRFToken": "test"})
    d2 = r2.get_json()
    assert d2["liked"] is False and d2["count"] == 0


def test_like_sick_period_allowed_for_non_participant(client, db):
    """Like auf Abwesenheit ist für jeden eingeloggten Nutzer erlaubt (alle sehen alles)."""
    owner = _create_and_login(client, db, "absowner@test.com", "pw")
    challenge, _ = _create_challenge_with_participation(db, owner.id)
    sp = _create_sick_period(db, owner.id, challenge.id)

    client.post("/auth/logout")
    outsider = User(email="absoutsider@test.com", is_approved=True)
    outsider.set_password("pw")
    db.session.add(outsider)
    db.session.commit()
    client.post("/auth/login", data={"email": "absoutsider@test.com", "password": "pw"})

    resp = client.post(f"/dashboard/sick-periods/{sp.id}/like", headers={"X-CSRFToken": "test"})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["liked"] is True
    assert data["count"] == 1


def test_like_sick_period_not_found(client, db):
    """Like auf nicht existierende Abwesenheit gibt 404."""
    _create_and_login(client, db, "abs404@test.com", "pw")
    resp = client.post("/dashboard/sick-periods/999999/like", headers={"X-CSRFToken": "test"})
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 0bv.2: user_activities ueber mehrere gemeinsame Challenges
# ---------------------------------------------------------------------------
def test_user_activities_multi_challenge_selector(client, db):
    """Bei 2 gemeinsamen Challenges zeigt user_activities die via ?challenge_id
    gewaehlte Challenge; der Selektor listet beide, nichts 'verschwindet'."""
    today = date.today()
    # Ziel-User (nicht eingeloggt) in beiden Challenges accepted
    user_a = User(email="ua_multi@test.com", is_approved=True)
    user_a.set_password("testpass123")
    db.session.add(user_a)
    db.session.commit()
    ca = Challenge(name="Multi A", start_date=today - timedelta(days=7),
                   end_date=today + timedelta(days=30), penalty_per_miss=5.0,
                   bailout_fee=25.0, created_by_id=user_a.id)
    cb = Challenge(name="Multi B", start_date=today - timedelta(days=3),
                   end_date=today + timedelta(days=20), penalty_per_miss=5.0,
                   bailout_fee=25.0, created_by_id=user_a.id)
    db.session.add_all([ca, cb])
    db.session.commit()
    db.session.add_all([
        Activity(user_id=user_a.id, challenge_id=ca.id, activity_date=today,
                 duration_minutes=45, sport_type="lauf_ca", source="manual"),
        Activity(user_id=user_a.id, challenge_id=cb.id, activity_date=today,
                 duration_minutes=45, sport_type="rad_cb", source="manual"),
        ChallengeParticipation(user_id=user_a.id, challenge_id=ca.id, status="accepted"),
        ChallengeParticipation(user_id=user_a.id, challenge_id=cb.id, status="accepted"),
    ])
    db.session.commit()
    # Betrachter in beiden Challenges accepted, eingeloggt
    user_b = _create_and_login(client, db, email="ub_multi@test.com")
    db.session.add_all([
        ChallengeParticipation(user_id=user_b.id, challenge_id=ca.id, status="accepted"),
        ChallengeParticipation(user_id=user_b.id, challenge_id=cb.id, status="accepted"),
    ])
    db.session.commit()

    # Challenge A gewaehlt -> nur A-Aktivitaet, Selektor listet beide
    resp = client.get(f"/challenge-activities/user/{user_a.id}?challenge_id={ca.id}")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "lauf_ca" in body
    assert "rad_cb" not in body
    assert "Multi A" in body
    assert "Multi B" in body

    # Challenge B gewaehlt -> nur B-Aktivitaet
    resp = client.get(f"/challenge-activities/user/{user_a.id}?challenge_id={cb.id}")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "rad_cb" in body
    assert "lauf_ca" not in body


def test_dashboard_shows_pending_invitation(client, db):
    """User mit offener Einladung sieht die Einladungs-Karte oben im Dashboard."""
    user = _create_and_login(client, db, email="invitee@test.com")
    challenge, _ = _create_challenge_with_participation(db, user.id, status="invited")

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Einladung ausstehend" in body
    assert challenge.name in body
    # Annehmen-/Ablehnen-Formulare zeigen auf die Challenge-Routen
    assert f"/challenges/{challenge.public_id}/accept" in body
    assert f"/challenges/{challenge.public_id}/decline" in body


def test_dashboard_no_invitation_no_card(client, db):
    """Ohne offene Einladung (nur accepted) erscheint keine Einladungs-Karte."""
    user = _create_and_login(client, db, email="member@test.com")
    _create_challenge_with_participation(db, user.id, status="accepted")

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    assert "Einladung ausstehend" not in resp.get_data(as_text=True)


# --- ngk0: Notification bei Like auf fremden Beitrag ----------------------

def _count_like_notifications(db, user_id):
    from app.models.notification import Notification

    return db.session.scalar(
        db.select(db.func.count())
        .select_from(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.type == "activity_liked",
        )
    )


def _setup_owner_with_activity(client, db):
    """Owner A mit Aktivität anlegen, danach ausloggen. Gibt (owner, activity) zurück."""
    today = date.today()
    owner = _create_and_login(client, db, email="like_owner@test.com")
    challenge, _ = _create_challenge_with_participation(db, owner.id, status="accepted")
    activity = Activity(
        user_id=owner.id,
        challenge_id=challenge.id,
        activity_date=today,
        duration_minutes=45,
        sport_type="running",
        source="manual",
    )
    db.session.add(activity)
    db.session.commit()
    client.post("/auth/logout")
    return owner, activity


def test_like_foreign_activity_creates_notification(client, db):
    """Like auf fremden Beitrag → Urheber bekommt genau eine Notification."""
    owner, activity = _setup_owner_with_activity(client, db)
    _create_and_login(client, db, email="like_friend@test.com")

    resp = client.post(f"/dashboard/activities/{activity.id}/like")
    assert resp.status_code == 200
    assert resp.get_json()["liked"] is True
    assert _count_like_notifications(db, owner.id) == 1


def test_self_like_creates_no_notification(client, db):
    """Self-Like löst keine Notification aus."""
    today = date.today()
    owner = _create_and_login(client, db, email="self_like@test.com")
    challenge, _ = _create_challenge_with_participation(db, owner.id, status="accepted")
    activity = Activity(
        user_id=owner.id,
        challenge_id=challenge.id,
        activity_date=today,
        duration_minutes=45,
        sport_type="running",
        source="manual",
    )
    db.session.add(activity)
    db.session.commit()

    resp = client.post(f"/dashboard/activities/{activity.id}/like")
    assert resp.status_code == 200
    assert _count_like_notifications(db, owner.id) == 0


def test_unlike_creates_no_additional_notification(client, db):
    """Un-Like (Toggle aus) erzeugt keine zusätzliche Notification."""
    owner, activity = _setup_owner_with_activity(client, db)
    _create_and_login(client, db, email="unlike_friend@test.com")

    # 1. Like → eine Notification
    client.post(f"/dashboard/activities/{activity.id}/like")
    assert _count_like_notifications(db, owner.id) == 1

    # 2. erneuter POST = Un-Like → keine zusätzliche Notification
    resp = client.post(f"/dashboard/activities/{activity.id}/like")
    assert resp.status_code == 200
    assert resp.get_json()["liked"] is False
    # ua3l: die ungelesene Like-Notification wird beim Un-Like zurückgenommen
    assert _count_like_notifications(db, owner.id) == 0


# --- ua3l: Dedup + Un-Like-Rücknahme von Like-Notifications ---------------

def _count_unread_like_notifications(db, user_id):
    from app.models.notification import Notification

    return db.session.scalar(
        db.select(db.func.count())
        .select_from(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.type == "activity_liked",
            Notification.read_at.is_(None),
        )
    )


def _latest_like_message(db, user_id):
    """Text der neuesten ungelesenen (gebündelten) Like-Notification."""
    from app.models.notification import Notification

    return db.session.scalar(
        db.select(Notification.message)
        .where(
            Notification.user_id == user_id,
            Notification.type == "activity_liked",
            Notification.read_at.is_(None),
        )
        .order_by(Notification.created_at.desc())
        .limit(1)
    )


def test_relike_after_unlike_yields_single_notification(client, db):
    """like → unlike → like erzeugt genau EINE ungelesene Notification (kein Spam)."""
    owner, activity = _setup_owner_with_activity(client, db)
    _create_and_login(client, db, email="relike_friend@test.com")

    client.post(f"/dashboard/activities/{activity.id}/like")    # like
    client.post(f"/dashboard/activities/{activity.id}/like")    # unlike → zurückgenommen
    client.post(f"/dashboard/activities/{activity.id}/like")    # re-like

    assert _count_unread_like_notifications(db, owner.id) == 1


def test_two_different_likers_bundled_into_one(client, db):
    """s779: Zwei verschiedene Liker → EINE gebündelte Notification ('A und B')."""
    owner, activity = _setup_owner_with_activity(client, db)

    _create_and_login(client, db, email="liker_one@test.com")
    client.post(f"/dashboard/activities/{activity.id}/like")
    client.post("/auth/logout")

    _create_and_login(client, db, email="liker_two@test.com")
    client.post(f"/dashboard/activities/{activity.id}/like")

    assert _count_unread_like_notifications(db, owner.id) == 1
    msg = _latest_like_message(db, owner.id)
    assert " und " in msg and msg.endswith("haben deinen Beitrag geliked")


def test_three_likers_bundled_message(client, db):
    """s779: Drei Liker → eine Notification 'X und 2 weitere'."""
    owner, activity = _setup_owner_with_activity(client, db)
    for email in ("liker_a@test.com", "liker_b@test.com", "liker_c@test.com"):
        _create_and_login(client, db, email=email)
        client.post(f"/dashboard/activities/{activity.id}/like")
        client.post("/auth/logout")

    assert _count_unread_like_notifications(db, owner.id) == 1
    assert "2 weitere haben deinen Beitrag geliked" in _latest_like_message(db, owner.id)


def test_unlike_one_of_two_shrinks_message(client, db):
    """s779: Un-Like eines von zwei Likern → Text schrumpft auf den Verbliebenen."""
    owner, activity = _setup_owner_with_activity(client, db)

    stayer = _create_and_login(client, db, email="stayer@test.com")
    stay_name = stayer.display_name
    client.post(f"/dashboard/activities/{activity.id}/like")
    client.post("/auth/logout")

    _create_and_login(client, db, email="leaver@test.com")
    client.post(f"/dashboard/activities/{activity.id}/like")    # like → 'leaver und stayer'
    assert _count_unread_like_notifications(db, owner.id) == 1
    client.post(f"/dashboard/activities/{activity.id}/like")    # un-like leaver

    assert _count_unread_like_notifications(db, owner.id) == 1
    assert _latest_like_message(db, owner.id) == f"{stay_name} hat deinen Beitrag geliked"


# ---------------------------------------------------------------------------
# 1t8s.5: Spenden-Voting auf dem Dashboard (Banner, Gewinner, Detail-Link)
# ---------------------------------------------------------------------------

def _create_finished_challenge_with_participation(db, user_id, status="accepted"):
    """Kürzlich beendete Challenge (innerhalb RECENT_FINISHED_DAYS) + Teilnahme."""
    today = date.today()
    challenge = Challenge(
        name="Voting Finished Challenge",
        start_date=today - timedelta(days=30),
        end_date=today - timedelta(days=3),
        penalty_per_miss=5.0,
        bailout_fee=25.0,
        created_by_id=user_id,
    )
    db.session.add(challenge)
    db.session.commit()
    db.session.add(
        ChallengeParticipation(
            user_id=user_id, challenge_id=challenge.id, status=status, weekly_goal=3
        )
    )
    db.session.commit()
    return challenge


def _create_poll(db, challenge_id, created_by_id, status="open", winner_proposal_id=None):
    from app.models.donation import DonationPoll

    poll = DonationPoll(
        challenge_id=challenge_id,
        status=status,
        max_votes_per_user=1,
        created_by_id=created_by_id,
        winner_proposal_id=winner_proposal_id,
    )
    db.session.add(poll)
    db.session.commit()
    return poll


def test_dashboard_shows_voting_banner_for_participant(client, db):
    """Beendete Challenge + offener Poll + Teilnehmer → Voting-Banner sichtbar."""
    user = _create_and_login(client, db, email="votebanner@test.com")
    challenge = _create_finished_challenge_with_participation(db, user.id)
    _create_poll(db, challenge.id, user.id, status="open")

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Abstimmung" in body
    assert f"/donation/{challenge.public_id}" in body


def test_dashboard_hides_voting_banner_for_non_participant(client, db):
    """Offener Poll, aber User ohne Teilnahme → kein Voting-Banner."""
    owner = _create_and_login(client, db, email="voteowner@test.com")
    challenge = _create_finished_challenge_with_participation(db, owner.id)
    _create_poll(db, challenge.id, owner.id, status="open")

    client.post("/auth/logout")
    outsider = User(email="voteoutsider@test.com", is_approved=True)
    outsider.set_password("testpass123")
    db.session.add(outsider)
    db.session.commit()
    client.post("/auth/login", data={"email": "voteoutsider@test.com", "password": "testpass123"})

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Abstimmung über das Spendenziel läuft" not in body


def test_dashboard_shows_winner_on_finished_card(client, db):
    """Poll closed + Gewinner → Gewinner-Name auf der Abschluss-Karte."""
    from app.models.donation import DonationProposal

    user = _create_and_login(client, db, email="votewinner@test.com")
    challenge = _create_finished_challenge_with_participation(db, user.id)
    proposal = DonationProposal(
        challenge_id=challenge.id,
        created_by_id=user.id,
        name="Seenotretter e.V.",
    )
    db.session.add(proposal)
    db.session.commit()
    _create_poll(
        db, challenge.id, user.id, status="closed", winner_proposal_id=proposal.id
    )

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Seenotretter e.V." in body
    assert "Spendenziel:" in body
    # Offener-Poll-Banner darf bei geschlossenem Poll nicht erscheinen
    assert "Abstimmung über das Spendenziel läuft" not in body


def test_challenge_detail_has_donation_link(client, db):
    """Challenge-Detailseite verlinkt auf die Spendenziel-Seite."""
    user = _create_and_login(client, db, email="detaillink@test.com")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    resp = client.get(f"/challenges/{challenge.public_id}")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert f"/donation/{challenge.public_id}" in body
    assert "Spendenziele" in body


def test_unlike_keeps_already_read_notification(client, db):
    """Eine bereits GELESENE Like-Notification bleibt beim Un-Like erhalten (historisch)."""
    from app.services import notifications as notif_service

    owner, activity = _setup_owner_with_activity(client, db)
    _create_and_login(client, db, email="readlike_friend@test.com")

    client.post(f"/dashboard/activities/{activity.id}/like")
    assert _count_unread_like_notifications(db, owner.id) == 1

    # Urheber liest die Notification → read_at gesetzt
    notif_service.mark_read(owner.id)
    assert _count_unread_like_notifications(db, owner.id) == 0

    # Un-Like darf die gelesene Notification NICHT löschen
    client.post(f"/dashboard/activities/{activity.id}/like")
    assert _count_like_notifications(db, owner.id) == 1
    assert _count_unread_like_notifications(db, owner.id) == 0


# ---------------------------------------------------------------------------
# vnjb: Dashboard-Hinweis "Spendenziel vorschlagen" während der Vorschlagsphase
# ---------------------------------------------------------------------------

def test_dashboard_shows_propose_hint_on_active_card(client, db):
    """Aktive Challenge + Teilnehmer + kein Poll → Vorschlags-Hinweis sichtbar."""
    user = _create_and_login(client, db, email="proposehint@test.com")
    challenge, _ = _create_challenge_with_participation(db, user.id)

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Spendenziel vorschlagen" in body
    assert f"/donation/{challenge.public_id}" in body


def test_dashboard_shows_propose_hint_on_finished_card(client, db):
    """Beendete Challenge ohne Poll + Teilnehmer → Vorschlags-Hinweis sichtbar."""
    user = _create_and_login(client, db, email="proposehintfin@test.com")
    challenge = _create_finished_challenge_with_participation(db, user.id)

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Spendenziel vorschlagen" in body
    assert f"/donation/{challenge.public_id}" in body


def test_dashboard_hides_propose_hint_when_poll_exists(client, db):
    """Sobald ein Poll existiert, verschwindet der Vorschlags-Hinweis."""
    user = _create_and_login(client, db, email="proposehintpoll@test.com")
    challenge = _create_finished_challenge_with_participation(db, user.id)
    _create_poll(db, challenge.id, user.id, status="open")

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Spendenziel vorschlagen" not in body


def test_dashboard_hides_propose_hint_for_non_participant(client, db):
    """User ohne Teilnahme sieht den Vorschlags-Hinweis nicht."""
    owner = _create_and_login(client, db, email="proposehintowner@test.com")
    _create_challenge_with_participation(db, owner.id)

    client.post("/auth/logout")
    outsider = User(email="proposehintout@test.com", is_approved=True)
    outsider.set_password("testpass123")
    db.session.add(outsider)
    db.session.commit()
    client.post("/auth/login", data={"email": "proposehintout@test.com", "password": "testpass123"})

    resp = client.get("/dashboard/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Spendenziel vorschlagen" not in body
