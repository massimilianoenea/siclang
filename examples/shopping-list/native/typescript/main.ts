// node main.ts: this project's server. The spec's calls, as the service (runtime.ts) runs
// them on this application (app.ts), behind this project's transport (serve.ts) and
// login (authenticate.ts), with its bindings of the integrations (integrations.ts), its
// scheduler (schedules.ts) and its incidents (incidents.ts).
//
// The IR: SIC_IR, else <project>/.sic/ir.json (`sic ir` writes it; the deploy runs it).
// DATABASE_PATH: the SQLite file; without it, the data is in memory.
// PORT (8080) and HOST (127.0.0.1): where it listens.
import { Service, Spec } from "./runtime.ts";
import { app } from "./app.ts";
import { openStore } from "./stores.ts";
import { integrations } from "./integrations.ts";
import { report } from "./incidents.ts";
import { startSchedules } from "./schedules.ts";
import { serve } from "./serve.ts";

const spec = Spec.load();
const path = process.env.DATABASE_PATH;
const store = openStore(spec, path ? "sqlite" : "memory", path);
const service = new Service(spec, app, store, { target: "shopping-list/typescript", integrations, report });
const address = await serve(service, { port: Number(process.env.PORT ?? 8080) });
console.log(`listening on ${address}`);
startSchedules(service.schedules, async (name) => {
  const a = await service.schedule(name);
  if (!a.ok) throw new Error(`${a.error}: ${a.detail}`);
});
for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.on(signal, () => {
    service.close();
    process.exit(0);
  });
}
