# Deploy to Render

This deploys the live web app (`server.py`) to a public URL. The server runs the
synthetic stream by default (no dataset upload needed); Gemini and Arize run live
if you set their secrets.

## 1. Push the repo to GitHub

```bash
git init && git add . && git commit -m "Sentinel"
git branch -M main
git remote add origin https://github.com/<you>/sentinel-fraud-agent.git
git push -u origin main
```

## 2. Create the service on Render

1. Sign in at https://render.com (free tier is fine).
2. **New → Blueprint**, connect your GitHub repo. Render reads `render.yaml`
   and creates the web service automatically.
   - Or **New → Web Service** manually with:
     Build command `pip install -r requirements.txt`, Start command `python server.py`.
3. First deploy will start. It binds to Render's `PORT` automatically.

## 3. Set the secret environment variables

In the service's **Environment** tab, add:

| Key | Value |
|-----|-------|
| `ARIZE_MODE` | `live` |
| `ARIZE_API_KEY` | your Arize API key |
| `ARIZE_SPACE` | your Arize space id |
| `GEMINI_MODE` | `live` |
| `GCP_PROJECT` | your GCP project id |
| `GCP_LOCATION` | `global` |
| `GEMINI_MODEL` | `gemini-3-flash-preview` |
| `GOOGLE_CREDENTIALS_JSON` | the full contents of a service-account JSON key (see below) |

Then **Manual Deploy → Clear build cache & deploy**.

### Getting the Google service-account key

A server can't use your `gcloud login`, so create a key:

```bash
gcloud iam service-accounts create sentinel --project YOUR_PROJECT
gcloud projects add-iam-policy-binding YOUR_PROJECT \
  --member="serviceAccount:sentinel@YOUR_PROJECT.iam.gserviceaccount.com" \
  --role="roles/aiplatform.user"
gcloud iam service-accounts keys create key.json \
  --iam-account=sentinel@YOUR_PROJECT.iam.gserviceaccount.com
```

Open `key.json`, copy the entire JSON, and paste it as the value of
`GOOGLE_CREDENTIALS_JSON` in Render. The app writes it to a temp file and
authenticates Gemini with it automatically. **Do not commit `key.json`.**

## 4. Open the URL

Render gives you `https://sentinel-fraud-agent.onrender.com`. Open it and click
**Start live run**. The top bar shows the active modes (Data / Arize / Gemini).

## Notes

- **Free tier sleeps** after ~15 min idle; the first request then takes ~30s to
  wake. Open it a minute before recording.
- **Sim vs. live:** without secrets it still runs (synthetic stream, simulated
  Gemini/Arize), so the URL is never broken.
- **Running the trained model on the server** would require committing
  `model.joblib` (it's gitignored by default). For a public demo the synthetic
  stream is simpler and looks identical.
- The built-in Flask server is fine for a demo; for production use a WSGI server.
