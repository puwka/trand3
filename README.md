# Trend Watching Web Service

Monitors short videos (TikTok, Reels, Shorts, VK Clips) for viral content using AI analysis.

## Project Structure

```
trand/
├── backend/           # FastAPI + Worker
│   ├── app/
│   │   ├── api/       # REST routes
│   │   ├── models/    # Pydantic schemas
│   │   ├── services/  # Fetcher, Analyzer, Downloader
│   │   ├── config.py
│   │   ├── database.py
│   │   └── worker.py
│   ├── main.py
│   └── requirements.txt
├── frontend/          # React + Vite + Tailwind + ShadcnUI
│   └── src/
├── supabase/          # SQL schema + setup docs
└── README.md
```

## Setup

### 1. Supabase

1. Create a project at [supabase.com](https://supabase.com)
2. Run `supabase/setup.sql` in the SQL Editor
3. Create a **public** Storage bucket named `viral-videos`
4. Copy Project URL and `service_role` key to `backend/.env`

See `supabase/README.md` for details.

### 2. Backend

```bash
cd backend
python -m venv venv
venv\Scripts\activate   # Windows
pip install -r requirements.txt
```

Create `backend/.env`:

```
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_SERVICE_KEY=eyJ...
OPENAI_API_KEY=sk-...
NEUROAPI_BASE_URL=https://api.neuroapi.com/v1
```

Run:

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173

## Usage

1. **Settings**: Add sources (channel URLs) and topics (keywords for AI).
2. **Dashboard**: View viral videos found by the worker.
3. The worker runs every 30 minutes and processes active sources.
