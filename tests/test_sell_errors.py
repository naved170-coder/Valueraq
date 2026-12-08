"""A rejected sell form keeps the ticks and says, at the top, what to fix."""
import re

from tests.test_app import Base
from tests.test_phase1_forms import CORE


class SellFormErrors(Base):
    def post(self, **kw):
        data = dict(CORE, csrf=self.csrf(), intent="submit", costs_total="8000",
                    email="new@example.com", password="longpassword1", **kw)
        return self.client.post("/sell/", data=data).get_data(as_text=True)

    def box(self, page, name):
        return re.search(r'<input type="checkbox" name="%s"[^>]*>' % name, page).group(0)

    def test_ticks_are_kept_after_an_error(self):
        page = self.post(title="Short", agree="1")
        self.assertIn("checked", self.box(page, "agree"))
        self.assertIn("checked", self.box(page, "confirm"))

    def test_ticks_are_not_added_for_the_visitor(self):
        page = self.client.get("/sell/").get_data(as_text=True)
        self.assertNotIn("checked", self.box(page, "agree"))
        self.assertNotIn("checked", self.box(page, "confirm"))
