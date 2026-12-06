// The scheduler of this project: croner runs the spec's schedules in this process, at
// the cron expression and time zone each one has. Another project could use pg-boss, the
// system's cron or a Kubernetes CronJob instead: the spec says when (the IR's cron, in
// the manifest's time zone), the service runs a schedule by name.
import { Cron } from "croner";

type Schedule = { name: string; cron: string; timeZone: string };

export function startSchedules(schedules: readonly Schedule[], run: (name: string) => Promise<void>): void {
  for (const s of schedules) {
    new Cron(s.cron, {
      name: s.name,
      timezone: s.timeZone,
      protect: true, // a run still going: the next one waits for the one after
      unref: true, // the server keeps the process alive, not the timers
      catch: (e) => console.error(`schedule ${s.name}:`, e),
    }, () => run(s.name));
  }
}
