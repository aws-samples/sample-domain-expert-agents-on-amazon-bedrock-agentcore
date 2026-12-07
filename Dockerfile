# The service host's image (docs/architecture/host.md, 2 and 4): ARM64, the package with its `host` extra only,
# installed from uv.lock, run as a non-root user. Nothing of tools/ (the local launcher and the platform model among
# them) or tests is copied in. Of the demo's pack, the image's default, only the files the pack's loader requires,
# listed one by one: its index, the parts it pins (its method, and each fixture system's specification and code), and
# the set's manifest, schedule, briefs, documents, data and contracts. The host binds the pack's systems through them
# (docs/architecture/host.md, 6). No register, calibration set or batch run is copied, wherever it lands in the pack
# (tests/test_image.py).
#
# Build:          docker build --platform linux/arm64 -t workflow-kernel-host .
# Run locally:    docker run --rm -p 127.0.0.1:8080:8080 --env-file <file> workflow-kernel-host
#                 (the port is published to loopback only; another machine reaches it through an SSH tunnel)
#
# The base images come from Amazon ECR Public, its mirror of the Docker official python image, pinned by the image
# index's digest (read with `docker buildx imagetools inspect`); a bump changes the digest here, never only the tag.
# uv comes from PyPI, installed with pip: its version pinned, and its two linux/arm64 wheels' SHA-256 required, so pip
# installs no other bytes and never builds from source.

FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
RUN printf '%s ' 'uv==0.13.8' \
        '--hash=sha256:5337c30bb893b4f9ce0ceb921ba2da0d13f649da644f40ad3bef84083bef0203' \
        '--hash=sha256:0b3e8b1a4f5e405e31e2ff33de8af4744831e9f7338539671efbd8c3c94e791d' > /tmp/uv-requirement.txt \
    && pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
        --only-binary=:all: --require-hashes -r /tmp/uv-requirement.txt \
    && rm /tmp/uv-requirement.txt
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE NOTICE THIRD-PARTY-LICENSES ./
COPY src ./src
RUN uv sync --locked --no-editable --extra host

FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin host
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY demo/index.yaml /app/pack/index.yaml
COPY demo/methods/new_beans /app/pack/methods/new_beans
COPY demo/systems/roaster-fixture.md demo/systems/roaster.py demo/systems/cafe-fixture.md demo/systems/cafe.py \
     /app/pack/systems/
COPY demo/sets/new-beans/pack.yaml demo/sets/new-beans/schedule.yaml \
     demo/sets/new-beans/roaster-data.yaml demo/sets/new-beans/cafe-data.yaml /app/pack/sets/new-beans/
COPY demo/sets/new-beans/briefs /app/pack/sets/new-beans/briefs
COPY demo/sets/new-beans/documents /app/pack/sets/new-beans/documents
COPY demo/sets/roaster-contract.json demo/sets/cafe-contract.json /app/pack/sets/
COPY LICENSE NOTICE THIRD-PARTY-LICENSES /app/
# Inside the container the listener takes every interface, as the runtime contract requires; this image alone sets it.
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WORKFLOW_KERNEL_HOST=0.0.0.0 \
    WORKFLOW_KERNEL_METHODS=/app/pack/methods \
    WORKFLOW_KERNEL_PACK=/app/pack \
    WORKFLOW_KERNEL_SET=/app/pack/sets/new-beans
USER 10001
EXPOSE 8080
CMD ["workflow-kernel-host"]
