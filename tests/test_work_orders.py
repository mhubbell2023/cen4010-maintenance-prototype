import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import app


class WorkOrderTests(unittest.TestCase):
    def test_resident_can_submit_request_and_staff_can_update_status(self):
        with TemporaryDirectory() as folder:
            database = Path(folder) / "test_work_orders.sqlite3"
            description = "Water is pooling under the sink."

            with patch.dict(app.config, {"TESTING": True, "DATABASE": database}):
                client = app.test_client()

                response = client.post(
                    "/",
                    data={"unit": "203", "description": description},
                )
                self.assertEqual(response.status_code, 303)

                dashboard = client.get("/maintenance")
                self.assertEqual(dashboard.status_code, 200)
                self.assertIn(b"Request #1", dashboard.data)
                self.assertIn(description.encode(), dashboard.data)
                self.assertIn(b'value="New" selected', dashboard.data)

                response = client.post(
                    "/maintenance/1/status",
                    data={"status": "In Progress"},
                )
                self.assertEqual(response.status_code, 303)

                dashboard = client.get("/maintenance")
                self.assertIn(b'value="In Progress" selected', dashboard.data)

    def test_triage_suggestion_survives_status_change(self):
        with TemporaryDirectory() as folder:
            database = Path(folder) / "test_work_orders.sqlite3"
            description = "Water is pooling under the sink."
            suggestion = {
                "category": "Plumbing",
                "priority": "High",
                "reason": "An active leak can cause water damage.",
            }

            with patch.dict(app.config, {"TESTING": True, "DATABASE": database}):
                client = app.test_client()

                response = client.post(
                    "/",
                    data={"unit": "203", "description": description},
                )
                self.assertEqual(response.status_code, 303)

                with patch("app.suggest_triage", return_value=suggestion) as triage:
                    response = client.post("/maintenance", data={"order_id": "1"})
                    self.assertEqual(response.status_code, 303)
                    triage.assert_called_once_with(description)

                response = client.post(
                    "/maintenance/1/status",
                    data={"status": "In Progress"},
                )
                self.assertEqual(response.status_code, 303)

                dashboard = client.get("/maintenance")
                self.assertEqual(dashboard.status_code, 200)
                self.assertIn(b"Category: Plumbing", dashboard.data)
                self.assertIn(b"Priority: High", dashboard.data)
                self.assertIn(b"An active leak can cause water damage.", dashboard.data)
                self.assertIn(b'value="In Progress" selected', dashboard.data)

    def test_staff_priority_is_saved_separately_from_ai_priority(self):
        with TemporaryDirectory() as folder:
            database = Path(folder) / "test_work_orders.sqlite3"
            suggestion = {
                "category": "Plumbing",
                "priority": "High",
                "reason": "An active leak can cause water damage.",
            }

            with patch.dict(app.config, {"TESTING": True, "DATABASE": database}):
                client = app.test_client()

                response = client.post(
                    "/",
                    data={"unit": "203", "description": "Water is pooling under the sink."},
                )
                self.assertEqual(response.status_code, 303)

                with patch("app.suggest_triage", return_value=suggestion):
                    response = client.post("/maintenance", data={"order_id": "1"})
                    self.assertEqual(response.status_code, 303)

                response = client.post(
                    "/maintenance/1/priority",
                    data={"priority": "Medium"},
                )
                self.assertEqual(response.status_code, 303)

                dashboard = client.get("/maintenance")
                self.assertEqual(dashboard.status_code, 200)
                self.assertIn(b'value="Medium" selected', dashboard.data)
                self.assertIn(b"Priority: High", dashboard.data)

    def test_appointment_survives_dashboard_reload(self):
        with TemporaryDirectory() as folder:
            database = Path(folder) / "test_work_orders.sqlite3"
            appointment = "2026-12-03T14:30"

            with patch.dict(app.config, {"TESTING": True, "DATABASE": database}):
                client = app.test_client()

                response = client.post(
                    "/",
                    data={"unit": "203", "description": "Kitchen sink leak."},
                )
                self.assertEqual(response.status_code, 303)

                # Open the dashboard as staff before submitting the form.
                self.assertEqual(client.get("/maintenance").status_code, 200)

                response = client.post(
                    "/maintenance/1/appointment",
                    data={"appointment_at": appointment},
                )
                self.assertEqual(response.status_code, 303)

                dashboard = client.get("/maintenance")
                self.assertEqual(dashboard.status_code, 200)
                self.assertIn(f'value="{appointment}"'.encode(), dashboard.data)