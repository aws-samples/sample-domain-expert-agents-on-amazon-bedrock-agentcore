"""Run the host on this machine: the same app as deployed, from the same environment, bound to 127.0.0.1, with the
platform model in front. Nothing else.

It reads its whole configuration from the environment, exactly as the runtime gives it to the image
(Settings.from_environment: the pool, the client, the tables, the bucket, the key, the model, the methods), and builds
the host with app_for, the one way a host is built. So a local run:
- uses the operator's own AWS credentials (the standard chain), not the runtime's role;
- reads and writes the deployed stores: the case and directory tables, the bucket, the key;
- does not start on what stops the deployed host at start (host_app.refusals: an environment that breaks or traces
  LangChain, a model id the agent can't use), checked before anything else is called;
- calls the pinned model, so it first runs the Bedrock preflight (tools/preflight.py) on the settings' model and
  region with the operator's credentials, and serves only if its outcome is ok: a step of every run, never skipped;
- verifies real tokens of the real pool, and maps them through the real directory;
- is serialised with every other writer of a case, deployed or local, by the case's lock.

In front of the app it puts what AgentCore Runtime does before a request reaches the container (tools/session_pins.py):
each session pinned to its first verified user, and every non-2xx answer turned into the platform's 424.

It listens on 127.0.0.1 only, and refuses to start if WORKFLOW_KERNEL_HOST names anything else. Another machine reaches
it through an SSH tunnel. It is not part of the package, so the image never holds it.

Run: python tools/local_host.py, with the host's environment set (src/workflow_kernel/host/app.py lists it).
"""

from __future__ import annotations

import logging
import os
import sys

import preflight
from session_pins import platform

from workflow_kernel.host.app import HOST_VARIABLE, LOOPBACK, Settings, app_for, refusals, serve
from workflow_kernel.host.identity import Verifier, issuer_of


def main(argv: list[str] | None = None) -> int:
    if os.environ.get(HOST_VARIABLE) not in (None, "", LOOPBACK):
        raise SystemExit(f"the local host listens on {LOOPBACK} only, not {os.environ[HOST_VARIABLE]!r}")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_environment({**os.environ, HOST_VARIABLE: LOOPBACK})
    problems = refusals(settings, os.environ)  # the deployed host's start check, on the same environment
    if problems:
        raise SystemExit("the host does not start: " + "; ".join(problems))
    outcome = preflight.run(settings.model, settings.region)  # every local run is a live-model run
    if outcome.status != preflight.OK:
        raise SystemExit(f"{outcome.line()}; the local host does not serve")
    logging.getLogger("workflow_kernel.local_host").info("%s", outcome.line())
    verifier = Verifier(issuer_of(settings.region, settings.pool_id), settings.client_id)
    app = platform(app_for(settings), lambda authorization: verifier.verify(authorization)["sub"])
    serve(app, LOOPBACK, settings.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
