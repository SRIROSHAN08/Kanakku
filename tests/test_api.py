import logging
import os
import tempfile
import unittest
from contextlib import nullcontext
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

_database_dir = tempfile.TemporaryDirectory(prefix="kanakku-tests-")
os.environ["KANAKKU_DATABASE"] = str(Path(_database_dir.name) / "test.sqlite3")
os.environ["DATABASE_URL"] = ""
os.environ["KANAKKU_JWT_SECRET"] = "kanakku-integration-test-secret-0123456789"
os.environ["KANAKKU_ADMIN_EMAIL"] = "admin@example.com"
os.environ["KANAKKU_ADMIN_PASSWORD"] = "test-admin-password-123"
os.environ["OAUTH_CLIENT_ID"] = ""
os.environ["OAUTH_CLIENT_SECRET"] = ""
os.environ["OAUTH_REDIRECT_URI"] = ""
for _provider_setting in ("AI_API_URL", "AI_API_KEY", "AI_MODEL"):
    os.environ[_provider_setting] = ""
os.environ["AI_INPUT_COST_PER_1M"] = "0"
os.environ["AI_OUTPUT_COST_PER_1M"] = "0"

from fastapi.testclient import TestClient

from backend.main import app
from backend.api import auth as auth_module
from backend.api import entries as entries_module
from backend import main as main_module
from backend.core import database as database_module


class StubGoogleResponse:
    def __init__(self, body: dict) -> None:
        self.body = body

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self.body


class StubGoogleClient:
    def __init__(self, email: str, subject: str, verified: bool = True) -> None:
        self.email = email
        self.subject = subject
        self.verified = verified

    def post(self, _url: str, data: dict, headers: dict) -> StubGoogleResponse:
        self.assert_token_exchange(data, headers)
        return StubGoogleResponse({"access_token": "test-access-token"})

    def get(self, _url: str, headers: dict) -> StubGoogleResponse:
        if headers.get("Authorization") != "Bearer test-access-token":
            raise AssertionError("Expected the Google access token in the userinfo request")
        return StubGoogleResponse(
            {"sub": self.subject, "email": self.email, "email_verified": self.verified}
        )

    @staticmethod
    def assert_token_exchange(data: dict, headers: dict) -> None:
        if data.get("grant_type") != "authorization_code" or headers.get("Accept") != "application/json":
            raise AssertionError("Unexpected Google token exchange parameters")


class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.context = TestClient(app)
        cls.client = cls.context.__enter__()
        cls.client.post(
            "/api/auth/login",
            json={"email": "admin@example.com", "password": "test-admin-password-123"},
        )
        cls.admin = cls.client
        cls.alice = TestClient(app)
        cls.alice.post(
            "/api/auth/register",
            json={"email": "alice@example.com", "password": "alice-secure-password"},
        )
        cls.bob = TestClient(app)
        cls.bob.post(
            "/api/auth/register",
            json={"email": "bob@example.com", "password": "bob-secure-password"},
        )
        cls.alice.post(
            "/api/entries",
            headers=cls.csrf(cls.alice),
            json={
                "type": "expense", "amount": 4000, "category": "Friends paid",
                "friend_name": "Maya", "note": "Dinner", "date": "2026-12-02",
            },
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.context.__exit__(None, None, None)
        _database_dir.cleanup()

    @staticmethod
    def sign_in(client: TestClient, email: str, password: str) -> None:
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text

    @staticmethod
    def csrf(client: TestClient) -> dict[str, str]:
        token = client.cookies.get("kanakku_csrf")
        return {"X-CSRF-Token": token} if token else {}

    def test_registration_password_policy_and_user_isolation(self) -> None:
        too_short = self.admin.post(
            "/api/auth/register",
            json={"email": "short@example.com", "password": "short"},
        )
        self.assertEqual(too_short.status_code, 422)
        charlie = TestClient(app)
        response = charlie.post(
            "/api/auth/register",
            json={"email": "charlie@example.com", "password": "charlie-secure-password"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["role"], "user")

        created = charlie.post(
            "/api/entries",
            headers=self.csrf(charlie),
            json={
                "type": "expense", "amount": 4000, "category": "Friends paid",
                "friend_name": "Maya", "note": "Dinner", "date": "2026-12-02",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(len(charlie.get("/api/entries").json()), 1)
        self.assertEqual(self.bob.get("/api/entries").json(), [])
        self.assertEqual(self.bob.get("/api/friends").json(), [])

    def test_postgres_row_factory_accepts_statements_without_result_columns(self) -> None:
        cursor = type("Cursor", (), {"description": None})()
        make_row = database_module.compatibility_row_factory(cursor)
        self.assertEqual(make_row([]), {})

    def test_salary_income_category_accepts_income_entries(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "income@example.com", "password": "income-secure-password"},
        )
        response = user.post(
            "/api/entries",
            headers=self.csrf(user),
            json={
                "type": "income",
                "amount": 50000,
                "category": "Salary & income",
                "note": "Monthly salary",
                "date": "2026-12-03",
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["type"], "income")
        self.assertEqual(response.json()["category"], "Salary & income")
        self.assertEqual(user.get("/api/dashboard?month=2026-12").json()["income"], 50000)

        invalid_expense = user.post(
            "/api/entries",
            headers=self.csrf(user),
            json={
                "type": "expense",
                "amount": 20,
                "category": "Salary & income",
                "note": "",
                "date": "2026-12-03",
            },
        )
        self.assertEqual(invalid_expense.status_code, 422)

    def test_dashboard_current_balance_carries_salary_across_calendar_month(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "yearend@example.com", "password": "yearend-secure-password"},
        )
        headers = self.csrf(user)
        for entry_type, amount, category, entry_date in (
            ("income", 50000, "Salary & income", "2026-12-31"),
            ("expense", 12000, "Food & drink", "2026-12-30"),
            ("expense", 1000, "Transport", "2026-12-31"),
            ("expense", 1500, "Food & drink", "2027-01-01"),
        ):
            response = user.post(
                "/api/entries",
                headers=headers,
                json={
                    "type": entry_type, "amount": amount, "category": category,
                    "note": category, "date": entry_date,
                },
            )
            self.assertEqual(response.status_code, 201, response.text)

        class FixedDate(date):
            @classmethod
            def today(cls) -> date:
                return cls(2027, 1, 1)

        with patch.object(entries_module, "DateType", FixedDate):
            dashboard = user.get("/api/dashboard?month=2027-01").json()

        self.assertEqual(dashboard["income"], 0)
        self.assertEqual(dashboard["remaining"], -1500)
        self.assertEqual(dashboard["salary_cycle"]["salary_date"], "2026-12-31")
        self.assertEqual(dashboard["salary_cycle"]["income"], 50000)
        self.assertEqual(dashboard["salary_cycle"]["expenses"], 2500)
        self.assertEqual(dashboard["salary_cycle"]["remaining"], 47500)

    def test_borrowing_tracks_receipt_repayment_and_undo_without_inflating_income(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "borrowing@example.com", "password": "borrowing-secure-password"},
        )
        headers = self.csrf(user)
        created = user.post(
            "/api/borrowings",
            headers=headers,
            json={
                "amount": 1000,
                "lender_name": "Asha",
                "note": "Emergency",
                "date": "2026-12-04",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        borrowing = created.json()
        self.assertEqual(borrowing["friend_name"], "Asha")
        self.assertEqual(user.get("/api/dashboard?month=2026-12").json()["income"], 0)
        self.assertEqual(user.get("/api/dashboard?month=2026-12").json()["remaining"], 1000)

        partial = user.post(
            f"/api/borrowings/{borrowing['id']}/repayments",
            headers=headers,
            json={"amount": 300, "date": "2026-12-05", "note": ""},
        )
        self.assertEqual(partial.status_code, 201, partial.text)
        self.assertEqual(user.get("/api/borrowings").json()[0]["outstanding"], 700)
        dashboard = user.get("/api/dashboard?month=2026-12").json()
        self.assertEqual(dashboard["income"], 0)
        self.assertEqual(dashboard["remaining"], 700)
        self.assertEqual(dashboard["loan_repayments"], 300)

        repayment_id = partial.json()["id"]
        edit_repayment = user.put(
            f"/api/entries/{repayment_id}",
            headers=headers,
            json={"amount": 250},
        )
        self.assertEqual(edit_repayment.status_code, 409)
        delete_repayment = user.delete(f"/api/entries/{repayment_id}", headers=headers)
        self.assertEqual(delete_repayment.status_code, 409)

        overpayment = user.post(
            f"/api/borrowings/{borrowing['id']}/repayments",
            headers=headers,
            json={"amount": 701, "date": "2026-12-05", "note": ""},
        )
        self.assertEqual(overpayment.status_code, 422)

        undone = user.post("/api/history/undo", headers=headers)
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertEqual(user.get("/api/borrowings").json()[0]["outstanding"], 1000)
        redone = user.post("/api/history/redo", headers=headers)
        self.assertEqual(redone.status_code, 200, redone.text)
        self.assertEqual(user.get("/api/borrowings").json()[0]["outstanding"], 700)

        self.assertEqual(self.bob.get("/api/borrowings").json(), [])

    def test_trips_tag_expenses_preserve_balance_and_support_lifecycle(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "trips@example.com", "password": "trips-secure-password"},
        )
        headers = self.csrf(user)
        today = date.today().isoformat()
        user.post(
            "/api/entries",
            headers=headers,
            json={
                "type": "income", "amount": 2000, "category": "Salary & income",
                "note": "Salary", "date": today,
            },
        )
        created = user.post(
            "/api/trips",
            headers=headers,
            json={"title": "Coastal weekend", "budget": 1000},
        )
        self.assertEqual(created.status_code, 201, created.text)
        trip_id = created.json()["id"]
        second_trip = user.post(
            "/api/trips",
            headers=headers,
            json={"title": "Another trip"},
        )
        self.assertEqual(second_trip.status_code, 409)

        included = user.post(
            "/api/entries",
            headers=headers,
            json={
                "type": "expense", "amount": 500, "category": "Food & drink",
                "note": "Dinner", "date": today,
            },
        )
        self.assertEqual(included.status_code, 201, included.text)
        self.assertEqual(included.json()["trip_id"], trip_id)
        excluded = user.post(
            "/api/entries",
            headers=headers,
            json={
                "type": "expense", "amount": 250, "category": "Utilities",
                "note": "Home bill", "date": today, "include_in_active_trip": False,
            },
        )
        self.assertEqual(excluded.status_code, 201, excluded.text)
        self.assertIsNone(excluded.json()["trip_id"])

        split = user.post(
            "/api/shared-expenses",
            headers=headers,
            json={
                "amount": 200, "member_count": 2, "category": "Transport",
                "note": "Taxi", "date": today,
            },
        )
        self.assertEqual(split.status_code, 201, split.text)
        paid = user.post(
            f"/api/shared-expenses/{split.json()['id']}/members/{split.json()['members'][0]['id']}/settle",
            headers=headers,
            json={"status": "paid", "date": today},
        )
        self.assertEqual(paid.status_code, 200, paid.text)
        trip = user.get("/api/trips").json()[0]
        self.assertEqual(trip["net_spent"], 600)
        self.assertEqual(trip["gross_spent"], 700)
        self.assertEqual(trip["reimbursements"], 100)
        self.assertEqual(
            {item["category"]: item["amount"] for item in trip["categories"]},
            {"Food & drink": 500, "Transport": 100},
        )
        self.assertEqual(user.get(f"/api/dashboard?month={date.today():%Y-%m}").json()["remaining"], 1150)
        self.assertEqual(self.bob.get("/api/trips").json(), [])

        renamed = user.post(
            f"/api/trips/{trip_id}/edit",
            headers=headers,
            json={"title": "Coastal long weekend", "budget": 1200},
        )
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["title"], "Coastal long weekend")
        self.assertEqual(renamed.json()["budget"], 1200)
        completed = user.post(f"/api/trips/{trip_id}/complete", headers=headers)
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(completed.json()["status"], "completed")
        next_trip = user.post(
            "/api/trips",
            headers=headers,
            json={"title": "City break"},
        )
        self.assertEqual(next_trip.status_code, 201, next_trip.text)
        reopen_conflict = user.post(f"/api/trips/{trip_id}/reopen", headers=headers)
        self.assertEqual(reopen_conflict.status_code, 409)
        self.assertEqual(
            user.post(f"/api/trips/{next_trip.json()['id']}/complete", headers=headers).status_code,
            200,
        )
        reopened = user.post(f"/api/trips/{trip_id}/reopen", headers=headers)
        self.assertEqual(reopened.status_code, 200, reopened.text)
        self.assertEqual(reopened.json()["status"], "active")

    def test_google_sign_in_creates_and_links_verified_accounts(self) -> None:
        with (
            patch.object(auth_module, "OAUTH_CLIENT_ID", "test-google-client"),
            patch.object(auth_module, "OAUTH_CLIENT_SECRET", "test-google-secret"),
            patch.object(auth_module, "OAUTH_REDIRECT_URI", ""),
            patch.object(auth_module, "OAUTH_FRONTEND_URL", ""),
            patch.object(auth_module, "FRONTEND_ORIGINS", ["http://testserver"]),
        ):
            client = TestClient(app, follow_redirects=False)
            self.assertEqual(client.get("/api/auth/providers").json(), {"google": True})

            def finish_google_sign_in(email: str, subject: str) -> None:
                started = client.get(
                    "/api/auth/google/start",
                    headers={"referer": "http://testserver/"},
                    follow_redirects=False,
                )
                self.assertEqual(started.status_code, 302)
                query = parse_qs(urlparse(started.headers["location"]).query)
                state = query["state"][0]
                self.assertEqual(query["client_id"], ["test-google-client"])
                self.assertEqual(query["redirect_uri"], ["http://testserver/api/auth/google/callback"])
                with patch.object(
                    auth_module.httpx,
                    "Client",
                    return_value=nullcontext(StubGoogleClient(email, subject)),
                ):
                    callback = client.get(
                        "/api/auth/google/callback",
                        params={"code": "test-code", "state": state},
                        follow_redirects=False,
                    )
                self.assertEqual(callback.status_code, 303)
                self.assertEqual(callback.headers["location"], "http://testserver/")
                self.assertEqual(client.get("/api/auth/me").status_code, 200)

            finish_google_sign_in("alice@example.com", "google-sub-alice")
            finish_google_sign_in("google-user@example.com", "google-sub-new-user")
            with database_module.connect() as connection:
                linked = connection.execute(
                    "SELECT google_sub FROM users WHERE email = ?",
                    ("alice@example.com",),
                ).fetchone()
                created = connection.execute(
                    "SELECT google_sub, role FROM users WHERE email = ?",
                    ("google-user@example.com",),
                ).fetchone()
            self.assertEqual(linked["google_sub"], "google-sub-alice")
            self.assertEqual(created["google_sub"], "google-sub-new-user")
            self.assertEqual(created["role"], "user")

    def test_google_sign_in_rejects_invalid_oauth_state(self) -> None:
        with (
            patch.object(auth_module, "OAUTH_CLIENT_ID", "test-google-client"),
            patch.object(auth_module, "OAUTH_CLIENT_SECRET", "test-google-secret"),
            patch.object(auth_module, "OAUTH_FRONTEND_URL", ""),
            patch.object(auth_module, "FRONTEND_ORIGINS", ["http://testserver"]),
        ):
            client = TestClient(app, follow_redirects=False)
            response = client.get(
                "/api/auth/google/callback",
                params={"code": "test-code", "state": "forged-state"},
                follow_redirects=False,
            )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "http://testserver/?auth_error=google_failed")

    def test_google_sign_in_rejects_unverified_email(self) -> None:
        with (
            patch.object(auth_module, "OAUTH_CLIENT_ID", "test-google-client"),
            patch.object(auth_module, "OAUTH_CLIENT_SECRET", "test-google-secret"),
            patch.object(auth_module, "OAUTH_FRONTEND_URL", ""),
            patch.object(auth_module, "FRONTEND_ORIGINS", ["http://testserver"]),
        ):
            client = TestClient(app, follow_redirects=False)
            started = client.get(
                "/api/auth/google/start",
                headers={"referer": "http://testserver/"},
                follow_redirects=False,
            )
            state = parse_qs(urlparse(started.headers["location"]).query)["state"][0]
            with patch.object(
                auth_module.httpx,
                "Client",
                return_value=nullcontext(
                    StubGoogleClient("unverified@example.com", "google-sub-unverified", False)
                ),
            ):
                response = client.get(
                    "/api/auth/google/callback",
                    params={"code": "test-code", "state": state},
                    follow_redirects=False,
                )
            self.assertEqual(response.headers["location"], "http://testserver/?auth_error=google_failed")
            self.assertEqual(client.get("/api/auth/me").status_code, 401)

    def test_oauth_access_log_filter_redacts_callback_query(self) -> None:
        from backend.core.logging_config import OAuthAccessLogFilter

        record = logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            __file__,
            1,
            '%s - "%s %s HTTP/%s" %d',
            ("127.0.0.1", "GET", "/api/auth/google/callback?code=secret&state=secret", "1.1", 303),
            None,
        )
        self.assertTrue(OAuthAccessLogFilter().filter(record))
        self.assertNotIn("secret", record.getMessage())
        self.assertIn("[query redacted]", record.getMessage())

    def test_csrf_is_required_for_authenticated_financial_changes(self) -> None:
        response = self.admin.post(
            "/api/entries",
            json={
                "type": "expense", "amount": 12, "category": "Food & drink",
                "note": "Coffee", "date": "2026-12-02",
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_user_cannot_access_administrator_analytics(self) -> None:
        user = TestClient(app)
        self.sign_in(user, "alice@example.com", "alice-secure-password")
        self.assertEqual(user.get("/api/admin/overview").status_code, 403)

    def test_undo_and_redo_preserve_repayment_ledger(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "undo@example.com", "password": "undo-secure-password"},
        )
        headers = self.csrf(user)
        created = user.post(
            "/api/entries",
            headers=headers,
            json={
                "type": "expense", "amount": 4000, "category": "Friends paid",
                "friend_name": "Nila", "note": "Cab", "date": "2026-12-02",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        loan = user.get("/api/friends").json()[0]
        repayment = user.post(
            f"/api/entries/{loan['id']}/repayments",
            headers=headers,
            json={"amount": 4000, "date": "2026-12-02", "note": "Paid in full"},
        )
        self.assertEqual(repayment.status_code, 201, repayment.text)
        self.assertEqual(user.get("/api/friends").json(), [])
        expense = next(entry for entry in user.get("/api/entries").json() if entry["id"] == loan["id"])
        self.assertEqual(expense["repaid"], 4000)
        self.assertEqual(expense["outstanding"], 0)

        undone = user.post("/api/history/undo", headers=headers)
        self.assertEqual(undone.status_code, 200, undone.text)
        self.assertEqual(user.get("/api/friends").json()[0]["outstanding"], 4000)
        expense = next(entry for entry in user.get("/api/entries").json() if entry["id"] == loan["id"])
        self.assertEqual(expense["repaid"], 0)

        redone = user.post("/api/history/redo", headers=headers)
        self.assertEqual(redone.status_code, 200, redone.text)
        self.assertEqual(user.get("/api/friends").json(), [])

    def test_shared_expense_settlements_preserve_history_and_reconcile_categories(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "split@example.com", "password": "split-secure-password"},
        )
        headers = self.csrf(user)
        invalid_category = user.post(
            "/api/shared-expenses",
            headers=headers,
            json={
                "amount": 10, "member_count": 2, "category": "Unlisted",
                "note": "", "date": "2026-12-03",
            },
        )
        self.assertEqual(invalid_category.status_code, 422)
        created = user.post(
            "/api/shared-expenses",
            headers=headers,
            json={
                "amount": 1000, "member_count": 4, "category": "Food & drink",
                "note": "Group dinner", "date": "2026-12-03",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        split = created.json()
        self.assertEqual(len(split["members"]), 3)
        self.assertEqual([member["share_amount"] for member in split["members"]], [250, 250, 250])
        for screen in ("shared", "borrowed", "trips", "guide"):
            activity = user.post(
                "/api/events",
                headers=headers,
                json={"event_type": "page_view", "screen": screen},
            )
            self.assertEqual(activity.status_code, 202, activity.text)

        paid = user.post(
            f"/api/shared-expenses/{split['id']}/members/{split['members'][0]['id']}/settle",
            headers=headers,
            json={"status": "paid", "date": "2026-12-04"},
        )
        self.assertEqual(paid.status_code, 200, paid.text)
        covered = user.post(
            f"/api/shared-expenses/{split['id']}/members/{split['members'][1]['id']}/settle",
            headers=headers,
            json={"status": "covered", "date": "2026-12-04"},
        )
        self.assertEqual(covered.status_code, 200, covered.text)
        self.assertEqual(covered.json()["outstanding"], 250)
        self.assertEqual([member["status"] for member in covered.json()["members"]], ["paid", "covered", "pending"])

        blocked_edit = user.put(
            f"/api/entries/{split['entry_id']}",
            headers=headers,
            json={"amount": 1100},
        )
        blocked_delete = user.delete(f"/api/entries/{split['entry_id']}", headers=headers)
        self.assertEqual(blocked_edit.status_code, 409)
        self.assertEqual(blocked_delete.status_code, 409)

        dashboard = user.get("/api/dashboard?month=2026-12").json()
        self.assertEqual(dashboard["reimbursements"], 250)
        self.assertEqual(dashboard["categories"], [{"category": "Food & drink", "amount": 750}])
        analysis = user.post(
            "/api/analyze",
            headers=headers,
            json={"message": "What is still owed?", "month": "2026-12"},
        )
        self.assertEqual(analysis.status_code, 200, analysis.text)
        self.assertIn("₹250", analysis.json()["answer"])

        self.assertEqual(user.post("/api/history/undo", headers=headers).status_code, 200)
        self.assertEqual(user.post("/api/history/undo", headers=headers).status_code, 200)
        undone_split = user.get("/api/shared-expenses").json()[0]
        self.assertTrue(all(member["status"] == "pending" for member in undone_split["members"]))
        updated = user.put(
            f"/api/entries/{split['entry_id']}",
            headers=headers,
            json={"amount": 1200, "member_count": 3, "category": "Utilities"},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["category"], "Utilities")
        self.assertEqual(updated.json()["member_count"], 3)
        self.assertEqual(len(user.get("/api/shared-expenses").json()[0]["members"]), 2)

        deleted = user.delete(f"/api/entries/{split['entry_id']}", headers=headers)
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(user.get("/api/shared-expenses").json(), [])
        self.assertEqual(user.post("/api/history/undo", headers=headers).status_code, 200)
        self.assertEqual(len(user.get("/api/shared-expenses").json()), 1)

    def test_expense_edit_delete_and_undo(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "edit@example.com", "password": "edit-secure-password"},
        )
        headers = self.csrf(user)
        created = user.post(
            "/api/entries",
            headers=headers,
            json={
                "type": "expense", "amount": 85, "category": "Fuel",
                "note": "Commute", "date": "2026-12-02",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        entry_id = created.json()["id"]
        updated = user.put(
            f"/api/entries/{entry_id}",
            headers=headers,
            json={"amount": 90, "category": "Utilities", "note": "Monthly bill"},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["amount"], 90)
        self.assertEqual(updated.json()["category"], "Utilities")
        self.assertEqual(user.post("/api/history/undo", headers=headers).status_code, 200)
        self.assertEqual(user.get("/api/entries").json()[0]["category"], "Fuel")
        self.assertEqual(user.delete(f"/api/entries/{entry_id}", headers=headers).status_code, 200)
        self.assertEqual(user.get("/api/entries").json(), [])
        self.assertEqual(user.post("/api/history/undo", headers=headers).status_code, 200)
        self.assertEqual(len(user.get("/api/entries").json()), 1)

    def test_admin_metrics_are_aggregate_and_user_scoped(self) -> None:
        response = self.admin.get("/api/admin/overview")
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertGreaterEqual(data["users"]["total"], 2)
        self.assertGreaterEqual(data["transactions"]["total"], 1)
        self.assertIn("recent_events", data)
        self.assertNotIn("note", str(data))

    def test_analyzer_usage_is_metered_without_saving_chat_content(self) -> None:
        user = TestClient(app)
        self.sign_in(user, "alice@example.com", "alice-secure-password")
        response = user.post(
            "/api/analyze",
            headers=self.csrf(user),
            json={"message": "What do my friends owe me?", "month": "2026-12"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("Maya", response.json()["answer"])
        admin_data = self.admin.get("/api/admin/overview").json()
        self.assertGreaterEqual(admin_data["ai"]["requests"], 1)
        self.assertNotIn("What do my friends owe me?", str(admin_data))

    def test_analyzer_tracks_spending_between_actual_salary_dates(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "salary-cycle@example.com", "password": "salary-cycle-secure-password"},
        )
        headers = self.csrf(user)
        today = date.today()
        previous_salary = today - timedelta(days=35)
        latest_salary = today - timedelta(days=10)
        invalid_expense = user.post(
            "/api/entries",
            headers=headers,
            json={
                "type": "expense", "amount": 10, "category": "Other income",
                "note": "", "date": today.isoformat(),
            },
        )
        self.assertEqual(invalid_expense.status_code, 422)

        def add_entry(entry_type: str, amount: int, category: str, entry_date: date) -> dict:
            response = user.post(
                "/api/entries",
                headers=headers,
                json={
                    "type": entry_type, "amount": amount, "category": category,
                    "note": category, "date": entry_date.isoformat(),
                },
            )
            self.assertEqual(response.status_code, 201, response.text)
            return response.json()

        add_entry("income", 50000, "Salary & income", previous_salary)
        add_entry("expense", 2500, "Food & drink", previous_salary + timedelta(days=5))
        add_entry("income", 60000, "Salary & income", latest_salary)
        add_entry("expense", 4000, "Food & drink", latest_salary + timedelta(days=2))
        add_entry("expense", 2000, "Transport", latest_salary + timedelta(days=5))
        other_income = add_entry(
            "income", 5000, "Other income", latest_salary + timedelta(days=6),
        )
        self.assertEqual(other_income["category"], "Other income")

        response = user.post(
            "/api/analyze",
            headers=headers,
            json={
                "message": "How am I spending since my last salary?",
                "month": today.strftime("%Y-%m"),
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn(f"Since your last salary on {latest_salary.isoformat()}", response.json()["answer"])
        self.assertIn("₹6,000", response.json()["answer"])
        self.assertIn("higher than the previous salary cycle", response.json()["answer"])
        self.assertIn("Food & drink is the top category at ₹4,000", response.json()["answer"])

    def test_analyzer_explains_when_no_salary_cycle_is_recorded(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "no-salary@example.com", "password": "no-salary-secure-password"},
        )
        headers = self.csrf(user)
        response = user.post(
            "/api/analyze",
            headers=headers,
            json={
                "message": "How am I spending since my last salary?",
                "month": date.today().strftime("%Y-%m"),
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("don’t have a salary credit date yet", response.json()["answer"])

    def test_release_announcements_are_seen_once_per_user(self) -> None:
        user = TestClient(app)
        user.post(
            "/api/auth/register",
            json={"email": "updates@example.com", "password": "updates-secure-password"},
        )
        headers = self.csrf(user)
        announcements = user.get("/api/announcements")
        self.assertEqual(announcements.status_code, 200, announcements.text)
        self.assertTrue(announcements.json())
        announcement = announcements.json()[0]
        self.assertFalse(announcement["seen"])

        seen = user.post(
            f"/api/announcements/{announcement['id']}/seen",
            headers=headers,
        )
        self.assertEqual(seen.status_code, 200, seen.text)
        duplicate = user.post(
            f"/api/announcements/{announcement['id']}/seen",
            headers=headers,
        )
        self.assertEqual(duplicate.status_code, 200, duplicate.text)
        self.assertTrue(user.get("/api/announcements").json()[0]["seen"])
        self.assertFalse(self.bob.get("/api/announcements").json()[0]["seen"])
        self.assertEqual(
            user.post("/api/announcements/unknown/seen", headers=headers).status_code,
            404,
        )

    def test_existing_unowned_entries_are_migrated_to_bootstrap_admin(self) -> None:
        legacy_path = Path(_database_dir.name) / "legacy.sqlite3"
        original_path = database_module.DATABASE_PATH
        try:
            import sqlite3

            with sqlite3.connect(legacy_path) as legacy:
                legacy.execute(
                    """
                    CREATE TABLE entries (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        type TEXT NOT NULL,
                        amount REAL NOT NULL,
                        category TEXT NOT NULL,
                        note TEXT NOT NULL DEFAULT '',
                        entry_date TEXT NOT NULL,
                        friend_name TEXT,
                        related_id INTEGER
                    )
                    """
                )
                legacy.execute(
                    """
                    INSERT INTO entries (type, amount, category, note, entry_date)
                    VALUES ('expense', 25, 'Food & drink', 'Legacy coffee', '2026-12-01')
                    """
                )
            database_module.DATABASE_PATH = legacy_path
            main_module.startup()
            with database_module.connect() as migrated:
                row = migrated.execute(
                    """
                    SELECT e.note, e.user_id, u.email FROM entries e
                    JOIN users u ON u.id = e.user_id WHERE e.note = 'Legacy coffee'
                    """
                ).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["email"], "admin@example.com")
        finally:
            database_module.DATABASE_PATH = original_path


if __name__ == "__main__":
    unittest.main()
