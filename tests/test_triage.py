
"""Unit tests for WorkOrder Hub's AI triage module.

Validate structured AI responses and reject malformed or inconsistent
recommendations. Mock the OpenAI client to ensure repeatable testing
without network access or API costs.
"""

import json
import unittest
from unittest.mock import patch

from triage import suggest_triage


class TriageTests(unittest.TestCase):

    def setUp(self):
        """Prepare a valid AI response and mock the external API."""

        self.description = "Water is pooling under the kitchen sink."

        self.valid_suggestion = {
            "category": "Plumbing",
            "priority": "High",
            "reason": "An active leak may cause water damage.",
            "external_specialist": "Possibly needed",
            "specialist_type": "Plumber",
        }

        # Use a fictional API key rather than real credentials.
        self.enterContext(
            patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
        )

        # Prevent actual requests to the OpenAI API.
        self.mock_openai = self.enterContext(
            patch("triage.OpenAI")
        )

        self.mock_response = (
            self.mock_openai.return_value.responses.create.return_value
        )

    # Response helper

    def set_response(self, suggestion):
        """Convert a simulated AI response into JSON."""
        self.mock_response.output_text = json.dumps(suggestion)

    # Valid response tests

    def test_valid_triage_response(self):
        """Accept a complete and correctly structured recommendation."""
        self.set_response(self.valid_suggestion)

        result = suggest_triage(self.description)

        self.assertEqual(result, self.valid_suggestion)

    def test_valid_no_specialist_response(self):
        """Accept routine maintenance without a specialist recommendation."""
        suggestion = {
            **self.valid_suggestion,
            "external_specialist": "Not indicated",
            "specialist_type": "None",
        }

        self.set_response(suggestion)

        self.assertEqual(
            suggest_triage(self.description),
            suggestion,
        )

    # JSON and required field validation tests

    def test_malformed_json_rejected(self):
        """Reject AI responses containing invalid JSON."""
        self.mock_response.output_text = "Invalid JSON response"

        with self.assertRaises(ValueError):
            suggest_triage(self.description)

    def test_missing_required_field_rejected(self):
        """Verify that every required response field is enforced."""
        for field in self.valid_suggestion:
            with self.subTest(field=field):
                suggestion = self.valid_suggestion.copy()
                del suggestion[field]

                self.set_response(suggestion)

                with self.assertRaises(ValueError):
                    suggest_triage(self.description)

    def test_empty_required_field_rejected(self):
        """Reject empty or whitespace-only required fields."""
        for field in self.valid_suggestion:
            for value in ("", "   "):
                with self.subTest(field=field, value=value):
                    self.set_response({
                        **self.valid_suggestion,
                        field: value,
                    })

                    with self.assertRaises(ValueError):
                        suggest_triage(self.description)

    def test_invalid_field_type_rejected(self):
        """Reject non-string values in required response fields."""
        for field in self.valid_suggestion:
            for value in (None, 123, [], {}):
                with self.subTest(field=field, value=value):
                    self.set_response({
                        **self.valid_suggestion,
                        field: value,
                    })

                    with self.assertRaises(ValueError):
                        suggest_triage(self.description)

    def test_non_object_response_rejected(self):
        """Reject valid JSON that does not represent an object."""
        for value in ([], "response", 123, None):
            with self.subTest(value=value):
                self.set_response(value)

                with self.assertRaises(ValueError):
                    suggest_triage(self.description)

    # Classification validation tests

    def test_invalid_priority_rejected(self):
        """Reject priority values outside the supported classification set."""
        self.set_response({
            **self.valid_suggestion,
            "priority": "Critical",
        })

        with self.assertRaises(ValueError):
            suggest_triage(self.description)

    def test_invalid_specialist_recommendation_rejected(self):
        """Reject unsupported external specialist recommendation values."""
        self.set_response({
            **self.valid_suggestion,
            "external_specialist": "Automatically dispatch",
        })

        with self.assertRaises(ValueError):
            suggest_triage(self.description)

    # Recommendation consistency tests

    def test_unnecessary_specialist_type_rejected(self):
        """Reject a named specialist when no specialist is indicated."""
        self.set_response({
            **self.valid_suggestion,
            "external_specialist": "Not indicated",
            "specialist_type": "Plumber",
        })

        with self.assertRaises(ValueError):
            suggest_triage(self.description)

    def test_missing_specialist_type_rejected(self):
        """Require a specialist type when specialized help is recommended."""
        for recommendation in ("Possibly needed", "Likely needed"):
            with self.subTest(recommendation=recommendation):
                self.set_response({
                    **self.valid_suggestion,
                    "external_specialist": recommendation,
                    "specialist_type": "None",
                })

                with self.assertRaises(ValueError):
                    suggest_triage(self.description)


if __name__ == "__main__":
    unittest.main()