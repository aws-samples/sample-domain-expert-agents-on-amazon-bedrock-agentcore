"""The infrastructure app (docs/architecture/host.md, 4): `cdk synth` runs cdk-nag's AWS Solutions checks over both stacks,
and any finding that is neither resolved nor suppressed with its reason is an error.

Context, each required by the runtime stack (give it with -c name=value):
  inference_profile  the pinned inference profile id the agent calls
  foundation_model   the model id behind it
  model_regions      the regions the profile routes to, comma-separated
The stacks name no account or region: both come from the deploying credentials.
"""

from __future__ import annotations

import aws_cdk as cdk
from cdk_nag import AwsSolutionsChecks
from stacks import DataStack, RuntimeStack

app = cdk.App()


def required(name: str) -> str:
    value = app.node.try_get_context(name)
    if not value:
        raise SystemExit(f"the runtime stack needs -c {name}=…")
    return str(value)


data = DataStack(app, "WorkflowKernelData")
RuntimeStack(
    app,
    "WorkflowKernelRuntime",
    data=data,
    inference_profile=required("inference_profile"),
    foundation_model=required("foundation_model"),
    model_regions=[r.strip() for r in required("model_regions").split(",") if r.strip()],
)
cdk.Tags.of(app).add("project", "workflow-kernel")
cdk.Validations.of(app).add_plugins(AwsSolutionsChecks(app, verbose=True))
app.synth()
