---
title: What Is a Good Churn Rate for SaaS?
meta_title: What Is a Good Churn Rate for SaaS? (Value Table)
meta_description: What is a good churn rate for SaaS? Under 2% monthly is strong, 2% to 5% typical, above 5% hurts price. Yearly-loss table and worked example. Free calculator.
h1: What Is a Good Churn Rate for SaaS?
section: Quick answers
cluster: saas
order: 70
page_type: reference
answer: There is no single good number, because it depends on who the customers are. In VALUERAQ's valuation method, monthly churn under 2% raises a SaaS multiple, 2% to 5% is the baseline, and above 5% lowers it. Above 8% a month, most of the customer base is replaced within a year.
keywords: what is a good churn rate for saas, good saas churn rate, monthly churn benchmark
published: 2026-11-29
updated: 2026-11-29
publish_at: 2026-11-29T19:00Z
image: /static/img/articles/what-is-a-good-churn-rate-for-saas.png
image_alt: What Is a Good Churn Rate for SaaS? (VALUERAQ quick answer)
score: 8.6
related: /tools/saas-valuation/, /glossary/churn/, /glossary/revenue-churn/, /guides/saas-valuation/, /guides/saas-metrics-buyers-check/, /glossary/mrr/
cta: /tools/saas-valuation/
cta_text: Enter your MRR and monthly churn to see how churn moves your SaaS value range in about a minute.
---

## The short answer

A good monthly churn rate is one that keeps your customer base from shrinking faster than you can refill it. As a rule of thumb used in {{BRAND}}'s valuation method, **monthly churn under 2% is strong, 2% to 5% is the baseline, and above 5% starts to lower what a buyer will pay.** These are {{BRAND}}'s default assumptions for pricing a small SaaS, not market data or an industry benchmark.

Published benchmarks vary because they cover different customer types and sizes. Compare yourself with businesses like yours, not with a headline figure.

## What the percentages mean over a year

Monthly churn compounds, so a number that looks small each month adds up. The table shows the share of a starting customer base lost over 12 months, using 1 minus (1 minus monthly churn) to the power of 12. It is arithmetic, not a benchmark.

| Monthly churn | Lost in a year | Average customer lifetime (1 ÷ churn) | How {{BRAND}} treats it |
|---|---|---|---|
| 1% | 11.4% | 100 months | Under 2%: raises the multiple |
| 2% | 21.5% | 50 months | Baseline |
| 3% | 30.6% | 33 months | Baseline |
| 5% | 46.0% | 20 months | Baseline (upper edge) |
| 6% | 52.4% | 17 months | Above 5%: lowers the multiple |
| 8% | 63.2% | 13 months | Above 5%: lowers the multiple |

Above 8% a month, the tool lowers the multiple further, because most of the customer base is replaced within a year. Customer lifetime is a rough guide; real customers leave at different speeds.

## Monthly and annual churn are not the same number

Some sources quote churn per year. To compare, convert:

- **Monthly to annual:** 1 − (1 − monthly churn)^12. Example: 3% a month is 1 − 0.97^12 = 30.6% a year.
- **Annual to monthly:** 1 − (1 − annual churn)^(1/12). Example: 20% a year is 1 − 0.8^(1/12) = about 1.84% a month.

Multiplying by 12 gives the wrong answer, because each month's churn applies to a smaller base.

## Worked example: what churn does to a price

Take a SaaS business with $10,000 in monthly recurring revenue ([MRR](/glossary/mrr/)), so $120,000 a year. {{BRAND}}'s default range for SaaS is 2.0 to 5.0 times annual recurring revenue, with a midpoint of 3.5. Hold every other factor at the baseline and change only churn:

| Monthly churn | Adjustment to the multiple | Multiple | Value at midpoint |
|---|---|---|---|
| 1.5% | +10% | 3.85x | $462,000 |
| 3% | 0% | 3.50x | $420,000 |
| 6% | −10% | 3.15x | $378,000 |

Arithmetic: $120,000 × 3.85 = $462,000; $120,000 × 3.50 = $420,000; $120,000 × 3.15 = $378,000. The gap between 1.5% and 6% churn is $84,000 on the same revenue. The real tool also weighs growth, margin, age, customer concentration and owner hours, so a full result will differ. See the [methodology page](/methodology/) for every step.

## Customer churn or revenue churn?

Customer churn counts accounts that leave. [Revenue churn](/glossary/revenue-churn/) counts the dollars they took with them. If your largest customers stay and the small ones leave, revenue churn will look better than customer churn. Buyers usually ask for both, month by month, for at least 12 months. The [churn glossary entry](/glossary/churn/) has the formulas.

Buyers also want clean month-by-month records. See [what buyers check for SaaS](/guides/saas-metrics-buyers-check/).

## Frequently asked questions

### Is 5% monthly churn bad?

It sits at the top of the baseline range in {{BRAND}}'s method. It means about 46% of customers are gone after a year, so you need steady new sales just to stay level. It is not a failure, but a buyer will look closely at why.

### Where can I see how churn affects my own price?

Use the free [SaaS valuation tool](/tools/saas-valuation/). Enter MRR and churn, then change the churn to see the range move. For the full picture, read the [SaaS valuation guide](/guides/saas-valuation/).

## Sources

- [Stripe: Essential SaaS metrics](https://stripe.com/resources/more/essential-saas-metrics)
- [VALUERAQ methodology](/methodology/)
