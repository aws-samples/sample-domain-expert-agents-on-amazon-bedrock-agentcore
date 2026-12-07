"""The import contract (tools/check_imports.py): the kernel imports neither the evaluation, the adapters, the host nor
the packs; the adapters import neither the evaluation, the host nor the packs; the packs import only the kernel and the
adapters; the host does not import the evaluation; the client
imports none of the package and nothing imports the client; rich, the client's screen library, is imported by the client
alone; nothing imports a script of tools/."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from check_imports import main, violations  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / "src"


def test_the_tree_holds_the_contract(capsys):
    assert violations(SRC) == []
    assert main([str(SRC)]) == 0 and "0 violations" in capsys.readouterr().out


def plant(src: Path, relative: str, text: str) -> None:
    path = src / "workflow_kernel" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    for parent in path.relative_to(src).parents:
        if str(parent) != ".":
            (src / parent / "__init__.py").touch()
    path.write_text(text, encoding="utf-8")


def test_each_forbidden_import_is_found_in_every_form(tmp_path):
    plant(tmp_path, "kernel/a.py", "from ..evaluation import batch\n")
    plant(tmp_path, "kernel/b.py", "import workflow_kernel.adapters.files\n")
    plant(tmp_path, "kernel/c.py", "def f():\n    from ..adapters.files import FileStore\n    return FileStore\n")
    plant(tmp_path, "kernel/sub/d.py", "from ...evaluation.judge import Judge\n")
    plant(tmp_path, "kernel/__init__.py", "from ..adapters import files\n")
    plant(tmp_path, "adapters/e.py", "from workflow_kernel.evaluation import report\n")
    plant(tmp_path, "kernel/f.py", "import importlib\nm = importlib.import_module('workflow_kernel.adapters')\n")
    plant(tmp_path, "kernel/g.py", "from .. import adapters\n")
    found = violations(tmp_path)
    assert sorted({f.split(":", 1)[0] for f in found}) == [
        "workflow_kernel/adapters/e.py",
        "workflow_kernel/kernel/__init__.py",
        "workflow_kernel/kernel/a.py",
        "workflow_kernel/kernel/b.py",
        "workflow_kernel/kernel/c.py",
        "workflow_kernel/kernel/f.py",
        "workflow_kernel/kernel/g.py",
        "workflow_kernel/kernel/sub/d.py",
    ]
    assert main([str(tmp_path)]) == 1


def test_what_the_contract_allows_passes(tmp_path):
    plant(tmp_path, "kernel/a.py", "from .case import Case\nfrom . import yamlio\nimport json\n")
    plant(tmp_path, "adapters/b.py", "from ..kernel.ports import Model\n")
    plant(tmp_path, "evaluation/c.py", "from ..adapters.files import FileStore\nfrom ..kernel import yamlio\n")
    plant(tmp_path, "cli.py", "from .adapters.files import FileStore\nfrom .kernel.audit import audit\n")
    assert violations(tmp_path) == []


def test_the_host_imports_no_evaluation_and_nothing_below_it_imports_the_host(tmp_path):
    plant(tmp_path, "host/a.py", "from ..evaluation.runner import Runner\n")
    plant(tmp_path, "host/b.py", "def f():\n    import workflow_kernel.evaluation.batch\n")
    plant(tmp_path, "host/c.py", "import importlib\nm = importlib.import_module('workflow_kernel.evaluation')\n")
    plant(tmp_path, "kernel/d.py", "from ..host.acts import act\n")
    plant(tmp_path, "adapters/e.py", "from workflow_kernel.host import identity\n")
    assert sorted({f.split(":", 1)[0] for f in violations(tmp_path)}) == [
        "workflow_kernel/adapters/e.py",
        "workflow_kernel/host/a.py",
        "workflow_kernel/host/b.py",
        "workflow_kernel/host/c.py",
        "workflow_kernel/kernel/d.py",
    ]


def test_the_host_may_import_the_kernel_and_the_adapters_and_the_evaluation_the_host(tmp_path):
    plant(tmp_path, "host/a.py", "from ..kernel.engine import Engine\nfrom ..adapters.dynamodb import DynamoStore\n")
    plant(tmp_path, "evaluation/b.py", "from ..host.acts import act\n")
    assert violations(tmp_path) == []


def test_no_module_of_the_package_imports_a_script_of_tools(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "local_host.py").write_text("DEV = 1\n")
    src = tmp_path / "src"
    plant(src, "host/a.py", "from local_host import DEV\n")
    plant(src, "evaluation/b.py", "import tools.local_host\n")
    plant(src, "cli.py", "def f():\n    import local_host\n")
    plant(src, "adapters/c.py", "import json\nfrom ..kernel import yamlio\n")
    assert sorted({f.split(":", 1)[0] for f in violations(src)}) == [
        "workflow_kernel/cli.py",
        "workflow_kernel/evaluation/b.py",
        "workflow_kernel/host/a.py",
    ]


def test_the_repository_package_imports_no_script_of_tools():
    from check_imports import tool_modules

    src = Path(__file__).resolve().parents[1] / "src"
    assert {"local_host", "provision"} <= set(tool_modules(src))
    assert violations(src) == []


def test_the_client_imports_none_of_the_package_and_no_module_imports_the_client(tmp_path):
    plant(tmp_path, "client/a.py", "from ..kernel.engine import Engine\n")
    plant(tmp_path, "client/b.py", "import workflow_kernel.host.acts\n")
    plant(tmp_path, "client/c.py", "def f():\n    from ..adapters import files\n")
    plant(tmp_path, "client/d.py", "from workflow_kernel.evaluation import report\n")
    plant(tmp_path, "host/e.py", "from ..client.transport import LocalTransport\n")
    plant(tmp_path, "evaluation/f.py", "from .. import client\n")
    plant(tmp_path, "cli.py", "import workflow_kernel.client.signin\n")
    assert sorted({f.split(":", 1)[0] for f in violations(tmp_path)}) == [
        "workflow_kernel/cli.py",
        "workflow_kernel/client/a.py",
        "workflow_kernel/client/b.py",
        "workflow_kernel/client/c.py",
        "workflow_kernel/client/d.py",
        "workflow_kernel/evaluation/f.py",
        "workflow_kernel/host/e.py",
    ]


def test_the_client_may_import_itself_and_the_standard_library(tmp_path):
    plant(tmp_path, "client/a.py", "import json\nfrom .transport import Reply\nfrom . import signin\n")
    plant(tmp_path, "client/transport.py", "import ssl\n")
    plant(tmp_path, "client/signin.py", "import logging\n")
    assert violations(tmp_path) == []


def test_the_clients_screen_library_is_imported_by_the_client_alone(tmp_path):
    """rich is in the `client` extra alone, which the host image never installs: no module outside the client may
    import it, in any form."""
    plant(tmp_path, "client/view.py", "from rich.console import Console\nimport rich.text\n")
    plant(tmp_path, "host/a.py", "from rich.console import Console\n")
    plant(tmp_path, "kernel/b.py", "def f():\n    import rich\n")
    plant(tmp_path, "adapters/c.py", "import rich.markdown as md\n")
    plant(tmp_path, "cli.py", "from rich import print\n")
    plant(tmp_path, "evaluation/d.py", "import richer\n")  # another library whose name only starts so
    found = violations(tmp_path)
    assert sorted({f.split(":", 1)[0] for f in found}) == [
        "workflow_kernel/adapters/c.py",
        "workflow_kernel/cli.py",
        "workflow_kernel/host/a.py",
        "workflow_kernel/kernel/b.py",
    ]
    assert all("a library of the client alone" in f for f in found)


def test_the_packs_import_only_the_kernel_and_the_adapters_and_neither_of_those_imports_the_packs(tmp_path):
    plant(tmp_path, "packs/a.py", "from ..evaluation.batch import run_batch\n")
    plant(tmp_path, "packs/b.py", "def f():\n    import workflow_kernel.host.acts\n")
    plant(tmp_path, "packs/c.py", "import importlib\nm = importlib.import_module('workflow_kernel.host')\n")
    plant(tmp_path, "kernel/d.py", "from ..packs import targets\n")
    plant(tmp_path, "adapters/e.py", "from workflow_kernel.packs.pack import load\n")
    assert sorted({f.split(":", 1)[0] for f in violations(tmp_path)}) == [
        "workflow_kernel/adapters/e.py",
        "workflow_kernel/kernel/d.py",
        "workflow_kernel/packs/a.py",
        "workflow_kernel/packs/b.py",
        "workflow_kernel/packs/c.py",
    ]


def test_the_packs_may_import_the_kernel_and_the_adapters_and_the_host_and_the_evaluation_the_packs(tmp_path):
    plant(tmp_path, "packs/a.py", "from ..kernel import yamlio\nfrom ..adapters.packaged import PackagedMaterial\n")
    plant(tmp_path, "host/b.py", "from ..packs import targets\n")
    plant(tmp_path, "evaluation/c.py", "from ..packs import pack as packs\n")
    assert violations(tmp_path) == []


def test_langchains_agent_stack_is_imported_by_the_kernels_agent_package_and_the_bedrock_chat_adapter_alone(tmp_path):
    """The import contract: langchain, langchain_core, langgraph and langsmith only in workflow_kernel.kernel.agent and
    workflow_kernel.adapters.bedrock_chat, in every form, a lazy import included."""
    plant(tmp_path, "kernel/agent/a.py", "from langchain.agents import create_agent\nimport langgraph.types\n")
    plant(tmp_path, "kernel/agent/b.py", "from langchain_core.messages import AIMessage\nimport langsmith\n")
    plant(tmp_path, "adapters/bedrock_chat.py", "from langchain_core.tools import BaseTool\nimport langchain\n")
    plant(tmp_path, "kernel/turns.py", "def f():\n    import langchain_core.messages\n")
    plant(tmp_path, "host/a.py", "from langgraph.types import Command\n")
    plant(tmp_path, "adapters/bedrock.py", "import langsmith.run_helpers as rh\n")
    plant(tmp_path, "evaluation/c.py", "from langchain.agents import create_agent\n")
    plant(tmp_path, "packs/d.py", "import langchainx\n")  # another library whose name only starts so
    found = violations(tmp_path)
    assert sorted({f.split(":", 1)[0] for f in found}) == [
        "workflow_kernel/adapters/bedrock.py",
        "workflow_kernel/evaluation/c.py",
        "workflow_kernel/host/a.py",
        "workflow_kernel/kernel/turns.py",
    ]
    assert all(
        "which only workflow_kernel.kernel.agent, workflow_kernel.adapters.bedrock_chat import" in f for f in found
    )


def test_langchains_aws_integration_is_imported_by_the_bedrock_chat_adapter_alone(tmp_path):
    """The import contract: langchain_aws, the provider integration, is the Bedrock chat adapter's alone; not even the
    kernel's agent package may import it."""
    plant(tmp_path, "adapters/bedrock_chat.py", "from langchain_aws import ChatBedrockConverse\n")
    plant(
        tmp_path,
        "kernel/agent/a.py",
        "def f():\n    from langchain_aws.middleware import BedrockPromptCachingMiddleware\n",
    )
    plant(tmp_path, "adapters/other.py", "import langchain_aws\n")
    found = violations(tmp_path)
    assert sorted({f.split(":", 1)[0] for f in found}) == [
        "workflow_kernel/adapters/other.py",
        "workflow_kernel/kernel/agent/a.py",
    ]
    assert all("which only workflow_kernel.adapters.bedrock_chat import" in f for f in found)
