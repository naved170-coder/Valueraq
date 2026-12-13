"""A valuation that is refused says what to type, and is counted by field name only."""
import json

from app import db
from tests.test_app import Base


class ToolErrors(Base):
    def post(self, **data):
        return self.client.post("/tools/result/app/", headers={"Accept": "application/json"}, data=data)

    def test_message_names_the_missing_figure(self):
        fields = self.post(monthly_profit="0").json["fields"]
        self.assertIn("revenue", fields["monthly_revenue"])
        self.assertIn("Profit is 0", fields["monthly_profit"])

    def test_refusal_records_field_names_never_values(self):
        self.post(monthly_revenue="98765", monthly_profit="")
        with self.app.app_context():
            row = db.query("SELECT props FROM events WHERE name='tool_error'", one=True)
        self.assertEqual(json.loads(row["props"]), {"tool": "app", "fields": ["monthly_profit"]})
        self.assertNotIn("98765", row["props"])
