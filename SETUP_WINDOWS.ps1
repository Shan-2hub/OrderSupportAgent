$ErrorActionPreference = "Stop"
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python -m pytest -q
python -m assessment_agent.cli validate-prompts
python -m assessment_agent.cli scenarios
Write-Host "Setup complete. Build the Docker sandbox before running the assessor:"
Write-Host "docker build -t agent-capstone-sandbox:latest -f Dockerfile.sandbox ."
