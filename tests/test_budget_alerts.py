import unittest.mock as mock
import pytest

from werkzeug.security import generate_password_hash
from app import app, db, mail
from models import User, BudgetLimit, BudgetAlert, Expense, Notification, MilestoneNotification, NotificationPreference


@pytest.fixture
def client():
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["WTF_CSRF_ENABLED"] = False

    with app.app_context():
        db.drop_all()
        db.create_all()

        user = User(username="budget_tester", email="tester@example.com", password_hash=generate_password_hash("StrongPass123!"))
        db.session.add(user)
        db.session.commit()

        with app.test_client() as test_client:
            with test_client.session_transaction() as sess:
                sess["_user_id"] = str(user.id)
                sess["_fresh"] = True
            yield test_client, user.id

        db.session.remove()
        db.drop_all()


def test_configurable_thresholds_and_status(client):
    test_client, user_id = client

    res = test_client.post(
        "/budget/limits",
        json={
            "category": "Food",
            "limit_amount": 10000,
            "currency": "INR",
            "thresholds": [75, 90, 100],
        },
    )
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["status"] == "success"
    assert payload["limit"]["thresholds"] == [75, 90, 100]

    status_res = test_client.get("/budget/status?month=2026-12")
    assert status_res.status_code == 200
    categories = status_res.get_json()["categories"]
    food = next(c for c in categories if c["category"] == "Food")
    assert food["thresholds"] == [75, 90, 100]
    assert food["triggered_thresholds"] == []


def test_threshold_alerts_fire_once_per_period_and_send_email_and_in_app(client):
    test_client, user_id = client

    test_client.post(
        "/budget/limits",
        json={
            "category": "Dining",
            "limit_amount": 1000,
            "currency": "INR",
            "thresholds": [80, 100],
        },
    )

    with mock.patch.object(mail, "send") as mock_send:
        # 1) 850 / 1000 -> crosses 80% once
        r1 = test_client.post(
            "/add_expense",
            json={"category": "Dining", "amount": 850, "date": "2026-12-02", "currency": "INR"},
        )
        assert r1.status_code == 200
        assert mock_send.call_count == 1

        # 2) Another 50 (total 900 -> 90%) -> 80% already fired for 2026-12, 100% not reached yet
        r2 = test_client.post(
            "/add_expense",
            json={"category": "Dining", "amount": 50, "date": "2026-12-03", "currency": "INR"},
        )
        assert r2.status_code == 200
        assert mock_send.call_count == 1

        # 3) Another 150 (total 1050 -> 105%) -> crosses 100% once
        r3 = test_client.post(
            "/add_expense",
            json={"category": "Dining", "amount": 150, "date": "2026-12-04", "currency": "INR"},
        )
        assert r3.status_code == 200
        assert mock_send.call_count == 2

        with app.app_context():
            alerts = BudgetAlert.query.filter_by(user_id=user_id, category="Dining", year_month="2026-12").all()
            assert sorted(a.threshold for a in alerts) == [80, 100]

            notifs = Notification.query.filter_by(user_id=user_id, type="overspend").all()
            assert len(notifs) == 2

            milestones = MilestoneNotification.query.filter_by(user_id=user_id, category="budget").all()
            assert len(milestones) == 2

        # 4) New month (2027-01) -> thresholds fire fresh for the new period
        r4 = test_client.post(
            "/add_expense",
            json={"category": "Dining", "amount": 850, "date": "2027-01-05", "currency": "INR"},
        )
        assert r4.status_code == 200
        assert mock_send.call_count == 3


def test_email_opt_out_suppresses_email_but_keeps_in_app_notifications(client):
    test_client, user_id = client

    pref_res = test_client.post(
        "/api/budget/notification-preferences",
        json={"email_notification": False},
    )
    assert pref_res.status_code == 200
    assert pref_res.get_json()["email_notification"] is False

    test_client.post(
        "/budget/limits",
        json={
            "category": "Shopping",
            "limit_amount": 2000,
            "currency": "INR",
            "thresholds": [80, 100],
        },
    )

    with mock.patch.object(mail, "send") as mock_send:
        res = test_client.post(
            "/add_expense",
            json={"category": "Shopping", "amount": 2100, "date": "2026-12-02", "currency": "INR"},
        )
        assert res.status_code == 200
        assert mock_send.call_count == 0

    with app.app_context():
        notifs = Notification.query.filter_by(user_id=user_id, type="overspend").all()
        assert len(notifs) == 2
