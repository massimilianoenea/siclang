//! Where this project keeps the incidents of unexpected errors: a JSON file each, in the
//! directory INCIDENTS_DIR names (none: no incident is kept). sic fix reads them. Another
//! project could send them to an object store, a database table or its error tracker;
//! they hold the users' data, so they go where that data may go. Under sic's gates
//! (SIC_DRIVER set) the requests are sic's own: nothing is kept.
use std::sync::atomic::{AtomicU64, Ordering};

pub fn report(incident: serde_json::Value) {
    if std::env::var_os("SIC_DRIVER").is_some() {
        return;
    }
    let Some(dir) = std::env::var("INCIDENTS_DIR").ok().filter(|d| !d.is_empty()) else { return };
    static N: AtomicU64 = AtomicU64::new(0);
    let millis = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0);
    let file = std::path::Path::new(&dir).join(format!("{millis}-{}.json", N.fetch_add(1, Ordering::Relaxed)));
    let text = serde_json::to_string_pretty(&incident).unwrap_or_default() + "\n";
    match std::fs::create_dir_all(&dir).and_then(|_| std::fs::write(&file, text)) {
        Ok(()) => eprintln!("incident written: {}", file.display()),
        Err(e) => eprintln!("the incident could not be written: {e}"),
    }
}
