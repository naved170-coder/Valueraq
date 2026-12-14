"""Phase 1 SEO build: guide links, tool-to-marketplace links, keywords, thin guides, calendar."""
import json
import os
import re
import unittest

from tests.test_app import Base, V, M, db  # noqa: F401  (helpers shared with the main suite)

from app import catalog, content, linkgraph

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPECIFIC = re.compile(r"/(tools/[a-z0-9-]+|calculators/[a-z0-9-]+|businesses-for-sale/[a-z0-9-]+)/")

MERGED = {
    "how-long-does-due-diligence-take": "digital-business-due-diligence",
    "what-documents-do-buyers-ask-for": "data-room-checklist",
    "what-is-a-fair-price-for-a-small-saas": "saas-valuation-multiples",
}
EXPANDED = [
    "how-accurate-is-a-business-valuation-calculator", "how-much-does-it-cost-to-buy-an-existing-website",
    "how-much-does-it-cost-to-sell-an-online-business", "how-to-buy-a-domain-name", "how-to-calculate-sde",
    "how-to-finance-buying-an-online-business", "how-to-read-a-profit-and-loss-statement",
    "how-to-transfer-a-shopify-store", "how-to-value-a-business-with-no-profit", "tax-when-you-sell-a-website",
    "what-percentage-of-asking-price-do-online-businesses-sell-for", "should-i-sell-my-online-business",
]
DEFERRED = {"how-to-determine-enterprise-value": 349, "how-to-find-the-book-value-of-a-company": 565}
NEW_TOPICS = [
    "who-buys-online-businesses", "where-to-buy-and-sell-websites", "how-to-get-your-business-valued",
    "how-to-buy-an-ai-domain", "buying-and-selling-an-amazon-seller-account", "best-websites-to-sell-a-domain-name",
    "saas-marketplaces", "automated-businesses-for-sale", "best-small-businesses-to-invest-in",
    "how-to-price-a-business-for-sale", "online-business-for-sale-by-owner", "seller-due-diligence-checklist",
    "companies-that-buy-apps", "ecommerce-businesses-for-sale-uk", "one-word-domains-for-sale", "domain-flipping",
    "online-service-businesses-for-sale", "kdp-business-for-sale", "sell-your-business-online-for-free",
]
EXCLUDED_TOPICS = ["how-to-value-a-pub", "construction-business-valuation"]   # competitor topics approved 2026-12-05


def all_pages():
    for kind in ("guides", "glossary", "tools", "calculators"):
        for d in content.all_docs(kind):
            yield kind, d


class Item13GuideLinks(Base):
    def test_money_cluster_guides_always_list_a_tool_and_a_category(self):
        with self.app.app_context():
            checked = 0
            for d in content.list_docs("guides"):
                if d.cluster not in linkgraph.MONEY_CLUSTERS:
                    continue
                groups = dict(linkgraph.related_for(f"/guides/{d.slug}/", explicit=d.related, cluster=d.cluster, cta=d.cta))
                self.assertTrue(any(p.startswith("/tools/") for _, p in groups.get("Tools", [])), d.slug)
                self.assertTrue(any(p.startswith("/businesses-for-sale/") for _, p in groups.get("Marketplace", [])), d.slug)
                checked += 1
            self.assertGreater(checked, 40)

    def test_fallback_uses_the_guides_own_tool_and_defaults_to_website(self):
        with self.app.app_context():
            g = dict(linkgraph.related_for("/guides/x-test/", explicit=[], cluster="selling"))
            self.assertIn("/tools/website-valuation/", [p for _, p in g["Tools"]])
            self.assertIn("/businesses-for-sale/websites/", [p for _, p in g["Marketplace"]])
            g = dict(linkgraph.related_for("/guides/x-test/", explicit=["/tools/saas-valuation/"], cluster="analysis"))
            self.assertEqual(g["Tools"][0][1], "/tools/saas-valuation/")
            self.assertIn("/businesses-for-sale/saas/", [p for _, p in g["Marketplace"]])
            g = dict(linkgraph.related_for("/guides/x-test/", explicit=[], cluster="domains"))
            self.assertIn("/tools/website-valuation/", [p for _, p in g["Tools"]])

    def test_fallback_does_not_apply_to_other_clusters_or_glossary(self):
        with self.app.app_context():
            g = dict(linkgraph.related_for("/glossary/x-test/", explicit=[], cluster="selling"))
            self.assertNotIn("Tools", g)
            self.assertNotIn("Marketplace", g)
            g = dict(linkgraph.related_for("/guides/x-test/", explicit=[], cluster="nonexistent"))
            self.assertEqual(g.get("Tools", []), [])

    def test_no_money_cluster_guide_is_left_without_a_tool_or_category_link(self):
        missing = []
        for d in content.all_docs("guides"):
            if d.cluster not in linkgraph.MONEY_CLUSTERS:
                continue
            hay = d.body_md + " " + " ".join(d.related or []) + " " + (d.cta or "")
            if not SPECIFIC.search(hay):
                missing.append(d.slug)
        self.assertEqual(missing, [])

    def test_value_box_sits_after_the_first_section(self):
        slug = "how-to-sell-a-website"
        r = self.client.get(f"/guides/{slug}/")
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertEqual(html.count('class="value-box"'), 1)
        box = html.index('class="value-box"')
        h2s = [m.start() for m in re.finditer(r"<h2[ >]", html)]
        article = html.index('<article class="prose">')
        body_h2s = [p for p in h2s if p > article]
        self.assertTrue(body_h2s[0] < box < body_h2s[1])
        self.assertIn("Value your site free", html)
        self.assertRegex(html[box:box + 600], r'href="/tools/website-valuation/"')

    def test_value_box_names_the_matching_tool(self):
        html = self.client.get("/guides/saas-valuation/").get_data(as_text=True)
        self.assertIn("Value your SaaS business free", html)
        self.assertIn('href="/tools/saas-valuation/" data-track="guide_value_box"', html)

    def test_value_box_is_not_written_into_the_markdown(self):
        for d in content.all_docs("guides"):
            self.assertNotIn("value-box", d.body_md, d.slug)
            self.assertNotIn("Value your site free", d.body_md, d.slug)


class Item14ToolPages(Base):
    def test_each_tool_copy_links_to_its_category_and_to_sell(self):
        for t in catalog.TOOLS:
            d = content.load("tools", t["slug"])
            cat = catalog.CAT_BY_TOOL[t["key"]]
            self.assertIn(f"]({cat['path']})", d.body_md, t["slug"])
            self.assertIn("](/sell/)", d.body_md, t["slug"])

    def test_paragraph_comes_right_after_the_worked_example(self):
        for t in catalog.TOOLS:
            body = content.load("tools", t["slug"]).body_md
            start = body.index("## Worked example")
            end = body.index("\n## ", start + 5)
            section = body[start:end]
            self.assertIn("/businesses-for-sale/", section, t["slug"])
            self.assertIn("(/sell/)", section, t["slug"])
            self.assertNotIn("/businesses-for-sale/", body[:start], t["slug"])

    def test_sidebar_has_a_browse_link_beside_the_list_button(self):
        for t in catalog.TOOLS:
            cat = catalog.CAT_BY_TOOL[t["key"]]
            html = self.client.get(t["path"]).get_data(as_text=True)
            self.assertIn(f'href="{cat["path"]}">Browse {cat["plural"]} for sale</a>', html, t["slug"])
            i = html.index('href="/sell/">List a business</a>')
            self.assertIn(f"Browse {cat['plural']} for sale", html[i:i + 300], t["slug"])

    def test_tool_pages_still_render_the_example(self):
        for t in catalog.TOOLS:
            r = self.client.get(t["path"])
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("[[ex:", r.get_data(as_text=True))


class Item26Keywords(Base):
    def test_every_guide_tool_and_glossary_term_has_keywords(self):
        for kind, d in all_pages():
            if kind == "calculators":
                continue
            self.assertTrue(d.keywords, f"{kind}/{d.slug}")

    def test_no_keyword_is_shared_between_any_two_pages(self):
        owner = {}
        for kind, d in all_pages():
            for kw in {k.strip().lower() for k in (d.keywords or [])}:
                self.assertNotIn(kw, owner, f'"{kw}" on {kind}/{d.slug} and {owner.get(kw)}')
                owner[kw] = f"{kind}/{d.slug}"

    def test_primary_keywords_are_unique(self):
        firsts = {}
        for kind, d in all_pages():
            if d.keywords:
                k = d.keywords[0].lower()
                self.assertNotIn(k, firsts, f"{k}: {kind}/{d.slug} and {firsts.get(k)}")
                firsts[k] = f"{kind}/{d.slug}"

    def test_saas_tool_owns_saas_valuation_calculator(self):
        tool = content.load("tools", "saas-valuation")
        self.assertEqual(tool.keywords[0], "saas valuation calculator")
        for kind, d in all_pages():
            if (kind, d.slug) != ("tools", "saas-valuation"):
                self.assertNotIn("saas valuation calculator", [k.lower() for k in (d.keywords or [])])
        self.assertIn("saas valuation calculator", catalog.TOOLS_BY_SLUG["saas-valuation"]["meta_title"].lower())

    def test_calculator_page_is_retitled_around_the_arr_multiple(self):
        c = catalog.CALCS_BY_SLUG["saas-valuation-calculator"]
        self.assertEqual(c["path"], "/calculators/saas-valuation-calculator/")   # URL unchanged
        self.assertEqual(c["name"], "ARR Multiple Calculator")
        self.assertIn("ARR Multiple", c["meta_title"])
        self.assertIn("ARR multiple", c["description"])
        self.assertLessEqual(len(c["meta_title"]), 60)
        self.assertLessEqual(len(c["description"]), 160)
        doc = content.load("calculators", "saas-valuation-calculator")
        self.assertEqual(doc.keywords[0], "arr multiple calculator")
        self.assertIn("(/tools/saas-valuation/)", doc.body_md)
        html = self.client.get(c["path"]).get_data(as_text=True)
        self.assertIn("<h1>ARR Multiple Calculator</h1>", html)
        self.assertIn('href="/tools/saas-valuation/"', html)
        self.assertNotIn("saas valuation calculator", c["meta_title"].lower())
        self.assertNotIn("saas valuation calculator", c["description"].lower())

    def test_tool_titles_do_not_overlap_the_calculator_title(self):
        self.assertNotIn("arr multiple", catalog.TOOLS_BY_SLUG["saas-valuation"]["meta_title"].lower())
        for t in catalog.TOOLS:
            self.assertLessEqual(len(t["meta_title"]), 60, t["slug"])

    def test_keyword_lines_parse_as_plain_lists(self):
        for kind, d in all_pages():
            for k in d.keywords or []:
                self.assertEqual(k, k.strip())
                self.assertTrue(k)
                self.assertNotIn(",", k)


class Item27ThinGuides(Base):
    def test_merged_pages_are_gone_and_redirect(self):
        redirects = json.load(open(os.path.join(ROOT, "seo", "redirects.json")))["redirects"]
        for old, new in MERGED.items():
            self.assertFalse(os.path.exists(os.path.join(ROOT, "content", "guides", old + ".md")), old)
            self.assertEqual(redirects[f"/guides/{old}/"], f"/guides/{new}/")
            r = self.client.get(f"/guides/{old}/")
            self.assertEqual(r.status_code, 301, old)
            self.assertTrue(r.headers["Location"].endswith(f"/guides/{new}/"), r.headers["Location"])
            self.assertEqual(self.client.get(f"/guides/{new}/").status_code, 200)

    def test_nothing_links_to_a_merged_page_or_lists_it_as_related(self):
        for kind, d in all_pages():
            for old in MERGED:
                self.assertNotIn(f"/guides/{old}/", d.body_md, f"{kind}/{d.slug}")
                self.assertNotIn(f"/guides/{old}/", " ".join(d.related or []) + (d.cta or ""), f"{kind}/{d.slug}")

    def test_merged_content_moved_into_the_sibling(self):
        dd = content.load("guides", "digital-business-due-diligence")
        self.assertIn("## How long due diligence takes", dd.body_md)
        self.assertIn("how long does due diligence take", [k.lower() for k in dd.keywords])
        dr = content.load("guides", "data-room-checklist")
        self.assertIn("## Documents buyers ask for, and where to get each", dr.body_md)
        self.assertIn("documents for due diligence", [k.lower() for k in dr.keywords])
        sm = content.load("guides", "saas-valuation-multiples")
        self.assertIn("## What is a fair price for a small SaaS business?", sm.body_md)
        self.assertIn("fair price for a saas business", [k.lower() for k in sm.keywords])
        for slug, lo, hi in (("data-room-checklist", 1500, 2700), ("saas-valuation-multiples", 1500, 2700)):
            self.assertTrue(lo <= content.load("guides", slug).words <= hi, slug)

    def test_expanded_guides_are_long_with_a_faq_example_and_tool_link(self):
        for slug in EXPANDED:
            d = content.load("guides", slug)
            self.assertGreaterEqual(d.words, 900, slug)
            self.assertGreaterEqual(len(d.faqs()), 2, slug)
            self.assertTrue(d.answer, slug)
            self.assertRegex(d.body_md, r"\]\(/(tools|calculators)/[a-z-]+/\)", slug)
            self.assertRegex(d.body_md, r"(?i)worked example|example", slug)
            self.assertNotIn("publish_at", d.meta, slug)   # live pages; the timed-page word limit no longer applies

    def test_no_guide_is_left_under_600_words_except_the_deferred_finance_pages(self):
        thin = {d.slug: d.words for d in content.all_docs("guides") if d.words < 600}
        self.assertEqual(thin, DEFERRED)

    def test_deferred_finance_guides_body_is_unchanged(self):
        for slug, words in DEFERRED.items():
            self.assertEqual(content.load("guides", slug).words, words)

    def test_worked_example_numbers_match_the_engine(self):
        # how-accurate: cautious and confident website inputs
        base = dict(monthly_revenue=7000, monthly_profit=4000, age_years=4)
        cautious = V.value_business("website", {**{k: None for k in V.TOOL_INPUTS["website"]}, **base,
                                                "owner_hours": 30, "top_channel_pct": 85, "growth_pct": 0})
        confident = V.value_business("website", {**{k: None for k in V.TOOL_INPUTS["website"]}, **base,
                                                 "owner_hours": 8, "top_channel_pct": 40, "growth_pct": 10})
        self.assertEqual((cautious["adjustment_factor"], cautious["value"]["mid"]), (0.878, 135000))
        self.assertEqual((confident["adjustment_factor"], confident["value"]["mid"]), (1.191, 183000))
        self.assertEqual(cautious["value"]["low"], 105000)
        self.assertEqual(confident["value"]["high"], 229000)
        # should-i-sell: fix first, then sell
        x = {k: None for k in V.TOOL_INPUTS["website"]}
        now = V.value_business("website", {**x, "monthly_revenue": 7000, "monthly_profit": 3500, "age_years": 4,
                                           "owner_hours": 30, "top_channel_pct": 85, "growth_pct": 0})
        fixed = V.value_business("website", {**x, "monthly_revenue": 7000, "monthly_profit": 3500, "age_years": 4,
                                             "owner_hours": 8, "top_channel_pct": 55, "growth_pct": 0})
        self.assertEqual((now["value"]["mid"], fixed["value"]["mid"]), (118000, 148000))
        # no-profit SaaS example and the merged fair-price example
        s = {k: None for k in V.TOOL_INPUTS["saas"]}
        r = V.value_business("saas", {**s, "mrr": 8000, "monthly_profit": -1000, "growth_pct": 40, "monthly_churn": 3,
                                      "gross_margin": 80, "top_customer_pct": 5, "age_years": 2, "owner_hours": 15})
        self.assertEqual((r["value"]["low"], r["value"]["mid"], r["value"]["high"]), (221000, 386000, 552000))
        r = V.value_business("saas", {**s, "mrr": 4000, "monthly_churn": 6, "top_customer_pct": 35,
                                      "gross_margin": 85, "growth_pct": 10})
        self.assertEqual((r["adjustment_factor"], r["value"]["mid"]), (0.898, 151000))
        # arithmetic stated in the prose
        self.assertEqual(64500 * 3.2, 206400)
        self.assertEqual(58000 * 3.2, 185600)
        self.assertEqual(round(27000 * 100000 / 30000), 90000)

    def test_default_multiples_quoted_in_expanded_pages_match_the_engine(self):
        self.assertEqual((V.BASE["website"]["low"], V.BASE["website"]["mid"], V.BASE["website"]["high"]), (2.5, 3.2, 4.0))
        self.assertEqual(V.BASE["ecommerce"]["mid"], 2.7)
        body = content.load("guides", "how-to-calculate-sde").body_md
        self.assertIn("$161,250", body)
        self.assertIn("$258,000", body)

    def test_expanded_pages_still_render_and_keep_holds(self):
        # Held pages stay held (not visible until approved); the rest render.
        for slug in EXPANDED:
            d = content.load("guides", slug)
            r = self.client.get(f"/guides/{slug}/")
            self.assertEqual(r.status_code, 404 if d.held and not d.released else 200, slug)
            if d.held:
                self.assertTrue(d.hold_reason, slug)


class Item36Calendar(Base):
    def setUp(self):
        super().setUp()
        self.cal = json.load(open(os.path.join(ROOT, "seo", "calendar.json")))
        # The 19 Scout topics; on 2026-12-05 Naveed approved 4 competitor-named topics after them (days 110-113)
        self.new19 = [d for d in self.cal["days"] if d["pages"][0]["slug"] in NEW_TOPICS]
        # The 23-day block (19 Scout topics + 4 competitor topics), found by slug: later runs may append days after it
        days = self.cal["days"]
        # The SEO self-check may reorder topics inside the block, so take the earliest of them, whichever it is
        i = next(n for n, d in enumerate(days) if d["pages"][0]["slug"] in NEW_TOPICS)
        self.block, self.before = days[i:i + 23], days[:i]

    def test_nineteen_new_days_follow_the_last_existing_day(self):
        days = self.cal["days"]
        slugs = [p["slug"] for d in days for p in d["pages"]]
        for s in NEW_TOPICS:
            self.assertEqual(slugs.count(s), 1, s)
        new_days = [d for d in days if d["pages"][0]["slug"] in NEW_TOPICS]
        self.assertEqual(len(new_days), 19)
        old_days = self.before
        self.assertGreater(min(d["day"] for d in new_days), max(d["day"] for d in old_days))
        self.assertEqual(sorted(d["pages"][0]["slug"] for d in new_days), sorted(NEW_TOPICS))
        nums = [d["day"] for d in new_days]
        self.assertEqual(nums, list(range(nums[0], nums[0] + 19)))
        self.assertEqual(self.block[:19], new_days)

    def test_each_new_day_is_one_long_guide_in_the_existing_format(self):
        keys = {"kind", "type", "slug", "title", "primary_keyword", "secondary_keywords", "cluster", "section",
                "words", "tool_link", "brief", "hold", "hold_reason", "priority", "images"}
        existing = next(p for d in self.cal["days"] for p in d["pages"]
                        if p["slug"] == "online-businesses-for-sale-under-5000")
        self.assertEqual(set(existing), keys)
        for d in self.new19:
            self.assertEqual(len(d["pages"]), 1)
            p = d["pages"][0]
            self.assertEqual(set(p), keys, p["slug"])
            self.assertEqual((p["kind"], p["type"], p["words"]), ("guides", "Article", "1,500-2,500"))
            self.assertEqual(p["images"], "1 featured image + 1 or 2 charts")
            self.assertTrue(p["title"] and p["primary_keyword"] and p["brief"])
            self.assertIsInstance(p["secondary_keywords"], list)
            self.assertIsInstance(p["hold"], bool)
            if p["hold"]:
                self.assertTrue(p["hold_reason"])
            self.assertTrue(re.match(r"^/[a-z0-9/-]+/$", p["tool_link"]), p["slug"])

    def test_excluded_topics_are_not_in_the_calendar(self):
        slugs = {p["slug"] for d in self.cal["days"] for p in d["pages"]} | {p["slug"] for p in self.cal["parked"]}
        for s in EXCLUDED_TOPICS:
            self.assertNotIn(s, slugs)
        for word in ("pub", "construction"):
            self.assertNotIn(word + " ", " ".join(d["pages"][0]["slug"].replace("-", " ") + " " for d in self.new19))

    def test_no_new_keyword_collides_with_existing_pages_or_the_rest_of_the_calendar(self):
        owner = {}
        for kind, d in all_pages():
            for kw in d.keywords or []:
                owner[kw.lower()] = f"{kind}/{d.slug}"
        seen = {}
        for d in self.block:
            p = d["pages"][0]
            for kw in [p["primary_keyword"]] + p["secondary_keywords"]:
                kw = kw.lower()
                if owner.get(kw) != f"guides/{p['slug']}":  # once written, the page owns its own keywords
                    self.assertNotIn(kw, owner, f"{p['slug']}: {kw}")
                self.assertNotIn(kw, seen, f"{p['slug']}: {kw} also on {seen.get(kw)}")
                seen[kw] = p["slug"]
        older = {}
        for d in self.before:
            for p in d["pages"]:
                for kw in [p["primary_keyword"]] + p.get("secondary_keywords", []):
                    older[kw.lower()] = p["slug"]
        for kw in seen:
            self.assertNotIn(kw, older, kw)

    def test_merged_pages_are_not_scheduled_to_be_rewritten(self):
        slugs = {p["slug"] for d in self.cal["days"] for p in d["pages"]}
        for old in MERGED:
            self.assertNotIn(old, slugs)

    def test_calendar_still_loads_for_the_admin_view(self):
        from app import seoauto
        with self.app.app_context():
            seoauto.calendar.cache_clear()
            cal = seoauto.calendar()
            last = next(p for d in cal["days"] for p in d["pages"] if p["slug"] == "valueraq-vs-bizequity")
            self.assertFalse(last["written"])
            self.assertEqual(last["path"], "/guides/valueraq-vs-bizequity/")


if __name__ == "__main__":
    unittest.main()
