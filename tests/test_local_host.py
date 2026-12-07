"""The local host (tools/local_host.py): a thin launcher. It reads the same environment as the deployed host, builds the
same app with app_for, puts the platform model in front, and listens on 127.0.0.1 only. Nothing else."""

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import local_host  # noqa: E402
import preflight  # noqa: E402
from session_pins import PinnedSessions, RuntimeErrors  # noqa: E402

ENVIRONMENT = {
    "WORKFLOW_KERNEL_REGION": "eu-central-1",
    "WORKFLOW_KERNEL_POOL_ID": "eu-central-1_EXAMPLE",
    "WORKFLOW_KERNEL_CLIENT_ID": "client",
    "WORKFLOW_KERNEL_CASE_TABLE": "cases",
    "WORKFLOW_KERNEL_DIRECTORY_TABLE": "directory",
    "WORKFLOW_KERNEL_BUCKET": "lines",
    "WORKFLOW_KERNEL_KEY": "key",
    "WORKFLOW_KERNEL_MODEL": "provider.model-v1",
    "WORKFLOW_KERNEL_METHODS": "methods",
    "WORKFLOW_KERNEL_PACK": "pack",
    "WORKFLOW_KERNEL_SET": "pack/sets/dev",
}


@pytest.fixture
def launched(monkeypatch):
    """The launcher's run, with the app it builds, the preflight it runs and the listener it asks for recorded instead
    of made: no AWS call, no socket. The preflight answers ok unless a test says otherwise."""
    from bedrock_agentcore.runtime import BedrockAgentCoreApp

    built, served, checked = [], [], []
    answer = [preflight.OK]

    def run(model, region, profile=None, session=None):
        checked.append((model, region, profile, session))
        return preflight.Outcome(answer[0], model, region, "" if answer[0] == preflight.OK else "SomeCode")

    def app_for(settings):
        built.append(settings)
        return BedrockAgentCoreApp(debug=False)

    for name in list(ENVIRONMENT) + ["WORKFLOW_KERNEL_HOST", "WORKFLOW_KERNEL_PORT"]:
        monkeypatch.delenv(name, raising=False)
    for name, value in ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(local_host, "app_for", app_for)
    monkeypatch.setattr(local_host.preflight, "run", run)
    monkeypatch.preflight = (checked, answer)
    monkeypatch.setattr(local_host, "serve", lambda app, address, port: served.append((app, address, port)))
    return built, served, monkeypatch


def test_it_builds_the_deployed_app_from_the_environment_alone_and_serves_it_on_loopback(launched):
    built, served, _ = launched
    assert local_host.main() == 0
    ((settings,),) = [built]
    assert (settings.region, settings.pool_id, settings.case_table, settings.model) == (
        "eu-central-1",
        "eu-central-1_EXAMPLE",
        "cases",
        "provider.model-v1",
    )
    assert settings.host == "127.0.0.1"
    ((app, address, port),) = served
    assert (address, port) == ("127.0.0.1", 8080)
    assert [m.cls for m in app.user_middleware] == [PinnedSessions, RuntimeErrors]  # the platform model in front


def test_it_listens_on_loopback_only(launched):
    _, served, monkeypatch = launched
    for address in ("0.0.0.0", "::", "192.168.0.2", "localhost"):
        monkeypatch.setenv("WORKFLOW_KERNEL_HOST", address)
        with pytest.raises(SystemExit, match="127.0.0.1 only"):
            local_host.main()
    assert served == []
    monkeypatch.setenv("WORKFLOW_KERNEL_HOST", "127.0.0.1")
    assert local_host.main() == 0


def test_a_missing_setting_stops_it_as_it_stops_the_deployed_host(launched):
    _, served, monkeypatch = launched
    monkeypatch.delenv("WORKFLOW_KERNEL_CASE_TABLE")
    with pytest.raises(SystemExit, match="WORKFLOW_KERNEL_CASE_TABLE"):
        local_host.main()
    assert served == []


def test_the_launcher_sets_the_environment_and_the_bind_and_calls_the_same_app_builder_nothing_else():
    tree = ast.parse((ROOT / "tools" / "local_host.py").read_text(encoding="utf-8"))
    calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert {"Settings.from_environment", "preflight.run", "app_for", "platform", "serve"} <= calls
    assert not calls & {"Host", "build", "make_app", "handler", "FileStore", "argparse.ArgumentParser"}
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert not imported & {"FileStore", "Host", "build", "make_app", "Scripted", "say", "MappingDirectory"}


def test_the_local_host_serves_only_after_an_ok_preflight(launched):
    """Every local run is a live-model run: the preflight on the settings' model and region, with the operator's
    standard credential chain, comes first, and anything but ok stops the run before it serves."""
    built, served, monkeypatch = launched
    checked, answer = monkeypatch.preflight
    for status in (preflight.NOT_ENABLED, preflight.DENIED, preflight.UNKNOWN, preflight.THROTTLED):
        answer[0] = status
        with pytest.raises(
            SystemExit, match=f"preflight: {status}: provider.model-v1 in eu-central-1 .*does not serve"
        ):
            local_host.main()
    assert served == [] and built == []  # nothing built, nothing served
    answer[0] = preflight.OK
    assert local_host.main() == 0 and len(served) == 1
    assert checked == [("provider.model-v1", "eu-central-1", None, None)] * 5  # the standard chain: no profile given


def test_it_refuses_an_environment_that_breaks_or_traces_langchain_as_the_deployed_host_does(launched):
    from workflow_kernel.host import app as host_app

    built, served, monkeypatch = launched
    checked, _ = monkeypatch.preflight
    for name, value in (("LANGCHAIN_TRACING", "1"), ("LANGSMITH_TRACING", "true")):
        monkeypatch.setenv(name, value)
        settings = host_app.Settings.from_environment(dict(ENVIRONMENT))
        (deployed,) = host_app.refusals(settings, {name: value})
        with pytest.raises(SystemExit, match=f"^the host does not start: {deployed}$"):
            local_host.main()
        monkeypatch.delenv(name)
    assert served == [] and built == [] and checked == []  # refused before the preflight's live call
