.PHONY: personal personal-install gpu-mac dev test eval compare smoke up gpu logs
personal-install:   ## one-time set-up for personal use (a virtual environment in .venv)
	python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-personal.txt
	@test -f .env || cp .env.personal.example .env
	@echo "Now put your free GROQ_API_KEY in .env, then run: make personal"
personal: ## run on this computer for one person: no sign-in, no S3/Postgres/Redis; stories in ./my-stories
	.venv/bin/python backend/personal.py
gpu-mac:  ## run the picture models on this Mac (Apple Silicon). Needs: .venv-gpu, see docs/FREE_GPU.md
	cd gpu && DEVICE=mps ../.venv-gpu/bin/uvicorn server:app --host 127.0.0.1 --port 8080 --workers 1
dev:      ## run on a laptop: SQLite, local files, fake GPU, scripted Claude unless ANTHROPIC_API_KEY is set
	cd backend && python dev_server.py
test:
	cd backend && python -m pytest -q tests
eval:     ## score the story pipeline on evals/letters; fails on regression against the baseline
	cd backend && python -m evals.run --baseline evals/reports/baseline.json
compare:  ## run several model setups on the same letters; writes a blind rating sheet for staff
	cd backend && python -m evals.compare --configs evals/configs.example.json --only $(or $(SETUPS),groq,gemma-local)
smoke:    ## time the real image and video models on invented content; prints a capacity estimate
	cd backend && python -m scripts.gpu_smoke
up:
	docker compose up -d --build
gpu:
	docker compose --profile gpu up -d --build
logs:
	docker compose logs -f api worker
