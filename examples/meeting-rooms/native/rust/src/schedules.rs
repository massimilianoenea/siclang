//! The scheduler of this project: the cron crate reads each schedule's cron expression,
//! chrono-tz its time zone, and a thread per schedule waits for the next run. Another
//! project could use tokio-cron-scheduler, the system's cron or a Kubernetes CronJob
//! instead; SicLang only gives the list and Service::schedule.
use crate::service::Service;
use chrono::Utc;
use std::str::FromStr;

pub fn start_schedules(service: Service) {
    for s in service.schedules {
        let service = service.clone();
        std::thread::spawn(move || {
            let tz: chrono_tz::Tz = match s.time_zone.parse() {
                Ok(tz) => tz,
                Err(e) => return eprintln!("schedule {}: the time zone {}: {e}", s.name, s.time_zone),
            };
            // the cron crate counts seconds too: at second 0
            let when = match cron::Schedule::from_str(&format!("0 {}", s.cron)) {
                Ok(w) => w,
                Err(e) => return eprintln!("schedule {}: {}: {e}", s.name, s.cron),
            };
            for next in when.upcoming(tz) {
                std::thread::sleep((next.with_timezone(&Utc) - Utc::now()).to_std().unwrap_or_default());
                if let Err(e) = service.schedule(s.name, None) {
                    eprintln!("schedule {}: {}: {}", s.name, e.error, e.detail);
                }
            }
        });
    }
}
