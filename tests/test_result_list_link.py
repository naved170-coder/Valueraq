from app import valuation as V
from tests.test_app import Base


class ResultListLink(Base):
    def test_list_link_sits_above_the_workings(self):
        html = self.client.post("/tools/result/saas/", data={k: str(v) for k, v in V.EXAMPLES["saas"].items()},
                                headers={"Accept": "application/json"}).get_json()["html"]
        link = html.index("Selling? List this business free")
        self.assertLess(link, html.index("How this figure was reached"))
