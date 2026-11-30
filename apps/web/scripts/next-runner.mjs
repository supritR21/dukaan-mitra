import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { spawnSync } from "node:child_process";

const mode = process.argv[2];
if (mode !== "dev" && mode !== "build") {
  throw new Error("Expected dev or build mode");
}

if (mode === "build" && process.env.VERCEL && !process.env.NEXT_PUBLIC_API_URL) {
  throw new Error("Set NEXT_PUBLIC_API_URL to the public HTTPS FastAPI URL before building on Vercel.");
}

if (mode === "dev") {
  const localEnv = resolve(process.cwd(), "../../.env");
  if (existsSync(localEnv)) {
    process.loadEnvFile(localEnv);
    process.env.AUTH_DATABASE_URL = process.env.AUTH_DATABASE_URL?.replace("@postgres:5432", "@localhost:5433");
    process.env.BACKEND_INTERNAL_URL = "http://localhost:8000";
  }
}

// Building static route metadata must not depend on a runtime signing secret.
process.env.BETTER_AUTH_SECRET ??= randomBytes(32).toString("hex");
const require = createRequire(import.meta.url);
const nextBin = require.resolve("next/dist/bin/next");
const args = mode === "dev" ? ["dev", "--webpack", "--hostname", "0.0.0.0"] : ["build", "--webpack"];
const result = spawnSync(process.execPath, [nextBin, ...args], { stdio: "inherit", env: process.env });
process.exit(result.status ?? 1);
