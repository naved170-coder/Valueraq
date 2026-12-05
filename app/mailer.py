"""Transactional email through Resend (plain HTTPS, no SDK).

Design rules:
  * Email never breaks a page. Sending happens on a background thread and every
    failure is logged, not raised.
  * Without RESEND_API_KEY the site behaves exactly as before (messages are logged
    as skipped), so local development and tests need no account.
  * In tests, messages are collected in app.extensions["outbox"] instead of sent.
"""
import html as _html
import json
import threading
import urllib.error
import urllib.request

from flask import current_app

API = "https://api.resend.com/emails"


def enabled():
    return bool(current_app.config.get("RESEND_API_KEY"))


def _post(api_key, payload, logger):
    req = urllib.request.Request(API, data=json.dumps(payload).encode(), method="POST", headers={
        "Authorization": "Bearer " + api_key, "Content-Type": "application/json",
        "User-Agent": "valueraq-mailer/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
        logger.info("email sent: %s -> %s", payload["subject"], ", ".join(payload["to"]))
        return True
    except urllib.error.HTTPError as e:
        logger.error("email failed (%s): %s | %s", e.code, payload["subject"], e.read()[:300].decode("utf-8", "replace"))
    except Exception as e:  # network errors, timeouts
        logger.error("email failed: %s | %s", payload["subject"], e)
    return False


def _wrap(body_html, can_reply=False):
    brand = current_app.config["BRAND"]
    site = current_app.config["SITE_URL"]
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:16px;line-height:1.5;color:#12201c;'
        'max-width:560px;margin:0 auto;padding:24px">'
        f'<p style="font-weight:700;letter-spacing:.06em;color:#0d6a54;margin:0 0 16px">{brand}</p>'
        f'{body_html}'
        '<hr style="border:0;border-top:1px solid #dfe6e3;margin:24px 0">'
        f'<p style="font-size:13px;color:#5b6b66;margin:0">This is an automatic message from '
        f'<a href="{site}" style="color:#0d6a54">{site.replace("https://", "")}</a>. '        + ('' if can_reply else 'Please don\'t reply to this address.') + '</p></div>')


def send(to, subject, text, html=None, reply_to=None, headers=None):
    """Queue one email. `to` is an address or a list. Returns True if queued."""
    app = current_app._get_current_object()
    recipients = [a.strip() for a in ([to] if isinstance(to, str) else to) if a and "@" in a]
    if not recipients:
        return False
    payload = {"from": app.config["EMAIL_FROM"], "to": recipients, "subject": subject, "text": text,
               "html": _wrap(html or "".join(f"<p>{_html.escape(p)}</p>" for p in text.split("\n\n")),
                             can_reply=bool(reply_to))}
    if reply_to:
        payload["reply_to"] = reply_to
    if headers:
        payload["headers"] = headers
    if app.config.get("TESTING"):
        app.extensions.setdefault("outbox", []).append(payload)
        return True
    if not enabled():
        app.logger.info("email skipped (RESEND_API_KEY not set): %s -> %s", subject, ", ".join(recipients))
        return False
    threading.Thread(target=_post, args=(app.config["RESEND_API_KEY"], payload, app.logger), daemon=True).start()
    return True


def _btn(url, label):
    return (f'<p style="margin:20px 0"><a href="{_html.escape(url)}" style="background:#0d6a54;color:#fff;'
            f'text-decoration:none;padding:12px 18px;border-radius:6px;font-weight:700;display:inline-block">'
            f'{_html.escape(label)}</a></p>')


def _admins():
    return current_app.config.get("ADMIN_EMAILS") or []


def _pro_free_line():
    """'Pro is free on your account until 1 March 2027.' while the launch offer is on, else None."""
    import datetime as _dt
    from . import auth
    end = auth.pro_free_until()
    if not end:
        return None
    d = _dt.datetime.fromtimestamp(end, _dt.timezone.utc)
    return f"Pro is free on your account until {d.day} {d:%B %Y}."


# ---------------------------------------------------------------- the six messages
def welcome(user, verify_url=None):
    c = current_app.config
    site = c["SITE_URL"]
    from . import auth
    until = auth.pro_free_until()
    from .filters import long_day
    day = long_day(until)
    perks = "72-hour first look at new listings, instant saved-search alerts and a deal check on every listing"
    offer_t = f"Pro is free for you until {day}: {perks}.\n\n" if until else ""
    offer_h = f"<p><b>Pro is free for you until {day}:</b> {perks}.</p>" if until else ""
    confirm_t = (f"First, please confirm your email address (the link works for 7 days):\n{verify_url}\n\n"
                 if verify_url else "")
    text = (f"Welcome to {c['BRAND']}.\n\n{confirm_t}Your account is ready. You can value a website, SaaS, AI business, "
            f"app, newsletter or ecommerce store, save detailed reports, and browse or list businesses for sale.\n\n"
            f"{offer_t}Start a valuation: {site}/tools/\n\nSave a search for instant alerts: {site}/businesses-for-sale/\n\n"
            f"List a business free: {site}/sell/\n\nYour account: {site}/account/")
    html = (f"<p>Welcome to {c['BRAND']}.</p>"
            + ("<p>First, please confirm your email address. You need this to list a business or message sellers.</p>"
               + _btn(verify_url, "Confirm my email") + "<p>The link works for 7 days.</p>" if verify_url else "")
            + "<p>Your account is ready. You can value a website, SaaS, AI business, "
            "app, newsletter or ecommerce store, save detailed reports, and browse or list businesses for sale.</p>"
            + offer_h + _btn(site + "/tools/", "Start a valuation")
            + _btn(site + "/businesses-for-sale/", "Save a search for instant alerts")
            + _btn(site + "/sell/", "List a business free"))
    return send(user["email"], f"Welcome to {c['BRAND']}" + (": please confirm your email" if verify_url else ""),
                text, html)


def verify_email(user, verify_url):
    c = current_app.config
    text = (f"Please confirm your email address for {c['BRAND']} (the link works for 7 days):\n{verify_url}\n\n"
            "If you didn't create an account, you can ignore this email.")
    html = (f"<p>Please confirm your email address for {c['BRAND']}.</p>" + _btn(verify_url, "Confirm my email")
            + "<p>The link works for 7 days. If you didn't create an account, you can ignore this email.</p>")
    return send(user["email"], f"Confirm your email for {c['BRAND']}", text, html)


def admin_bot_alert(what):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/activity/"
    text = (f"Possible bot activity on {c['BRAND']}.\n\n{what}\n\nThe site is already blocking the extra requests. "
            f"Check the activity log: {url}\n\nYou'll get at most one of these emails an hour.")
    html = (f"<p>Possible bot activity on {c['BRAND']}.</p><p><b>{_html.escape(what)}</b></p>"
            "<p>The site is already blocking the extra requests.</p>" + _btn(url, "Open the activity log")
            + "<p>You'll get at most one of these emails an hour.</p>")
    return send(_admins(), f"{c['BRAND']}: possible bot activity", text, html)


def password_reset(user, token):
    c = current_app.config
    url = f"{c['SITE_URL']}/reset-password/{token}/"
    text = (f"We received a request to reset the password for your {c['BRAND']} account.\n\n"
            f"Choose a new password here (the link works once and expires in 1 hour):\n{url}\n\n"
            "If you didn't ask for this, you can ignore this email. Your password stays the same.")
    html = (f"<p>We received a request to reset the password for your {c['BRAND']} account.</p>"
            + _btn(url, "Choose a new password")
            + "<p>The link works once and expires in 1 hour.</p>"
              "<p>If you didn't ask for this, you can ignore this email. Your password stays the same.</p>")
    return send(user["email"], f"Reset your {c['BRAND']} password", text, html)


def inquiry_to_seller(seller_email, listing_title, buyer_email, message, budget=None, bought_before=None):
    c = current_app.config
    url = c["SITE_URL"] + "/account/inquiries/"
    extra = []
    if budget:
        extra.append(("Budget range", budget))
    if bought_before in ("yes", "no"):
        extra.append(("Has bought an online business before", "Yes" if bought_before == "yes" else "No"))
    extra_text = "".join(f"{k}: {v}\n" for k, v in extra)
    text = (f"A buyer has sent you a message about your listing \"{listing_title}\".\n\n"
            f"From: {buyer_email}\n{extra_text}\n{message}\n\n"
            f"You can reply to this email to answer the buyer directly, or see all inquiries here: {url}")
    html = (f"<p>A buyer has sent you a message about your listing <b>{_html.escape(listing_title)}</b>.</p>"
            f"<p style=\"color:#5b6b66;margin-bottom:4px\">From {_html.escape(buyer_email)}</p>"
            + "".join(f"<p style=\"color:#5b6b66;margin:0 0 4px\">{_html.escape(k)}: <b>{_html.escape(v)}</b></p>"
                      for k, v in extra)
            + f"<blockquote style=\"margin:8px 0 0;padding:12px 16px;background:#f2f5f3;border-left:3px solid #0d6a54;"
            f"white-space:pre-wrap\">{_html.escape(message)}</blockquote>"
            "<p>Reply to this email to answer the buyer directly.</p>" + _btn(url, "See all inquiries"))
    return send(seller_email, f"New inquiry about \"{listing_title[:60]}\"", text, html, reply_to=buyer_email)


def listing_decision(seller_email, listing_title, status, note, public_url, listing_id=None, ownership_done=False):
    c = current_app.config
    if status == "published":
        subject = f"Your listing is live on {c['BRAND']}"
        site = c["SITE_URL"]
        manage = f"{site}/account/listings/" + (f"#listing-{listing_id}" if listing_id else "")
        feature = f"{site}/account/listings/" + (f"#feature-{listing_id}" if listing_id else "")
        text = (f"Good news: your listing \"{listing_title}\" has passed review and is now live.\n\n"
                f"View it: {public_url}\n\nManage it: {site}/account/listings/\n\n"
                f"Get more buyers: share your listing\n{public_url}\n\n"
                + ("" if ownership_done else f"Get the free ownership badge\n{manage}\n\n")
                + f"Featured placement opens soon\n{feature}")
        html = (f"<p>Good news: your listing <b>{_html.escape(listing_title)}</b> has passed review and is now live.</p>"
                + _btn(public_url, "View your listing")
                + f'<p style="margin:4px 0"><b>Get more buyers:</b> <a href="{_html.escape(public_url)}" '
                  f'style="color:#0d6a54">share your listing</a></p>'
                + ("" if ownership_done else
                   f'<p style="margin:4px 0"><b><a href="{_html.escape(manage)}" style="color:#0d6a54">'
                   f'Get the free ownership badge</a></b></p>')
                + f'<p style="margin:4px 0">Featured placement opens soon. '
                  f'<a href="{_html.escape(feature)}" style="color:#0d6a54">Tell me when it opens</a></p>')
    else:
        subject = f"Your {c['BRAND']} listing needs changes"
        reason = f"\n\nReviewer note: {note}" if note else ""
        text = (f"Your listing \"{listing_title}\" was not approved in its current form.{reason}\n\n"
                f"Edit it and it will be reviewed again: {c['SITE_URL']}/account/listings/")
        html = (f"<p>Your listing <b>{_html.escape(listing_title)}</b> was not approved in its current form.</p>"
                + (f"<p><b>Reviewer note:</b> {_html.escape(note)}</p>" if note else "")
                + "<p>Edit it and it will be reviewed again.</p>"
                + _btn(c["SITE_URL"] + "/account/listings/", "Edit your listing"))
    return send(seller_email, subject, text, html)


def admin_new_listing(listing_title, category, seller_email):
    c = current_app.config
    from . import db
    url = c["SITE_URL"] + "/admin/listings/?status=pending"
    row = db.query("SELECT COUNT(*) n, MIN(updated_at) oldest FROM listings WHERE status='pending'", one=True)
    waiting_n = row["n"] or 0
    oldest_h = max(0, int((db.now() - row["oldest"]) // 3600)) if row["oldest"] else 0
    tag = (f"{waiting_n} waiting, oldest {oldest_h}h" if oldest_h >= 1 else f"{waiting_n} waiting") if waiting_n else ""
    text = (f"A listing is waiting for review.\n\nTitle: {listing_title}\nCategory: {category}\n"
            f"Seller: {seller_email}\n\n"
            + (f"Listings waiting now: {waiting_n}. The oldest has waited {oldest_h} hours.\n\n" if waiting_n else "")
            + f"Review it: {url}")
    html = (f"<p>A listing is waiting for review.</p><p><b>{_html.escape(listing_title)}</b><br>"
            f"Category: {_html.escape(category)}<br>Seller: {_html.escape(seller_email)}</p>"
            + (f"<p>Listings waiting now: <b>{waiting_n}</b>. The oldest has waited <b>{oldest_h} hours</b>.</p>"
               if waiting_n else "")
            + _btn(url, "Review listings"))
    subject = (f"New listing to review ({tag}): {listing_title[:50]}" if tag
               else f"New listing to review: {listing_title[:60]}")
    return send(_admins(), subject, text, html)


def seller_welcome(to, listing_title, edit_url, gaps):
    """Sent once, when someone submits or saves their first listing."""
    c = current_app.config
    site = c["SITE_URL"]
    pro = _pro_free_line()
    todo = ("\n\nTo send it for review, please add:\n" + "\n".join(f"- {g}" for g in gaps)) if gaps else ""
    text = (f"Welcome on board, and thank you for listing \"{listing_title}\" on {c['BRAND']}.\n\n"
            "What happens next:\n"
            "1. Our team reviews every listing, usually within two business days.\n"
            "2. Once it is live, buyers can message you from the listing page. You'll get an email for each inquiry.\n"
            "3. Verified figures sell faster: you can ask us to check your revenue and traffic from your account."
            f"{todo}\n\nFree ownership badge: confirm you own your website from My listings and a badge shows on your listing."
            + (f"\n\n{pro}" if pro else "")
            + f"\n\nYour listing: {edit_url}\n\nWhile you wait, see what your business is worth: {site}/tools/")
    html = (f"<p>Welcome on board, and thank you for listing <b>{_html.escape(listing_title)}</b> on {c['BRAND']}.</p>"
            "<p><b>What happens next</b></p><ol>"
            "<li>Our team reviews every listing, usually within two business days.</li>"
            "<li>Once it is live, buyers can message you from the listing page. You'll get an email for each inquiry.</li>"
            "<li>Verified figures sell faster: you can ask us to check your revenue and traffic from your account.</li></ol>"
            + ("<p><b>To send it for review, please add:</b></p><ul>" + "".join(f"<li>{_html.escape(g)}</li>" for g in gaps)
               + "</ul>" if gaps else "")
            + "<p>Free ownership badge: confirm you own your website from My listings and a badge shows on your listing.</p>"
            + (f"<p>{_html.escape(pro)}</p>" if pro else "")
            + _btn(edit_url, "Complete your listing" if gaps else "View your listing")
            + f'<p>While you wait, <a href="{site}/tools/" style="color:#0d6a54">see what your business is worth</a>.</p>')
    return send(to, f"Welcome on board: your {c['BRAND']} listing", text, html)


def listing_missing_info(to, listing_title, gaps, n, edit_url, is_live=False, before_live=False):
    """Reminder 1 (after 24 hours) and 2 (day 3) for a listing that is missing details."""
    c = current_app.config
    lead = ("Buyers skip listings without figures, so" if is_live else
            "Almost there. Our reviewers have your listing, but it can't go live yet." if before_live
            else "Your listing can't be reviewed yet:")
    subject = (f"Your listing needs a few details: {listing_title[:50]}" if n == 1
               else f"Last reminder: complete your listing \"{listing_title[:45]}\"")
    text = (f"{lead} \"{listing_title}\" is missing:\n" + "\n".join(f"- {g}" for g in gaps)
            + f"\n\nIt takes about five minutes. Complete it here: {edit_url}\n\n"
              "Your phone number and email stay private: only our reviewers see them."
            + ("\n\nThis is the last reminder we'll send." if n >= 2 else ""))
    html = (f"<p>{_html.escape(lead)} <b>{_html.escape(listing_title)}</b> is missing:</p><ul>"
            + "".join(f"<li>{_html.escape(g)}</li>" for g in gaps) + "</ul>"
            + "<p>It takes about five minutes.</p>" + _btn(edit_url, "Complete your listing")
            + "<p style=\"color:#5b6b66\">Your phone number and email stay private: only our reviewers see them.</p>"
            + ("<p>This is the last reminder we'll send.</p>" if n >= 2 else ""))
    return send(to, subject, text, html)


def admin_contact_message(name, email, topic, message):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/messages/"
    text = (f"New message from the contact form.\n\nFrom: {name or 'No name'} <{email}>\nTopic: {topic or '-'}\n\n"
            f"{message}\n\nReply to this email to answer them. All messages: {url}")
    html = (f"<p>New message from the contact form.</p><p style=\"color:#5b6b66;margin-bottom:4px\">"
            f"From {_html.escape(name or 'No name')} &lt;{_html.escape(email)}&gt; · Topic: {_html.escape(topic or '-')}</p>"
            f"<blockquote style=\"margin:0;padding:12px 16px;background:#f2f5f3;border-left:3px solid #0d6a54;"
            f"white-space:pre-wrap\">{_html.escape(message)}</blockquote>"
            "<p>Reply to this email to answer them.</p>" + _btn(url, "All messages"))
    return send(_admins(), f"Contact form: {(topic or 'new message')[:60]}", text, html, reply_to=email)


# ---------------------------------------------------------------- marketplace notifications
def watch_alert(to, listing_title, kind, listing_path, old_price=None, new_price=None, currency="USD"):
    c = current_app.config
    url = c["SITE_URL"] + listing_path
    manage = c["SITE_URL"] + "/account/watchlist/"
    title = _html.escape(listing_title)
    if kind == "sold":
        subject = f"Sold: {listing_title[:60]}"
        text = (f"A listing on your watchlist has been sold: \"{listing_title}\".\n\n{url}\n\n"
                f"Manage your watchlist: {manage}")
        html = f"<p>A listing on your watchlist has been <b>sold</b>: {title}.</p>" + _btn(manage, "Open your watchlist")
    else:
        from .filters import money
        old, new = money(old_price, currency), money(new_price, currency)
        subject = f"Price reduced: {listing_title[:55]}"
        text = (f"The asking price of a listing on your watchlist has dropped.\n\n\"{listing_title}\"\n"
                f"Was {old}, now {new}.\n\n{url}\n\nManage your watchlist: {manage}")
        html = (f"<p>The asking price of a listing on your watchlist has dropped.</p><p><b>{title}</b><br>"
                f"Was {old}, now <b>{new}</b>.</p>" + _btn(url, "View the listing"))
    return send(to, subject, text, html)


def message_notification(to, listing_title, from_role, body, inquiry_id):
    c = current_app.config
    url = f"{c['SITE_URL']}/account/inquiries/{inquiry_id}/"
    text = (f"You have a new message from {from_role} about \"{listing_title}\".\n\n{body}\n\n"
            f"Reply on {c['BRAND']}: {url}")
    html = (f"<p>You have a new message from {from_role} about <b>{_html.escape(listing_title)}</b>.</p>"
            f"<blockquote style=\"margin:0;padding:12px 16px;background:#f2f5f3;border-left:3px solid #0d6a54;"
            f"white-space:pre-wrap\">{_html.escape(body)}</blockquote>" + _btn(url, "Reply"))
    return send(to, f"New message about \"{listing_title[:55]}\"", text, html)


def admin_verification_request(listing_title, kind, seller_email, note):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/listings/?status=published&verification=requested"
    text = (f"A seller has asked for verification.\n\nListing: {listing_title}\nRequested: {kind}\n"
            f"Seller: {seller_email}\n\nEvidence they can share:\n{note}\n\nReview: {url}")
    html = (f"<p>A seller has asked for verification.</p><p><b>{_html.escape(listing_title)}</b><br>"
            f"Requested: {_html.escape(kind)}<br>Seller: {_html.escape(seller_email)}</p>"
            f"<blockquote style=\"margin:0;padding:12px 16px;background:#f2f5f3;border-left:3px solid #0d6a54;"
            f"white-space:pre-wrap\">{_html.escape(note)}</blockquote>"
            "<p>Reply to this email to arrange the evidence check with the seller.</p>" + _btn(url, "Review requests"))
    return send(_admins(), f"Verification request: {listing_title[:55]}", text, html, reply_to=seller_email)


def verification_decision(seller_email, listing_title, label, granted, note, public_url):
    c = current_app.config
    if granted:
        subject = f"Your listing is now {label.lower()}"
        text = (f"Your listing \"{listing_title}\" now shows the \"{label}\" badge.\n\n{public_url}\n\n"
                f"What the badge means: {c['SITE_URL']}/verification/")
        html = (f"<p>Your listing <b>{_html.escape(listing_title)}</b> now shows the "
                f"<b>{_html.escape(label)}</b> badge.</p>" + _btn(public_url, "View your listing"))
    else:
        subject = "Your verification request"
        why = f"\n\nReviewer note: {note}" if note else ""
        text = (f"We couldn't verify your listing \"{listing_title}\" this time.{why}\n\n"
                f"You can request verification again from My listings: {c['SITE_URL']}/account/listings/")
        html = (f"<p>We couldn't verify your listing <b>{_html.escape(listing_title)}</b> this time.</p>"
                + (f"<p><b>Reviewer note:</b> {_html.escape(note)}</p>" if note else "")
                + _btn(c["SITE_URL"] + "/account/listings/", "Open My listings"))
    return send(seller_email, subject, text, html)


def search_alert(to, search_label, listing_title, listing_path, price_text):
    c = current_app.config
    url = c["SITE_URL"] + listing_path
    manage = c["SITE_URL"] + "/account/watchlist/"
    text = (f"A new listing matches your saved search \"{search_label}\".\n\n{listing_title}\n{price_text}\n\n{url}\n\n"
            f"Manage or delete your saved searches: {manage}")
    html = (f"<p>A new listing matches your saved search <b>{_html.escape(search_label)}</b>.</p>"
            f"<p><b>{_html.escape(listing_title)}</b><br>{_html.escape(price_text)}</p>" + _btn(url, "View the listing")
            + f'<p style="font-size:13px;color:#5b6b66">Manage or delete your saved searches in your '
              f'<a href="{manage}" style="color:#0d6a54">watchlist</a>.</p>')
    return send(to, f"New listing: {listing_title[:60]}", text, html)


def admin_error_alert(error_type, message, method, path, count):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/errors/"
    text = (f"The website hit a server error.\n\nType: {error_type}\nMessage: {message}\nRequest: {method} {path}\n"
            f"Times seen: {count}\n\nDetails: {url}\n\nVisitors saw the standard error page. You'll get at most one "
            "email a day about this particular problem.")
    html = (f"<p>The website hit a server error.</p><p><b>{_html.escape(error_type)}</b>: {_html.escape(message)}<br>"
            f"Request: {_html.escape(method)} {_html.escape(path)}<br>Times seen: {count}</p>"
            "<p>Visitors saw the standard error page. You'll get at most one email a day about this particular problem.</p>"
            + _btn(url, "See error details"))
    return send(_admins(), f"Website error: {error_type}", text, html)


def seo_run_missed(a):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/seo-reports/"
    queue = (f"{a['queued']} finished page(s) are still queued and will keep publishing until {a['queue_ends']}."
             if a["queued"] else "No finished pages are left in the queue, so nothing new will publish until the run works again.")
    last = f"The last report on file is for {a['last']}." if a["last"] else "No report is on file yet."
    text = (f"The daily SEO run for {a['day']} did not happen. {last}\n\n{queue}\n\n"
            "The most common reason is that the Claude usage allowance has run out or a payment is due. "
            "Open Claude > Settings > Usage, and add usage or wait for the reset. Then open the scheduled task "
            "in Claude and run it once by hand.\n\n"
            f"Reports: {url}\n\nYou get this email once for each missed day.")
    html = (f"<p>The daily SEO run for <b>{_html.escape(a['day'])}</b> did not happen. {_html.escape(last)}</p>"
            f"<p>{_html.escape(queue)}</p>"
            "<p>The most common reason is that the Claude usage allowance has run out or a payment is due. "
            "Open Claude &gt; Settings &gt; Usage, and add usage or wait for the reset. Then open the scheduled task "
            "in Claude and run it once by hand.</p><p>You get this email once for each missed day.</p>"
            + _btn(url, "Open SEO reports"))
    return send(_admins(), f"Action needed: daily SEO run missed ({a['day']})", text, html)


def seo_needs_owner(w):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/seo-reports/"
    items = w["needs_owner"]
    text = ("This morning's automatic check of the SEO system found something it could not fix by itself:\n\n"
            + "\n".join(f"- {i}" for i in items) + f"\n\nDetails: {url}\n\nEverything else was checked and is working.")
    html = ("<p>This morning's automatic check of the SEO system found something it could not fix by itself:</p><ul>"
            + "".join(f"<li>{_html.escape(i)}</li>" for i in items)
            + "</ul><p>Everything else was checked and is working.</p>" + _btn(url, "Open SEO reports"))
    return send(_admins(), f"VALUERAQ SEO: {len(items)} item(s) need you", text, html)


def seo_research_low(s):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/seo-reports/"
    n = len(s["ready"])
    what = (f"Competitor research is saved for only {n} upcoming page{'s' if n != 1 else ''} "
            f"(about {s['days']} day{'s' if s['days'] != 1 else ''} of writing; runs out around {s['runs_out']}). "
            f"{len(s['waiting'])} planned pages are waiting for research.")
    text = (f"{what}\n\nNew pages are only written once their top Google results have been compared, so the daily run "
            f"will slow down or stop when it runs out.\n\nWhat to do: open a chat with Claude and ask it to "
            f"\"collect the next pages\".\n\n{url}")
    html = (f"<p>{_html.escape(what)}</p><p>New pages are only written once their top Google results have been compared, "
            "so the daily run will slow down or stop when it runs out.</p><p><b>What to do:</b> open a chat with Claude and "
            "ask it to \"collect the next pages\".</p>" + _btn(url, "Open SEO reports"))
    return send(_admins(), f"VALUERAQ SEO: competitor research runs out around {s['runs_out']}", text, html)


def login_code(to, code, purpose="login"):
    minutes = current_app.config["LOGIN_CODE_MINUTES"]
    what = "finish logging in" if purpose == "login" else "turn on two-step login"
    text = (f"Your {current_app.config['BRAND']} code is {code}\n\nEnter it to {what}. It works for {minutes} minutes.\n\n"
            "If you didn't ask for this, someone may know your password: change it in Account > Settings.")
    html = (f"<p>Enter this code to {what}:</p>"
            f'<p style="font:700 28px/1.2 monospace;letter-spacing:4px;margin:16px 0">{_html.escape(code)}</p>'
            f"<p>It works for {minutes} minutes. If you didn't ask for this, someone may know your password: "
            "change it in Account &gt; Settings.</p>")
    return send(to, f"Your {current_app.config['BRAND']} login code", text, html)  # the code stays out of the subject, which is logged


def agents_daily_report(r, pending_n=0):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/agents/?date=" + r["date"]
    did = []
    for name, info in (r.get("agents") or {}).items():
        for d in (info or {}).get("did", [])[:4]:
            did.append(f"{name}: {d}")
    nxt = r.get("next") or []
    dec = [f"{d.get('title', '')}" + (f" ({d['why']})" if d.get("why") else "") + (f" [undo: {d['commit']}]" if d.get("commit") else "")
           for d in (r.get("decisions") or []) if isinstance(d, dict)]
    did = [f"Decision: {d}" for d in dec] + did
    text = (f"Daily report from Rehan for {r['date']}\n\n{r.get('summary', '')}\n\nDone:\n" + "\n".join(f"- {d}" for d in did)
            + ("\n\nTomorrow:\n" + "\n".join(f"- {n}" for n in nxt) if nxt else "")
            + (f"\n\n{pending_n} proposal(s) wait for your Approve or Reject." if pending_n else "") + f"\n\n{url}")
    html = (f"<p><b>{_html.escape(r.get('summary', ''))}</b></p><p>Done:</p><ul>"
            + "".join(f"<li>{_html.escape(d)}</li>" for d in did) + "</ul>"
            + ("<p>Tomorrow:</p><ul>" + "".join(f"<li>{_html.escape(n)}</li>" for n in nxt) + "</ul>" if nxt else "")
            + (f"<p><b>{pending_n} proposal(s) wait for your Approve or Reject.</b></p>" if pending_n else "")
            + _btn(url, "Open Agents dashboard"))
    return send(_admins(), f"VALUERAQ daily report from Rehan, {r['date']}", text, html)


# ---------------------------------------------------------------- Phase 1 sellers: featured interest and weekly seller email
def admin_feature_interest(listing_title, seller_email, views, listing_id):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/listings/?status=published"
    text = (f"A seller wants to hear when Featured placement opens.\n\nListing: #{listing_id} {listing_title}\n"
            f"Seller: {seller_email}\nViews so far: {views}\n\nPublished listings: {url}")
    html = (f"<p>A seller wants to hear when Featured placement opens.</p><p><b>#{listing_id} "
            f"{_html.escape(listing_title)}</b><br>Seller: {_html.escape(seller_email)}<br>Views so far: {views}</p>"
            + _btn(url, "Published listings"))
    return send(_admins(), f"Featured interest: {listing_title[:60]}", text, html, reply_to=seller_email)


def seller_weekly_digest(to, blocks, unsub_url):
    """Monday email for a seller. blocks: one dict per published listing (see seller_digest.build_block)."""
    c = current_app.config
    one = len(blocks) == 1
    b0 = blocks[0]
    subject = (f"Your listing this week: {b0['views']} views, {b0['saves']} saves, {b0['messages']} messages"
               if one else f"Your weekly report for {len(blocks)} listings on {c['BRAND']}")
    text_parts, html_parts = [], []
    for b in blocks:
        t = [f"{b['title']}", f"Last 7 days: {b['views']} views, {b['saves']} saves, {b['messages']} messages."]
        h = [f"<h2 style=\"font-size:18px;margin:24px 0 4px\">{_html.escape(b['title'])}</h2>"
             f"<p style=\"margin:0 0 8px\">Last 7 days: <b>{b['views']}</b> views, <b>{b['saves']}</b> saves, "
             f"<b>{b['messages']}</b> messages.</p>"]
        if b.get("low"):
            low = b["low"]
            t.append(f"Your listing has had only {low['views']} views since it went live {low['days']} days ago. "
                     "Two things to try:\n" + "\n".join(f"- {x}" for x in low["suggestions"]))
            h.append(f"<p><b>Your listing has had only {low['views']} views since it went live {low['days']} days ago.</b> "
                     "Two things to try:</p><ul>" + "".join(f"<li>{_html.escape(x)}</li>" for x in low["suggestions"]) + "</ul>")
        t.append(f"Listing strength: {b['score']}/100 ({b['label']})")
        h.append(f"<p style=\"margin:0 0 4px\">Listing strength: <b>{b['score']}/100</b> ({_html.escape(b['label'])})</p>")
        if b["tips"]:
            t.append("Top tips:\n" + "\n".join(f"- {x}" for x in b["tips"]))
            h.append("<ul>" + "".join(f"<li>{_html.escape(x)}</li>" for x in b["tips"]) + "</ul>")
        t.append(f"Edit your listing: {b['edit_url']}")
        h.append(_btn(b["edit_url"], "Edit your listing"))
        if b.get("stale"):
            st = b["stale"]
            t.append(f"Is this still for sale? You haven't updated it in {st['days']} days.\n"
                     f"Yes, still for sale: {st['still_url']}\nNo, it is sold: {st['sold_url']}")
            h.append(f"<p><b>Is this still for sale?</b> You haven't updated it in {st['days']} days.</p>"
                     f'<p style="margin:4px 0"><a href="{_html.escape(st["still_url"])}" style="color:#0d6a54">'
                     f'Yes, still for sale</a></p>'
                     f'<p style="margin:4px 0"><a href="{_html.escape(st["sold_url"])}" style="color:#0d6a54">'
                     f'No, it is sold</a></p>')
        text_parts.append("\n".join(t))
        html_parts.append("".join(h))
    text = ("Here is how your listing did over the last 7 days.\n\n" + "\n\n".join(text_parts)
            + f"\n\nStop these weekly emails: {unsub_url}")
    html = ("<p>Here is how your listing did over the last 7 days.</p>" + "".join(html_parts)
            + f'<p style="font-size:13px;color:#5b6b66;margin-top:24px"><a href="{_html.escape(unsub_url)}" '
              f'style="color:#5b6b66">Stop these weekly emails</a></p>')
    return send(to, subject, text, html)


# ---------------------------------------------------------------- buyer messages and weekly buyer email (Phase 1, buyers)
def buyer_message_sent(to, listing_title, similar, save_url):
    """After a buyer's message goes to the seller: confirm it, show up to 3 similar open listings."""
    c = current_app.config
    site = c["SITE_URL"]
    from .filters import money
    rows = [(l["title"], site + f"/marketplace/{l['category']}/{l['slug']}-{l['id']}/",
             money(l["asking_price"], l["currency"]) if l["asking_price"] else "Price on request") for l in similar[:3]]
    text = (f"Your message was sent to the seller of \"{listing_title}\".\n\n"
            "Sellers usually reply by email. You will also see the reply in your account: "
            f"{site}/account/inquiries/\n")
    html = (f"<p>Your message was sent to the seller of <b>{_html.escape(listing_title)}</b>.</p>"
            f"<p>Sellers usually reply by email. You will also see the reply in your "
            f"<a href=\"{site}/account/inquiries/\" style=\"color:#0d6a54\">account</a>.</p>")
    if rows:
        text += "\nSimilar businesses for sale:\n" + "\n".join(f"- {t} ({p}): {u}" for t, u, p in rows) + "\n"
        html += ("<p><b>Similar businesses for sale</b></p><ul>"
                 + "".join(f"<li><a href=\"{_html.escape(u)}\" style=\"color:#0d6a54\">{_html.escape(t)}</a> "
                           f"({_html.escape(p)})</li>" for t, u, p in rows) + "</ul>")
    text += f"\nGet an email when a new one is listed: {save_url}"
    html += "<p>Want an email when a new one is listed?</p>" + _btn(save_url, "Save this search")
    return send(to, f"Your message was sent to the seller of {listing_title[:50]}", text, html)


def inquiry_reminder(to, listing_title, hours, inquiry_id):
    """Seller reminder: a buyer message has had no reply for 24 or 72 hours."""
    c = current_app.config
    url = f"{c['SITE_URL']}/account/inquiries/{inquiry_id}/"
    text = (f"A buyer wrote to you about \"{listing_title}\" {hours} hours ago and has not had a reply yet.\n\n"
            "Buyers move on quickly. A short answer today keeps them interested.\n\n"
            f"Reply here: {url}")
    html = (f"<p>A buyer wrote to you about <b>{_html.escape(listing_title)}</b> {hours} hours ago and has not had a "
            "reply yet.</p><p>Buyers move on quickly. A short answer today keeps them interested.</p>"
            + _btn(url, "Reply to the buyer"))
    return send(to, f"A buyer is waiting for your reply: {listing_title[:50]}", text, html)


def weekly_buyer_digest(user, new_listings, new_total, drops, sold, unsub_url):
    """Monday email. Only called when there is something real to report."""
    c = current_app.config
    site = c["SITE_URL"]
    from .filters import money
    lines, html = [], ""

    def link(l):
        return site + f"/marketplace/{l['category']}/{l['slug']}-{l['id']}/"
    if new_listings:
        more = new_total - len(new_listings)
        lines.append("New listings that match your saved searches:")
        html += "<p><b>New listings that match your saved searches</b></p><ul>"
        for l in new_listings:
            price = money(l["asking_price"], l["currency"]) if l["asking_price"] else "Price on request"
            lines.append(f"- {l['title']} ({price}): {link(l)}")
            html += (f"<li><a href=\"{_html.escape(link(l))}\" style=\"color:#0d6a54\">{_html.escape(l['title'])}</a> "
                     f"({_html.escape(price)})</li>")
        if more > 0:
            lines.append(f"...and {more} more: {site}/account/watchlist/")
            html += f"<li><a href=\"{site}/account/watchlist/\" style=\"color:#0d6a54\">and {more} more</a></li>"
        html += "</ul>"
        lines.append("")
    if drops:
        lines.append("Price drops on your watchlist:")
        html += "<p><b>Price drops on your watchlist</b></p><ul>"
        for d in drops:
            old, new = money(d["old_price"], d["currency"]), money(d["new_price"], d["currency"])
            lines.append(f"- {d['title']}: was {old}, now {new}: {link(d)}")
            html += (f"<li><a href=\"{_html.escape(link(d))}\" style=\"color:#0d6a54\">{_html.escape(d['title'])}</a>: "
                     f"was {_html.escape(old)}, now <b>{_html.escape(new)}</b></li>")
        html += "</ul>"
        lines.append("")
    if sold:
        lines.append("Sold on your watchlist:")
        html += "<p><b>Sold on your watchlist</b></p><ul>"
        for l in sold:
            lines.append(f"- {l['title']}")
            html += f"<li>{_html.escape(l['title'])}</li>"
        html += "</ul>"
        lines.append("")
    tools = site + "/tools/"
    lines.append(f"Check what a business is worth before you make an offer (free): {tools}")
    html += _btn(tools, "Value a business free")
    text = ("Your week on " + c["BRAND"] + "\n\n" + "\n".join(lines)
            + f"\n\nStop these weekly emails: {unsub_url}")
    html = ("<p>Here is what changed in the last 7 days.</p>" + html
            + f'<p style="font-size:13px;color:#5b6b66"><a href="{_html.escape(unsub_url)}" style="color:#5b6b66">'
              "Stop these weekly emails</a> (one click, no login).</p>")
    return send(user["email"], "Your week on " + c["BRAND"] + ": new listings and price changes", text, html,
                headers={"List-Unsubscribe": f"<{unsub_url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})


# ---------------------------------------------------------------- Phase 1 founders: valuation emails, founder reminders, Featured slots
def valuation_email(to, tool_name, r, reopen_url, unsub_url):
    """The valuation a visitor asked to be emailed. r is the valuation result dict."""
    from .filters import money, mult
    c = current_app.config
    v, m = r["value"], r["multiple"]
    levers = (r.get("levers") or [])[:3]
    text = [f"Your {tool_name} estimate from {c['BRAND']}", "",
            f"Estimated value: {money(v['low'])} to {money(v['high'])} (midpoint {money(v['mid'])}).",
            f"Multiple used: {mult(m['low'])} to {mult(m['high'])}."]
    html = (f"<p>Here is the valuation you asked us to email you.</p>"
            f"<p style=\"font-size:20px;margin:8px 0\"><b>{_html.escape(money(v['low']))} to {_html.escape(money(v['high']))}</b><br>"
            f"<span style=\"font-size:14px;color:#5b6b66\">Midpoint {_html.escape(money(v['mid']))}. "
            f"Multiple used: {_html.escape(mult(m['low']))} to {_html.escape(mult(m['high']))}.</span></p>")
    if levers:
        text += ["", "Your biggest levers:"] + [f"- {lv['text']} (+{money(lv['gain'])})" for lv in levers]
        html += ("<p><b>Your biggest levers</b></p><ul>"
                 + "".join(f"<li>{_html.escape(lv['text'])} <b>(+{_html.escape(money(lv['gain']))})</b></li>" for lv in levers)
                 + "</ul>")
    text += ["", f"Open this valuation again: {reopen_url}",
             "", f"We'll email you occasional tips on selling. Stop them any time (one click): {unsub_url}"]
    html += (_btn(reopen_url, "Open this valuation")
             + f'<p style="font-size:13px;color:#5b6b66">We\'ll email you occasional tips on selling. '
               f'<a href="{_html.escape(unsub_url)}" style="color:#5b6b66">Unsubscribe</a> any time (one click, no login).</p>')
    return send(to, f"Your {tool_name} estimate: {money(v['low'])} to {money(v['high'])}", "\n".join(text), html,
                headers={"List-Unsubscribe": f"<{unsub_url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})


def founder_reminder(user, days, end_label, unsub_url):
    """Launch-offer reminder 30, 7 or 1 days before free Pro ends."""
    c = current_app.config
    site = c["SITE_URL"]
    when = {1: "tomorrow", 7: "in 7 days", 30: "in 30 days"}.get(days, f"in {days} days")
    price = f"${c['FOUNDER_PRICE_MONTHLY']} a month or ${c['FOUNDER_PRICE_YEARLY']} a year"
    keep = ("All valuation tools and calculators, the full methodology, three saved reports, browsing listings, "
            "messaging sellers and listing a business. VALUERAQ takes no commission when a business sells.")
    text = (f"Free Pro ends on {end_label} ({when}).\n\n"
            f"You joined before the offer ended, so you are a founding member. You keep Pro for life at "
            f"{price} once payment opens. Normal Pro costs ${c['PLANS']['pro_monthly']['price_usd']} a month. "
            f"Nothing is charged now, and we'll tell you before payment opens.\n\n"
            f"What you keep for free anyway: {keep}\n\nYour plan: {site}/account/billing/\n\n"
            f"Stop these reminders: {unsub_url}")
    html = (f"<p><b>Free Pro ends on {_html.escape(end_label)}</b> ({when}).</p>"
            f"<p>You joined before the offer ended, so you are a <b>founding member</b>. You keep Pro for life at "
            f"<b>{_html.escape(price)}</b> once payment opens. Normal Pro costs "
            f"${c['PLANS']['pro_monthly']['price_usd']} a month. Nothing is charged now, and we'll tell you before payment opens.</p>"
            f"<p><b>What you keep for free anyway:</b> {_html.escape(keep)}</p>"
            + _btn(site + "/account/billing/", "See your plan")
            + f'<p style="font-size:13px;color:#5b6b66"><a href="{_html.escape(unsub_url)}" style="color:#5b6b66">'
              "Stop these reminders</a> (one click, no login).</p>")
    return send(user["email"], f"Free Pro ends {when}: you keep Pro at ${c['FOUNDER_PRICE_MONTHLY']} a month",
                text, html, headers={"List-Unsubscribe": f"<{unsub_url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})


def admin_featured_refused(listing_id, title, category_name):
    text = (f"A Featured payment came in for listing #{listing_id} ({title}), but all Featured slots in "
            f"{category_name} are taken, so the listing was NOT made Featured. Refund the payment or move the listing.")
    html = (f"<p>A Featured payment came in for <b>#{listing_id} {_html.escape(title)}</b>, but all Featured slots in "
            f"{_html.escape(category_name)} are taken, so the listing was <b>not</b> made Featured. "
            "Refund the payment or move the listing.</p>")
    return send(_admins(), f"Featured slot full: listing #{listing_id}", text, html)


# ---------------------------------------------------------------- Phase 1 nurture: follow-ups to valuation leads
def lead_followup(to, step, tool_name, r, list_url, unsub_url, fees, reopen_url=None):
    """Day 3 or day 10 follow-up to a valuation lead. `fees` comes from nurture.fee_example()."""
    from .filters import money
    c = current_app.config
    v = r["value"]
    rng = f"{money(v['low'])} to {money(v['high'])}"
    btn = "List it free (your figures are filled in)"
    lever = (r.get("levers") or [None])[0]
    stop = "Not selling? Reply 'not now' or unsubscribe"
    e = _html.escape
    if step == 3:
        subject = f"Your {tool_name} valuation: what buyers would ask"
        checks = ["Whether your revenue and profit are real. Buyers ask for proof, like bank or payment records.",
                  "How much of the work depends on you, and how fast someone else could take over.",
                  "Where your customers or traffic come from, and what happens if one source stops."]
        text = [f"Your {tool_name} valuation: {rng}.", ""]
        html = [f"<p>Your {e(tool_name)} valuation: <b>{e(rng)}</b>.</p>"]
        if lever:
            line = f"Your biggest lever: {lever['text']} (+{money(lever['gain'])})."
            text += [line, ""]
            html.append(f"<p>Your biggest lever: {e(lever['text'])} <b>(+{e(money(lever['gain']))})</b>.</p>")
        text += ["Three things buyers check:"] + [f"- {x}" for x in checks]
        html.append("<p><b>Three things buyers check</b></p><ul>" + "".join(f"<li>{e(x)}</li>" for x in checks) + "</ul>")
        nofee = ("There is no commission when it sells. Listing is free." if not c["SALE_FEE_SELLER_PCT"]
                 else "Listing is free.")
        text += ["", f"{btn}: {list_url}", "", nofee]
        html.append(_btn(list_url, btn))
        html.append(f"<p>{nofee}</p>")
        if any(rule.rule == "/sell/concierge/" for rule in current_app.url_map.iter_rules()):   # only if the page exists
            cu = c["SITE_URL"] + "/sell/concierge/"
            text += ["", f"Want help writing the listing? See the concierge option: {cu}"]
            html.append(f'<p>Want help writing the listing? <a href="{e(cu)}">See the concierge option</a>.</p>')
    else:
        subject = "Thinking of selling?"
        sale = money(fees["sale"])
        fee = (f"On a {sale} sale, a seller keeps {money(fees['ours'])} on {c['BRAND']}, "
               f"{money(fees['flippa'])} on a {fees['flippa_pct']}% marketplace and {money(fees['ef'])} on a "
               f"{fees['ef_pct']}% marketplace. Those are fees the other sites publish.")
        text = [f"Thinking of selling? Your {tool_name} valuation was {rng}.", "", fee, "",
                f"{btn}: {list_url}", "", f"{stop}: {unsub_url}"]
        html = [f"<p>Thinking of selling? Your {e(tool_name)} valuation was <b>{e(rng)}</b>.</p>", f"<p>{e(fee)}</p>",
                _btn(list_url, btn)]
    if step == 3:
        text += ["", f"Stop these emails (one click): {unsub_url}"]
    if reopen_url:
        text += ["", f"Open your valuation again: {reopen_url}"]
        html.append(f'<p style="font-size:13px"><a href="{e(reopen_url)}">Open your valuation again</a></p>')
    if step == 3:
        html.append(f'<p style="font-size:13px;color:#5b6b66"><a href="{e(unsub_url)}" style="color:#5b6b66">Unsubscribe</a> '
                    "any time (one click, no login).</p>")
    else:
        html.append(f'<p style="font-size:13px;color:#5b6b66">Not selling? Reply \'not now\' or '
                    f'<a href="{e(unsub_url)}" style="color:#5b6b66">unsubscribe</a> (one click, no login).</p>')
    return send(to, subject, "\n".join(text), "".join(html),
                headers={"List-Unsubscribe": f"<{unsub_url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})


# ---------------------------------------------------------------- Phase 1 brokers
def admin_broker_application(b, account_email):
    c = current_app.config
    url = c["SITE_URL"] + "/admin/brokers/?status=pending"
    lines = [("Firm", b["firm_name"]), ("Website", b["website"] or "-"), ("Contact", b["contact_name"] or "-"),
             ("Email", b["contact_email"] or account_email), ("Account", account_email),
             ("Businesses for sale", str(b["business_count"] if b["business_count"] is not None else "-")),
             ("Note", b["note"] or "-")]
    text = "A broker or agency applied to list clients' businesses.\n\n" + "\n".join(f"{k}: {v}" for k, v in lines) \
        + f"\n\nApprove or reject: {url}"
    html = ("<p>A broker or agency applied to list clients' businesses.</p>"
            + "".join(f'<p style="margin:0 0 4px;color:#5b6b66">{_html.escape(k)}: <b>{_html.escape(v)}</b></p>'
                      for k, v in lines)
            + _btn(url, "Review the application"))
    return send(_admins(), f"Broker application: {b['firm_name'][:60]}", text, html)


def broker_decision(to, b, note=None):
    c = current_app.config
    site = c["SITE_URL"]
    if b["status"] == "approved":
        bulk, page = site + "/account/listings/bulk/", f"{site}/brokers/{b['slug']}/"
        text = (f"Good news: {b['firm_name']} is approved as a broker on {c['BRAND']}.\n\n"
                f"Listing is free and we take no commission. Every listing shows \"Listed by {b['firm_name']}\", "
                f"buyer messages go to your account, and our team reviews each listing before it goes live.\n\n"
                f"Upload many listings at once from a CSV file: {bulk}\n\nYour public page: {page}"
                + (f"\n\nNote from us: {note}" if note else ""))
        html = (f"<p>Good news: <b>{_html.escape(b['firm_name'])}</b> is approved as a broker on {c['BRAND']}.</p>"
                f"<p>Listing is free and we take no commission. Every listing shows "
                f"\"Listed by {_html.escape(b['firm_name'])}\", buyer messages go to your account, and our team reviews "
                "each listing before it goes live.</p>"
                + (f"<p><b>Note from us:</b> {_html.escape(note)}</p>" if note else "")
                + _btn(bulk, "Upload your listings")
                + f'<p>Your public page: <a href="{_html.escape(page)}" style="color:#0d6a54">{_html.escape(page)}</a></p>')
        return send(to, f"You're approved as a broker on {c['BRAND']}", text, html)
    text = (f"Thank you for applying to list clients' businesses on {c['BRAND']}. We are not able to approve "
            f"{b['firm_name']} right now."
            + (f"\n\nNote from us: {note}" if note else "")
            + f"\n\nYou can still list your own business free: {site}/sell/\nIf something changed, you can apply again: "
              f"{site}/brokers/")
    html = (f"<p>Thank you for applying to list clients' businesses on {c['BRAND']}. We are not able to approve "
            f"<b>{_html.escape(b['firm_name'])}</b> right now.</p>"
            + (f"<p><b>Note from us:</b> {_html.escape(note)}</p>" if note else "")
            + "<p>You can still list your own business free. If something changed, you can apply again.</p>"
            + _btn(site + "/brokers/", "Apply again"))
    return send(to, f"About your {c['BRAND']} broker application", text, html)


def admin_broker_upload(b, upload_id, created, skipped):
    """One email for a whole bulk upload."""
    c = current_app.config
    url = f"{c['SITE_URL']}/admin/listings/?status=pending&upload={upload_id}"
    text = (f"{b['firm_name']} uploaded {created} listing{'' if created == 1 else 's'} for review"
            + (f" ({skipped} row{'' if skipped == 1 else 's'} with errors left out)" if skipped else "")
            + f".\n\nReview them together, or approve all that pass the checks: {url}")
    html = (f"<p><b>{_html.escape(b['firm_name'])}</b> uploaded <b>{created}</b> listing{'' if created == 1 else 's'} "
            "for review"
            + (f" ({skipped} row{'' if skipped == 1 else 's'} with errors left out)" if skipped else "")
            + ".</p><p>Review them together, or approve all that pass the checks.</p>"
            + _btn(url, "Open the upload"))
    return send(_admins(), f"Broker upload: {created} listing{'' if created == 1 else 's'} from {b['firm_name'][:50]}",
                text, html)


def broker_upload_live(to, approved, left):
    c = current_app.config
    url = c["SITE_URL"] + "/account/listings/"
    text = (f"{approved} of your uploaded listing{'' if approved == 1 else 's'} {'is' if approved == 1 else 'are'} "
            f"now live on {c['BRAND']}."
            + (f" {left} still need{'s' if left == 1 else ''} a closer look: open them to see what is missing." if left else "")
            + f"\n\nYour listings: {url}")
    html = (f"<p><b>{approved}</b> of your uploaded listing{'' if approved == 1 else 's'} "
            f"{'is' if approved == 1 else 'are'} now live on {c['BRAND']}.</p>"
            + (f"<p>{left} still need{'s' if left == 1 else ''} a closer look. Open them to see what is missing.</p>" if left else "")
            + _btn(url, "See your listings"))
    return send(to, f"{approved} listing{'' if approved == 1 else 's'} live on {c['BRAND']}", text, html)


# ================================================================ Phase 1 import: concierge listing
def admin_concierge_request(req_id, website_url, asking_price, email, revenue=None, profit=None, note=None):
    """Tell the admins a seller asked us to write their listing."""
    from .filters import money
    url = current_app.config["SITE_URL"] + f"/admin/concierge/{req_id}/"
    rows = [("Website", website_url), ("Asking price", money(asking_price) if asking_price else "not given"),
            ("Email", email)]
    if revenue:
        rows.append(("Monthly revenue", money(revenue)))
    if profit:
        rows.append(("Monthly profit", money(profit)))
    if note:
        rows.append(("Note", note))
    text = ("A seller asked us to write their listing.\n\n" + "\n".join(f"{k}: {v}" for k, v in rows)
            + f"\n\nOpen the request and create the draft: {url}\n\nWe promised a draft within two business days.")
    html = ("<p>A seller asked us to write their listing.</p><ul>"
            + "".join(f"<li><b>{_html.escape(k)}:</b> {_html.escape(str(v))}</li>" for k, v in rows) + "</ul>"
            + _btn(url, "Open the request") + "<p>We promised a draft within two business days.</p>")
    return send(_admins(), f"Concierge request #{req_id}: {website_url}", text, html)


def concierge_draft_ready(user, title, edit_url, verify_url=None):
    """The seller's draft listing is ready to check. Nothing goes live until they submit it."""
    c = current_app.config
    forgot = c["SITE_URL"] + "/forgot-password/"
    confirm_t = f"First, confirm your email address (one click):\n{verify_url}\n\n" if verify_url else ""
    text = (f"Your draft listing is ready to check.\n\nTitle: {title}\n\n{confirm_t}"
            f"Open it here, check every figure, change anything you like, then press Submit for review:\n{edit_url}\n\n"
            "Nothing goes live until you submit it, and our team reviews it before it is published.\n\n"
            f"If you have not chosen a password yet, use \"Forgot password\" with this email address: {forgot}")
    html = ("<p><b>Your draft listing is ready to check.</b></p>"
            f"<p>Title: {_html.escape(title)}</p>"
            + (("<p>First, confirm your email address.</p>" + _btn(verify_url, "Confirm my email")) if verify_url else "")
            + _btn(edit_url, "Review and edit my listing")
            + "<p>Check every figure, change anything you like, then press <b>Submit for review</b>. "
              "Nothing goes live until you submit it, and our team reviews it before it is published.</p>"
            + f'<p style="font-size:14px">No password yet? Use <a href="{_html.escape(forgot)}">Forgot password</a> '
              "with this email address.</p>")
    return send(user["email"], "Your draft listing is ready to check", text, html)
