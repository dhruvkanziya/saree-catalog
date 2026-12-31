@echo off
cd /d "%~dp0"
if not exist cloud-env.yaml (
  echo Copy cloud-env.example.yaml to cloud-env.yaml and fill it in first.
  pause
  exit /b 1
)
set /p PROJECT=Project ID: 
call gcloud run deploy saree-catalog --source . --project "%PROJECT%" --region us-central1 --min-instances 0 --max-instances 1 --cpu-throttling --memory 1Gi --timeout 900 --allow-unauthenticated --env-vars-file cloud-env.yaml
pause
