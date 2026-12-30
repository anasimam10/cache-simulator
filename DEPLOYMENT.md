# Deployment Guide — CacheLab (FastAPI + Next.js)

This project is split cleanly into two deployable services:
- **Backend:** FastAPI + Uvicorn (`app.py`, `simulator/`, `workloads/`, `results/`, `traces/`)
- **Frontend:** Next.js 15 App Router (`frontend/`)

---

## 1. Push to GitHub
```bash
git init
git add .
git commit -m "CacheLab FastAPI + Next.js"
git branch -M main
git remote add origin <YOUR_GITHUB_REPO_URL>
git push -u origin main
```

## 2. Deploy FastAPI Backend (Render or Railway)

### Option A: Render (using included `render.yaml`)
1. Go to [render.com](https://render.com) → **New** → **Blueprint** (or **Web Service**).
2. Connect your GitHub repo.
3. Render automatically detects `render.yaml`:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`
   - **Health Check:** `/health`
4. Copy the live backend URL (e.g. `https://cachelab-fastapi.onrender.com`).
5. Verify interactive Swagger docs at `<BACKEND_URL>/docs`.

### Option B: Docker / Railway / Fly.io
- Included `Dockerfile` and `Procfile` work out of the box on Railway, Fly.io, and Google Cloud Run.

## 3. Deploy Next.js Frontend (Vercel)
1. Go to [vercel.com](https://vercel.com) → **Add New Project**.
2. Select your GitHub repo and set **Root Directory** to `frontend`.
3. Add Environment Variable:
   - `NEXT_PUBLIC_API_URL` = `https://cachelab-fastapi.onrender.com` (your FastAPI URL, no trailing slash)
4. Click **Deploy**.

Vercel automatically builds Next.js and proxies every `/api/*` request to your live FastAPI backend via `frontend/next.config.ts`.

---

## Running Both Locally
```bash
# Terminal 1 — FastAPI backend (:8080, Swagger at /docs)
python app.py

# Terminal 2 — Next.js frontend (:3000)
cd frontend
npm install
npm run dev
```
