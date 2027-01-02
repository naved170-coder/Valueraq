# VALUERAQ master plan

**Read this file first.** Every Claude chat, scheduled run and agent working on VALUERAQ reads this file before
starting, and updates it before finishing. It is the single source of truth for rules, targets, the TODO list and
the WORKDONE list. If anything here conflicts with an older chat, this file wins. Only Naveed changes the rules.

Owner: Naveed Anjum (not technical; reads on his phone). Business: Advent Business Consultax LLC (US).
Site: https://www.valueraq.com, Flask/Python on Render, auto-deploys from `main`.
Last updated: 2026-12-04

---

## 1. Goal

Make money from VALUERAQ: valuation tools bring visitors, the marketplace turns them into sellers and buyers,
revenue comes from Pro, Featured listings and sale commissions.

## 2. Standing rules (never break these)

1. **Rehan decides (from 2026-12-05, Naveed's instruction).** Rehan, the CEO agent, takes all decisions and acts on
   the live site himself, without waiting for approval. Objective: **maximise revenue and profit, minimise expenses,
   grow the website on a fast track.** He reports every decision in his daily report, with how to undo it.
   Hard limits that apply to everyone, Rehan included (these are not approvals, they are lines never crossed):
   - Never invent anything: testimonials, reviews, users, sales, listings, figures, credentials or sources.
   - Keep every promise already made to users: the launch offer date, the founding price ($19/month, $169/year for
     accounts created before the offer ends), and terms shown when someone listed or signed up. Changes apply only
     going forward, with notice on the site.
   - Stay legal and honest: privacy and terms must describe what the site really does; email only people who opted
     in, and honour every unsubscribe; no buying links, fake traffic, spam or other tricks Google penalises.
   - Never spend money or sign up for paid services; never touch secrets, admin accounts or other people's data;
     never delete users, listings or messages. Anything needing money or Naveed's own action goes to Admin → Agents
     → Approvals as a request.
   - Every change passes the tests and the SEO audit before it goes live, as its own commit so it can be undone.
   - Naveed can pause all agents at any time (Admin → Agents), and anything he says wins.
   Work Naveed asks for in a chat still follows his instructions in that chat.
2. **TODO and WORKDONE.** Every new request goes into the TODO list (section 7) with a date. When done, move it to
   WORKDONE (section 8) with the date. When Naveed asks for pending work, show both lists.
3. **Keep costs low.** No paid services that need human work. Cheapest model that does the job well
   (see section 5). No paid ads.
4. **No reminders needed.** Planned work runs automatically. A run that cannot finish must still leave a report
   (see `seo/RUNBOOK.md`). Silence is never acceptable.
5. **SEO quality.** Before writing any new content, compare the top 5 Google results for its keyword, then write
   something more valuable. Use the word "Free" in Google titles and descriptions where true.
6. **Ranker (the daily SEO run and morning self-check) never edits** policy pages (`content/pages/`), prices, fees,
   commission or `app/` code. Those decisions belong to Rehan (rule 1).
7. **Plain English** in everything shown to Naveed. Short, no jargon.

## 3. Targets

- Google click-through rate above **10%**.
- Main markets: **USA, UK, Canada, Australia** (US English, US dollars).
- Money chain to report every day: visitors → valuation tool uses → sign-ups → listings → paid plans and sales.

## 4. The plan (agreed 2026-12-04)

| Step | What | Status |
|---|---|---|
| 1 | This shared plan file | Done 2026-12-04 |
| 2 | Conversion audit against Flippa, Acquire, Empire Flippers (report: "VALUERAQ Conversion Audit" doc, 10 findings). Naveed approved 2–9 on 2026-12-04; 3, 4, 6, 7, 8 built. | In progress |
| 3 | Listings bottleneck: get sellers listing. Key flow: valuation result → "List it free in one click" → follow-up email. Method to be decided by Naveed (he rejected the founding-seller/free-Pro plan on 2026-11-07). | Waiting for Naveed |
| 4 | Agent team (section 6): Rehan's evening run (agents/REHAN.md) + Admin → Agents. Ranker = existing SEO run and self-check | Built 2026-12-04 |
| 5 | Daily money-chain report with weekly targets | With step 4 |

Budget for steps 1 to 4: run inside Naveed's $20 Claude plan. Only if the weekly limit stops work more than once,
he may move to the bigger Max plan for one month. Use Sonnet for building and fixing; Opus only for big decisions
(pricing, strategy, audit findings).

## 5. Model rules

- **Haiku:** research, collecting pages, checks, data tidying, short copy.
- **Sonnet:** building, fixing, writing articles, normal decisions.
- **Opus:** only big decisions, and the reason is written in the report.

## 6. Agent team (approved idea 2026-12-04, build after step 2)

Runs as scheduled Claude tasks inside the $20 plan (once or twice a day), not on the API.
Rehan runs each time and calls in the others only when there is work for them.

| Agent | Role | Usual model |
|---|---|---|
| Rehan | CEO: plans the day, splits the budget, assigns work, checks results, daily report to Naveed | Sonnet |
| Webster | Website: audit against competitors, find and fix issues (after approval) | Sonnet |
| Ranker | SEO: everything search; takes over the daily SEO run | Haiku / Sonnet |
| Pixel | Content and design: articles, images, social posts | Haiku / Sonnet |
| Sage | Strategist: second opinion on Rehan's decisions | Sonnet |
| Scout | Research only, cheapest | Haiku |

- Priority now: **phase 1, website** (make visitors want to pay). Once the website is good:
  **SEO first, website second, content third.** Rehan may suggest changes.
- Agents consult each other but never undo each other's work.
- Anything that changes the live site or spends money goes to Admin → Agents → Approvals.
- Admin → Agents dashboard: mockup approved for review on 2026-12-04 (sample data). Under option 2 it shows
  usage and run times instead of dollars.

## 7. TODO list (open items)

**Keywords (Naveed asked for a keyword check, 2026-12-05).** Ranker: (1) new pages must target a keyword from
`seo/keywords.json` (Google Keyword Planner) or a query we already get in Search Console (`kw-positions` log), with
buying, selling or valuing intent. No more general finance terms (net profit, WACC, cash flow, goodwill, book value):
we sit at 55 to 90 for them with zero clicks. (2) Put effort where we can win: SaaS valuation calculator (many small
sites rank, we get 256 impressions at 77), the website-worth family (Google ranks articles here, so build the guide
side and link the tool) and apps (we are 7.8 for "app valuation"). (3) "For sale" keywords are owned by Flippa,
BizBuySell, Acquire and Quiet Light; our category pages climb only with real listings, so listings come first.
(4) Days 91 and 92 were retargeted from "acquirer company" and "site to buy" (wrong intent) to "who buys online businesses" and "where to buy and sell websites".

**CTR (Naveed, 2026-12-05): CTR is low mainly because most pages sit at positions 50 to 90.** Snippets for the 9
pages already near page 1 were rewritten to match their real queries (2026-12-05). Ranker and Rehan: read the daily
`ctr-pages` log; (1) push pages ranked 8 to 30 onto page 1 (internal links from strong pages, fuller answers to the
exact query); (2) after 14 days compare their CTR and rewrite again if still under 3%; (3) don't chase generic finance
terms (net profit, WACC) where big sites own page 1; aim glossary pages at "for a website / online business" versions.

**Rehan's top priority (Naveed, 2026-12-05): make the listing form better than every competitor's.**
Benchmark the full listing flow of Flippa, Acquire.com, Empire Flippers and Microns (fields, steps, time to submit,
help text, trust, mobile) against ours and ship improvements until ours is clearly easier and more complete for
sellers and more useful for buyers. Already done (build on it, don't redo): 7-field submit, total-costs box with
optional breakdown, description template, prefill from valuation results, inline sign-up, "paste your existing
listing" importer, concierge listing, broker bulk upload. Ideas to test: progress steps with save-as-you-go, live
preview of the listing card, instant price check against our valuation engine while typing, screenshot/proof
uploads for revenue and traffic, smart hints per category, mobile-first layout. Measure: sell-form starts vs
submits (analytics), time to submit, listings per week. Report each change in the daily report.

Moved here from chat notes on 2026-12-04. Naveed: tell Claude if any item is already done or no longer wanted.

- 2026-12-04 — Naveed: create Product Hunt, Crunchbase and Indie Hackers profiles with hello@valueraq.com (texts given in chat, approved 9).
- 2026-12-05 — Naveed: send 15-20 invitations a day to brokers and public sellers (kit: agents/outreach.md).
- 2026-12-05 — Naveed: add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in Render (steps in agents/GOOGLE_SIGNIN_SETUP.md).
- 2026-12-06 — Social media agent **Sonia** (VALUERAQ only; Facebook, LinkedIn, X). Pixel creates the posts (text,
  code-made images, charts, short animations; no Higgsfield or other paid tools). Website posts 2 a day automatically
  (7:30 pm and 3:30 am Pakistan time). Sonia replies to comments 4 times a day (3:40 am, 9:40 am, 3:40 pm, and inside
  Rehan's 9:40 pm run; Haiku; stops at once if no new comments): simple ones answered, sensitive ones sent to Naveed in
  Admin → Social. X posts without links (about $1/month in X credits; Naveed buys and sets a spending limit). LinkedIn
  by "Copy and post" until LinkedIn approves the Community Management API for the LLC. Needs a rule change allowing
  posts and replies on VALUERAQ's own three accounts only. Waiting for Naveed's go-ahead to build; Naveed to set up
  the Facebook, X and LinkedIn developer apps and add their keys in Render.
- 2026-12-04 — Audit item 1 (payments) and item 10 (phone speed): not approved for now.
- 2026-12-05 — Naveed's decisions (build): 29 email capture on valuation results; 30 founding members (accounts created
  before 1 March 2027) keep Pro for life at $19/month or $169/year (normal Pro $29/$250), reminders 30/7/1 days before;
  31 "Continue with Google" (Naveed adds keys in Google Cloud project "Valueraq"); 32 Naveed named as expert reviewer
  with full credentials and a profile page; 33 sourced outside multiples beside our ranges; 34 Featured limited to 3
  slots per category; 35 keep "two business days" review promise (no change); 37 competitor-named articles allowed if
  factual and fair (5 held topics released, 4 added as days 110-113).
- 2026-12-04 — Sale fees: Naveed decided to keep "no commission" for now (config SALE_FEE_*). If fees are switched on later, change config and /fees/ together.
- 2026-12-04 — Follow-up email to people who value a business but don't list: not built yet (needs their email; only for signed-in users).
- 2026-12-04 — Step 4: build the agent team and Admin → Agents dashboard (after mockup approval).
- 2026-11-23 — Raise daily improvements of existing pages from competitor research to 15 a day.
- 2026-12-04 — DataForSEO: Naveed said not now.
- 2026-10-04 — Payments: allow any payment method, not only Stripe (asked about Payoneer Checkout).
- 2026-10-04 — Planned fees, not live: 3% seller + 1.5% buyer commission, $500 minimum; Escrow.com fee + 1%.
- 2026-10-04 — Stop buyers and sellers dealing directly to skip the fee (messages must hide contact details).
- 2026-10-02 — Phase 2 §9 new revenue streams: waiting on payment provider.
- 2026-10-02 — Comparable sales database and market index: on hold until there is sales data.
- 2026-10-02 — PostgreSQL move: left for now.

## 8. WORKDONE list

Full dated history before 2026-12-04 is in Naveed's Claude notes; summary:

- 2026-10-01 to 10-02 — Sign-up/login fixes, pricing page, six valuation tools improved, Settings tab, Resend email,
  Cloudflare R2 daily backups, watchlists, messaging, seller analytics, verification badges, Phase 2 sections.
- 2026-10-04 — Social links, Google Analytics with cookie notice, contact details, refund and six policy pages,
  core guides, yearly price changes, LLC named as owner, slogan.
- 2026-10-05 to 10-20 — SEO automation: daily run, approvals, reports, content calendar, Task data,
  morning self-check, Search Console connection, Rankings.
- 2026-11-04 to 11-23 — Title rewrites for click-through, top-5 comparison rule, targets set.
- 2026-12-04 — PLAN.md created (this file).
- 2026-12-04 — /blog/ index confirmed in the code (template blog_index.html); removed from TODO.
- 2026-12-04 — Conversion audit items built (approved 2026-12-04): valuation results now offer "List this business free"
  with revenue, costs, age and asking price (midpoint) filled into the listing form, kept through sign-up (#3);
  fee comparison "What a seller keeps from a $100,000 sale" vs Flippa and Empire Flippers on pricing and sell pages (#4);
  trust strip on home and sell pages, valuations count shown only once it reaches 250 (#6); home hero buttons
  "Get a free valuation" and "List your business free", header now "Free valuation" and "Sell free" (#7);
  listing cards show revenue and profit multiple (#8). 4 new tests; 139 tests pass.
- 2026-12-04 — Search Console confirmed connected (daily data in the logs); removed from TODO.
- 2026-12-04 — Approved 2a/b/c, 5 and the competing-pages fix. Built: "Already listed on Flippa, Acquire or Empire
  Flippers? Add it here free" on home, sell intro and sell form (2b); Pro gets 72-hour first look at new listings
  (hidden from others, from search and the sitemap until then; config PRO_FIRST_LOOK_HOURS), instant saved-search
  alerts (others get theirs when the listing opens), and a deal check on every listing comparing the asking price
  with our valuation range (free users see a locked box); pricing, compare table, account page and /fees/ updated (5);
  the website-worth "competition" was the old /calculators/website-worth-calculator/ address already merged on
  2026-12-01, so the rankings check now counts a redirected page as the page it moved to (no more false alerts);
  first two community posts written in marketing/community-posts.md (2c). 6 new tests; 145 tests pass.

- 2026-12-08 — Rehan's run: sell form keeps ticked boxes after an error and lists each error at the top; valuation
  results show a "List this business free" link near the top; Admin → Agents report figures say when they were taken.
- 2026-12-12 - Irum Guestpost daily run: 2 free guest-post sites prepared, 8 near misses held (agents/outreach/2026-12-12.json, status proposed); none sent.
- 2026-12-12 - Rehan's run: tool pages show the form first on phones; results and errors come into view; self-named bots left out of sign-up and tool counts; research for 4 glossary pages; 5 free guest-post sites approved (not sent).
- 2026-12-13 - Irum Guestpost daily run: 1 free guest-post site prepared (needs a named human author), 9 near misses held (agents/outreach/2026-12-13.json, status proposed); none sent.
- 2026-12-13 - Rehan's run: on phones the cookie notice no longer covers the form; website tool starts with one revenue box; tool errors say what to type; sign-up and sell-form "started" now count typing only (not comparable with earlier counts); the funnel log counts which tool box stops people (tool_error); research for 3 guides.
- 2026-12-14 - Irum Guestpost daily run: 1 free guest-post site prepared (low priority, needs an account), 8 near misses held (agents/outreach/2026-12-14.json, status proposed); none sent.
- 2026-12-14 - Rehan's run: published 8 held pages (UK selling, tax when you sell, broker, cost to sell, newsletter, asking-price percentage, price allocation; where-to-buy-and-sell at 6 am 15 Dec) with `released: yes`, so Reject in Admin, Approvals still takes them down; Australia and Canada tax guides stay held; research for 3 guides.
- 2026-12-15 - Irum Guestpost daily run: 1 free guest-post site prepared (low priority, contact route unconfirmed), 9 near misses held (agents/outreach/2026-12-15.json, status proposed); none sent.

- 2026-12-16 - Irum Guestpost daily run: 0 free guest-post sites prepared (searches only returned pages already reviewed), 1 near miss held (agents/outreach/2026-12-16.json, status proposed); none sent.
- 2026-12-17 - Irum Guestpost daily run: 0 free guest-post sites prepared (no new page states guest posts are free), 3 near misses held (agents/outreach/2026-12-17.json, status proposed); none sent.
- 2026-12-15 - Rehan's run: no site change (about 10 visitors a day is too few to measure); report flags that broker invitations and the marketing mailbox, both Naveed's, are what unlock growth.
- 2026-12-19 - Irum Guestpost daily run: 0 free guest-post sites prepared (no new page states guest posts are free), 2 near misses held (agents/outreach/2026-12-19.json, status proposed); none sent.
- 2026-12-17 - Rehan's run: no site change (about 23 visitors a day, nothing measurable); broker invitations and the marketing mailbox remain Naveed's.
- 2026-12-19 - Rehan's run: no site change (about 21 visitors a day, nothing measurable); broker invitations and the marketing mailbox remain Naveed's.
- 2026-12-21 - Irum Guestpost daily run: 1 free guest-post site prepared (it also sells sponsored placements, Rehan to decide), 4 near misses held (agents/outreach/2026-12-21.json, status proposed); none sent.
- 2026-12-21 - Rehan's run: published the two held selling guides (selling for free; SaaS marketplaces, live 6 am 22 Dec) after correcting Acquire.com and SEEK fees; fixed 3 failing tests; research for 3 guides; Needle guest post not approved. Australia and Canada tax guides stay held.
- 2026-12-22 - Irum Guestpost daily run: 0 free guest-post sites prepared (no new page states guest posts are free), 1 near miss held (agents/outreach/2026-12-22.json, status proposed); none sent.
- 2026-12-22 - Rehan's run: no site change (about 22 visitors a day, nothing measurable); broker invitations and the marketing mailbox remain Naveed's.
- 2026-12-23 - Rehan's run: no site change (about 25 visitors a day, nothing measurable); one new listing awaits review in Admin; broker invitations and the marketing mailbox remain Naveed's.
- 2026-12-24 - Rehan's run: no site change (about 29 visitors a day, nothing measurable); one listing still awaits review in Admin; broker invitations (5 this week) and the marketing mailbox remain Naveed's.
- 2026-12-25 - Rehan's run: no site change (about 26 visitors a day, nothing measurable); listing review, broker invitations and the marketing mailbox remain Naveed's; Ranker needs new research for pages at positions 4 to 30.
- 2026-12-26 - Irum Guestpost daily run: 0 free guest-post sites prepared (no new page states guest posts are free), 2 near misses held (agents/outreach/2026-12-26.json, status proposed); none sent.
- 2026-12-26 - Rehan's run: no site change (about 22 visitors a day, nothing measurable); listing review, broker invitations and the marketing mailbox remain Naveed's; Ranker needs new research for pages at positions 4 to 30.
- 2026-12-27 - Irum Guestpost daily run: 0 free guest-post sites prepared (no new page states guest posts are free), 2 near misses held (agents/outreach/2026-12-27.json, status proposed); none sent.
- 2026-12-28 - Irum Guestpost daily run: 0 free guest-post sites prepared (no new page states guest posts are free), 2 near misses held (agents/outreach/2026-12-28.json, status proposed); none sent.
- 2026-12-27 - Rehan's run: no site change (about 24 visitors a day, nothing measurable); listing review, broker invitations and the marketing mailbox remain Naveed's; Ranker research for new pages runs out around 2 Jan.
- 2026-12-29 - Rehan's run: no site change (about 24 visitors a day, nothing measurable); listing review, broker invitations and the marketing mailbox remain Naveed's; Ranker's new-page research lasts until about 3 Jan.
- 2026-12-30 - Rehan's run: no site change (about 38 visitors a day, nothing measurable); listing review, the held Flippa article, broker invitations and the marketing mailbox remain Naveed's; Ranker's new-page research lasts until about 3 Jan.

## 9. How to update this file

- Add new requests to section 7 with today's date (Pakistan time).
- When something is done, delete it from section 7 and add one line to section 8 with the date.
- Change sections 2, 3 or 5 only when Naveed says so.
- 2026-12-04 — Naveed approved the held SEO topics in Admin → Approvals.
- 2026-12-04 — Launch offer (approved): Pro free for every signed-in account until 1 March 2027 (config PRO_FREE_UNTIL);
  banners on pricing, account, first-look page, deal check and marketplace; visitors without an account are asked to sign up.
- 2026-12-04 — Community posts: Naveed can't post them; approved publishing as guides instead. Both guides
  (affiliate-website-valuation, saas-valuation) already hold the same worked examples in fuller form, so nothing added
  (no duplicate pages).
- 2026-12-04 — Keyword view (approved, admin area): article keywords on Approvals and SEO reports are bold, one size
  larger, with monthly searches on hover or tap.
- 2026-12-04 — Agent team built (mockup approved): agents/REHAN.md runbook for Rehan's evening run (9:40 pm Pakistan
  time, scheduled task), Admin → Agents dashboard (team cards, last-run activity, approvals with Approve/Reject, Pause
  all, daily reports by date, money-chain figures, allowance used per model), daily report emailed once per run,
  figures logged daily for the run (agents-metrics), decisions and pause logged for the run (agent-decision,
  agents-paused), `manage.py agents-check`. Ranker stays the existing SEO run and self-check. 4 new tests; 151 pass.
- 2026-12-04 — SEO research top-up: research for the 6 remaining calendar articles and 8 older guides; 3 general
  finance guides marked deferred.
- 2026-12-05 — Phase 1 batch 1 built by 5 agents in parallel (approved items 1–28 and 36 of "VALUERAQ Phase 1 Findings,
  Batch 1"): Pro card and offer on pricing/home/header/sign-up, no wasted trials during the offer, sign-up without
  name and 8-character passwords, return to the right page after email confirmation, updated Pro wording (1–4, 6, 7);
  sign-up links for buyers, contact-box questions and budget, real buyer demand on empty categories, "Email me new
  listings" capture, held messages for unconfirmed buyers, buyer confirmation and seller reminders, weekly buyer email
  (5, 10, 12, 19, 20, 24); Featured interest button, better seller emails, "listing in review" checklist, oldest-first
  review queue, weekly seller email with still-for-sale check, sell timeline (8, 9, 11, 16, 25, 28); 7-field sell form,
  list straight from a valuation with inline sign-up, biggest levers on results, two-field tool forms with costs
  option, description template, one funnel event and button tracking (15, 17, 18, 21, 22, 23); guide → tool links and
  value box, tool → marketplace links, keywords on every page, SaaS calculator renamed ARR Multiple Calculator, 3 thin
  guides merged with 301s and 12 expanded, 19 new calendar topics (5 held because they name companies) (13, 14, 26,
  27, 36). 164 new tests; 315 pass.
- 2026-12-05 — Research for the 23 new calendar topics (days 91-113) collected by Scout and saved in seo/serp.
- 2026-12-05 — Decisions 29-34 built by 3 agents: email capture on valuation results with /v/<token>/ link, Admin →
  Leads with CSV, privacy section (29); founding members keep Pro at $19/month or $169/year for life after 1 March 2027,
  shown on pricing and account pages, reminders 30/7/1 days before (30); "Continue with Google" (hidden until
  GOOGLE_CLIENT_ID/SECRET are set; steps in agents/GOOGLE_SIGNIN_SETUP.md) (31); Naveed named as reviewer on guides,
  tools and methodology, profile page /about/naveed-anjum/ (32); published outside multiples (Flippa, FE International,
  Quiet Light, Acquire.com) beside our ranges for 5 of 6 types, none for AI (33); Featured limited to 3 slots per
  category with waiting list (34). 367 tests pass.
- 2026-12-05 — Listings drive (Naveed agreed): broker/agency accounts with /brokers/ page, Admin → Brokers approval,
  "Listed by <firm>" badge and broker page, CSV bulk upload (200 rows) with preview and "Approve all from this upload";
  "Already listed elsewhere? Paste your listing" importer (no scraping); concierge listing /sell/concierge/ with Admin →
  Concierge (one click creates a draft for the seller); day-3 and day-10 "List it free" emails to valuation leads
  (US daytime, stop when they list or unsubscribe). Rehan's top priority: listing form better than competitors.
  458 tests pass.
- 2026-12-05 — Ranker: primary keyword now in the meta title and the first sentence of the meta description on all 263
  pages (guides, glossary, tools, categories; 252 rewritten, only meta lines changed); ecommerce category now "Ecommerce
  Businesses for Sale". URL audit of 284 addresses: all lowercase, hyphenated, short, max 2 levels, redirects for
  missing slash and capitals; no URL changes recommended (ranking history is tied to the address).
- 2026-12-05 — Rehan's run: sell form open without an account; submitted listings go to review after email
  confirmation; inline password minimum 8; rough price check and browser-saved draft in the form; password change no
  longer confirms email; daily `agents-funnel` log (sessions, channels, landing pages, sell-form starts and errors);
  tool box on glossary pages. Listing-form priority stays open (preview, progress, proof uploads).
- 2026-12-07 — Rehan's run: "sign-up started" now counts only people who use the sign-up form (earlier counts include
  crawlers); invitation kit has a "send these 5 today" list and 2 new brokers; fresh competitor research saved for 3
  pages (asking price, buying checklist, marketplace vs broker) for Ranker to apply.
- 2026-12-09 - Naveed asked for an outreach agent, Irum Guestpost (agents/IRUM.md): finds free guest-post sites daily, Rehan approves each batch; sending waits for the mailbox Naveed must create.
- 2026-12-09 - Rehan's run: daily figures now show engaged visitors (2+ pages or an action) beside raw visitors.
- 2026-12-10 - Rehan's run: sell form shows a live preview of the listing card buyers will see (listing-form priority stays open: progress steps, proof uploads); fresh research for 5 pages near page one.
- 2026-12-10 - Irum Guestpost daily run: 4 free guest-post sites prepared, 11 near misses held (agents/outreach/2026-12-10.json, status proposed); none sent.
- 2026-12-11 - Rehan's run: valuation tools accept 5k, 1.2m and similar; sign-up page keeps the email after an error; new daily counts for sign-ups submitted and refused; App Valuation Tool Google title starts with Free; research for 4 pages near page one.
- 2026-12-18 - Rehan's run: no site change (about 20 visitors a day, nothing measurable); broker invitations and the marketing mailbox remain Naveed's.
- 2026-12-20 - Rehan's run: no site change (about 20 visitors a day, nothing measurable); broker invitations and the marketing mailbox remain Naveed's.
- 2026-12-28 - Rehan's run: no site change (about 27 visitors a day, nothing measurable); listing review, broker invitations and the marketing mailbox remain Naveed's; Ranker's new-page research lasts until about 3 Jan.
- 2026-12-31 - Rehan's run: no site change (about 35 visitors a day, nothing measurable); listing review, held Flippa articles, broker invitations and the marketing mailbox remain Naveed's; Ranker's new-page research lasts until about 4 Jan.
- 2027-01-01 - Rehan's run: no site change (about 36 visitors a day, nothing measurable); listing review, held Flippa articles, broker invitations and the marketing mailbox remain Naveed's; Ranker's new-page research lasts until about 5 Jan.
- 2027-01-02 - Rehan's run: no site change (about 36 visitors a day, nothing measurable); 5 new listings await review in Admin, held Flippa articles, broker invitations and the marketing mailbox remain Naveed's; Ranker's new-page research lasts until about 5 Jan, improvement research has run out.
