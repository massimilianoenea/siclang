"""The project's own code next to the generated one (docs/native.md).

On copies of the two examples, each with its native/ folder:

- the build copies native/<target>/ in; the generated driver binds the project's
  transport (serve) when there is one, and nothing else: the project's own entry point
  (main.ts, src/bin/server.rs) puts the service, its login, its integrations, its
  scheduler, its incidents and its tracing together, and compiles with the generated
  code;
- the dependencies of native/ are added to the pack's package.json and Cargo.toml;
- without native/ the build is the one it was: no hook, nothing added;
- a native file with the path of a generated one stops the build (E0510); a dependency
  at another version than the one the pack pins, or a script of the pack, becomes the
  project's with a warning (E0511), and the manifests take the project's own tables
  ([profile.*], new features, [[bin]], [package] keys) but not the pack's (the package's
  name, its features);
- the TypeScript build passes tsc --strict and node --test, the project's tests included;
- an email from the login names the User with that email, an unknown one is
  unauthenticated (TypeScript, through the service and the project's status codes; Rust,
  through service::identify, with the project's jsonwebtoken check).

Usage: uv run --no-project python tests/check_native.py   (needs uv, node, npm and a Rust
toolchain)
"""
from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# one cargo target dir per checkout: every build names its binary "driver"
ROOT_KEY = hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
RUST = next(iter(sorted((Path.home() / ".rustup" / "toolchains").glob("stable-*/bin"))), Path.home() / ".cargo" / "bin")
ENV = {**os.environ, "PATH": f"{RUST}:{Path.home() / '.cargo' / 'bin'}:{os.environ['PATH']}",
       "CARGO_TARGET_DIR": str(Path(tempfile.gettempdir()) / f"sic-cargo-target-native-{ROOT_KEY}")}
SIC = [UV, "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with", "cel-python",
       "python", str(ROOT / "tools" / "sic.py")]

# the service of the TypeScript target, asked as the login would say: by email
IDENTITY_TEST = """import { test } from "node:test";
import assert from "node:assert/strict";
import { App } from "./app.ts";
import { createService } from "./calls.ts";
import { status } from "./serve.ts";

test("an email names the User with that email", async () => {
  const service = createService(new App());
  assert.ok((await service.seed("User", { email: "anna@example.com" })).ok);
  const ask = (user: { email: string } | null) => service.call("MyLists", {}, { user });
  const known = await ask({ email: "anna@example.com" });
  assert.equal(known.ok, true, JSON.stringify(known));
  const stranger = await ask({ email: "zoe@example.com" });
  assert.equal(stranger.ok ? null : stranger.error, "unauthenticated");
  const nobody = await ask(null);
  assert.equal(nobody.ok ? null : status(nobody.error, false), 401);
});
"""


def sh(cmd, cwd=None, timeout=900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=ENV, capture_output=True, text=True, timeout=timeout)


def copy(example: str, work: Path) -> Path:
    out = work / example
    shutil.copytree(ROOT / "examples" / example, out, ignore=shutil.ignore_patterns(".sic", "node_modules", "target"))
    return out


def build(project: Path, target: str) -> subprocess.CompletedProcess:
    return sh([*SIC, "build", str(project), target])


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="sic-native-"))
    results: list[tuple[str, bool, str]] = []

    def expect(what: str, ok: bool, detail: str = "") -> None:
        results.append((what, ok, detail))
        print(("OK  " if ok else "NO  ") + what + (f" | {detail[-600:]}" if detail and not ok else ""), flush=True)

    # TypeScript: the shopping list, with its login and its ProductLocator
    shop = copy("shopping-list", work)
    out = shop / ".sic" / "build" / "typescript"
    logo = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0xFF, 0x00, 0xC3])  # not UTF-8
    (shop / "native" / "typescript" / "assets").mkdir(parents=True, exist_ok=True)
    (shop / "native" / "typescript" / "assets" / "logo.png").write_bytes(logo)
    (shop / "native" / "typescript" / ".npmrc").write_text("fund=false\n", encoding="utf-8")
    (shop / "native" / "typescript" / ".env.local").write_text("SECRET=1\n", encoding="utf-8")
    r = build(shop, "typescript")
    expect("the shopping list builds with its native code", r.returncode == 0, r.stdout + r.stderr)
    expect("a file that is not text (an image) is copied as it is, .npmrc too, .env* not",
           (out / "assets" / "logo.png").exists() and (out / "assets" / "logo.png").read_bytes() == logo
           and (out / ".npmrc").exists() and not (out / ".env.local").exists())
    driver_ts = (out / "driver.ts").read_text(encoding="utf-8") if (out / "driver.ts").exists() else ""
    expect("driver.ts binds the project's transport (serve.ts), and only that",
           'import { serve } from "./serve.ts"' in driver_ts and "authenticate" not in driver_ts
           and "integrations" not in driver_ts, driver_ts)
    pkg = json.loads((out / "package.json").read_text(encoding="utf-8")) if (out / "package.json").exists() else {}
    expect("package.json has the native dependencies next to the pack's",
           pkg.get("dependencies", {}).get("jose") == "6.2.19" and "hono" in pkg.get("dependencies", {})
           and "drizzle-orm" in pkg.get("dependencies", {}) and pkg.get("scripts", {}).get("start") == "node main.ts",
           str(pkg))

    (shop / "native" / "typescript" / "identity.test.ts").write_text(IDENTITY_TEST, encoding="utf-8")
    r = build(shop, "typescript")
    cached = ROOT / "examples" / "shopping-list" / ".sic" / "build" / "typescript" / "node_modules"
    if (cached / "jose").exists():
        (out / "node_modules").symlink_to(cached)
    else:
        sh(["npm", "install", "--no-audit", "--no-fund", "--silent"], cwd=out)
    r = sh(["npx", "tsc", "-p", "."], cwd=out)
    expect("tsc --strict on the generated and the native code, the project's main.ts and serve.ts included",
           r.returncode == 0, r.stdout + r.stderr)
    r = sh(["node", "--test"], cwd=out)
    passed = re.search(r"(?:ℹ|#) pass (\d+)", r.stdout)  # the spec reporter, or TAP off a terminal
    expect("node --test: the examples, the project's tests, the email of a login",
           r.returncode == 0 and passed is not None, r.stdout[-1500:] + r.stderr[-500:])

    # the project's code writes on stdout (a logger): the driver's answers do not mix with it
    serve_ts = out / "serve.ts"
    serve_ts.write_text('console.log("a line of the project");\n' + serve_ts.read_text(encoding="utf-8"), encoding="utf-8")
    sys.path.insert(0, str(ROOT / "tools"))
    import sic_verify

    driver = sic_verify.Target("typescript", ["node", "driver.ts"], out, dict(os.environ), None)
    answer = driver.send(sic_verify.DUMP)
    driver.stop()
    expect("the driver answers on its own channel while the project's code writes on stdout",
           "ok" in answer, str(answer))

    native = shop / "native" / "typescript"
    (native / "app.ts").write_text("export const mine = 1;\n", encoding="utf-8")
    r = build(shop, "typescript")
    expect("a native file with a generated path stops the build (E0510)",
           r.returncode != 0 and "E0510" in r.stdout + r.stderr and "native/typescript/app.ts" in r.stdout + r.stderr,
           r.stdout + r.stderr)
    (native / "app.ts").unlink()
    good = (native / "package.json").read_text(encoding="utf-8")
    mine = json.loads(good)
    mine["dependencies"]["drizzle-orm"] = "0.44.0"
    mine["scripts"]["driver"] = "node mine.ts"
    (native / "package.json").write_text(json.dumps(mine), encoding="utf-8")
    r = build(shop, "typescript")
    pkg = json.loads((out / "package.json").read_text(encoding="utf-8")) if r.returncode == 0 else {}
    expect("a version the pack pins and a script of the pack become the project's, with a warning (E0511)",
           r.returncode == 0 and "warning: E0511 drizzle-orm 0.44.0" in r.stderr
           and pkg["dependencies"]["drizzle-orm"] == "0.44.0" and pkg["scripts"]["driver"] == "node mine.ts",
           r.stdout + r.stderr)
    (native / "package.json").write_text(json.dumps({"name": "mine"}), encoding="utf-8")
    r = build(shop, "typescript")
    expect("the package's name stays the pack's (E0511)",
           r.returncode != 0 and "error: E0511 name is the pack's" in r.stdout + r.stderr, r.stdout + r.stderr)
    (native / "package.json").write_text(good, encoding="utf-8")

    shutil.rmtree(shop / "native")
    r = build(shop, "typescript")
    driver_ts = (out / "driver.ts").read_text(encoding="utf-8")
    pkg = json.loads((out / "package.json").read_text(encoding="utf-8"))
    expect("without native/, no hook and nothing added",
           r.returncode == 0 and "serve" not in driver_ts.split("import")[-1] and "jose" not in json.dumps(pkg)
           and not (out / "integrations.ts").exists() and not (out / "main.ts").exists(), driver_ts)

    # Rust: the meeting rooms, with a login checked by jsonwebtoken
    rooms = copy("meeting-rooms", work)
    out = rooms / ".sic" / "build" / "rust"
    r = build(rooms, "rust")
    expect("the meeting rooms build with their native code", r.returncode == 0, r.stdout + r.stderr)
    driver_rs = (out / "src" / "bin" / "driver.rs").read_text(encoding="utf-8") if (out / "src" / "bin" / "driver.rs").exists() else ""
    lib_rs = (out / "src" / "lib.rs").read_text(encoding="utf-8") if (out / "src" / "lib.rs").exists() else ""
    expect("the driver binds src/serve.rs; the project's modules are in lib.rs",
           "Some(serve::serve)" in driver_rs and "authenticate" not in driver_rs
           and "pub mod authenticate;" in lib_rs and "pub mod serve;" in lib_rs, driver_rs + lib_rs)
    cargo = (out / "Cargo.toml").read_text(encoding="utf-8") if (out / "Cargo.toml").exists() else ""
    expect("Cargo.toml has the native dependencies and binary next to the pack's",
           'jsonwebtoken = { version = "12.0.0"' in cargo and "axum" in cargo and "serde_json" in cargo
           and 'name = "server"' in cargo and 'name = "driver"' in cargo, cargo)
    r = sh(["cargo", "test", "--quiet", "--test", "identity", "--test", "examples"], cwd=out, timeout=1800)
    expect("cargo test: the examples and the project's login, an email naming its User",
           r.returncode == 0 and "1 passed" in r.stdout, r.stdout[-1500:] + r.stderr[-1500:])
    r = sh(["cargo", "build", "--quiet", "--features", "postgres", "--bin", "server"], cwd=out, timeout=1800)
    expect("the project's own entry point (src/bin/server.rs, a [[bin]] of its Cargo.toml) compiles",
           r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:])

    # the session hook: the driver binds it and answers for it
    session_rs = rooms / "native" / "rust" / "src" / "session.rs"
    session_rs.write_text('use serde_json::{json, Value};\n\n'
                          'pub fn session(_service: &crate::service::Service, user: Value) -> Result<Value, String> {\n'
                          '    Ok(json!({ "headers": { "x-user": user.get("email").cloned().unwrap_or(Value::Null) } }))\n'
                          '}\n', encoding="utf-8")
    r = build(rooms, "rust")
    driver_rs = (out / "src" / "bin" / "driver.rs").read_text(encoding="utf-8") if r.returncode == 0 else ""
    answer = {}
    if "Some(session::session)" in driver_rs:
        sys.path.insert(0, str(ROOT / "tools"))
        import sic_verify

        driver = sic_verify.Target("rust", ["cargo", "run", "--quiet", "--bin", "driver"], out, dict(os.environ), None)
        answer = driver.send(sic_verify.Step("session", {"session": {"user": {"id": 1, "email": "a@b.it"}}}))
        driver.stop()
    expect("the driver binds src/session.rs and answers a session request with it",
           answer.get("ok") == {"headers": {"x-user": "a@b.it"}}, r.stdout + r.stderr + str(answer))
    session_rs.unlink()

    (rooms / "native" / "rust" / "Cargo.toml").write_text(
        '[dependencies]\nserde_json = "1.0.100"\n\n[features]\nmine = []\n\n[profile.release]\nlto = true\n', encoding="utf-8")
    r = build(rooms, "rust")
    cargo = (out / "Cargo.toml").read_text(encoding="utf-8") if r.returncode == 0 else ""
    expect("a crate the pack pins becomes the project's with a warning (E0511); its features and profiles are added",
           r.returncode == 0 and "warning: E0511 serde_json" in r.stderr and '\nserde_json = "1.0.100"\n' in cargo
           and "\nmine = []\n" in cargo and "[profile.release]\nlto = true" in cargo, r.stdout + r.stderr + cargo)
    (rooms / "native" / "rust" / "Cargo.toml").write_text('[package]\nedition = "2024"\nlicense = "MIT"\n', encoding="utf-8")
    r = build(rooms, "rust")
    cargo = (out / "Cargo.toml").read_text(encoding="utf-8") if r.returncode == 0 else ""
    expect("the project gives the edition and the metadata of [package]",
           r.returncode == 0 and '\nedition = "2024"\n' in cargo and '\nlicense = "MIT"\n' in cargo
           and 'edition = "2021"' not in cargo, r.stdout + r.stderr + cargo)
    (rooms / "native" / "rust" / "Cargo.toml").write_text('[package]\nname = "mine"\n\n[features]\npostgres = []\n', encoding="utf-8")
    r = build(rooms, "rust")
    expect("the package's name and the pack's features stay the pack's (E0511)",
           r.returncode != 0 and "E0511 the name of the package is the pack's" in r.stdout + r.stderr
           and "E0511 the feature postgres is the pack's" in r.stdout + r.stderr, r.stdout + r.stderr)
    (rooms / "native" / "rust" / "src" / "app.rs").write_text("", encoding="utf-8")
    r = build(rooms, "rust")
    expect("a native src/app.rs stops the build (E0510)",
           r.returncode != 0 and "native/rust/src/app.rs: error: E0510" in r.stdout + r.stderr, r.stdout + r.stderr)

    shutil.rmtree(work, ignore_errors=True)
    wrong = sum(not ok for _, ok, _ in results)
    print(f"\n{len(results) - wrong} of {len(results)} as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
