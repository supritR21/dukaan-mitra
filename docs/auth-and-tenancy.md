# Authentication and tenant access

## Request path

1. A user registers or signs in through Better Auth in Next.js. Better Auth stores the session in an HTTP-only cookie and its own PostgreSQL tables.
2. The web client requests a 15-minute ES256 JWT through Better Auth's token endpoint for each business API call.
3. FastAPI retrieves Better Auth's public key from `/api/auth/jwks` and validates signature, key ID, issuer, audience, subject and time claims. Public keys are cached for five minutes and refreshed for a new key ID.
4. A shop API route selects a shop ID from the URL, then queries `shop_memberships` for the verified user ID and that shop. Missing membership returns 404. Owner-only actions also check the stored role.

The JWT never grants shop access on its own. Signing out clears the browser session; an already issued JWT can remain valid until its 15-minute expiry. The web client stores no persistent business token.

## Configuration

`BETTER_AUTH_URL` and `AUTH_ISSUER` must match the externally visible web origin. `AUTH_JWKS_URL` should resolve from FastAPI to the web service. `AUTH_AUDIENCE` is `dukaan-mitra-api` and must match the Better Auth JWT plugin. Use a unique, random `BETTER_AUTH_SECRET` and a production database password before deployment. In production, use HTTPS and a real SMTP service if password reset is offered.

Google sign-in is activated only when both Google credentials are configured. The redirect URI is `${BETTER_AUTH_URL}/api/auth/callback/google`. Password reset is activated when SMTP host and sender are configured; the optional Mailpit Compose override can receive local reset messages.

## Schema ownership

Compose runs `auth-migrate` and `backend-migrate` independently before app startup. Alembic autogeneration excludes Better Auth tables. Do not alter Better Auth tables in an Alembic revision or business tables in the Better Auth migration script.
