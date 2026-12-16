# Ask Bulbul

## Run (use a COPY of your database first)
1. Install Ollama, then: `ollama pull qwen3:8b` and `ollama pull bge-m3`
2. `pip install -r requirements.txt`
3. Set the connection string, including the database name:
   - Linux/Mac:  `export MONGODB_URI="mongodb://localhost:27017/yourdb"`
   - PowerShell: `$env:MONGODB_URI="mongodb://localhost:27017/yourdb"`
4. `uvicorn main:app --port 8000`, then open http://localhost:8000

## Data used
- `properties`: active, not deleted, status Available or Fresh. Phone numbers and admin notes are never read.
- `journals`: published articles (re-read hourly).
- `content/plans.json`: REPLACE the sample with your real plans.
- Visits: guests go to a new `chatleads` collection. Logged-in users also get a `Booking`.
  Check that the date format `YYYY-MM-DD HH:MM` suits your admin panel.

## Logged-in bookings from Next.js
Set `BULBUL_API_KEY` here and on your Next.js server. Your server route calls `POST /chat`
with headers `X-Bulbul-Key` and `X-User-Id` (taken from the verified login session, never from the browser).

## Before going live
- Database user: read `properties`, `journals`; read/write `bookings`, `chatleads`, `users` only.
- Add rate limiting, HTTPS, Redis sessions, team alerts for new leads, and a privacy notice.
- Test 50+ real questions, including Hinglish.

## Run with Docker Compose (local)
Create a `.env` file next to docker-compose.yml from `.env.example`, then fill in real values
(never commit `.env` — it is gitignored and dockerignored). Example test setup:

    MONGODB_URI=mongodb://host.docker.internal:27017/your_test_db

(or your Atlas test connection string). Then:

    docker compose up -d --build

Ollama builds as a separate service and pre-pulls `qwen3:8b` and `bge-m3` on first start.
This is intentionally slow the first time (several minutes depending on your connection); later
starts are fast because models persist in the `ollama` volume. Ollama is NOT published to the host
and is reachable from the app container only at `http://ollama:11434`.

Open http://localhost:8000 (serves the widget only when `DEV_MODE=true`, otherwise 404).
Check Ollama is healthy:

    docker compose logs ollama        # should show both models pulled
    curl http://localhost:8000/health/deep -H "X-Bulbul-Key: <your-key>"
    # -> {"ollama": "ok", "mongo": "ok"}

Stop with `docker compose down`. This setup runs the model on CPU.

## Deploy on Render
1. Push this repo to GitHub.
2. In Render: **Blueprints** -> **Connect repo** -> select this repo -> **Apply**.
   The blueprint (`render.yaml`) creates:
   - a private service `ollama` (`type: pserv`, 20 GB disk at `/root/.ollama`), and
   - the web service `ask-bulbul` (health check `GET /health`).
3. In the Render dashboard, set these as environment variables (do **not** store them in the repo):
   - `MONGODB_URI` — point to a **TEST** MongoDB copy (never production). Set `sync: false`.
   - `BULBUL_API_KEY` — strong random secret, identical to what your website sends. Set `sync: false`.
   - `DEV_MODE=false` (production).

Ollama is reachable from the web service as `http://ollama:11434` (Render private service hostname).
The first deploy is slow while the two models download onto the Ollama disk.

### Add only the Ollama private service manually (if ask-bulbul already exists)
If you already have an `ask-bulbul` web service and only want to add Ollama:
1. Render Dashboard -> your `ask-bulbul` service -> **Environment** -> add:
   - `OLLAMA_URL=http://ollama:11434`
   - `LLM_PROVIDER=ollama`
   - `DEV_MODE=false`
   - `MONGODB_URI` and `BULBUL_API_KEY` (same values as the web service already uses)
2. **New service** -> **Private service** -> deploy from this GitHub repo.
   - Runtime: Docker
   - Dockerfile path: `./ollama/Dockerfile`
   - Build context: `./ollama`
   - Name: `ollama`
   - Disk: 20 GB mounted at `/root/.ollama`
   - Env: `OLLAMA_KEEP_ALIVE=24h`, `CHAT_MODEL=qwen3:8b`, `EMBED_MODEL=bge-m3`
   - Do **not** expose a public port.
3. The web service can now reach Ollama at `http://ollama:11434` on Render's private network.

## Health checks
- `GET /health` — basic `{"status": "ok"}` (used by Render health checks).
- `GET /health/deep` — requires `X-Bulbul-Key`; returns `{"ollama": "ok", "mongo": "ok"}` or
  the failing part with a short safe reason.
- `GET /` — serves the bundled widget only when `DEV_MODE=true`; otherwise 404.

