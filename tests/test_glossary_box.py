"""Glossary pages offer the free valuation tool."""
from tests.test_app import Base


class GlossaryBox(Base):
    def test_box_on_glossary_page(self):
        html = self.client.get("/glossary/profit-multiple/").get_data(as_text=True)
        self.assertIn('data-track="glossary_value_box"', html)
