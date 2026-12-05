import { spawn, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { DshPluginConfig, VNextServerInfo } from "./types.ts";

export interface ManagedRuntime {
  info: VNextServerInfo;
  process: ChildProcess;
  stop: () => void;
}

function resolvePythonBin(config: DshPluginConfig): string {
  const cands = [config.pythonBin, process.env.EDA_RUNTIME_PYTHON, process.env.PYTHON, process.platform === "win32" ? "python" : "python3", "python"];
  return cands.find((v): v is string => Boolean(v && v.trim())) || "python";
}

function resolveDefaultPythonPath(config: DshPluginConfig): string | undefined {
  if (config.pythonPath) return config.pythonPath;
  const siblingSrc = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "src");
  if (fs.existsSync(path.join(siblingSrc, "eda_bridge_runtime", "__init__.py"))) {
    return process.env.PYTHONPATH ? `${siblingSrc}${path.delimiter}${process.env.PYTHONPATH}` : siblingSrc;
  }
  return process.env.PYTHONPATH;
}

export async function startManagedRuntime(config: DshPluginConfig = {}, timeoutMs = 15000): Promise<ManagedRuntime> {
  const args = ["-m", "eda_bridge_runtime.cli", "serve", "--port", "0", "--sync-interval", String(config.syncInterval ?? 1.5)];
  if (config.registryPath) args.push("--registry", config.registryPath);
  const env: NodeJS.ProcessEnv = { ...process.env };
  const pyPath = resolveDefaultPythonPath(config);
  if (pyPath) env.PYTHONPATH = pyPath;
  if (config.runtimeHome) env.EDA_RUNTIME_HOME = config.runtimeHome;

  const child = spawn(resolvePythonBin(config), args, { env, stdio: ["ignore", "pipe", "pipe"] });
  const info = await new Promise<VNextServerInfo>((resolve, reject) => {
    let stdoutBuf = "", stderrBuf = "";
    const fail = (err: unknown) => { clearTimeout(timer); reject(err); };
    const timer = setTimeout(() => { child.kill(); reject(new Error(`eda-runtime timed out: ${stderrBuf.trim()}`)); }, timeoutMs);
    child.stderr?.on("data", (c) => { stderrBuf += c.toString("utf8"); });
    child.stdout?.on("data", (c) => {
      stdoutBuf += c.toString("utf8");
      const nl = stdoutBuf.indexOf("\n");
      if (nl >= 0) { clearTimeout(timer); try { resolve(JSON.parse(stdoutBuf.slice(0, nl)) as VNextServerInfo); } catch (e) { reject(e); } }
    });
    child.on("error", fail);
    child.on("exit", (code) => fail(new Error(`eda-runtime exited (${code}): ${stderrBuf.trim()}`)));
  });

  return { info, process: child, stop: () => { if (!child.killed) child.kill(); } };
}
