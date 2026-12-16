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

## Run with Docker
Create a `.env` file next to docker-compose.yml:

    MONGODB_URI=mongodb://host.docker.internal:27017/your_test_db

(or your Atlas test connection string). Then:

    docker compose up -d --build
    docker compose exec ollama ollama pull qwen3:8b
    docker compose exec ollama ollama pull bge-m3

Open http://localhost:8000. Stop with `docker compose down`. This setup runs the model on CPU.
