// The project's own code, tested on its own: the generated examples test the spec.
import { test } from "node:test";
import assert from "node:assert/strict";
import { SignJWT, generateKeyPair, exportJWK, createLocalJWKSet } from "jose";
import { verifier } from "./authenticate.ts";
import { productLocator } from "./integrations.ts";

test("a signed token names its email; a wrong one names nobody", async () => {
  const { publicKey, privateKey } = await generateKeyPair("ES256");
  const other = await generateKeyPair("ES256");
  const jwk = { ...(await exportJWK(publicKey)), alg: "ES256", kid: "k" };
  const check = verifier(createLocalJWKSet({ keys: [jwk] }), "https://id.example", "shopping-list");
  const sign = (key: CryptoKey, claims: Record<string, unknown>) =>
    new SignJWT(claims).setProtectedHeader({ alg: "ES256", kid: "k" }).setIssuer("https://id.example")
      .setAudience("shopping-list").setExpirationTime("5m").sign(key);
  const ask = (token?: string) =>
    check(new Request("http://x/", { headers: token ? { authorization: `Bearer ${token}` } : {} }));
  assert.deepEqual(await ask(await sign(privateKey, { email: "anna@example.com" })), { email: "anna@example.com" });
  assert.equal(await ask(await sign(other.privateKey, { email: "anna@example.com" })), null);
  assert.equal(await ask(await sign(privateKey, { email: "anna@example.com", email_verified: false })), null);
  assert.equal(await ask(), null);
});

test("ProductLocator: a location, none, or a failure", async () => {
  const answer = (status: number, body: unknown) => async () => new Response(JSON.stringify(body), { status });
  assert.deepEqual(await productLocator("http://c/", answer(200, { aisle: 3, shelf: 2 })).locate("Milk"), { aisle: 3, shelf: 2 });
  assert.equal(await productLocator("http://c/", answer(404, {})).locate("Milk"), null);
  await assert.rejects(productLocator("http://c/", answer(500, {})).locate("Milk"));
});
