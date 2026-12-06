//! The tracing of this project: a span for every operation, query, reaction and schedule
//! the service runs, with the OpenTelemetry API, named as in the spec, with its spec line
//! (sic.at) and, for an error, the rule that rejected or the step that was running
//! (sic.error.at). The SDK and the exporter are the deploy's to install (none: every call
//! here is a no-op). Another project could log, count, or watch nothing.
use crate::observe::{Observe, Observed};
use crate::runtime::SpecError;
use opentelemetry::trace::{SpanKind, Status, TraceContextExt, Tracer};
use opentelemetry::{global, Context, KeyValue};

pub fn observer() -> Observe {
    Box::new(|o: &Observed| {
        let tracer = global::tracer("meeting-rooms");
        let mut attributes = vec![KeyValue::new("sic.kind", o.unit.kind), KeyValue::new("sic.at", o.unit.at)];
        if !o.unit.module.is_empty() {
            attributes.push(KeyValue::new("sic.module", o.unit.module));
        }
        if let Some(user) = o.user {
            attributes.push(KeyValue::new("enduser.id", user.to_string()));
        }
        let span = tracer.span_builder(o.unit.name).with_kind(SpanKind::Internal).with_attributes(attributes).start(&tracer);
        let cx = Context::current_with_span(span);
        let guard = cx.clone().attach();
        let at = o.unit.at;
        Box::new(move |error: Option<&SpecError>| {
            if let Some(e) = error {
                let span = cx.span();
                span.set_attribute(KeyValue::new("error.type", e.code.clone()));
                span.set_attribute(KeyValue::new("sic.error.at", e.at.clone().unwrap_or_else(|| at.to_string())));
                span.set_status(Status::error(if e.code == "internal" { e.code.clone() } else { format!("{}: {}", e.code, e.detail) }));
            }
            drop(guard);
            cx.span().end();
        })
    })
}
