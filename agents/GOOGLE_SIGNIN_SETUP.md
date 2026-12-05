# Switch on "Continue with Google" (one-time setup, about 15 minutes)

Until you do this, the Google button stays hidden on the site. Nothing breaks.

**Important: never photograph, screenshot or share the Client Secret. Do not send it in chat, email or WhatsApp. Anyone who has it can pretend to be VALUERAQ. You will paste it only into Render, in step 12.**

## Part A: Create the project

1. On a computer, open https://console.cloud.google.com and sign in with the Google account that owns VALUERAQ.
2. At the top of the page, click the project name box, then click **New project**.
3. Type **Valueraq** as the project name. Click **Create**. Wait a few seconds, then make sure "Valueraq" is the selected project at the top.

## Part B: Set up the consent screen (what people see when they click the button)

4. Open the menu (three lines, top left) and go to **APIs & Services**, then **OAuth consent screen**. (Google may call this "Google Auth Platform". Click **Get started** if you see it.)
5. Fill in:
   - App name: **VALUERAQ**
   - User support email: **hello@valueraq.com**
   - Audience / User type: **External**
   - Contact email: **hello@valueraq.com**
6. Under **Branding** (or "App domain"), add the authorized domain **valueraq.com**. If asked for links, use https://www.valueraq.com, https://www.valueraq.com/privacy/ and https://www.valueraq.com/terms/.
7. Under **Data access** (or "Scopes"), click **Add or remove scopes**. Tick these three only: **openid**, **email**, **profile** (shown as ".../auth/userinfo.email" and ".../auth/userinfo.profile"). Click **Update**, then **Save**.

## Part C: Create the sign-in key

8. Go to **APIs & Services**, then **Credentials**. Click **Create credentials**, then **OAuth client ID**.
9. Application type: **Web application**. Name: **VALUERAQ website**.
10. Under **Authorized redirect URIs**, click **Add URI** and paste exactly this, with nothing extra:
    `https://www.valueraq.com/auth/google/callback`
    Click **Create**.
11. A box shows your **Client ID** and **Client secret**. Click the copy icon next to each, one at a time. (Keep this box open until step 12 is done.)

## Part D: Give the keys to the website

12. Open https://dashboard.render.com, then the **valueraq** service, then **Environment**. Click **Add environment variable** twice:
    - Key **GOOGLE_CLIENT_ID**, value: the Client ID you copied.
    - Key **GOOGLE_CLIENT_SECRET**, value: the Client secret you copied.
    Click **Save changes**. Render restarts the site by itself (about two minutes).

## Part E: Publish the consent screen

13. Back in Google Cloud, go to **OAuth consent screen** (or **Audience**). Under "Publishing status" click **Publish app**, then **Confirm**. This lets anyone with a Google account sign in. (If you skip this, only test users you name can sign in.)
    For only these basic scopes (email, profile, openid), Google does not ask for a review.

## Check that it works

14. Open https://www.valueraq.com/login/ in a private window. You should see a white **Continue with Google** button above the email form. Click it, choose an account, and you should land in your account.
15. If the button is missing, check both Render values are filled in and saved, with no spaces. If Google shows "redirect_uri_mismatch", the address in step 10 is not exact. Fix it in Google Cloud and try again.

## If the secret leaks

Go to Google Cloud, Credentials, open "VALUERAQ website", click **Add secret** (or reset secret), copy the new one into Render (step 12), then disable the old one.
