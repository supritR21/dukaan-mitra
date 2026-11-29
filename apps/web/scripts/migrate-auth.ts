import { getMigrations } from "better-auth/db/migration";
import { auth } from "../src/lib/auth";
import { authPool } from "../src/lib/auth-db";

async function main() {
  const { toBeCreated, toBeAdded, runMigrations } = await getMigrations(auth.options);
  if (toBeCreated.length || toBeAdded.length) {
    await runMigrations();
  }
  process.stdout.write(`Better Auth schema ready (${toBeCreated.length} new tables, ${toBeAdded.length} columns).\n`);
}

main()
  .catch((error: unknown) => {
    console.error(error);
    process.exitCode = 1;
  })
  .finally(async () => {
    await authPool.end();
  });
