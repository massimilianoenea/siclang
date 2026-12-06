//! The transport of this project: HTTP with axum, on the service sic generates. The spec
//! says what each call does; how the screens reach it is this project's choice (another
//! project could speak WebSocket, gRPC or a queue). The UI is typed from ui/openapi.json,
//! which describes these routes.
//!
//!   POST /operations/<Name>, POST /queries/<Name>   the input as the JSON body: 200 with
//!                                                   the output, 204 when there is none
//!   POST /allowed/<Name>                            the operation's permission alone:
//!                                                   {"allowed": true|false}
//!
//! An error is {"error": code, "detail": text}, with a status by its code. Who makes a
//! request: authenticate.rs. The driver calls serve() for the screens' gate, which pins
//! the example's actor and time on the service (docs/driver.md).
use crate::service::{Answer, Service, Who};
use axum::body::Bytes;
use axum::extract::{Path, State};
use axum::http::{HeaderMap, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::post;
use axum::{Json, Router};
use serde_json::{json, Value};

/// The status of an error: those the spec declares are 422; forbidden with nobody, 401.
pub fn status(code: &str, someone: bool) -> u16 {
    match code {
        "forbidden" if !someone => 401,
        "invalid_input" => 400,
        "unauthenticated" => 401,
        "forbidden" => 403,
        "not_found" | "no_such_call" => 404,
        "conflict" | "invalid_transition" | "restricted" => 409,
        "internal" | "invalid_output" => 500,
        // given up for a call that ran at the same time: nothing was written, the client
        // may try again
        "retry" => 503,
        _ => 422,
    }
}

fn error(code: &str, detail: &str, someone: bool) -> Response {
    let detail = if code == "internal" { "see the server's log" } else { detail };
    let status = StatusCode::from_u16(status(code, someone)).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
    (status, Json(json!({ "error": code, "detail": detail }))).into_response()
}

async fn handle(State(service): State<Service>, Path((prefix, name)): Path<(String, String)>, headers: HeaderMap, body: Bytes) -> Response {
    let kind = service.operations.iter().find(|(n, _, _)| *n == name).map(|(_, k, _)| *k);
    let fits = match prefix.as_str() {
        "operations" | "allowed" => kind == Some("operation"),
        "queries" => kind == Some("query"),
        _ => false,
    };
    if !fits {
        return error("no_such_call", &format!("no {prefix} {name}"), false);
    }
    let user = match crate::authenticate::authenticate(&headers) {
        Ok(user) => user,
        Err(e) => {
            eprintln!("authenticate: {}", e.detail);
            return error("internal", "", false);
        }
    };
    let someone = user.is_some();
    let input: Value = if body.iter().all(u8::is_ascii_whitespace) {
        json!({})
    } else {
        match serde_json::from_slice(&body) {
            Ok(v) => v,
            Err(_) => return error("invalid_input", "the body is not JSON", someone),
        }
    };
    let who = Who { user, ..Who::default() };
    let allowed = prefix == "allowed";
    // the call runs on the thread that makes it, and blocks: off the async workers
    let answer: Answer = match tokio::task::spawn_blocking(move || {
        if allowed { service.allowed(&name, input, who) } else { service.call(&name, input, who) }
    })
    .await
    {
        Ok(a) => a,
        Err(e) => return error("internal", &e.to_string(), someone),
    };
    match answer {
        Err(f) => error(&f.error, &f.detail, someone),
        Ok(v) if allowed => Json(json!({ "allowed": v })).into_response(),
        Ok(Value::Null) => StatusCode::NO_CONTENT.into_response(),
        Ok(v) => Json(v).into_response(),
    }
}

pub fn router(service: Service) -> Router {
    Router::new().route("/{prefix}/{name}", post(handle)).with_state(service)
}

/// Listens on port (0: any free one), on a thread of its own; the address.
pub fn serve(service: Service, port: u16) -> Result<String, String> {
    let host = std::env::var("HOST").unwrap_or_else(|_| "127.0.0.1".into());
    let (ready, listening) = std::sync::mpsc::channel::<Result<String, String>>();
    std::thread::spawn(move || {
        let runtime = match tokio::runtime::Builder::new_multi_thread().enable_all().build() {
            Ok(r) => r,
            Err(e) => return drop(ready.send(Err(e.to_string()))),
        };
        runtime.block_on(async move {
            let listener = match tokio::net::TcpListener::bind((host.as_str(), port)).await {
                Ok(l) => l,
                Err(e) => return drop(ready.send(Err(format!("{host}:{port}: {e}")))),
            };
            let address = listener.local_addr().map(|a| format!("http://{a}")).map_err(|e| e.to_string());
            let _ = ready.send(address);
            if let Err(e) = axum::serve(listener, router(service)).await {
                eprintln!("server: {e}");
            }
        });
    });
    listening.recv().map_err(|e| e.to_string())?
}
