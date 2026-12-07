# Known limitations

What the sample does not do yet. What a real deployment adds is the README's
[Before production](../README.md#before-production), and [Hardening](guides/deploy.md#hardening-for-a-real-deployment)
has the detail.

- **No real system is bound: a demo deployment ships a fictional in-process system** for each system of the demo's
  method, its pack's fixtures, bound as the evaluation binds a pack's, and serves the demo's method alone. A real
  deployment binds real targets later, for example through AgentCore Gateway ([Bind a system](guides/bind-a-system.md)).
- **The base image's scan has open findings** (the Amazon ECR scan on push, 2026-12-02), all in operating-system
  packages of the Debian 13 base, `python:3.12-slim` (from Amazon ECR Public) at its pinned digest:
  - HIGH: util-linux CVE-2026-76642, CVE-2026-78408, CVE-2026-78409 and CVE-2026-78410;
  - MEDIUM: util-linux CVE-2026-3184, shadow CVE-2026-135901 and dpkg CVE-2026-91094;
  - LOW: libzstd CVE-2026-124851;
  - not yet rated: openssl CVE-2026-120666.

  As of 2026-12-02, no newer base image is published, and Debian has no fixed util-linux, dpkg or openssl yet;
  Debian's security archive has fixes for shadow and libzstd (`+deb13u1`). The base is re-pinned when fixes appear.
  The host runs Python and invokes no util-linux tool.
- **Password sign-in**: the client uses Cognito's password flow, so the password travels to Cognito, inside TLS.
- **One region**, and an act capped at 12 minutes. A case's lock outlives a host that dies mid-act by up to its
  15-minute lease.
- **A disconnect stops a streamed act at its next text delta or step**, within the model call's timeout and the act's
  cap.
- **The deploy-check workflow** runs only the checks that need no member's sign-in; **the evaluation workflow** runs
  only by hand, once its role and model ids are set
  ([From GitHub Actions](evaluation/running-a-batch.md#5-from-github-actions)).
- **Tracing is off**, and switching it on needs redaction first.
