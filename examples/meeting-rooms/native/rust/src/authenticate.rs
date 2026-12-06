//! Who makes a request: a bearer token signed by the identity provider, checked with
//! jsonwebtoken against its public key. The spec only knows a User by its email; the
//! token carries it. AUTH_PUBLIC_KEY: the provider's key (PEM, ES256); AUTH_ISSUER and
//! AUTH_AUDIENCE: what the token must say about who issued it and for whom.
use crate::service::Identity;
use crate::runtime::{Res, SpecError};
use axum::http::HeaderMap;
use jsonwebtoken::{decode, Algorithm, DecodingKey, Validation};
use serde_json::Value;
use std::sync::OnceLock;

/// The check of a request with one key.
pub struct Verifier {
    key: DecodingKey,
    validation: Validation,
}

impl Verifier {
    pub fn new(pem: &[u8], issuer: Option<&str>, audience: Option<&str>) -> Result<Self, String> {
        let key = DecodingKey::from_ec_pem(pem).map_err(|e| format!("AUTH_PUBLIC_KEY: {e}"))?;
        let mut validation = Validation::new(Algorithm::ES256);
        match issuer {
            Some(iss) => validation.set_issuer(&[iss]),
            None => validation.iss = None,
        }
        match audience {
            Some(aud) => validation.set_audience(&[aud]),
            None => validation.validate_aud = false,
        }
        Ok(Verifier { key, validation })
    }

    /// The email of a valid token, or nobody: no token, a wrong one, an unverified email.
    pub fn identity(&self, headers: &HeaderMap) -> Option<Identity> {
        let header = headers.get("authorization")?.to_str().ok()?;
        let token = header.strip_prefix("Bearer ").or_else(|| header.strip_prefix("bearer "))?;
        let claims = decode::<Value>(token, &self.key, &self.validation).ok()?.claims;
        if claims.get("email_verified") == Some(&Value::Bool(false)) {
            return None;
        }
        claims.get("email")?.as_str().map(|e| Identity::Email(e.to_string()))
    }
}

pub fn authenticate(headers: &HeaderMap) -> Res<Option<Identity>> {
    if !headers.contains_key("authorization") {
        return Ok(None); // nobody: no key needed
    }
    static VERIFIER: OnceLock<Result<Verifier, String>> = OnceLock::new();
    let verifier = VERIFIER.get_or_init(|| {
        let pem = std::env::var("AUTH_PUBLIC_KEY").map_err(|_| "AUTH_PUBLIC_KEY is not set: the identity provider's key".to_string())?;
        let issuer = std::env::var("AUTH_ISSUER").ok();
        let audience = std::env::var("AUTH_AUDIENCE").ok();
        Verifier::new(pem.as_bytes(), issuer.as_deref(), audience.as_deref())
    });
    match verifier {
        Ok(v) => Ok(v.identity(headers)),
        Err(e) => Err(SpecError::new("internal", e.clone())),
    }
}
