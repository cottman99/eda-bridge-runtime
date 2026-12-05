import json
import os
import subprocess
import sys


def _cp936_environment() -> dict[str, str]:
    return {**os.environ, "PYTHONIOENCODING": "cp936"}


def test_mcp_cli_uses_utf8_when_windows_pipe_defaults_to_cp936(tmp_path):
    request_id = "中文请求"
    request = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "编码测试", "version": "1"},
        },
    }

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "eda_bridge_runtime.cli",
            "mcp",
            "serve",
            "--registry",
            str(tmp_path / "connections.json"),
        ],
        input=(json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"),
        capture_output=True,
        env=_cp936_environment(),
        check=False,
    )

    assert completed.returncode == 0, completed.stderr.decode("utf-8", errors="replace")
    response = json.loads(completed.stdout.decode("utf-8"))
    assert response["id"] == request_id
    assert response["result"]["capabilities"]["resources"] == {"listChanged": True}
