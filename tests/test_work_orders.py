import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import app


class WorkOrderTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        database = Path(folder) / "test_work_orders.sqlite3"
        self.enterContext(
            patch.dict(app.config, {"TESTING": True, "DATABASE": database})
        )
        self.client = app.test_client()

        self.request_data = {
            "resident_name": "Jordan Lee",
            "title": "Kitchen sink leak",
            "unit": "203",
            "description": "Water is pooling under the sink.",
        }
        self.suggestion = {
            "category": "Plumbing",
            "priority": "High",
            "reason": "An active leak can cause water damage.",
        }

    def test_resident_can_submit_request_and_staff_can_update_status(self):
        response = self.client.post("/", data=self.request_data)
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Request #1", dashboard.data)
        self.assertIn(b"Jordan Lee", dashboard.data)
        self.assertIn(b"Kitchen sink leak", dashboard.data)
        self.assertIn(b"Water is pooling under the sink.", dashboard.data)
        self.assertIn(b'value="New" selected', dashboard.data)

        response = self.client.post(
            "/maintenance/1/status", data={"status": "In Progress"}
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b'value="In Progress" selected', dashboard.data)

    def test_triage_suggestion_survives_status_change(self):
        response = self.client.post(
            "/",
            data={
                **self.request_data,
                "resident_phone": "202-555-0147",
                "resident_email": "jordan@example.com",
            },
        )
        self.assertEqual(response.status_code, 303)

        with patch("app.suggest_triage", return_value=self.suggestion) as triage:
            response = self.client.post("/maintenance", data={"order_id": "1"})
            self.assertEqual(response.status_code, 303)
            triage.assert_called_once_with(self.request_data["description"])

        response = self.client.post(
            "/maintenance/1/status", data={"status": "In Progress"}
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"202-555-0147", dashboard.data)
        self.assertIn(b"jordan@example.com", dashboard.data)
        self.assertIn(b"Category: Plumbing", dashboard.data)
        self.assertIn(b"Priority: High", dashboard.data)
        self.assertIn(b"An active leak can cause water damage.", dashboard.data)
        self.assertIn(b'value="In Progress" selected', dashboard.data)

    def test_staff_priority_is_saved_separately_from_ai_priority(self):
        response = self.client.post("/", data=self.request_data)
        self.assertEqual(response.status_code, 303)

        with patch("app.suggest_triage", return_value=self.suggestion):
            response = self.client.post("/maintenance", data={"order_id": "1"})
            self.assertEqual(response.status_code, 303)

        response = self.client.post(
            "/maintenance/1/priority", data={"priority": "Medium"}
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b'value="Medium" selected', dashboard.data)
        self.assertIn(b"Priority: High", dashboard.data)

    def test_appointment_survives_dashboard_reload(self):
        appointment = "2026-12-03T14:30"
        response = self.client.post("/", data=self.request_data)
        self.assertEqual(response.status_code, 303)

        self.assertEqual(self.client.get("/maintenance").status_code, 200)

        response = self.client.post(
            "/maintenance/1/appointment", data={"appointment_at": appointment}
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(f'value="{appointment}"'.encode(), dashboard.data)
        