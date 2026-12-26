# ALTRON V10 — Owner-approved Facebook Page Text Publishing (local development)

## What is implemented

- Retains V9 Research Studio, editorial review, post drafts, local calendar, existing Job Hunter safety features, admin login, queue, and other source code unchanged except where V10 integrates safely.
- Adds an **editable Content Studio text draft** UI and `PUT /api/drafts/{id}` endpoint. The post copy is editable only while unapproved. No content or source URL is silently rewritten by AI.
- Adds an explicit owner authorization step requiring **source fact review, publishing rights confirmation and external-send consent** after V9's separate draft approval.
- Adds **Facebook Page text publishing** (`POST /{page-id}/feed`) using a server-held Page access token. This is completely disabled until authorized credentials and a valid Page ID are configured.
- Requires **GET read-back of the exact provider-generated post ID** before counting a published post. A POST response without a valid ID is not verified.
- Persists the one-shot state as `SENDING` **before** contacting the external provider. Repeated calls do not retry a potentially already-published post. Crashes and ambiguous network outcomes require human reconciliation.
- Shows publishing status, consent controls, cancellation before send, and audit events in the Content Studio. The dashboard count uses only provider-readback-verified records.
- Restricts V10 outbound publishing to owner-reviewed publisher articles already in the V9 `research_articles` table. The final Facebook post must contain the exact source URL and must not include drafting instructions.
- Uses fixed HTTPS Graph API host, fixed supported version choices, redirect rejection, bounded JSON response, timeouts, no secrets embedded in URLs, and no social tokens stored in the database or frontend.

## Required server-side configuration (never commit credentials)

```bash
export ALTRON_FB_PAGE_ID='YOUR_NUMERIC_PAGE_ID'
export ALTRON_FB_PAGE_ACCESS_TOKEN='YOUR_AUTHORIZED_PAGE_ACCESS_TOKEN'
export ALTRON_FB_GRAPH_VERSION='v27.0' # or v26.0 where supported
```

The Page token must be legitimately obtained for a Page you manage and have appropriate publishing privileges (commonly `pages_manage_posts` and other permissions depending on Graph API operations and app review). Availability varies by app, account and Graph API version. **V10 does not implement OAuth token acquisition, refresh, Facebook media publishing, reels, Instagram, YouTube, LinkedIn, Pinterest or Quora publishing.** Only authorized Page text-post publishing is implemented at an integration-code level.

## Workflow

1. Run the private app using `README.md` setup instructions.
2. In **Research Studio**, sync an allowlisted publisher feed; manually open and inspect the original article; save an editorial review note.
3. Create a **Facebook** content template from the article.
4. In **Content Studio**, edit the text: add your own accurate commentary, remove any internal drafting reminders, and retain the original article URL inside the text. Save it.
5. Complete the V9 source/text/rights approval checklist.
6. Complete the independent V10 external publishing checklist. This only records consent; it does not post.
7. If authorized Page API credentials are configured, select **Publish once to Facebook Page** and confirm. The app calls the provider once and attempts read-back verification. The verified count increments only on confirmation.
8. If status becomes `OUTCOME_UNKNOWN`, **do not retry automatically**. Check the Page directly and reconcile manually; duplicate posting is worse than a delayed update.

## Tests, verification and limitations

- **107/107 local automated tests passed**: 90 V9 regression tests plus 17 new V10 tests, including mocked external POST/GET, duplicate prevention, missing credentials, edited-copy restrictions, editorial gates, API authentication, CSRF and live metric consistency.
- `node --check altron_web/static/ui.js` and `python -m compileall -q altron_web` passed.
- The UI was checked with static DOM checks and HTTP API/unit tests. Headless Chromium localhost browser smoke was blocked by administrator policy, **so no claim of full rendered UI visual verification** is made.
- No Facebook token was supplied. No live Facebook post, source RSS connection, YouTube upload, Instagram reel, external job application, or hosted worker was tested.
- This ZIP is a **standalone development package**, not the full GitHub `hemant7311/altron` repository. Existing YouTube integration files were deliberately not modified, and GitHub branch write previously returned 403.
- Provider API behavior and required permissions can change; reverify against Meta documentation before deploying.
- No AI LLM was integrated for script generation in V10. V9 source-based templates and local human editing remain; do not confuse those with AI-generated or independently fact-checked copy.

## Sources consulted for implementation

- Meta Facebook Page Feed: https://developers.facebook.com/docs/graph-api/reference/page/feed/
- Meta Page Post: https://developers.facebook.com/docs/graph-api/reference/page-post/
- LinkedIn Posts API (researched, **not** implemented): https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api

## Remaining priorities

- Authorized YouTube / Instagram / LinkedIn / Pinterest connectors, OAuth setup and credential lifecycle.
- Source-grounded LLM writing with independent claim checking and reviewer sign-off.
- Safe publication reconciliation workflows, media upload and scheduled delivery workers.
- Advanced video editing, animation, dubbing, messaging and calendar integrations, operational deployment and original-repo regression.
