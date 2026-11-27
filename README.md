# Sama Letters to Stories

Turns a letter into a sequence of illustrated postcards and a short illustrated film, with a language model (free options: Groq, self-hosted Gemma 4 or Sarvam; or Claude) reading and writing the story and open models (FLUX.2 [klein] 4B, Wan 2.2 TI2V-5B) making the pictures and motion.

See `docs/SYSTEM_DESIGN.md` for the full design.

## Personal use on your own computer (start here)

No accounts, no S3 bucket, no Postgres, no Redis: one process, a SQLite file and a folder of pictures in `./my-stories`.

```bash
make personal-install      # once: makes .venv and copies .env.personal.example to .env
# put your free GROQ_API_KEY (console.groq.com) in .env
make personal              # http://127.0.0.1:8000, only reachable from this computer
```

- Pictures and films are placeholders until a GPU is connected. Free options (this Mac, Kaggle, Colab) are in `docs/FREE_GPU.md`.
- New stories default to **pencil sketches** with the **words written over a faded sketch**. Change the style (pencil, ink, watercolour, painterly, **oil painting**) and layout in step 4.
- In step 1, pick an **emotional tone** and list the **people in the letter**.
- In step 5, choose **"Moving oil paintings"** for the film, and **add your own music**.
- In "Your stories", **Impact film** joins several approved letters into one film.
- Writer review links are switched off: you are the writer. Back up `./my-stories` to keep your stories.

## Run it on a laptop for development (no keys, no GPU)

```bash
cd backend
pip install -r requirements.txt pytest
curl -L -o /tmp/Kalam-Regular.ttf https://raw.githubusercontent.com/google/fonts/main/ofl/kalam/Kalam-Regular.ttf
FONT_PATH=/tmp/Kalam-Regular.ttf python dev_server.py      # http://127.0.0.1:8000
```

With no language model configured, a scripted stand-in answers and the fake GPU makes placeholder pictures and clips, so every screen and the real film assembly can be tried.

## Choose a language model (free options)

| Set | Uses | Your data |
| --- | --- | --- |
| `GROQ_API_KEY` (free at console.groq.com) | gpt-oss-120b, gpt-oss-20b, Qwen3.8-27B for images | Not trained on, not retained by default |
| `OLLAMA_MODEL=gemma4` with `docker compose --profile llm up -d` | Gemma 4 on your own machine | Never leaves it |
| `OPENAI_COMPAT_BASE_URL` + `OPENAI_COMPAT_MODEL` | Any server you run, e.g. vLLM with Sarvam-30B for Marathi | Never leaves it |
| `ANTHROPIC_API_KEY` | Claude (paid) | Not trained on |

Mix them per role with `LLM_REASONING`, `LLM_FAST`, `LLM_VISION` and add `LLM_FALLBACK=ollama:gemma4` for when Groq's free quota runs out. Free tiers that train on your data (Gemini, Mistral) are blocked for real letters. Compare configurations on your own letters with `python -m evals.run`. Details in `docs/SYSTEM_DESIGN.md`, "Choosing a language model".

## Run it as a shared server with Docker (several staff, sign-in, writer review links)

```bash
cp .env.example .env          # fill in SECRET_KEY, SIGNUP_CODE and GROQ_API_KEY (or another model, see below)
docker compose up -d --build  # app on http://localhost:8000
```

The first account created becomes the administrator. Others sign up with `SIGNUP_CODE`.

## Choose where pictures and video are made

| `GPU_BACKEND` | Use for | Set up |
| --- | --- | --- |
| `fake` | Development | Nothing |
| `hf_space` | Pilot | Create a **private** Gradio Space with **ZeroGPU** hardware, push `hf_space/`, set `HF_SPACE` and `HF_TOKEN` |
| `local` | Production | On an NVIDIA GPU host (24 GB+): `docker compose --profile gpu up -d`, set `GPU_URL` and the same `GPU_TOKEN` on both sides |

Children's photos in production should only go to a GPU Sama controls (`local`).

## Tests and evaluation

```bash
cd backend && FONT_PATH=/tmp/Kalam-Regular.ttf python -m pytest -q tests
python -m evals.run --save-baseline           # first run with a real ANTHROPIC_API_KEY
python -m evals.run --baseline evals/reports/baseline.json   # after any prompt or model change; exits 1 on regression
```

Add real letters (with the writer's permission) to `backend/evals/letters/` in the same shape as the two invented examples.

### Choosing between models

```bash
make compare SETUPS=groq,gemma-local      # setups are defined in backend/evals/configs.example.json
```

This runs every setup on the same letters and writes, in `backend/evals/reports/compare-<time>/`:

- `ratings.csv`: a **blind** sheet for staff. Each letter's postcard sets are labelled Set 1, Set 2… in a random order, so nobody knows which model wrote which. Staff score every card for faithfulness, voice and dignity (1 to 5) and pick the set they'd post.
- `comparison.md`: the automatic measures and every postcard, with model names. Open it only after rating.
- `key.json`: which set is which model. Keep it away from raters.

Then reveal and tally: `cd backend && python -m evals.compare --score evals/reports/compare-<time>/ratings.csv`.

## Writer approval

Before a story can be approved, the person who wrote the letter (or the partner, for a child) approves it through a private link: step 5 → "Create a review link". If they can't be reached, untick the requirement and record why.

## First run on a real GPU

```bash
cd backend
GPU_BACKEND=hf_space HF_SPACE=your-org/sama-letters-gpu HF_TOKEN=... python -m scripts.gpu_smoke
```

It uses invented content only, saves every picture and clip to `backend/scripts/smoke_out/` for you to look at, and prints seconds per picture, seconds per clip, GPU minutes per story and stories per day on your quota.

## Languages

The writer's review page is available in English, Hindi and Marathi. Ask a native speaker on the team to check the Hindi and Marathi wording (the table at the top of `web/review.html`) before launch.

## Database changes

Edit `backend/app/models.py`, then `cd backend && alembic revision --autogenerate -m "what changed"` and review the generated file. Docker runs `alembic upgrade head` once before the app starts.

## Layout

```
backend/app/         FastAPI app: routers, Claude layer (ai/), jobs (tasks.py), film assembly (film.py), checks, storage
backend/tests/       end-to-end tests with a scripted Claude and the fake GPU
backend/evals/       evaluation harness and letter fixtures
backend/migrations/  Alembic database migrations
gpu/                 GPU service (FLUX.2 [klein] 4B, Wan 2.2 TI2V-5B)
hf_space/            the same three operations as a ZeroGPU Space
web/                 the browser app and the writer's review page (no build step)
docs/                system design
```

## Before launch

- Read the licence on each model card (FLUX.2 [klein] **4B** and Wan 2.2 are Apache 2.0; the 9B klein and FLUX.2 dev are not).
- Confirm the current data-use terms of whichever language-model provider you use (they change).
- Set `COOKIE_SECURE=true` and serve over HTTPS.
- Agree the photo retention period and set `PHOTO_RETENTION_DAYS_AFTER_APPROVAL`.
