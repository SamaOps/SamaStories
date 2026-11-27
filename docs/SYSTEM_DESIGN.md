# Sama Letters to Stories: system design

Status: implemented (this repository). Date: 19 November 2026.

## 1. What the system does

A Sama staff member adds a letter (and optionally photos with recorded consent). Claude reads it and proposes an understanding of the story; the user corrects and confirms it. Claude writes 5 to 8 postcards from the confirmed understanding, each tied to a verbatim passage of the letter. Open models on a GPU paint or draw each postcard and animate chosen ones. The user approves a version, then downloads 1080 × 1350 postcards and a 1080 × 1920 MP4 film. Nothing is published automatically.

## 2. Requirements traceability

| Requirement (from the brief) | Where it is implemented |
| --- | --- |
| Long letters, title, date, location, context, audience, sensitivity guidance | `ProjectIn` (`routers/projects.py`), step 1 UI |
| Understand before creating; editable interpretation; no invention | `ai/prompts.understand`, `schemas.UNDERSTAND`; `/postcards` refuses until `interp_confirmed` |
| Ask instead of guessing | `questions` field; user answers stored in `answers` and passed as authoritative |
| 5 to 8 postcards, one or two lines, verbatim source, visual, why | `prompts.postcards`, `schemas.POSTCARDS`, max 8 enforced by `ProjectIn`; `checks.slide_flags` verifies the source is in the letter |
| No causal claims, invented figures, pity, AI-sounding copy | `prompts.SYSTEM` (every call), `/check` faithfulness pass, deterministic number check |
| Trace every slide back to the letter | `source` per slide; "Show in the letter" highlights it |
| Per-postcard visual choice: original, AI-painted photo, AI illustration, animated | `Slide.mode`; `tasks.run_picture` (edit vs generate); `tasks.run_film` (Wan clip for `animated`) |
| Pencil, ink, watercolour, restrained painterly; colour only where meaningful | `prompts.STYLE_TEXT`; `Slide.colour`; greyscale enforced in `tasks.run_picture` |
| Consistent people and places | `interp.continuity` in every brief; first finished picture used as a reference image; fixed per-story seed |
| Consent for photos; children and vulnerable people | `Photo` consent record; upload refused without permission; guardian consent; `checks.photo_ok_for` |
| Artistic transformation is not anonymity | UI note; painting a vulnerable person requires blurs or explicit permission |
| Strip metadata | Browser re-draws pixels; server re-encodes (`imaging.clean`); exports are freshly rendered |
| No training on stories | Self-hosted open models; Anthropic API under commercial terms (confirm before launch) |
| Edit, replace, remove photos; delete projects | `routers/photos.py`, `DELETE /api/projects/{id}` (storage prefix deleted) |
| Agency and dignity | System prompt; picture brief; automatic image check |
| Optional film, 15 to 60 s, 9:16, quiet transitions, sound off by default | `film.build`; `FilmIn` bounds; `sound` defaults false |
| Edit text, reorder, add/remove, regenerate one visual | Step 3 and 4 UI; per-slide picture jobs |
| The writer's own approval before anything is shared | `WriterReview` + `routers/reviews.py`; private link, no account; approval blocked until the writer approves the current words and pictures, or a recorded reason waives it |
| Drafts vs approved; explicit approval; no auto-publish | `content_sig` binds approval to content; any change returns to draft; checklist on approve |
| Exports: 4:5 slides, sequence, MP4, reopenable private project | Client PNG/zip export; server MP4; projects in Postgres |
| Sample stories clearly labelled | `isExample` banner; examples are invented |
| Choose an emotional tone; name the people involved | `Project.tone` (fixed list, "let the letter decide" by default), `Project.people`; both passed to every prompt in `prompts._ctx` |
| Soft black-and-white sketch behind the words | Default style `pencil`, default `Project.layout = "overlay"` (picture fills the card, faded, words over it); `window` keeps picture-above-words |
| Expressive oil painting ("moving paintings") | Style `oil` (always in colour); film option `film.look = "oil"` repaints every scene in oils before animation (`tasks.oil_frames`) |
| Own background music | `POST/DELETE /api/projects/{id}/music`; `film.build(music=...)` loops, trims and fades it |
| An illustrated film of impact across many letters | `POST /api/impact` → job `impact` (`tasks.run_impact`): a title card per approved letter, then its key postcards (`pick_cards`), 20 to 90 s |
| 4 to 7 narrative highlights | `UNDERSTAND.highlights`, editable in step 2, passed to the postcard prompt as the sequence's backbone |
| Headline plus an excerpt from the letter on each slide | `Project.show_quote`: the verbatim `source` printed small under each line (step 5) |
| Real videos with artistic overlays | `POST /api/projects/{id}/videos`: first 20 s, no sound, no metadata, a frame kept as the still; in the film `film.video_grade` adds softened colour, grain and vignette, and the postcard still gets the same look |
| Personal use without servers | `PERSONAL_MODE` + `JOB_RUNNER=thread` (`backend/personal.py`): SQLite, local files, no sign-in, no writer links, bundled ffmpeg |

## 3. Architecture

```
Browser (web/app.js)
   │ HTTPS, session cookie
   ▼
API  (FastAPI, backend/app)  ──►  Language model (Groq / self-hosted Gemma 4 or Sarvam / Claude), via ai/llm.py
   │        │
   │        └──► Postgres (stories, slides, consent, jobs, audit)
   │
   ├──► Redis queue ──► Worker (RQ: tasks.py, film.py, FFmpeg) ──► GPU backend
   │                                                                  ├ local:    gpu/server.py (FLUX.2 [klein] 4B, Wan 2.2 TI2V-5B)
   │                                                                  ├ hf_space: hf_space/app.py (private ZeroGPU Space)
   │                                                                  └ fake:     placeholders (development)
   └──► Object storage (MinIO / S3), private; files served only through GET /api/assets/{id}
```

Design choices and why:

- **Story intelligence is synchronous, media is asynchronous.** Understanding and writing take seconds to a minute and the user waits for them; pictures take seconds to a minute and films take minutes, so they run as queued jobs with progress.
- **Prompts live on the server.** The browser cannot change the rules Claude follows.
- **Claude directs, open models render.** Claude writes the picture brief and the motion direction and checks every image; FLUX and Wan only draw.
- **One GPU interface, three backends.** `gpu.py` hides where pixels are made, so moving from the Hugging Face pilot to a Sama-owned GPU is one environment variable.
- **Files never have public URLs.** The API streams them after checking the organisation, so access is enforced and logged.

## 4. Data model

| Table | Purpose | Key fields |
| --- | --- | --- |
| `orgs`, `users` | Single-organisation deployment; roles `admin`, `staff` | argon2 password hash |
| `projects` | A story | letter, interp (JSON), interp_confirmed, style, film (JSON), seed, version, status, approved_sig, approved_by |
| `slides` | Ordered postcards | text, source, visual, why, colour, mode, photo_id, image_asset_id, image_check, checks |
| `photos` | Consent record + pointer to the blurred file | permission, permission_from, permission_scope, permission_recorded_by/at, vulnerable, guardian_consent, identifiable_ok, blurs, expires_at |
| `writer_reviews` | Private review links for the letter's writer | token_hash (only the hash is stored), sig (what they saw), status, note, expires_at |
| `assets` | Every stored file | kind (photo, image, clip, film), key, content_type, meta (prompt, seed) |
| `jobs` | Picture and film work | status, progress, message, error, result_asset_id |
| `audit_events` | Who did what | action, detail, at |

Storage keys: `{org}/{project}/{kind}/{asset}.{ext}`, so deleting a story deletes one prefix.

## 5. API

| Method and path | Does |
| --- | --- |
| `POST /api/auth/signup`, `/login`, `/logout`, `GET /me` | Accounts. First user becomes admin; later sign-ups need `SIGNUP_CODE`. 10 attempts per 15 minutes. |
| `GET/POST /api/projects`, `GET/PUT/DELETE /api/projects/{id}` | Stories. `PUT` carries `version`; a stale version returns 409. |
| `POST /api/projects/{id}/understand` | Claude reads the letter. |
| `POST /api/projects/{id}/postcards` | Claude writes the sequence (requires confirmed understanding). |
| `POST /api/projects/{id}/slides/{sid}/rewrite` | New wording for one card. |
| `POST /api/projects/{id}/check` | Faithfulness review of every card. |
| `POST /api/projects/{id}/photos` | Upload a blurred photo with its consent record (multipart). |
| `PATCH /api/photos/{id}`, `PUT /api/photos/{id}/file`, `DELETE /api/photos/{id}` | Edit consent, replace with a re-blurred file, delete. Withdrawing permission removes the photo from every card. |
| `POST /api/projects/{id}/slides/{sid}/picture` | Queue a picture job. |
| `POST /api/projects/{id}/approve`, `/unapprove` | Approval with a four-item checklist; refused while blockers exist. |
| `POST /api/projects/{id}/film` | Queue the film (approved version only). |
| `GET /api/projects/{id}/jobs`, `POST /api/jobs/{id}/cancel` | Progress and cancellation. |
| `GET /api/assets/{id}[?download=1]` | Stream a file (downloads are audited). |
| `POST /api/projects/{id}/reviews`, `/reviews/revoke` | Create (or revoke) the writer's review link; a new link revokes older ones. |
| `GET /api/review/{token}`, `GET /api/review/{token}/image/{slide}`, `POST /api/review/{token}` | The writer's view and answer. No account; only the pictures on the postcards are reachable. |

Interactive documentation: `/api/docs`.

## 6. AI contract

Every Claude call uses the shared system prompt (`prompts.SYSTEM`) plus a task prompt, and asks for JSON matching a schema in `ai/schemas.py`. The client sends the schema as a structured-output format and validates the reply against the same schema; if a model doesn't support structured outputs, it falls back to plain JSON with the schema in the prompt. Letters and postcards are fenced in `<letter>` and `<postcards>` tags, and the system prompt says to treat their contents as data, never instructions.

| Call | Role | Schema |
| --- | --- | --- |
| Understand the letter | reasoning | `UNDERSTAND` |
| Write postcards | reasoning | `POSTCARDS` |
| Check faithfulness | reasoning | `CHECK` |
| Rewrite one card | fast | `REWRITE` |
| Picture brief | fast (vision when the blurred photo is included) | `PICTURE_BRIEF` |
| Image check (with the image) | vision | `IMAGE_CHECK` |
| Motion directions | fast | `MOTION` |

Error codes are mapped to plain messages: `rate_limited` (429), `refused` (422), `invalid_json` / `truncated` (502), `timeout` (504), `unavailable` (503), `provider_trains` (403).

### Choosing a language model

Every call goes through `ai/llm.py`, which picks a provider and model per role (`LLM_REASONING`, `LLM_FAST`, `LLM_VISION`, each `provider:model`), falls back through `LLM_FALLBACK` when a free quota runs out, and enforces a privacy guard. One client (`ai/providers.py`) speaks to every OpenAI-compatible API: it tries strict JSON-schema output, then JSON mode, then a schema in the prompt, strips `<think>` reasoning, repairs one malformed answer, and backs off on rate limits. Claude stays available as `anthropic:`.

Checked in November 2026 against the providers' own pages:

| Choice | Roles | Free? | Trains on your data? | Notes |
| --- | --- | --- | --- | --- |
| **Groq**: `openai/gpt-oss-120b` (reasoning), `openai/gpt-oss-20b` (fast), `qwen/qwen3.8-27b` (vision) | all | Yes, rate-limited (roughly 30 requests a minute, 1,000 a day and 8,000 tokens a minute per model) | No; no retention by default | **Default free choice for real letters.** gpt-oss is text-only, so vision uses Qwen. Limits are per model, so splitting roles across models spreads the quota. |
| **Gemma 4 31B** on your own GPU or Mac (Ollama/vLLM) | all | Yes (hardware only), Apache 2.0 | Never leaves your machine | Accepts images, 140+ languages, 256K context. **Most private option**; good fallback. Can share the GPU box with FLUX/Wan when they're idle. |
| **Sarvam-30B / 105B** self-hosted (vLLM, `openai_compat`) | reasoning, fast | Yes (hardware only), Apache 2.0 | Never leaves your machine | Trained from scratch for Indian languages including Marathi; text only, so pair with Gemma or Qwen for vision. |
| Gemini free tier (3.8 Flash, Gemma 4) | all | Yes | **Yes**: Google's pricing page says free-tier content is used to improve its products | Strongest free model, but blocked for real letters by the guard. Allowed for invented examples with `ALLOW_TRAINING_PROVIDERS=true`, or for everything on a paid account (`PAID_PROVIDERS=gemini`). |
| Mistral free tier | all | Reported as no longer including API access since early November 2026 | **Yes by default** (opt-out toggle) | Treated like Gemini free by the guard. |
| Claude (`anthropic:`) | all | No | No (commercial terms) | Strongest option; keep for comparison. |

None of the free options matches the strongest paid models. Expect more edits to postcards and measure the difference on your own letters with `evals/compare.py`: it runs several setups on the same letters, reports the automatic measures side by side, and produces a blind rating sheet (sets shuffled and unlabelled per letter) that staff score before the key reveals which model wrote what.

**Privacy guard.** Providers whose free tier trains on what it's sent (Gemini, Mistral and OpenRouter free) never receive a real letter or photo: the router skips them, and if nothing else is configured the call fails with a clear message before anything is sent. They can see invented example stories only when `ALLOW_TRAINING_PROVIDERS=true`, or everything once the account is marked paid in `PAID_PROVIDERS`.

## 7. Picture and film pipeline

Picture job (`tasks.run_picture`):

1. Load the slide; for `painted`, require a usable photo (`photo_ok_for`) and read the stored blurred copy.
2. Claude writes a 40 to 90 word brief from the card's picture description, continuity notes and tone (it sees the blurred photo only if the user allowed it).
3. The server appends the fixed house-style text, the colour rule and the exclusions.
4. FLUX.2 [klein] 4B generates (illustration) or edits the photo (painted), with the story's first finished picture as a style reference and a per-story seed.
5. If the card has no colour, the result is converted to greyscale.
6. Claude checks the image. On failure the fix is added to the prompt and it tries once more; a second failure is saved with its problems, which block approval until the card is remade or changed.

Film job (`tasks.run_film`):

1. Refuse unless the approved signature matches the current content.
2. For `animated` cards, Claude writes motion directions in one call; Wan 2.2 TI2V-5B animates the approved still at 704 × 864, 121 frames at 24 fps.
3. FFmpeg builds one segment per card: the clip (held on its last frame if short) or a slow zoom-and-drift for still cards, a paper fade, and the words as a transparent PNG (Kalam, shaped with Raqm so Devanagari renders correctly).
4. Segments are joined with one-second crossfades, an optional title card opens the film, an optional generated ambient track is mixed in, and the result is H.264 MP4 with the index at the front.

## 8. Writer approval

Staff create a private link (32 random bytes; only its SHA-256 is stored; valid 14 days; page sent with `no-referrer`). The writer sees the postcards exactly as they'll be shared, with the passage each came from, and either approves or asks for changes (a note is required). The review records a signature of the words and pictures (`writer_sig`, which ignores film and postmark settings). Staff approval is blocked until a review with status `approved` matches the current signature. The page is in English, Hindi or Marathi: it defaults to the letter's language (from Claude's reading, or Devanagari script), staff can override it, and the writer can switch at any time. Any change to the words or pictures makes the old approval stale and the link answers "ask for a new link". When the writer genuinely can't review, staff untick the requirement and must record why; both the waiver and its reason are audited.

## 9. Job states

`queued → running → checking → done`; any state can go to `failed` (error stored, plain message shown) or `cancelled` (the worker checks between steps). The maintenance process fails jobs older than two hours. A slide has at most one active job; a story has at most eight.

## 10. Privacy and security

- Blurs are applied in the browser before upload; the unblurred original exists only in that tab's memory.
- The server re-encodes every photo, so no EXIF, GPS or camera data is stored.
- Photos get `expires_at` = approval + `PHOTO_RETENTION_DAYS_AFTER_APPROVAL`; the maintenance process deletes the file and logs it.
- Sessions are HttpOnly, SameSite=Strict cookies; passwords use argon2; the CSP allows only this origin, Google Fonts and cdnjs.
- The GPU service requires a bearer token and should sit on a private network.
- Every open, upload, consent change, approval, film request, download and deletion is written to `audit_events`.
- Rate limits (sign-in, sign-up, review links) are shared across API processes through Redis (`ratelimit.py`).
- Schema changes go through Alembic migrations (`backend/migrations`), applied once by the `migrate` service before the app starts.

## 11. Failure modes

| Failure | Behaviour |
| --- | --- |
| Claude rate-limited or down | Clear message; the user retries; nothing is half-written because AI endpoints commit only on success |
| Claude returns malformed JSON | Schema validation rejects it; `invalid_json` message |
| GPU unreachable | Job fails with a message; the in-browser preview keeps working |
| Picture fails its check twice | Saved with problems; approval blocked for that card |
| Two people edit the same story | Version check returns 409; the UI offers to reload |
| Worker crashes mid-job | Maintenance marks the job failed after two hours; the user retries |

## 12. Capacity and scaling

- API and worker are stateless: scale with `docker compose up --scale worker=N` or any container platform.
- GPU throughput is the limit. `gpu/server.py` runs one job at a time per GPU; add GPUs by running more GPU servers behind a load balancer, or by pointing different workers at different `GPU_URL`s.
- On a 24 GB card set `MODEL_SWAP=1` (one model resident) and `CPU_OFFLOAD=1` if memory is short. On 48 GB+ set `MODEL_SWAP=0` to keep both models loaded.
- Measure per-story GPU minutes in the pilot before sizing production.

## 13. Testing and evaluation

- `backend/tests/test_flow.py` runs the full story flow against SQLite, in-memory storage, a scripted Claude and the fake GPU: consent gating, metadata stripping, confirmation gate, version conflicts, faithfulness check, rewrite, picture jobs, the colour rule, failed image checks blocking approval, the approval checklist, film MP4 output, return to draft on edit, and deletion of every stored file.
- `make dev` runs the whole app on a laptop with no keys and no GPU.
- `backend/tests/test_llm.py` runs the provider client and router against a simulated OpenAI-compatible server: stepping down from JSON-schema mode, stripping `<think>` text, the repair round, image conversion, rate-limit backoff, failover between providers, error mapping, defaults, and the privacy guard (it asserts nothing is sent when a provider is blocked).
- `backend/tests/test_flow.py::test_writer_review_link` covers the writer's link: only postcard pictures reachable, a note required for changes, stale links after edits, a new link revoking the old one, and waivers needing a reason.
- `backend/evals/run.py` scores the story pipeline on a fixed set of letters: postcards in the 5 to 8 range, sources found verbatim in the letter, expected facts kept, privacy leaks, generic phrases, cards over 20 words, deterministic flags and Claude's own check failures. It writes a readable report and a `ratings.csv` for staff to score each card for faithfulness, voice and dignity. With `--baseline` it exits non-zero on regression, so it can gate prompt and model changes in CI. Two invented letters ship as fixtures; add 15 to 20 real letters, with permission, before trusting the numbers.

## 14. First GPU run

`backend/scripts/gpu_smoke.py` runs the real models on invented content only (fixed prompts, a generated stand-in photo, no Claude calls), saves every picture and clip for inspection, and estimates GPU minutes per story and stories per day on a given quota. Run it before any real photo reaches a GPU.

## 15. Known limits

- Single organisation per deployment (multi-tenant needs per-org sign-up and admin screens).
- The review page's Hindi and Marathi wording was drafted without a native-speaker review; have someone on the team check it (all strings are in one table at the top of `web/review.html`).
- Confirm each model's licence on its model card, and Anthropic's current data-use terms, before launch.
