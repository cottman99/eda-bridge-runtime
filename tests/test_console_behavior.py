import shutil
import subprocess

import pytest

from eda_bridge_runtime.web_ui import render_console_ui


def test_console_probe_cache_and_empty_ssh_registration():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required to execute console JavaScript")
    html = render_console_ui(api_url="http://runtime.test", token="test")
    assert "Active Jobs" not in html
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    harness = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const elements = new Map();
const buttons = new Map();
const events = new Map();
const requests = [];
let reachable = true;
let registered = [];
const element = (id) => {
  if (!elements.has(id)) elements.set(id, {
    innerHTML: "", textContent: "", value: "", classList: { toggle() {} },
    querySelectorAll(selector) {
      if (selector !== "[data-test]") return [];
      const b = { dataset: { test: "local" } };
      buttons.set("test", b);
      return [b];
    },
  });
  return elements.get(id);
};
const tick = () => new Promise(resolve => setImmediate(resolve));
vm.runInNewContext(fs.readFileSync(0, "utf8"), {
  document: { getElementById: element },
  EventSource: class { addEventListener(ev, fn) { events.set(ev, fn); } },
  fetch: async (url) => {
    requests.push(url);
    let data = {};
    if (url.endsWith("/test")) data = { reachable };
    else if (url.endsWith("/connect")) data = {
      status: registered.length ? "connected" : "no_eda_detected", registered,
    };
    else if (url.includes("/connections")) data = { connections: [{
      connection_id: "local", kind: "local",
      ...(url.includes("probe=1") ? { reachable } : {}),
    }] };
    else data = { contexts: [] };
    return { ok: true, text: async () => JSON.stringify(data) };
  },
});
(async () => {
  await tick();
  assert(!element("conn-list").innerHTML.includes("ONLINE"));
  await buttons.get("test").onclick();
  assert(element("conn-list").innerHTML.includes("ONLINE"));
  events.get("context.captured")();
  await tick();
  assert(element("conn-list").innerHTML.includes("ONLINE"));
  reachable = false;
  await element("btn-refresh").onclick();
  assert(element("conn-list").innerHTML.includes("OFFLINE"));
  events.get("connections.updated")();
  await tick();
  assert(element("conn-list").innerHTML.includes("OFFLINE"));
  element("inp-host").value = "test-host";
  await element("btn-add-ssh").onclick();
  assert.match(element("banner").textContent, /No usable EDA.*vendor bridge packages/);
  registered = [{}];
  await element("btn-add-ssh").onclick();
  assert.equal(element("banner").textContent, "Connected test-host.");
  assert(!requests.some(url => url.includes("/jobs")));
  assert.deepEqual([...events.keys()], ["snapshot", "connections.updated", "context.captured"]);
})().catch(err => { console.error(err); process.exitCode = 1; });
"""
    result = subprocess.run(
        [node, "-e", harness], input=script, text=True, capture_output=True, timeout=15
    )
    assert result.returncode == 0, result.stderr
