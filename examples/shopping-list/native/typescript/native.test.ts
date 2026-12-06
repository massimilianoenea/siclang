// The project's own code, tested on its own: the spec's examples and the random sessions
// test the backend through the driver (sic verify).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { SignJWT, generateKeyPair, exportJWK, createLocalJWKSet } from "jose";
import { verifier } from "./authenticate.ts";
import { productLocator } from "./integrations.ts";
import { orderForShopping } from "./ordering.ts";
import { Service, Spec } from "./runtime.ts";
import type { Incident } from "./runtime.ts";
import { app } from "./app.ts";
import { MemoryStore, SqliteStore } from "./stores.ts";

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

test("OrderForShopping: the serpentine path, unknown last, names without case", () => {
  const item = (id: number, name: string, location: { aisle: number; shelf: number } | null) => ({ id, name, location });
  const items = [item(1, "bread", { aisle: 1, shelf: 5 }), item(2, "milk", { aisle: 2, shelf: 1 }),
    item(3, "pasta", { aisle: 1, shelf: 2 }), item(4, "salt", { aisle: 2, shelf: 8 }), item(5, "candles", null),
    item(6, "Apples", null)];
  assert.deepEqual(orderForShopping({ items }).map((r) => r.id), [3, 1, 4, 2, 6, 5]);
});

// The IR sic writes (SIC_IR, else <project>/.sic/ir.json after `sic ir`).
const ir = process.env.SIC_IR ?? fileURLToPath(new URL("../../.sic/ir.json", import.meta.url));

test("an unexpected error answers internal and gives report its incident", { skip: !existsSync(ir) && "no IR: run sic ir" }, async () => {
  const spec = Spec.load(ir);
  for (const store of [new MemoryStore(spec), new SqliteStore(spec)]) {
    const incidents: Incident[] = [];
    const broken = { ...app, operations: { ...app.operations, RemoveItem: () => { throw new Error("boom"); } } };
    const service = new Service(spec, broken, store, { target: "test", report: (i) => { incidents.push(i); } });
    const user = await service.seed("User", { email: "anna@example.com" });
    assert.ok(user.ok);
    const home = await service.call("CreateHousehold", { name: "Home" }, { user: user.value });
    const list = await service.call("CreateShoppingList", { name: "Groceries", household: (home as any).value.id }, { user: user.value });
    const milk = await service.call("AddItem", { list: (list as any).value.id, name: "milk" }, { user: user.value });
    const answer = await service.call("RemoveItem", { item: (milk as any).value.id }, { user: { email: "anna@example.com" } });
    assert.equal(answer.ok, false);
    assert.equal(!answer.ok && answer.error, "internal");
    assert.equal(incidents.length, 1);
    const incident = incidents[0] as any;
    assert.equal(incident.incident, "sic-incident/0.1");
    assert.equal(incident.at, spec.operations.RemoveItem.at);
    assert.equal(incident.request.name, "RemoveItem");
    assert.equal(incident.request.user, user.value);
    assert.match(incident.error, /boom/);
    // the records it read: the item, its list, the household, the user
    assert.deepEqual(Object.keys(incident.data).sort(), ["Household", "Item", "ShoppingList", "User"]);
    service.close();
  }
});
