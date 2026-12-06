// node main.ts: this project's server. The spec's calls, as the service sic generates
// them, behind this project's transport (serve.ts) and login (authenticate.ts), with its
// bindings of the integrations (integrations.ts), its scheduler (schedules.ts), its
// incidents (incidents.ts) and its tracing (tracing.ts).
//
// DATABASE_URL: Postgres, with the schema of the project's migrations (sic migrate),
// applied by the deploy (drizzle-kit migrate, for one); without it, the data is in memory.
// PORT (8080) and HOST (127.0.0.1): where it listens.
import { createService } from "./calls.ts";
import * as A from "./app.ts";
import * as D from "./drizzle.ts";
import * as S from "./schema.ts";
import * as M from "./model.ts";
import { integrations } from "./integrations.ts";
import { report } from "./incidents.ts";
import { startSchedules } from "./schedules.ts";
import { serve } from "./serve.ts";
import { observe } from "./tracing.ts";

const url = process.env.DATABASE_URL;
const store = url ? D.DrizzleStore.connect(url, S.tables, M.references) : undefined;
const service = createService(new A.App(store, integrations), { report, observe });
const address = await serve(service, { port: Number(process.env.PORT ?? 8080) });
console.log(`listening on ${address}`);
startSchedules(service.schedules, async (name) => {
  const a = await service.schedule(name);
  if (!a.ok) throw new Error(`${a.error}: ${a.detail}`);
});
for (const signal of ["SIGINT", "SIGTERM"] as const) {
  process.on(signal, () => void service.close().finally(() => process.exit(0)));
}
