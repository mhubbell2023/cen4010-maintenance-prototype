"""Integration tests for WorkOrder Hub.

Exercise Flask routes, SQLite persistence, rendered templates, and access
restrictions using isolated temporary databases and upload directories.
AI responses are mocked to keep these tests reproducible without live API calls.
These tests validate application integration, not live AI accuracy.
"""

import unittest
import sqlite3
from contextlib import closing
from io import BytesIO
from PIL import Image
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


from app import app


class WorkOrderTests(unittest.TestCase):
    def setUp(self):
        """Isolate each test using temporary storage and simulated staff authentication."""
        # Automatically remove test data after each test, even on failure.
        folder = self.enterContext(TemporaryDirectory())
        database = Path(folder) / "test_work_orders.sqlite3"

        self.enterContext(
            patch.dict(app.config, {
                "TESTING": True,
                "DATABASE": database,
                "UPLOAD_FOLDER": Path(folder) / "uploads",
                "SECRET_KEY": "test-secret-key",
            })
        )

        self.client = app.test_client()

        # Simulate an authenticated staff session; this is not a login test.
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
            "external_specialist": "Possibly needed",
            "specialist_type": "Plumber",
        }
        

    # Request creation helper
    def create_request(self, title, priority=None,
                       appointment=None, status=None):
        """Submit a request and optionally configure staff-controlled workflow fields."""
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

    # Core maintenance workflow tests

    def test_resident_can_submit_request_and_staff_can_update_status(self):
        """Verify submission and subsequent staff status changes through the dashboard."""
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
        """Verify AI advice persists and contact information is excluded from the AI call."""
        response = self.client.post(
            "/",
            data={
                **self.request_data,
                "resident_phone": "202-555-0147",
                "resident_email": "jordan@example.com",
            },
        )
        self.assertEqual(response.status_code, 303)

        # Substitute a deterministic AI response and inspect the actual input.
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
        """Ensure staff decisions remain independent of AI priority recommendations."""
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
        """Verify the saved appointment is displayed after a fresh dashboard request."""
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

    # Sorting tests

    def test_sort_by_staff_priority(self):
        """Check that staff priority determines ordering, with unassigned requests last."""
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
        """Use conflicting AI and staff priorities to verify staff authority over sorting."""
        second = self.create_request(
            "Staff high priority", priority="High"
        )
        first = self.create_request(
            "Staff low priority", priority="Low"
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
        """Verify chronological appointment ordering with unscheduled requests last."""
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

    # Filtering tests

    def test_filter_awaiting_staff_review(self):
        """Show unreviewed active requests while excluding reviewed and completed records."""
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
        """Show reviewed active requests that still need an appointment."""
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
        """Show scheduled active requests while excluding completed and unscheduled records."""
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

    # Technician assignment tests

    def test_technician_assignment_persists(self):
        """Verify technician assignment and appointment survive a status change."""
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

    # Archiving and restoration tests

    def test_archive_completed_request(self):
        """Verify completed records move from the active dashboard to the archive."""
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
        """Reject archiving requests that are new or in progress."""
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
        """Return an archived record to the dashboard without changing its completed status."""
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
        """Verify archiving and restoration preserve request details and AI advice."""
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
        """Reject staff modifications and AI triage for archived records."""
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
        """Prevent unauthenticated clients from viewing or changing archived records."""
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


    # Image upload and access tests
    def create_test_image(self):
        """Generate an in-memory PNG fixture without relying on external files."""
        stream = BytesIO()
        with Image.new("RGB", (100, 100), color="blue") as image:
            image.save(stream, format="PNG")
        stream.seek(0)
        return stream

    def create_request_with_image(self):
        """Submit a multipart request with a synthetic photo and return its ID."""
        response = self.client.post("/", data={
            **self.request_data,
            "image": (self.create_test_image(), "test.png"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 303)
        return int(response.location.split("submitted=")[1])

    def test_submit_request_with_image(self):
        """Verify JPEG storage, dashboard visibility, and description-only AI input."""
        order_id = self.create_request_with_image()
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            result = connection.execute(
                "SELECT image_filename FROM work_orders WHERE id = ?", (order_id,)
            ).fetchone()
        self.assertIsNotNone(result)
        self.assertIsNotNone(result[0])
        self.assertTrue(result[0].endswith(".jpg"))
        image_path = Path(app.config["UPLOAD_FOLDER"]) / result[0]
        self.assertTrue(image_path.is_file())
        with Image.open(image_path) as image:
            self.assertEqual(image.format, "JPEG")
            image.verify()
        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(f"/maintenance/{order_id}/image".encode(), dashboard.data)
        with patch("app.suggest_triage", return_value=self.suggestion) as triage:
            response = self.client.post("/maintenance", data={"order_id": order_id})
            self.assertEqual(response.status_code, 303)
            triage.assert_called_once_with(self.request_data["description"])

    def test_submit_request_without_image(self):
        """Ensure a request can be saved without an optional photograph."""
        order_id = self.create_request("Request without photo")
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            result = connection.execute(
                "SELECT image_filename FROM work_orders WHERE id = ?", (order_id,)
            ).fetchone()
        self.assertIsNotNone(result)
        self.assertIsNone(result[0])

    def test_reject_invalid_image(self):
        """Reject invalid image content without saving a request or attachment."""
        response = self.client.post("/", data={
            **self.request_data,
            "image": (BytesIO(b"This is not an image"), "fake.jpg"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Upload a valid image file", response.data)
        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotIn(b"Kitchen sink leak", dashboard.data)
        folder = Path(app.config["UPLOAD_FOLDER"])
        self.assertFalse(folder.exists() and any(folder.iterdir()))

    def test_reject_oversized_image(self):
        """Reject uploads above the size limit without leaving stored records or files."""
        image = self.create_test_image()
        image.seek(0, 2)
        image.write(b"x" * (5 * 1024 * 1024))
        image.seek(0)
        response = self.client.post("/", data={
            **self.request_data, "image": (image, "large.png"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"5 MB or smaller", response.data)
        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotIn(b"Kitchen sink leak", dashboard.data)
        folder = Path(app.config["UPLOAD_FOLDER"])
        self.assertFalse(folder.exists() and any(folder.iterdir()))

    def test_staff_can_view_image(self):
        """Verify authenticated image access, JPEG content, and cache protection."""
        order_id = self.create_request_with_image()
        with self.client.get(f"/maintenance/{order_id}/image") as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "image/jpeg")
            self.assertIn("no-store", response.headers["Cache-Control"])
            with Image.open(BytesIO(response.data)) as image:
                self.assertEqual(image.format, "JPEG")
                image.verify()

    def test_image_requires_authentication(self):
        """Redirect unauthenticated image requests to staff login."""
        order_id = self.create_request_with_image()
        response = app.test_client().get(f"/maintenance/{order_id}/image")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/staff/login", response.location)

    def test_missing_image_returns_404(self):
        """Return not found for absent attachments and nonexistent request IDs."""
        order_id = self.create_request("No attached photo")
        for missing_id in (order_id, 99999):
            with self.subTest(order_id=missing_id):
                response = self.client.get(f"/maintenance/{missing_id}/image")
                self.assertEqual(response.status_code, 404)

    def test_image_survives_archive_and_restore(self):
        """Verify image bytes remain unchanged through archive and restore operations."""
        order_id = self.create_request_with_image()
        image_url = f"/maintenance/{order_id}/image"
        with self.client.get(image_url) as response:
            self.assertEqual(response.status_code, 200)
            original_image = response.data
        response = self.client.post(f"/maintenance/{order_id}/status", data={"status": "Completed"})
        self.assertEqual(response.status_code, 303)
        for action in ("archive", "restore"):
            response = self.client.post(f"/maintenance/{order_id}/{action}")
            self.assertEqual(response.status_code, 303)
            with self.client.get(image_url) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data, original_image)
        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(image_url.encode(), dashboard.data)


    # Resident tracking helper and tests
    def create_tracked_request(self, title="Kitchen sink leak"):
        """Create a request in a resident session and verify its private tracking link."""
        # Keep resident cookies separate from the authenticated staff client.
        resident = app.test_client()
        response = resident.post("/", data={**self.request_data, "title": title})
        self.assertEqual(response.status_code, 303)
        order_id = int(response.location.split("submitted=")[1])
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            token = connection.execute("SELECT tracking_token FROM work_orders WHERE id = ?", (order_id,)).fetchone()[0]
        self.assertTrue(token)
        url = f"/track/{token}"
        confirmation = resident.get(response.location)
        self.assertEqual(confirmation.status_code, 200)
        self.assertIn(url.encode(), confirmation.data)
        return resident, order_id, url

    def test_tracking_link_generated(self):
        """Verify the tracking link remains available on confirmation page refresh."""
        resident, order_id, url = self.create_tracked_request()
        self.assertIn(url.encode(), resident.get(f"/?submitted={order_id}").data)

    def test_resident_can_view_tracked_request(self):
        """Verify a fresh unauthenticated client can use the link and receives no-store headers."""
        _, _, url = self.create_tracked_request()
        response = app.test_client().get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Kitchen sink leak", response.data)
        self.assertIn(b"Water is pooling under the sink.", response.data)
        self.assertIn(b"New", response.data)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_invalid_tracking_token(self):
        """Reject a nonexistent tracking token with a not-found response."""
        self.create_tracked_request()
        self.assertEqual(app.test_client().get("/track/invalid-token").status_code, 404)

    def test_tracking_tokens_are_unique(self):
        """Verify distinct tokens resolve to their own request data only."""
        first, _, url1 = self.create_tracked_request("Sink leak")
        second, _, url2 = self.create_tracked_request("Broken dishwasher")
        self.assertNotEqual(url1, url2)
        for client, url, own, other in ((first, url1, b"Sink leak", b"Broken dishwasher"), (second, url2, b"Broken dishwasher", b"Sink leak")):
            response = client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertIn(own, response.data)
            self.assertNotIn(other, response.data)

    def test_tracking_link_not_exposed_to_other_session(self):
        """Prevent another session from discovering a tracking link using a request ID."""
        _, order_id, url = self.create_tracked_request()
        response = app.test_client().get(f"/?submitted={order_id}")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(url.encode(), response.data)

    def test_tracking_reflects_staff_changes(self):
        """Expose updated status and appointment without revealing the technician name."""
        resident, order_id, url = self.create_tracked_request()
        self.assertEqual(self.client.post(f"/maintenance/{order_id}/status", data={"status": "In Progress"}).status_code, 303)
        self.assertEqual(self.client.post(f"/maintenance/{order_id}/appointment", data={"appointment_at": "2026-12-04T10:30", "assigned_technician": "Test Technician"}).status_code, 303)
        response = resident.get(url)
        self.assertEqual(response.status_code, 200)
        for value in (b"In Progress", b"2026-12-04", b"10:30"):
            self.assertIn(value, response.data)
        self.assertNotIn(b"Test Technician", response.data)

    # Resident follow-up communication tests

    def test_resident_can_submit_follow_up(self):
        """Verify timestamped follow-up persistence without altering the original description."""
        resident, order_id, url = self.create_tracked_request()
        message = "The leak has gotten worse."
        self.assertEqual(resident.post(url + "/update", data={"message": message}).status_code, 303)
        response = resident.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn(message.encode(), response.data)
        self.assertIn(self.request_data["description"].encode(), response.data)
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            update = connection.execute("SELECT message, created_at FROM resident_updates WHERE order_id = ?", (order_id,)).fetchone()
            original = connection.execute("SELECT description FROM work_orders WHERE id = ?", (order_id,)).fetchone()[0]
        self.assertIsNotNone(update)
        self.assertEqual(update[0], message)
        self.assertTrue(update[1])
        self.assertEqual(original, self.request_data["description"])

    def test_multiple_follow_ups_are_preserved(self):
        """Verify successive messages remain visible in submission order."""
        resident, _, url = self.create_tracked_request()
        messages = ["The faucet has stopped leaking.", "The faucet is leaking again."]
        for message in messages:
            self.assertEqual(resident.post(url + "/update", data={"message": message}).status_code, 303)
        response = resident.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertLess(response.data.index(messages[0].encode()), response.data.index(messages[1].encode()))

    def test_follow_up_visible_to_staff(self):
        """Verify staff visibility, correct database association, and resident request isolation."""
        resident, order_id, url = self.create_tracked_request()
        other, other_id, other_url = self.create_tracked_request("Broken dishwasher")
        message = "Water is spreading onto the floor."
        self.assertEqual(resident.post(url + "/update", data={"message": message}).status_code, 303)
        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Resident follow-up updates", dashboard.data)
        self.assertIn(message.encode(), dashboard.data)
        self.assertNotIn(message.encode(), other.get(other_url).data)
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            rows = connection.execute("SELECT order_id, message FROM resident_updates").fetchall()
        self.assertEqual(rows, [(order_id, message)])

    def test_invalid_follow_up_rejected(self):
        """Reject invalid messages and tokens without inserting any follow-up records."""
        resident, _, url = self.create_tracked_request()
        for message in ("", "   ", "x" * 1001):
            with self.subTest(length=len(message)):
                self.assertEqual(resident.post(url + "/update", data={"message": message}).status_code, 400)
        self.assertEqual(resident.post("/track/invalid-token/update", data={"message": "Unauthorized update"}).status_code, 404)
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM resident_updates").fetchone()[0], 0)

    def test_completed_request_rejects_follow_up(self):
        """Verify completed requests hide the form and reject direct update submissions."""
        resident, order_id, url = self.create_tracked_request()
        self.assertEqual(self.client.post(f"/maintenance/{order_id}/status", data={"status": "Completed"}).status_code, 303)
        response = resident.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Submit update", response.data)
        # Bypass the hidden form to verify server-side enforcement.
        self.assertEqual(resident.post(url + "/update", data={"message": "Rejected update"}).status_code, 400)
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM resident_updates").fetchone()[0], 0)

    def test_archived_request_rejects_follow_up(self):
        """Reject archived updates and preserve earlier messages after restoration."""
        resident, order_id, url = self.create_tracked_request()
        self.assertEqual(resident.post(url + "/update", data={"message": "Original follow-up message."}).status_code, 303)
        self.assertEqual(self.client.post(f"/maintenance/{order_id}/status", data={"status": "Completed"}).status_code, 303)
        self.assertEqual(self.client.post(f"/maintenance/{order_id}/archive").status_code, 303)
        self.assertEqual(resident.post(url + "/update", data={"message": "Rejected archived update"}).status_code, 400)
        self.assertEqual(self.client.post(f"/maintenance/{order_id}/restore").status_code, 303)
        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Original follow-up message.", dashboard.data)
        self.assertNotIn(b"Rejected archived update", dashboard.data)


    # AI specialist recommendation integration tests

    def run_mock_triage(self, order_id, suggestion=None):
        """Generate a deterministic recommendation through the staff route."""
        with patch("app.suggest_triage", return_value=(
            self.suggestion if suggestion is None else suggestion
        )):
            response = self.client.post("/maintenance", data={"order_id": order_id})
        self.assertEqual(response.status_code, 303)

    def read_specialist(self, order_id):
        """Read persisted specialist fields using a separate database connection."""
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            return connection.execute(
                "SELECT external_specialist, specialist_type FROM triage_suggestions WHERE order_id = ?",
                (order_id,),
            ).fetchone()

    def test_specialist_recommendation_saved(self):
        """Verify both specialist fields are committed to SQLite."""
        order_id = self.create_request("Specialist persistence")
        self.run_mock_triage(order_id)
        self.assertEqual(self.read_specialist(order_id), ("Possibly needed", "Plumber"))

    def test_specialist_recommendation_displayed(self):
        """Verify a fresh dashboard request displays the saved recommendation."""
        order_id = self.create_request("Specialist display")
        self.run_mock_triage(order_id)
        response = self.client.get("/maintenance")
        self.assertEqual(response.status_code, 200)
        for value in (b"External specialist:", b"Possibly needed", b"Recommended specialist:", b"Plumber"):
            self.assertIn(value, response.data)

    def test_no_specialist_needed(self):
        """Show routine maintenance advice without a misleading specialist label."""
        order_id = self.create_request("Routine repair")
        self.run_mock_triage(order_id, {
            **self.suggestion, "category": "General maintenance", "priority": "Low",
            "reason": "Routine repair is sufficient.",
            "external_specialist": "Not indicated", "specialist_type": "None",
        })
        response = self.client.get("/maintenance")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Not indicated", response.data)
        self.assertNotIn(b"Recommended specialist:", response.data)
        self.assertEqual(self.read_specialist(order_id), ("Not indicated", "None"))

    def test_specialist_survives_archive_restore(self):
        """Preserve specialist advice on both dashboards throughout the lifecycle."""
        order_id = self.create_request("Archivable specialist advice", status="Completed")
        self.run_mock_triage(order_id)
        for action, page in (("archive", "/maintenance/archived"), ("restore", "/maintenance")):
            with self.subTest(action=action):
                self.assertEqual(self.client.post(f"/maintenance/{order_id}/{action}").status_code, 303)
                response = self.client.get(page)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Possibly needed", response.data)
                self.assertIn(b"Plumber", response.data)
                self.assertEqual(self.read_specialist(order_id), ("Possibly needed", "Plumber"))

    def test_rerun_triage_updates_specialist(self):
        """Replace AI advice without creating duplicate rows or changing staff priority."""
        order_id = self.create_request("Reassessed repair", priority="Medium")
        self.run_mock_triage(order_id)
        self.run_mock_triage(order_id, {
            **self.suggestion, "external_specialist": "Likely needed",
            "specialist_type": "Licensed plumber",
        })
        self.assertEqual(self.read_specialist(order_id), ("Likely needed", "Licensed plumber"))
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM triage_suggestions WHERE order_id = ?", (order_id,)
            ).fetchone()[0], 1)
            self.assertEqual(connection.execute(
                "SELECT staff_priority FROM work_orders WHERE id = ?", (order_id,)
            ).fetchone()[0], "Medium")

    def test_legacy_triage_migration(self):
        """Migrate an old schema without losing advice or inventing a specialist assessment."""
        order_id = self.create_request("Legacy repair")
        # Reproduce the original four-column table in isolated test storage.
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
            connection.execute("DROP TABLE IF EXISTS triage_suggestions")
            connection.execute("""CREATE TABLE triage_suggestions (
                order_id INTEGER PRIMARY KEY REFERENCES work_orders(id),
                category TEXT NOT NULL, priority TEXT NOT NULL, reason TEXT NOT NULL
            )""")
            connection.execute("INSERT INTO triage_suggestions VALUES (?, ?, ?, ?)",
                (order_id, "Plumbing", "High", "Legacy leak advice."))
        response = self.client.get("/maintenance")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Not yet assessed", response.data)
        self.assertIn(b"Legacy leak advice.", response.data)
        self.assertEqual(self.read_specialist(order_id), (None, None))
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            self.assertEqual(connection.execute(
                "SELECT category, priority, reason FROM triage_suggestions WHERE order_id = ?", (order_id,)
            ).fetchone(), ("Plumbing", "High", "Legacy leak advice."))
        # Rerunning triage fills the migrated columns normally.
        self.run_mock_triage(order_id)
        self.assertEqual(self.read_specialist(order_id), ("Possibly needed", "Plumber"))

    def test_specialist_not_visible_to_resident(self):
        """Keep internal AI recommendations out of resident tracking and protect staff routes."""
        resident, order_id, url = self.create_tracked_request()
        self.run_mock_triage(order_id)
        response = resident.get(url)
        self.assertEqual(response.status_code, 200)
        for value in (b"External specialist:", b"Possibly needed", b"Plumber", self.suggestion["reason"].encode()):
            self.assertNotIn(value, response.data)
        self.assertEqual(resident.get("/maintenance").status_code, 302)
        with patch("app.suggest_triage") as triage:
            self.assertEqual(resident.post("/maintenance", data={"order_id": order_id}).status_code, 403)
            triage.assert_not_called()

    def test_failed_triage_preserves_existing_suggestion(self):
        """Keep previous advice and manual controls available when AI validation fails."""
        order_id = self.create_request("AI failure recovery")
        self.run_mock_triage(order_id)
        with patch("app.suggest_triage", side_effect=ValueError("Invalid AI output")):
            response = self.client.post("/maintenance", data={"order_id": order_id})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"AI triage is unavailable", response.data)
        self.assertEqual(self.read_specialist(order_id), ("Possibly needed", "Plumber"))
        self.assertEqual(self.client.post(f"/maintenance/{order_id}/priority", data={"priority": "Low"}).status_code, 303)

    def test_triage_rejects_request_archived_during_processing(self):
        """Reject stale AI writes if a completed request is archived during the API call."""
        order_id = self.create_request("Concurrent archive", status="Completed")
        self.run_mock_triage(order_id)

        def archive_during_triage(description):
            # Simulate a concurrent staff action using a separate connection.
            with closing(sqlite3.connect(app.config["DATABASE"])) as connection, connection:
                connection.execute("UPDATE work_orders SET archived_at = CURRENT_TIMESTAMP WHERE id = ?", (order_id,))
            return {**self.suggestion, "external_specialist": "Likely needed"}

        with patch("app.suggest_triage", side_effect=archive_during_triage):
            response = self.client.post("/maintenance", data={"order_id": order_id})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.read_specialist(order_id), ("Possibly needed", "Plumber"))


        # Combined staff coordination tests

    def read_coordination(self, order_id):
        """Read persisted staff coordination fields."""
        with closing(sqlite3.connect(app.config["DATABASE"])) as connection:
            return connection.execute(
                """
                SELECT status, staff_priority,
                       appointment_at, assigned_technician
                FROM work_orders
                WHERE id = ?
                """,
                (order_id,),
            ).fetchone()

    def test_combined_coordination_update(self):
        """Verify all coordination fields are saved together."""
        resident, order_id, url = self.create_tracked_request()
        self.run_mock_triage(order_id)

        response = self.client.post(
            f"/maintenance/{order_id}/coordination",
            data={
                "status": "In Progress",
                "priority": "Medium",
                "appointment_at": "2026-12-05T10:30",
                "assigned_technician": "John Smith",
            },
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(
            self.read_coordination(order_id),
            ("In Progress", "Medium", "2026-12-05T10:30", "John Smith"),
        )

        dashboard = self.client.get("/maintenance")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b'value="In Progress" selected', dashboard.data)
        self.assertIn(b'value="Medium" selected', dashboard.data)
        self.assertIn(b"2026-12-05T10:30", dashboard.data)
        self.assertIn(b"John Smith", dashboard.data)

        # Confirm AI advice remains independent of staff decisions.
        self.assertIn(b"Priority: High", dashboard.data)
        self.assertEqual(
            self.read_specialist(order_id),
            ("Possibly needed", "Plumber"),
        )

        # Confirm resident tracking reflects the saved changes.
        tracking = resident.get(url)
        self.assertEqual(tracking.status_code, 200)
        self.assertIn(b"In Progress", tracking.data)
        self.assertIn(b"2026-12-05", tracking.data)
        self.assertIn(b"10:30", tracking.data)
        self.assertNotIn(b"John Smith", tracking.data)

    def test_coordination_allows_optional_fields(self):
        """Allow staff to save without assigning every field."""
        order_id = self.create_request("Awaiting coordination")

        response = self.client.post(
            f"/maintenance/{order_id}/coordination",
            data={
                "status": "New",
                "priority": "Medium",
                "appointment_at": "",
                "assigned_technician": "",
            },
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(
            self.read_coordination(order_id),
            ("New", "Medium", None, None),
        )

        # Staff can also clear an existing priority.
        response = self.client.post(
            f"/maintenance/{order_id}/coordination",
            data={
                "status": "New",
                "priority": "",
                "appointment_at": "",
                "assigned_technician": "",
            },
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(
            self.read_coordination(order_id),
            ("New", None, None, None),
        )

    def test_invalid_coordination_rejected(self):
        """Reject invalid fields without partially updating the record."""
        order_id = self.create_request(
            "Invalid coordination test",
            priority="Low",
        )

        original = self.read_coordination(order_id)

        valid_data = {
            "status": "In Progress",
            "priority": "High",
            "appointment_at": "2026-12-05T10:30",
            "assigned_technician": "John Smith",
        }

        invalid_fields = (
            {"status": "Invalid"},
            {"priority": "Urgent"},
            {"appointment_at": "invalid-date"},
            {"assigned_technician": "x" * 101},
        )

        for invalid in invalid_fields:
            with self.subTest(invalid=invalid):
                response = self.client.post(
                    f"/maintenance/{order_id}/coordination",
                    data={**valid_data, **invalid},
                )

                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    self.read_coordination(order_id),
                    original,
                )

    def test_coordination_requires_authentication(self):
        """Prevent unauthenticated users from changing staff fields."""
        order_id = self.create_request("Protected coordination")
        original = self.read_coordination(order_id)

        response = app.test_client().post(
            f"/maintenance/{order_id}/coordination",
            data={
                "status": "Completed",
                "priority": "High",
                "appointment_at": "2026-12-05T10:30",
                "assigned_technician": "Unauthorized technician",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            self.read_coordination(order_id),
            original,
        )

    def test_archived_coordination_cannot_be_modified(self):
        """Prevent combined updates to archived maintenance requests."""
        order_id = self.create_request(
            "Archived coordination",
            priority="Medium",
            status="Completed",
        )

        response = self.client.post(
            f"/maintenance/{order_id}/archive"
        )
        self.assertEqual(response.status_code, 303)

        original = self.read_coordination(order_id)

        response = self.client.post(
            f"/maintenance/{order_id}/coordination",
            data={
                "status": "In Progress",
                "priority": "High",
                "appointment_at": "2026-12-05T10:30",
                "assigned_technician": "John Smith",
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            self.read_coordination(order_id),
            original,
        )




if __name__ == "__main__":
    unittest.main()

        