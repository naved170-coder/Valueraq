---
title: App Valuation Tool
h1: App Valuation Tool
answer: The App Valuation Tool estimates what an iOS or Android app is worth as a multiple of its annual net profit, adjusted for age, growth, revenue model, platforms, acquisition-channel concentration and owner workload. It suits profitable consumer and utility apps earning from subscriptions, in-app purchases, ads or paid downloads.
keywords: app valuation calculator, free app valuation, how much is my app worth, app value calculator
updated: 2026-12-11
related: /guides/business-valuation/, /glossary/sde/, /glossary/churn/, /glossary/profit-multiple/
---

## What this tool does

App valuation is the process of estimating the value of a mobile application business from its earnings, user base and the risks attached to both. Small profitable apps usually change hands on a multiple of annual profit, so that is the method used here. The tool shows the base multiple, each adjustment and the resulting range.

Use it to price an app before listing it, to test a seller's asking price, or to see how switching revenue model or reducing ad dependence might affect value.

## Inputs you need

| Input | Why it matters | Required |
|---|---|---|
| Average monthly revenue | Checks the margin after store fees and costs | Yes |
| Average monthly net profit (SDE) | The base the multiple applies to | Yes |
| Business age and 12-month revenue trend | Durability and direction | No |
| Platforms | Presence on both stores reduces single-store risk | No |
| Revenue model | Subscriptions are more predictable than ads or one-off sales | No |
| Share of installs or revenue from the largest channel | Reliance on one ad network, one store feature or one keyword | No |
| Owner hours per week | Updates, support and store compliance take time | No |
| Monthly active users | Shown for context in your report | No |

Report revenue after app store commissions if that's how you receive it, and be consistent: profit should be revenue minus every cost, including paid user acquisition.

## How the valuation is calculated

1. **Annual profit** = average monthly profit × 12.
2. **Base multiple.** Apps start from [[ex:base_low]] to [[ex:base_high]] annual profit (midpoint [[ex:base_mid]]), a {{BRAND}} platform assumption. See [data sources](/data-sources/).
3. **Adjustments** for age, growth, platforms, revenue model, channel concentration and owner hours, listed in the [methodology](/methodology/#adjustments).
4. **Value range** = annual profit × adjusted multiples.

## Worked example

The hypothetical app in the form earns $9,000 a month and keeps $5,500 as profit. It is three years old, grows 5% a year, runs on iOS and Android, earns from subscriptions, gets 65% of installs from one channel and needs 12 owner hours a week.

- Annual profit: [[ex:metric]]
- Combined adjustment: × [[ex:factor]]
- Adjusted multiple: [[ex:mlow]] to [[ex:mhigh]]
- Estimated value: **[[ex:low]] to [[ex:high]]**, midpoint [[ex:mid]]

[[ex:adjustments]]

### What each input does to the example

Change one input at a time on the same app ($5,500 monthly profit, $66,000 a year) and the midpoint moves like this. The starting midpoint is $181,000 at an adjusted multiple of 2.74.

| Change one input | Adjusted midpoint multiple | Midpoint value | Change |
|---|---|---|---|
| None (the example above) | 2.74× | $181,000 | — |
| Revenue model: ads instead of subscriptions | 2.48× | $164,000 | −$17,000 |
| Revenue model: in-app purchases | 2.61× | $173,000 | −$8,000 |
| iOS only instead of both stores | 2.66× | $176,000 | −$5,000 |
| 85% of installs from one channel instead of 65% | 2.57× | $170,000 | −$11,000 |
| Owner works 25 hours a week instead of 12 | 2.61× | $172,000 | −$9,000 |
| Owner works 8 hours a week | 2.88× | $190,000 | +$9,000 |
| Six months old instead of three years | 2.20× | $145,000 | −$36,000 |
| Revenue down 10% a year instead of up 5% | 2.42× | $159,000 | −$22,000 |
| Revenue up 30% a year | 3.16× | $208,000 | +$27,000 |

Age and revenue trend move the number most. Revenue model, channel spread and owner time each move it by less, but they add up.

Want to see where your number sits? Browse [apps for sale](/businesses-for-sale/apps/) to compare how other sellers price an app. If you already have a figure in mind, you can [list it free](/sell/). Listing is free and {{BRAND}} takes no commission on the sale.

## What affects an app's value

**Platform risk.** Apps live inside Apple's and Google's stores and must follow their rules, fees and review processes. A policy change or a lost store feature can cut downloads quickly. Being on both platforms spreads that risk.

**Retention.** Monthly active users matter less than how many stay. Buyers ask for retention by install cohort, for example day 30 and day 90, and for subscription renewal rates.

**Acquisition cost.** If growth comes from paid ads, the buyer will compare cost per install with lifetime revenue per user. Profitable growth from organic search in the store, referrals or a brand is valued more highly.

**Technical condition.** An outdated codebase, deprecated SDKs or a single developer who wrote everything add work for a buyer. Clear documentation and a current build pipeline reduce it.

## Quick value table

Default range for profitable apps before adjustments for age, growth, platforms, revenue model, channel and owner time.

| Monthly profit | Yearly profit | Low (2.0×) | Midpoint (2.7×) | High (3.5×) |
|---|---|---|---|---|
| $500 | $6,000 | $12,000 | $16,200 | $21,000 |
| $1,000 | $12,000 | $24,000 | $32,400 | $42,000 |
| $2,500 | $30,000 | $60,000 | $81,000 | $105,000 |
| $5,000 | $60,000 | $120,000 | $162,000 | $210,000 |
| $10,000 | $120,000 | $240,000 | $324,000 | $420,000 |

## Why buyers rarely pay per user

Large deals are sometimes reported as a price per user, but buyers of small apps pay for profit. A million downloads with no income is worth far less than ten thousand paying subscribers. Active users matter as evidence that revenue will continue, so the tool shows monthly active users in your report but values the profit.

**Per-user price check, with the numbers.** Take an app with 50,000 monthly active users that makes $2,000 a month in profit ($24,000 a year). On the default range before adjustments, it is worth $24,000 × 2.0 = $48,000 to $24,000 × 3.5 = $84,000, midpoint $24,000 × 2.7 = $64,800 (the tool shows about $65,000). Divided by 50,000 users, that is about $0.96 to $1.68 per user.

So if someone quotes a per-user figure that comes to several times the profit-based price, ask what profit supports it. Turn it around too: divide any per-user offer by the app's yearly profit to see what multiple it really implies.

## Five ways to value an app, and the one this tool uses

| Method | How it works | When it fits |
|---|---|---|
| Income (earnings multiple) | Yearly profit × a multiple | Profitable small apps: **this tool** |
| Income (discounted cash flow) | Future cash flows brought back to today | Larger apps with reliable forecasts |
| Market | Compare with prices paid for similar apps or companies | When enough comparable sales exist |
| Cost | What it would cost to rebuild the app | Apps with little or no revenue |
| User-based | Users × a price per user | Fast-growing apps before profit; rarely used for small sales |

An intangible-asset approach (valuing the brand, code and IP on their own) is sometimes listed as a sixth. Results from these methods differ a lot, so when you compare two calculators, check which method each uses first. This tool uses the earnings multiple because that is how most small profitable apps are priced, and it shows every step. The [business valuation guide](/guides/business-valuation/) explains the methods in more detail.

## App-specific value drivers

| Factor | Effect in this tool |
|---|---|
| Revenue model | Subscriptions +5%; in-app purchases baseline; ads −5%; paid downloads −5% |
| Platforms | On both iOS and Android +3%; one platform baseline |
| Largest acquisition channel | Over 80% from one channel −12% (for example, paid installs from one ad network) |
| Age | Under 1 year −20%; 1 to under 2 years −10%; 4 years or more +5% |
| Owner hours per week | Over 40 hours −10%; over 20 to 40 hours −5%; under 10 hours +5% |
| Revenue trend | Falling more than 20% a year −25%; growing above 25% to 75% +15% (see the [methodology](/methodology/#adjustments) for every band) |
| Store rating and platform policy | Not scored; buyers check reviews and policy history in due diligence |

## Limitations

- The tool doesn't value apps with no profit or apps whose value lies in their technology or user base rather than earnings.
- It can't assess code quality, store account standing or intellectual property; those need due diligence.
- The base multiple is an editorial assumption, and results depend entirely on your inputs. It is not an appraisal.

## Frequently asked questions

### How much is my app worth?

Profitable small apps are commonly valued as a multiple of annual profit. With {{BRAND}}'s defaults that is about 2× to 3.5× before adjustments. Subscription apps with steady growth and low owner time sit higher in the range than ad-funded apps with falling downloads.

### Do downloads or active users set the value?

Not directly. They matter because they produce revenue and indicate how durable it is, but two apps with the same users can have very different profits. The tool records active users for context and values the earnings.

### Is an app with only iOS or only Android worth less?

Slightly, under this model: being on both platforms earns a small positive adjustment. The bigger factors are profit, growth, retention and how revenue is earned.

### What happens to my App Store account in a sale?

Transferring apps between developer accounts is handled through each store's app transfer process, and each store sets its own requirements. Check the current rules for both stores early, because they affect how the sale is structured.

### Is an app with high downloads but no revenue worth anything?

It can sell, but not on an earnings multiple. Buyers price it on its users, code and what they could earn from it, which varies too much for a calculator. See [how to value a business with no profit](/guides/how-to-value-a-business-with-no-profit/).

### Does it matter if my app earns from ads instead of subscriptions?

Yes, a little. In this tool subscriptions add 5% to the multiple and ads or paid downloads take 5% off, because subscription income is easier to predict. In the example above, switching from subscriptions to ads lowers the midpoint from $181,000 to $164,000.

### Do I need to transfer my whole developer account to sell an app?

Usually not. Both major stores let you transfer a single app to another developer account, with some exceptions. The guide to [transferring an app](/guides/how-to-transfer-an-app-to-a-new-owner/) covers the steps.
