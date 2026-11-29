import { Pool } from "pg";

export const authPool = new Pool({
  connectionString: process.env.AUTH_DATABASE_URL,
  max: Number(process.env.AUTH_DB_POOL_MAX ?? "5"),
});
