import assert from "node:assert/strict";
import test from "node:test";
import { createMcpClient } from "../lib/index.js";

for (const name of ["eda.run", "eda_run"]) {
  for (const failure of ["disconnect", "session"]) {
    test(`${name} reuses its key after ${failure}`, async (t) => {
      const calls = [];
      const executed = new Set();
      let first = true;
      t.mock.method(globalThis, "fetch", async (_url, init) => {
        const body = JSON.parse(init.body);
        if (body.method === "tools/call") {
          calls.push(body.params.arguments);
          executed.add(body.params.arguments.idempotency_key);
          if (first) {
            first = false;
            if (failure === "disconnect") throw new Error("connection lost after execution");
            return new Response(JSON.stringify({ error: { message: "session expired" } }), { status: 404 });
          }
        }
        return new Response(JSON.stringify({ result: {} }));
      });
      const client = createMcpClient(() => ({ url: "http://runtime.test" }), async () => true);
      const args = { purpose: "Verify safe recovery", mode: "live" };
      await client.request("tools/call", { name, arguments: args });
      assert.equal(calls.length, 2);
      assert.match(calls[0].idempotency_key, /^dsh_/);
      assert.deepEqual(calls[0], calls[1]);
      assert.equal(executed.size, 1);
      assert.equal(args.idempotency_key, undefined);
      await client.request("tools/call", { name, arguments: args });
      assert.notEqual(calls[0].idempotency_key, calls[2].idempotency_key);
      await client.request("tools/call", { name, arguments: { ...args, idempotency_key: "caller-key" } });
      assert.equal(calls[3].idempotency_key, "caller-key");
      await client.request("tools/call", { name: "eda.inspect", arguments: args });
      assert.equal(calls[4].idempotency_key, undefined);
    });
  }
}
