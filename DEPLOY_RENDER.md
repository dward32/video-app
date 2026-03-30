# Deploy the gallery API to Render (free tier)

Your iOS app must call a **public HTTPS URL** (not your Mac). Render gives you `https://<service>.onrender.com`.

## 1. Put this folder on GitHub

Create a repo and push the `Video App` contents (or at least the `backend/` folder if you only deploy the API).

## 2. Add PostgreSQL (recommended)

Galleries and Backblaze settings saved in the admin UI are stored in a **database**. On Render’s free web service, **local disk is ephemeral**, so use **Render PostgreSQL** (or another managed Postgres) and wire **`DATABASE_URL`** into the web service.

1. In the Render dashboard: **New** → **PostgreSQL** → create an instance (free tier available).
2. After it is provisioned, copy the **Internal Database URL** (or use Render’s “link database” flow so `DATABASE_URL` is injected automatically).

Without `DATABASE_URL`, the API falls back to **SQLite** inside the container — fine for a quick smoke test, **not** durable across deploys.

## 3. Create a Render Blueprint

1. Sign in at [render.com](https://render.com).
2. **New** → **Blueprint** → connect the repo.
3. Select `render.yaml` at the repo root.
4. Deploy.

## 4. Set environment variables (Dashboard)

Open your **web service** → **Environment** and add:

| Name | Notes |
|------|--------|
| `DATABASE_URL` | From linked Postgres (or paste Internal URL). The backend normalizes `postgres://` and uses the `psycopg` driver. |
| `ADMIN_API_KEY` | Long random string (protects `/admin/v1/*` JSON API). |
| `ADMIN_PASSWORD` | Optional; password for the web admin UI at `/admin/`. |
| `JWT_SECRET` | At least 32 random characters (used for client app tokens). |

Backblaze (optional if you configure in admin UI after deploy):

| Name | Notes |
|------|--------|
| `B2_ENDPOINT_URL` | e.g. `https://s3.us-east-005.backblazeb2.com` |
| `B2_KEY_ID` | Backblaze Application Key ID |
| `B2_APPLICATION_KEY` | Backblaze Application Key secret |
| `B2_BUCKET` | Bucket name |

Optional:

| Name | Notes |
|------|--------|
| `GALLERY_CODES_JSON` | e.g. `{"CODE1":"prefix1/"}` if you want codes defined only via env. |
| `DEFAULT_GALLERY_PREFIX` | Default folder prefix when using “open” mode. |

`ADMIN_SESSION_HTTPS_ONLY=1` is already set in `render.yaml` (use HTTPS cookies on Render).

## 5. First-run migration

If you previously used `galleries.json` or `b2_config.json` on disk, start the service once **with those files present** (or import is skipped). On first startup with an **empty** database, the server **imports** `galleries.json` and `b2_config.json` from the app working directory if they exist. For a fresh cloud deploy, define galleries and B2 in the admin UI or via env.

## 6. Point the iOS app at Render

In Xcode → your app scheme → **Run** → **Arguments** → **Environment Variables**:

- `GALLERY_API_BASE` = `https://<your-service-name>.onrender.com`

No trailing slash.

For a **Release** build, set the default API URL in `AppConfig.swift` or use your own build configuration.

## 7. Smoke test

- `GET https://<your-service>.onrender.com/health` → `{"ok":true}`
- Open `https://<your-service>.onrender.com/admin/` in a browser (use `ADMIN_PASSWORD` or `ADMIN_API_KEY` to log in).

---

**Cold starts:** Free services may sleep after idle. The first request can take ~30–60 seconds to wake up.
