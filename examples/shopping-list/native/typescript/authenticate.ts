// Who makes a request: a bearer token signed by the identity provider (OIDC), checked
// with jose against the provider's keys. The spec only knows a User by its email; the
// token carries it. AUTH_JWKS_URL: the provider's keys; AUTH_ISSUER and AUTH_AUDIENCE:
// what the token must say about who issued it and for whom.
import { createRemoteJWKSet, jwtVerify, type JWTVerifyGetKey } from "jose";

/** The check of a request with these keys: an email, or nobody when there is no token. */
export function verifier(keys: JWTVerifyGetKey, issuer?: string, audience?: string) {
  return async (request: Request): Promise<{ email: string } | null> => {
    const header = request.headers.get("authorization");
    if (header === null) return null;
    const token = /^Bearer (.+)$/i.exec(header)?.[1];
    if (token === undefined) return null;
    try {
      const { payload } = await jwtVerify(token, keys, { issuer, audience });
      return typeof payload.email === "string" && payload.email_verified !== false ? { email: payload.email } : null;
    } catch {
      return null;
    }
  };
}

let check: ((request: Request) => Promise<{ email: string } | null>) | undefined;

export async function authenticate(request: Request): Promise<{ email: string } | null> {
  if (!request.headers.has("authorization")) return null; // nobody: no keys needed
  if (check === undefined) {
    const url = process.env.AUTH_JWKS_URL;
    if (!url) throw new Error("AUTH_JWKS_URL is not set: the identity provider's keys");
    check = verifier(createRemoteJWKSet(new URL(url)), process.env.AUTH_ISSUER, process.env.AUTH_AUDIENCE);
  }
  return check(request);
}
