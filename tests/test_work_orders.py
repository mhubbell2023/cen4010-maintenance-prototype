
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
            patch.dict(app.config, {
                "TESTING": True,
                "DATABASE": database,
                "SECRET_KEY": "test-secret-key",
            })
        )

        self.client = app.test_client()

        with self.client.session_transaction() as session:
            session["staff_signed_in"] = True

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

    # Helper for creating requests with different properties
    def create_request(self, title, priority=None,
                       appointment=None, status=None):
        response = self.client.post(
            "/",
            data={**self.request_data, "title": title},
        )
        self.assertEqual(response.status_code, 303)

        order_id = int(response.location.split("submitted=")[1])

        if priority:
            response = self.client.post(
                f"/maintenance/{order_id}/priority",
                data={"priority": priority},
            )
            self.assertEqual(response.status_code, 303)

        if appointment:
            response = self.client.post(
                f"/maintenance/{order_id}/appointment",
                data={"appointment_at": appointment},
            )
            self.assertEqual(response.status_code, 303)

        if status:
            response = self.client.post(
                f"/maintenance/{order_id}/status",
                data={"status": status},
            )
            self.assertEqual(response.status_code, 303)

        return order_id

    # Existing workflow tests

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
            "/maintenance/1/status",
            data={"status": "In Progress"},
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
            response = self.client.post(
                "/maintenance",
                data={"order_id": "1"},
            )
            self.assertEqual(response.status_code, 303)
            triage.assert_called_once_with(
                self.request_data["description"]
            )

        response = self.client.post(
            "/maintenance/1/status",
            data={"status": "In Progress"},
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"202-555-0147", dashboard.data)
        self.assertIn(b"jordan@example.com", dashboard.data)
        self.assertIn(b"Category: Plumbing", dashboard.data)
        self.assertIn(b"Priority: High", dashboard.data)
        self.assertIn(
            b"An active leak can cause water damage.",
            dashboard.data,
        )
        self.assertIn(b'value="In Progress" selected', dashboard.data)

    def test_staff_priority_is_saved_separately_from_ai_priority(self):
        response = self.client.post("/", data=self.request_data)
        self.assertEqual(response.status_code, 303)

        with patch("app.suggest_triage", return_value=self.suggestion):
            response = self.client.post(
                "/maintenance",
                data={"order_id": "1"},
            )
            self.assertEqual(response.status_code, 303)

        response = self.client.post(
            "/maintenance/1/priority",
            data={"priority": "Medium"},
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

        self.assertEqual(
            self.client.get("/maintenance").status_code, 200
        )

        response = self.client.post(
            "/maintenance/1/appointment",
            data={"appointment_at": appointment},
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(
            f'value="{appointment}"'.encode(),
            dashboard.data,
        )

    # New sorting tests

    def test_sort_by_staff_priority(self):
        self.create_request(
            "Low priority request", priority="Low"
        )
        self.create_request("Unassigned request")
        self.create_request(
            "High priority request", priority="High"
        )
        self.create_request(
            "Medium priority request", priority="Medium"
        )

        dashboard = self.client.get("/maintenance?sort=priority")
        self.assertEqual(dashboard.status_code, 200)

        low = dashboard.data.index(b"Low priority request")
        unassigned = dashboard.data.index(b"Unassigned request")
        high = dashboard.data.index(b"High priority request")
        medium = dashboard.data.index(b"Medium priority request")

        self.assertLess(high, medium)
        self.assertLess(medium, low)
        self.assertLess(low, unassigned)

    def test_sort_ignores_ai_priority(self):
        first = self.create_request(
            "Staff low priority", priority="Low"
        )
        second = self.create_request(
            "Staff high priority", priority="High"
        )

        with patch("app.suggest_triage", return_value={
            **self.suggestion,
            "priority": "High",
        }):
            response = self.client.post(
                "/maintenance",
                data={"order_id": first},
            )
            self.assertEqual(response.status_code, 303)

        with patch("app.suggest_triage", return_value={
            **self.suggestion,
            "priority": "Low",
        }):
            response = self.client.post(
                "/maintenance",
                data={"order_id": second},
            )
            self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance?sort=priority")
        self.assertEqual(dashboard.status_code, 200)

        self.assertLess(
            dashboard.data.index(b"Staff high priority"),
            dashboard.data.index(b"Staff low priority"),
        )

    def test_sort_by_appointment(self):
        self.create_request(
            "Later appointment",
            appointment="2026-12-05T14:00",
        )
        self.create_request("No appointment")
        self.create_request(
            "Earlier appointment",
            appointment="2026-12-03T09:00",
        )

        dashboard = self.client.get(
            "/maintenance?sort=appointment"
        )
        self.assertEqual(dashboard.status_code, 200)

        earlier = dashboard.data.index(b"Earlier appointment")
        later = dashboard.data.index(b"Later appointment")
        unscheduled = dashboard.data.index(b"No appointment")

        self.assertLess(earlier, later)
        self.assertLess(later, unscheduled)

    # New filtering tests

    def test_filter_awaiting_staff_review(self):
        self.create_request("Pending review request")
        self.create_request(
            "Reviewed request",
            priority="High",
        )
        self.create_request(
            "Finished request",
            status="Completed",
        )

        dashboard = self.client.get(
            "/maintenance?filter=review"
        )
        self.assertEqual(dashboard.status_code, 200)

        self.assertIn(b"Pending review request", dashboard.data)
        self.assertNotIn(b"Reviewed request", dashboard.data)
        self.assertNotIn(b"Finished request", dashboard.data)

    def test_filter_awaiting_scheduling(self):
        self.create_request(
            "Needs scheduling",
            priority="High",
        )
        self.create_request("Needs review")
        self.create_request(
            "Already scheduled",
            priority="Medium",
            appointment="2026-12-04T10:00",
        )
        self.create_request(
            "Finished request",
            priority="Low",
            status="Completed",
        )

        dashboard = self.client.get(
            "/maintenance?filter=unscheduled"
        )
        self.assertEqual(dashboard.status_code, 200)

        self.assertIn(b"Needs scheduling", dashboard.data)
        self.assertNotIn(b"Needs review", dashboard.data)
        self.assertNotIn(b"Already scheduled", dashboard.data)
        self.assertNotIn(b"Finished request", dashboard.data)

    def test_filter_scheduled_requests(self):
        self.create_request(
            "Upcoming repair",
            priority="High",
            appointment="2026-12-04T10:00",
        )
        self.create_request(
            "Unscheduled repair",
            priority="Medium",
        )
        self.create_request(
            "Completed repair",
            priority="Low",
            appointment="2026-12-03T09:00",
            status="Completed",
        )

        dashboard = self.client.get(
            "/maintenance?filter=scheduled"
        )
        self.assertEqual(dashboard.status_code, 200)

        self.assertIn(b"Upcoming repair", dashboard.data)
        self.assertNotIn(b"Unscheduled repair", dashboard.data)
        self.assertNotIn(b"Completed repair", dashboard.data)

    def test_technician_assignment_persists(self):
        order_id = self.create_request("Leaking sink")

        response = self.client.post(
            f"/maintenance/{order_id}/appointment",
            data={
                "appointment_at": "2026-12-04T10:30",
                "assigned_technician": "John Smith",
            },
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"John Smith", dashboard.data)
        self.assertIn(b"2026-12-04T10:30", dashboard.data)

        response = self.client.post(
            f"/maintenance/{order_id}/status",
            data={"status": "In Progress"},
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"John Smith", dashboard.data)
        self.assertIn(b"2026-12-04T10:30", dashboard.data)
        self.assertIn(b'value="In Progress" selected', dashboard.data)

    def test_archive_completed_request(self):
        order_id = self.create_request(
            "Completed plumbing repair",
            status="Completed",
        )

        response = self.client.post(
            f"/maintenance/{order_id}/archive"
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertNotIn(
            b"Completed plumbing repair", dashboard.data
        )

        archived = self.client.get("/maintenance/archived")
        self.assertEqual(archived.status_code, 200)
        self.assertIn(
            b"Completed plumbing repair", archived.data
        )

    def test_cannot_archive_incomplete_request(self):
        for status in ("New", "In Progress"):
            with self.subTest(status=status):
                title = f"Unfinished repair - {status}"

                order_id = self.create_request(
                    title,
                    status=status,
                )

                response = self.client.post(
                    f"/maintenance/{order_id}/archive"
                )
                self.assertEqual(response.status_code, 400)

                dashboard = self.client.get("/maintenance")
                self.assertIn(title.encode(), dashboard.data)

                archived = self.client.get("/maintenance/archived")
                self.assertNotIn(title.encode(), archived.data)

    def test_restore_archived_request(self):
        order_id = self.create_request(
            "Restorable repair",
            status="Completed",
        )

        response = self.client.post(
            f"/maintenance/{order_id}/archive"
        )
        self.assertEqual(response.status_code, 303)

        response = self.client.post(
            f"/maintenance/{order_id}/restore"
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")
        self.assertIn(b"Restorable repair", dashboard.data)
        self.assertIn(b'value="Completed" selected', dashboard.data)

        archived = self.client.get("/maintenance/archived")
        self.assertNotIn(b"Restorable repair", archived.data)


    def test_archived_request_preserves_data(self):
        order_id = self.create_request(
            "Kitchen plumbing repair",
            priority="Medium",
        )

        response = self.client.post(
            f"/maintenance/{order_id}/appointment",
            data={
                "appointment_at": "2026-12-04T10:30",
                "assigned_technician": "John Smith",
            },
        )
        self.assertEqual(response.status_code, 303)

        with patch("app.suggest_triage", return_value=self.suggestion):
            response = self.client.post(
                "/maintenance",
                data={"order_id": order_id},
            )
            self.assertEqual(response.status_code, 303)

        response = self.client.post(
            f"/maintenance/{order_id}/status",
            data={"status": "Completed"},
        )
        self.assertEqual(response.status_code, 303)

        response = self.client.post(
            f"/maintenance/{order_id}/archive"
        )
        self.assertEqual(response.status_code, 303)

        archived = self.client.get("/maintenance/archived")

        self.assertIn(b"Kitchen plumbing repair", archived.data)
        self.assertIn(b"Water is pooling under the sink.", archived.data)
        self.assertIn(b"Medium", archived.data)
        self.assertIn(b"2026-12-04T10:30", archived.data)
        self.assertIn(b"John Smith", archived.data)
        self.assertIn(b"Plumbing", archived.data)
        self.assertIn(b"High", archived.data)
        self.assertIn(
            self.suggestion["reason"].encode(),
            archived.data,
        )

        response = self.client.post(
            f"/maintenance/{order_id}/restore"
        )
        self.assertEqual(response.status_code, 303)

        dashboard = self.client.get("/maintenance")

        self.assertIn(b"Kitchen plumbing repair", dashboard.data)
        self.assertIn(b"John Smith", dashboard.data)
        self.assertIn(b"2026-12-04T10:30", dashboard.data)
        self.assertIn(
            self.suggestion["reason"].encode(),
            dashboard.data,
        )

    def test_archived_request_cannot_be_modified(self):
        order_id = self.create_request(
            "Protected archived repair",
            priority="Medium",
            status="Completed",
        )

        response = self.client.post(
            f"/maintenance/{order_id}/archive"
        )
        self.assertEqual(response.status_code, 303)

        response = self.client.post(
            f"/maintenance/{order_id}/status",
            data={"status": "In Progress"},
        )
        self.assertEqual(response.status_code, 404)

        response = self.client.post(
            f"/maintenance/{order_id}/priority",
            data={"priority": "High"},
        )
        self.assertEqual(response.status_code, 404)

        response = self.client.post(
            f"/maintenance/{order_id}/appointment",
            data={
                "appointment_at": "2026-12-05T12:00",
                "assigned_technician": "Another Technician",
            },
        )
        self.assertEqual(response.status_code, 404)

        with patch("app.suggest_triage") as mock_triage:
            response = self.client.post(
                "/maintenance",
                data={"order_id": order_id},
            )
            self.assertEqual(response.status_code, 404)
            mock_triage.assert_not_called()

        archived = self.client.get("/maintenance/archived")

        self.assertIn(b"Status: Completed", archived.data)
        self.assertIn(b"Final priority: Medium", archived.data)
        self.assertNotIn(b"Another Technician", archived.data)

    def test_archive_routes_require_authentication(self):
        order_id = self.create_request(
            "Restricted maintenance record",
            status="Completed",
        )

        unauthenticated_client = app.test_client()

        response = unauthenticated_client.get(
            "/maintenance/archived"
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/staff/login", response.location)

        response = unauthenticated_client.post(
            f"/maintenance/{order_id}/archive"
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            f"/maintenance/{order_id}/archive"
        )
        self.assertEqual(response.status_code, 303)

        response = unauthenticated_client.post(
            f"/maintenance/{order_id}/restore"
        )
        self.assertEqual(response.status_code, 403)

        archived = self.client.get("/maintenance/archived")
        self.assertIn(
            b"Restricted maintenance record", archived.data
        )


if __name__ == "__main__":
    unittest.main()

        