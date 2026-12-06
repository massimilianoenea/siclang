//! cargo run --features postgres --bin server: this project's server. The spec's calls,
//! as the service sic generates them, behind this project's transport (serve.rs) and
//! login (authenticate.rs), with its scheduler (schedules.rs), its incidents
//! (incidents.rs) and its tracing (tracing.rs).
//!
//! DATABASE_URL: Postgres, with the schema of the project's migrations (sic migrate),
//! applied by the deploy, through an r2d2 pool (another project could pick deadpool, or
//! no pool); without it, the data is in memory. PORT (8080) and HOST
//! (127.0.0.1): where it listens.
use meeting_rooms::*;
use tokio::signal::unix::{signal, SignalKind};

fn main() {
    let options = service::Options { report: Some(Box::new(incidents::report)), observe: Some(tracing::observer()), ..Default::default() };
    let service = start(options).unwrap_or_else(|e| fail(&e));
    let port = std::env::var("PORT").ok().and_then(|p| p.parse().ok()).unwrap_or(8080);
    let address = serve::serve(service.clone(), port).unwrap_or_else(|e| fail(&e));
    println!("listening on {address}");
    schedules::start_schedules(service.clone());
    // until SIGINT or SIGTERM
    let runtime = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap_or_else(|e| fail(&e.to_string()));
    runtime.block_on(async {
        let mut term = signal(SignalKind::terminate()).unwrap_or_else(|e| fail(&e.to_string()));
        tokio::select! {
            _ = tokio::signal::ctrl_c() => {}
            _ = term.recv() => {}
        }
    });
    service.stop();
}

/// The service on Postgres, a connection of the r2d2 pool for each call; in memory
/// without DATABASE_URL.
fn start(options: service::Options) -> Result<service::Service, String> {
    #[cfg(feature = "postgres")]
    if let Ok(url) = std::env::var("DATABASE_URL") {
        use r2d2_postgres::postgres::{Config, NoTls};
        let config: Config = url.parse().map_err(|e: r2d2_postgres::postgres::Error| e.to_string())?;
        let manager = r2d2_postgres::PostgresConnectionManager::new(config, NoTls);
        let pool = r2d2::Pool::new(manager).map_err(|e| e.to_string())?;
        let database = move || -> Res<Box<dyn Store>> {
            let connection = pool.get().map_err(|e| SpecError::new("internal", e.to_string()))?;
            Ok(Box::new(PgStore::lent(connection)))
        };
        return calls::start(options, database, Integrations::unbound());
    }
    calls::start(options, Memory::default(), Integrations::unbound())
}

fn fail(e: &str) -> ! {
    eprintln!("server: {e}");
    std::process::exit(1);
}
