import os
import tempfile
import unittest
from pathlib import Path

_database_dir = tempfile.TemporaryDirectory(prefix="kanakku-tests-")
os.environ["KANAKKU_DATABASE"] = str(Path(_database_dir.name) / "test.sqlite3")
os.environ["DATABASE_URL"] = ""
os.environ["KANAKKU_JWT_SECRET"] = "kanakku-integration-test-secret-0123456789"
os.environ["KANAKKU_ADMIN_EMAIL"] = "admin@example.com"
os.environ["KANAKKU_ADMIN_PASSWORD"] = "test-admin-password-123"
for _provider_setting in ("AI_API_URL", "AI_API_KEY", "AI_MODEL"):
    os.environ[_provider_setting] = ""
os.environ["AI_INPUT_COST_PER_1M"] = "0"
os.environ["AI_OUTPUT_COST_PER_1M"] = "0"

from fastapi.testclient import TestClient

from backend.main import app
from backend import main as main_module
from backend.core import database as database_module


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
        for screen in ("shared", "guide"):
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
