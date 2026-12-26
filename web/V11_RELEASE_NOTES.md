# ALTRON V11 — Video delivery adapters (local development)

## Implemented in this build

- **YouTube Data API**: owner-approved *PRIVATE* MP4 upload using the official resumable upload client, optional Google OAuth bearer token, provider video ID check and authenticated `videos.list` read-back. Read-back must confirm private status, matching title and accepted upload state. A private upload does **not** count as a publicly published video.
- **Instagram Reels API**: professional-account container creation via official Graph endpoints, explicit user-initiated processing status check, **separate final owner confirmation** for `media_publish`, and media ID + `media_product_type=REELS` read-back before marking `PUBLISHED_VERIFIED`.
- **Media restrictions**: server-side YouTube files must be `.mp4` inside an admin-configured local directory, never accessed by arbitrary path. Basic MP4 signature checking, media content SHA-256 immutability, no symlinks, no fixed video-duration cap. Real codec/duration validation can be performed separately with existing `media_tools.inspect_local_video`/ffprobe; header validation alone is not proof of a playable file.
- **Instagram media URL restrictions**: HTTPS, exact configured media hostname, direct `.mp4`, no URL tokens/queries, no arbitrary server-side URL fetching. Source video must already be publicly reachable by Instagram.
- **Owner controls**: approved copy, individual media selection, three explicit confirmations, staged actions, cancellation while unsent, immutable attempt states, no automatic retries after ambiguous external POST, server-side API secrets, review history.
- **Dashboard**: new **Video Publishing** section; capability/status indicators, authorized releases, provider receipt IDs, manual status checking and audit events. Existing YouTube connector, Facebook publishing, research, job features remain untouched.

## NOT implemented / NOT verified

- No real YouTube/Instagram login or live post/upload was performed. All V11 provider tests used simulated responses. Tokens/permissions are not bundled.
- The YouTube adapter uploads **private** only. It does not make a public YouTube post, schedule its release or change audience settings. Owner must complete outstanding channel settings and publish externally.
- Instagram requires a Meta Instagram Professional account, correct app permissions and video hosted on the configured public media host; V11 does not host media itself.
- No in-app video upload form; copy licensed MP4s to `ALTRON_MEDIA_DIR` manually. No video rendering, advanced editing, animation, dubbing, automatic captions, OAuth account-link wizard, live provider verification, hosted 24/7 deployment or full upstream integration.
- Testing here is unit/API/static JS syntax only; browser visual tests and full original repository regression are not verified.

## Local setup (do not publish publicly without production hardening)

```bash
python -m pip install -r requirements.txt
# Only if using the YouTube adapter:
python -m pip install -r requirements-youtube.txt

# Existing V10 private dashboard settings (use actual private storage and high entropy setup token):
export ALTRON_DATA_DIR=/private/altron-data
export ALTRON_SETUP_TOKEN='<generate-a-long-unique-secret>'
export ALTRON_SECURE_COOKIES=1
export ALTRON_ORIGIN=https://your-https-host.example

# V11 YouTube private-upload configuration:
export ALTRON_MEDIA_DIR=/private/authorized-video-assets
export ALTRON_YOUTUBE_ACCESS_TOKEN='<OAuth-2.0-owner-granted-youtube.upload-token>'

# V11 Instagram Graph (Facebook Login) configuration:
export ALTRON_IG_USER_ID='<connected-instagram-professional-user-id>'
export ALTRON_IG_ACCESS_TOKEN='<authorized-page-access-token>'
export ALTRON_IG_MEDIA_HOST=media.yourdomain.com
export ALTRON_IG_GRAPH_VERSION=v27.0

python -m uvicorn altron_web.app:app --host 127.0.0.1 --port 8000
```

The YouTube OAuth access token is short lived. V11 does not create/refresh tokens; use an authorized account connection and refresh integration before attempting live uploads. The existing upstream YouTube connector was deliberately not overwritten. For Instagram, check current Meta permissions and Graph API version before deployment. Do not store tokens in `.env` inside the ZIP, browser, source control, application database, or application logs.

## API endpoints

Owner session + CSRF on every mutation:

| Endpoint | Meaning |
|---|---|
| `GET /api/video-publishing` | releases, safe capability flags and private/public counts |
| `POST /api/video-publishing/{draft_id}/authorize` | authorize an approved draft and a real MP4 asset with explicit consent; **nothing sent yet** |
| `POST /api/video-publishing/{draft_id}/cancel` | cancel unsent authorization |
| `POST /api/video-publishing/{draft_id}/execute` | YouTube private upload **OR** Instagram container creation, one-shot |
| `POST /api/video-publishing/{draft_id}/check` | Instagram container status read-only check; does not publish |
| `POST /api/video-publishing/{draft_id}/publish` | second explicit Instagram publishing action; no automatic retries |
| `GET /api/video-publishing/{draft_id}/history` | activity events |

## State flow

YouTube: `AUTHORIZED → UPLOADING → UPLOADED_PRIVATE_VERIFIED` (private only) or `OUTCOME_UNKNOWN`.

Instagram: `AUTHORIZED → CREATING_CONTAINER → CONTAINER_CREATED → PROCESSING/READY_TO_PUBLISH → PUBLISHING → PUBLISHED_VERIFIED`; on provider failure use `PROVIDER_ERROR` or `OUTCOME_UNKNOWN`.

After `OUTCOME_UNKNOWN`, the app **must not automatically retry** an external POST, as the first attempt might already have succeeded.

## Verification

Run `python -m unittest discover -s tests -v`; 127 local tests passed during package creation (107 previous + 20 new). `node --check altron_web/static/ui.js` and `python -m compileall` passed. The original ALTRON Github repository is **not updated**, because the GitHub integration previously failed to create a branch (403). Apply changes on a reviewed feature branch when permissions are restored.

## References

- YouTube official `videos.insert`: https://developers.google.com/youtube/data/reference/rest/v3/videos/insert
- YouTube official resumable upload: https://developers.google.com/youtube/data/guides/uploading_a_video
- Meta official Instagram API collection: https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api
