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

- **Google ADK 2.** Its `Workflow` runs the two agents in order and checks their output against a schema.
  The setup guide's `WorkflowAgent` import does not exist in the current ADK (2.17), so I used `Workflow`.
- **Gemini 3.x.** Gemini 2.5 Flash and Pro were retired on Google Cloud on 20 October 2026.

## Assumptions

- The brief asks for PostgreSQL and the setup guide uses Firestore. I followed the brief.
- The deliverables mention a "flagged student", "risk logic" and a "parent conversation log", which do not fit
  this product. I read them as a blocked product, the approval rules, and the audit log.
- The seller's category, SKU and price are trusted. The AI may not contradict them.
- One small team uses the app, so one shared password is enough for a prototype.

## Approval rules (the "risk" logic)

| Situation | What happens |
|---|---|
| Title, description, studio image or on-model image is missing | Approval is blocked and logged |
| Product is not approved | Publishing is blocked and logged |
| Text, price or an image changes after approval | It goes back to "Needs review" |
| The AI fails or refuses | Marked "Failed" with the reason, and nothing can be published |

I chose fixed rules instead of an AI score because a wrong listing costs customer trust, the rules are easy to
explain and test, and only a person can judge whether the AI image matches the real saree.

### Sample audit log

From a mock-mode run where I tried to break the rules on purpose:

| Action | Detail |
|---|---|
| UPLOADED | 1 photo(s) |
| AI_GENERATED | mode: mock |
| PUBLISH_BLOCKED | status was NEEDS_REVIEW |
| EDITED | title, description |
| APPROVAL_BLOCKED | missing: title |
| EDITED | title |
| APPROVED | |

## How I evaluated it

- **Automated tests** cover the approval rules, uploads, login, masked password, AI failures, retry and the ADK
  workflow with a stand-in model. One more test publishes to a real WooCommerce store: create, update without a
  duplicate, reuse a category, and create again after deletion. It runs only when a test store is configured.
- **By eye**, on four products with real Gemini, I compared each AI image with the original photo for colour,
  border and motifs, and each description with what the photo shows. The findings are in the prompt log.
- This is a small sample. I have not measured accuracy with a score.

## Known limits

- One shared app password. Real use would need separate users and roles.
- Regenerating an image and publishing again leaves the old image in the WordPress Media Library.
- Deployment settings are plain environment variables. Secret Manager would be better.
- AI images can still change a border or motif. A person must compare them with the original photos.

## What I would build next

1. An automatic check that compares the AI image with the original and warns about changed borders or motifs.
2. Separate users and roles, so the log shows who approved what.
3. Batch upload with a background queue, then price reading from tags and ZIP/CSV export.
4. A labelled set of saree photos to score descriptions and images after every prompt change.
5. Secret Manager for passwords, and clean-up of replaced images in WordPress.

## Prompt log

The full prompts are in `backend/app/agent.py` and `backend/app/images.py`.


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
- After that change KD-103 worked. The border and colours matched the photo, but the on-model image added
  striped bands on the pallu that the photo does not show. This is why a person must approve every item.
