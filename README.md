# AI Saree Catalog Generator

Upload raw saree photos, let AI create studio and on-model images and a description,
approve or reject the result, and publish approved products to WooCommerce.

**Status:** all core requirements are built. Bonus features (batch upload, price OCR, ZIP/CSV export) are not.

## Run it on Windows

1. Install [Python 3.11 to 3.13](https://www.python.org/downloads/) and [Node.js LTS](https://nodejs.org/).
2. Double-click `start-backend.bat` and wait for "Uvicorn running".
3. Double-click `start-frontend.bat`. The browser opens http://localhost:5173.

The app starts in **mock mode**: fake AI, no Google account, no cost.

### Use Supabase
In Supabase press **Connect**, copy the **Session pooler** string, and put it in `backend/.env`:

    DATABASE_URL=postgresql://postgres.xxxx:YOUR-PASSWORD@....pooler.supabase.com:5432/postgres

If the password contains symbols such as `@` or `#`, URL-encode them or choose a password without symbols.
Restart the backend. Tables are created automatically.

### Use real AI
Run `gcloud auth application-default login`, then in `backend/.env` set `AI_MODE=gemini`
and `GOOGLE_CLOUD_PROJECT` to the Project ID. Restart the backend. This costs money per image.

### Connect a store
1. In WordPress open **Users > Profile > Application Passwords** and create one (the user must be an
   Administrator or Shop manager, and the store must use https).
2. In this app open **Store settings**, fill in the three fields and press **Save and test connection**.

### Deploy to Cloud Run
Run `deploy.bat`. It reads `backend/.env`, creates a private image bucket, writes `cloud-env.yaml`
(kept out of Git) and deploys with minimum 0 and maximum 1 instances and CPU throttling on.
The app password is in `cloud-env.yaml`.

The Cloud Run service account needs **Vertex AI User** and **Cloud Run Builder** on the project, and
**Storage Object Admin** on the bucket. The script tries to grant them and lists any it could not.

### Run the tests
    cd backend
    venv\Scripts\python -m pytest

## Architecture

```mermaid
flowchart LR
  UI[React screen] --> API[FastAPI]
  API --> ADK[ADK workflow]
  ADK --> A[photo_analyst] --> C[copywriter]
  API --> IMG[Gemini image model]
  API --> DB[(PostgreSQL on Supabase)]
  API --> FILES[Image files]
  API --> GATE{Human approval}
  GATE -- approved --> WOO[WooCommerce store]
  GATE -- not approved --> BLOCK[Blocked and logged]
```

| File | Job |
|---|---|
| `backend/app/main.py` | API addresses and the approval rules |
| `backend/app/agent.py` | ADK workflow and text prompts |
| `backend/app/images.py` | Image prompts, Gemini call, mock images |
| `backend/app/db.py` | Database tables |
| `backend/app/storage.py` | Checks and saves photos |
| `backend/app/woo.py` | WordPress and WooCommerce calls |
| `backend/app/security.py` | Login, and encryption of the store password |
| `backend/app/config.py` | Settings from `.env` |
| `frontend/src/` | The screens |

## Main decisions

- **Two AI steps.** The analyst sees the photos and lists facts. The copywriter sees only those facts.
  This reduces invented claims such as "pure silk".
- **Approval gate on the server.** An item needs a title, a description and both AI images before approval.
  Editing or regenerating anything sends it back to review.
- **Audit log.** Every upload, AI run, edit, approval, rejection, publish
  and blocked attempt is stored.
- **No duplicates.** A category is matched by name before one is created. A product is matched by its saved id,
  then by SKU. Uploaded image ids are remembered, so a retry does not upload them again.
- **Store password.** It is encrypted in the database, and the screen only ever gets its last 4 characters.
- **CPU throttling.** Cloud Run slows the CPU once a reply is sent, so AI work finishes inside the request.
- **Mock mode.** The full app can be tested without spending money.

## Known limits

- One shared app password. Real use would need separate users and roles.
- Regenerating an image and publishing again leaves the old image in the WordPress Media Library.
- Deployment settings are plain environment variables. Secret Manager would be better.
- AI images can still change a border or motif. A person must compare them with the original photos.

## Prompt log

First real run: product KD-101, one photo of a reddish orange saree, category "Cotton".

| Prompt | Problem in the first output | What I changed |
|---|---|---|
| photo_analyst | Called the fabric a "silk-blend look" and described what the model was wearing | Do not name a fibre, only sheen and texture. Describe the saree, never the person |
| copywriter | Turned that into "Silk-Blend Saree" in the title, though the seller said Cotton. Wrote "The model is wearing..." | It now receives the seller's category and may name a fabric only from there |
| studio image | Added elephant and temple designs that are not visible in the photo | Copy only what is visible, and keep hidden parts plain |
| on-model image | Added motifs near the hem, and the face looked like the woman in the photo | Same rule, plus a clearly different woman |

Second run: product KD-102, a different photo (lime green saree), so this is not a like-for-like comparison.

- Better: the fabric line gave only sheen and texture, "cotton" came from the seller's category, the
  text no longer mentioned a model, and the studio image had no invented animals or buildings.
- Still wrong: the blouse line told customers that the "unstitched blouse piece is not visible".
  I added a rule to list what is there, never what is missing.
- Once, Gemini answered without an image. The app now tries once more, shows the reason, and
  "Try again" continues from the failed step instead of paying for finished steps again.
- KD-103, a photo of fabric only, was blocked once by Gemini's safety filter. The likely cause is my
  wording "remove hands ... and watermarks", so I now describe the clean scene I want instead. The cause
  is not confirmed, and the filter can still block harmless photos.
