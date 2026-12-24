import subprocess
import sys


def test_api_does_not_import_docker_or_provider_sdks() -> None:
    """ADR 0001: the web-facing process has no path to Docker or provider SDKs."""
    code = (
        "import sys, pkgutil, importlib, patchmark.api as api\n"
        "for m in pkgutil.walk_packages(api.__path__, 'patchmark.api.'):\n"
        "    importlib.import_module(m.name)\n"
        "banned = {'patchmark.sandbox.docker', 'anthropic', 'openai'} & set(sys.modules)\n"
        "sys.exit(f'API imports {banned}' if banned else 0)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
