// Where this project keeps the incidents of unexpected errors: a JSON file each, in the
// directory INCIDENTS_DIR names (none: no incident is kept). sic fix reads them. Another
// project could send them to an object store, a database table or its error tracker;
// they hold the users' data, so they go where that data may go. Under sic's gates
// (SIC_DRIVER set) the requests are sic's own: nothing is kept.
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { Incident } from "./service.ts";

export async function report(incident: Incident): Promise<void> {
  const dir = process.env.INCIDENTS_DIR;
  if (!dir || process.env.SIC_DRIVER) return;
  await mkdir(dir, { recursive: true });
  const file = join(dir, `${Date.now()}-${Math.random().toString(16).slice(2, 10)}.json`);
  await writeFile(file, JSON.stringify(incident, null, 1) + "\n");
  console.error(`incident written: ${file}`);
}
