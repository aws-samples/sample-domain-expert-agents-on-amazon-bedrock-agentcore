#!/usr/bin/env bash
# Synthesize both stacks with cdk-nag's checks, reaching no AWS account: no credentials, no config, no metadata
# service. The context values are examples; a deployment gives its own (infra/app.py lists them).
# Run from infra/ after `uv sync --locked` and `npm ci --ignore-scripts`.
set -euo pipefail
cd "$(dirname "$0")"
out="${CDK_OUT:-cdk.out}"
env -u AWS_PROFILE -u AWS_DEFAULT_PROFILE -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN \
  -u AWS_REGION -u AWS_DEFAULT_REGION \
  AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_CONFIG_FILE=/dev/null AWS_EC2_METADATA_DISABLED=true \
  CDK_DISABLE_VERSION_CHECK=1 CDK_DISABLE_CLI_TELEMETRY=true \
  npx --no-install cdk synth --app ".venv/bin/python app.py" --quiet -o "$out" \
  -c inference_profile=example.provider.model-v1 -c foundation_model=provider.model-v1 \
  -c model_regions=eu-central-1,eu-west-1
python3 - "$out/validation-report.json" <<'PY'
import json, sys
from pathlib import Path
report = Path(sys.argv[1])
found = [v["ruleName"] for p in json.loads(report.read_text())["pluginReports"] for v in p.get("violations", [])] if report.exists() else []
print(f"cdk-nag: {len(found)} unacknowledged finding{'s' if len(found) != 1 else ''}", *found, sep="\n  ")
sys.exit(1 if found else 0)
PY
