from eda_bridge_runtime.source_symbols import describe_symbols


def test_symbol_description_reads_source_without_running_it(tmp_path):
    (tmp_path / "sdk.py").write_text(
        'raise RuntimeError("must not run")\n'
        "class Design:\n"
        "    def add_wire(self, points: list, *, width=1):\n"
        '        """Create the requested wire."""\n'
        "        pass\n",
        encoding="utf-8",
    )
    result = describe_symbols([tmp_path], "add_wire", version="2026")
    item = result["results"][0]
    assert "width=1" in item["signature"]
    assert item["line"] == 3
    assert item["source_kind"] == "sdk_source"
    assert item["runtime_verified"] is False


def test_symbol_description_accepts_direct_python_file_root(tmp_path):
    pkg_dir = tmp_path / "my_bridge"
    pkg_dir.mkdir()
    helper_file = pkg_dir / "helpers.py"
    helper_file.write_text(
        "class BridgeHelpers:\n"
        "    def run_fast_sweep(self, freqs_ghz: list[float]):\n"
        '        """Run discrete frequency sweep cleanly."""\n'
        "        return freqs_ghz\n",
        encoding="utf-8",
    )
    result = describe_symbols([helper_file], "run_fast_sweep", version="vnext")
    assert result["status"] == "ready"
    item = result["results"][0]
    assert item["module"] == "my_bridge.helpers"
    assert "freqs_ghz" in item["signature"]
    assert "Run discrete frequency sweep" in item["docstring"]
