# ALTRON V9 — Research Studio, Editorial Gate, Local Content Planning

## Shipped in this local development package

1. **Trusted-publisher feed ingestion (read-only)** — RSS 2.0 and Atom parsing from a fixed HTTPS allowlist: Google Search Central, Google Search documentation updates, and GitHub Changelog. Includes response byte limits, timeouts, redirect refusal, DTD/entity refusal, article URL host validation, published-date parsing, and SQLite deduplication. No arbitrary feed URL is allowed.
2. **Research library** — source link, publisher, publication time, snippet, topic, and reproducible rule-based priority score, *not* audience/social trend data. Provider provenance never means article claims have been independently confirmed.
3. **Editor review and content** — Owner must read original article, provide a review note and check explicit confirmation before generating a source-based template. YouTube produces an **outline**, not video or an AI-authored script. All platforms produce text templates with attribution and source link, not fully automated fact-checking.
4. **Content approval and calendar** — The owner confirms source, text, and media rights; only approved drafts can be scheduled. Dates are validated within **18:00–18:59 Asia/Kolkata**, saved in UTC, and shown in the local calendar. **No publishing API is called.**
5. **Automatic daily publisher sync** — If the separate local worker is explicitly started (`ALTRON_WORKER_ENABLED=1`), after **09:00 IST** it queues one allowlisted publisher sync per day using a date+source idempotency key. Worker releases DB lock before network I/O, handles failures with bounded retry, and only imports article metadata. It does **not** auto-publish breaking news.
6. **Responsive frontend** — Adds a dedicated Research Studio screen, feed selector, publisher-origin display, ranked article library, editorial review form, draft templates, content approval checkboxes, and local content calendar. All API mutations require admin session and CSRF token.

## Confirmed testing boundaries

- **90/90 local automated tests passed** (`python -m unittest discover -s tests -v`). Includes 18 new V9 tests and all 72 V8 tests.
- JavaScript passed `node --check altron_web/static/ui.js`.
- Python passed `python -m compileall -q altron_web`.
- Live feed requests from this local environment could not be completed, so no live feed success is claimed; network calls are mocked in unit tests. The feature must be re-tested on a machine with internet access, against each provider's current feed.
- No OAuth account, YouTube integration, social publishing, video creation, or real job application was tested or connected in V9.
- This is a standalone dashboard/backend development package plus upstream patch candidates, **not** the original complete GitHub repository or a fully deployed agent. `main` was not edited; prior GitHub write attempt returned 403.

## Quick start

Follow `README.md` for initial admin setup and local environment. For optional daily feed ingestion, run in another terminal with the same data directory:

```bash
export ALTRON_WORKER_ENABLED=1
python -m altron_web.worker
```

On Windows PowerShell use `$env:ALTRON_WORKER_ENABLED="1"`.

Log in to the dashboard at `http://127.0.0.1:8765` in local development, open **Research Studio**, select a publisher feed, Sync, review the original link, add an editorial note, create a platform template, then open **Content Studio** to approve and plan it. Feed imports depend on internet access and publisher availability. **All actions remain local until separately authorized publishing adapters exist.**

## Follow-up implementation (not delivered in V9)

- More authorized feeds for AI/marketing/coding; cross-publisher corroboration and automated source freshness monitoring.
- LLM-assisted *source-grounded* script writing with human editorial review and quote/rights controls.
- Approved YouTube/Meta/Pinterest/LinkedIn publishing adapters, verified platform responses, retries without duplicate publishing, real publish receipts.
- Breaking-news notification and escalation, not unreviewed auto-publication.
- Actual media generation, animation, dubbing, deployment and full integration into the live GitHub repo.
