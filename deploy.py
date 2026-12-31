"""Deploys the app to Cloud Run. Run it with deploy.bat.

It reads backend/.env, so there is nothing to fill in by hand:
  1. creates a private Cloud Storage bucket and copies the local images into it
  2. lets the Cloud Run service account call Gemini and read the bucket
  3. writes cloud-env.yaml (never goes to GitHub) and deploys
"""
import json
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / "backend" / ".env"
CLOUD_FILE = ROOT / "cloud-env.yaml"
DATA = ROOT / "backend" / "data"
SERVICE, REGION = "saree-catalog", "us-central1"
GCLOUD = shutil.which("gcloud")


def gcloud(*args, quiet=False) -> tuple[bool, str]:
    result = subprocess.run([GCLOUD, *args], text=True, capture_output=quiet)
    return result.returncode == 0, (result.stdout or "") + (result.stderr or "")


def stop(message: str):
    sys.exit(f"\nSTOPPED: {message}")


def old_cloud_value(name: str) -> str:
    """Keep the same app password when deploying again."""
    if CLOUD_FILE.exists():
        found = re.search(rf'^{name}: (".*")\s*$', CLOUD_FILE.read_text(encoding="utf-8"), re.M)
        if found:
            return json.loads(found.group(1))
    return ""


def main():
    if not GCLOUD:
        stop("gcloud was not found. Close this window, open a new one and try again.")
    env = dotenv_values(ENV_FILE)
    project = env.get("GOOGLE_CLOUD_PROJECT") or ""
    if not project or project == "your-project-id":
        stop("GOOGLE_CLOUD_PROJECT is missing in backend/.env")
    if not (env.get("DATABASE_URL") or "").startswith("postgres"):
        stop("DATABASE_URL in backend/.env is not a Supabase address.")

    print("1/4  Image bucket")
    bucket = env.get("GCS_BUCKET") or f"{project}-saree-images"
    exists, _ = gcloud("storage", "buckets", "describe", f"gs://{bucket}", quiet=True)
    if not exists:
        ok, text = gcloud("storage", "buckets", "create", f"gs://{bucket}", f"--project={project}",
                          f"--location={REGION}", "--uniform-bucket-level-access",
                          "--public-access-prevention", quiet=True)
        if not ok:
            stop("Could not create the bucket.\n" + text)
    if not env.get("GCS_BUCKET"):
        if any((DATA / "images").glob("*.jpg")):
            ok, text = gcloud("storage", "cp", str(DATA / "images" / "*.jpg"), f"gs://{bucket}/images/", quiet=True)
            if not ok:
                stop("Could not copy the images.\n" + text)
        # From now on the laptop uses the same bucket, so both apps show the same images.
        lines = [l for l in ENV_FILE.read_text(encoding="utf-8").splitlines() if not l.startswith("GCS_BUCKET=")]
        ENV_FILE.write_text("\n".join([*lines, f"GCS_BUCKET={bucket}"]) + "\n", encoding="utf-8")

    print("2/4  Permissions for the Cloud Run service account")
    ok, number = gcloud("projects", "describe", project, "--format=value(projectNumber)", quiet=True)
    if not ok:
        stop("Could not read the project.\n" + number)
    account = f"serviceAccount:{number.split()[0]}-compute@developer.gserviceaccount.com"
    warnings = []
    ok, _ = gcloud("storage", "buckets", "add-iam-policy-binding", f"gs://{bucket}",
                   f"--member={account}", "--role=roles/storage.objectAdmin", quiet=True)
    if not ok:
        warnings.append(f"roles/storage.objectAdmin on the bucket {bucket}")
    for role in ("roles/aiplatform.user", "roles/run.builder"):
        ok, _ = gcloud("projects", "add-iam-policy-binding", project, f"--member={account}",
                       f"--role={role}", "--condition=None", quiet=True)
        if not ok:
            warnings.append(role)
    if warnings:
        print("     Could not grant these. That is fine if they are already set, else ask the project owner:")
        for item in warnings:
            print(f"     - {item} for {account}")

    print("3/4  Settings file")
    # The same key as the laptop, because it unlocks the store password saved in the database.
    key_file = DATA / "secret.key"
    key = env.get("SECRET_KEY") or (key_file.read_text() if key_file.exists() else secrets.token_urlsafe(48))
    settings = {
        "AI_MODE": env.get("AI_MODE") or "gemini",
        "GOOGLE_GENAI_USE_ENTERPRISE": "true",
        "GOOGLE_CLOUD_PROJECT": project,
        "GOOGLE_CLOUD_LOCATION": env.get("GOOGLE_CLOUD_LOCATION") or "global",
        "TEXT_MODEL": env.get("TEXT_MODEL") or "gemini-3.8-flash",
        "IMAGE_MODEL": env.get("IMAGE_MODEL") or "gemini-3.1-flash-image",
        "DATABASE_URL": env["DATABASE_URL"],
        "GCS_BUCKET": bucket,
        "APP_PASSWORD": old_cloud_value("APP_PASSWORD") or secrets.token_urlsafe(12),
        "SECRET_KEY": key,
    }
    CLOUD_FILE.write_text("".join(f"{k}: {json.dumps(v)}\n" for k, v in settings.items()), encoding="utf-8")

    print("4/4  Deploying. This takes 5 to 10 minutes, please wait.\n")
    ok, _ = gcloud(
        "run", "deploy", SERVICE, "--source", str(ROOT), f"--project={project}", f"--region={REGION}",
        "--min-instances=0", "--max-instances=1", "--cpu-throttling", "--memory=1Gi", "--timeout=900",
        "--allow-unauthenticated", f"--env-vars-file={CLOUD_FILE}", "--quiet",
    )
    if not ok:
        stop("The deployment failed. Send the text above to Claude.")
    print("\nDONE. Open the Service URL above. The app password is in cloud-env.yaml (APP_PASSWORD).")


if __name__ == "__main__":
    main()
