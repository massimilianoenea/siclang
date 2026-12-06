//! The project's own code, tested on its own: a token names a User by its email.
use axum::http::HeaderMap;
use jsonwebtoken::{encode, Algorithm, EncodingKey, Header};
use meeting_rooms::authenticate::Verifier;
use meeting_rooms::service::{identify, Identity};
use meeting_rooms::*;
use serde_json::json;

// a key pair for this test only, not a secret of any service
const PRIVATE: &str = "-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQg65q/dmWSKybxFex4
YUDSu59y6Ef/zgA6AlWbbgzm+/+hRANCAAQUtnANDMOuGJktfpY9dZcuEoqgBzYV
Jg7tY/jme3LIGl2YxrYGEMVvFohlCUtkHVx5fzKfLq7ZIGJYgKxTnsFl
-----END PRIVATE KEY-----";
const PUBLIC: &str = "-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEFLZwDQzDrhiZLX6WPXWXLhKKoAc2
FSYO7WP45ntyyBpdmMa2BhDFbxaIZQlLZB1ceX8yny6u2SBiWICsU57BZQ==
-----END PUBLIC KEY-----";

fn request(claims: serde_json::Value) -> HeaderMap {
    let key = EncodingKey::from_ec_pem(PRIVATE.as_bytes()).unwrap();
    let token = encode(&Header::new(Algorithm::ES256), &claims, &key).unwrap();
    let mut headers = HeaderMap::new();
    headers.insert("authorization", format!("Bearer {token}").parse().unwrap());
    headers
}

#[test]
fn a_token_names_the_user_with_its_email() -> Res<()> {
    let verifier = Verifier::new(PUBLIC.as_bytes(), Some("https://id.example"), Some("meeting-rooms")).unwrap();
    let exp = 4_102_444_800u64; // 2100
    let claims = |email: &str| json!({ "email": email, "iss": "https://id.example", "aud": "meeting-rooms", "exp": exp });
    let app = App::new();
    let anna = app.store.insert_user(User { email: "anna@example.com".into() })?;

    let who = verifier.identity(&request(claims("anna@example.com")));
    assert_eq!(who, Some(Identity::Email("anna@example.com".into())));
    assert_eq!(identify(&app, who)?, Some(anna));

    let stranger = verifier.identity(&request(claims("zoe@example.com")));
    assert_eq!(identify(&app, stranger).unwrap_err().code, "unauthenticated");

    let elsewhere = json!({ "email": "anna@example.com", "iss": "https://other.example", "aud": "meeting-rooms", "exp": exp });
    assert_eq!(verifier.identity(&request(elsewhere)), None);
    assert_eq!(verifier.identity(&HeaderMap::new()), None);
    Ok(())
}
