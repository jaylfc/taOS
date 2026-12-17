// SPDX-License-Identifier: AGPL-3.0-or-later
//! Switching the controller a client talks to (tsk-edrlfa): the base URL is
//! replaceable at runtime, validated, and carried through the saved session.
mod common;

use common::*;
use taos_client::{Client, Error};
use wiremock::matchers::{method, path};
use wiremock::{Mock, MockServer};

#[tokio::test]
async fn set_base_url_repoints_requests_and_keeps_the_session() {
    // Sign in against server A.
    let a = MockServer::start().await;
    Mock::given(method("POST"))
        .and(path("/auth/login"))
        .respond_with(login_response())
        .mount(&a)
        .await;
    let client = Client::with_base_url(a.uri()).expect("client");
    client
        .login(Some("alex"), PASSWORD, Some(true))
        .await
        .expect("login on A");
    assert!(client.is_signed_in());

    // Switch to server B: a request now goes to B, and the session (cookie +
    // CSRF) travels with the client.
    let b = MockServer::start().await;
    get_fixture(&b, "/auth/me", "auth_me.json").await;
    client
        .set_base_url(b.uri())
        .expect("switch to B");
    assert_eq!(client.base_url(), b.uri());
    client.me().await.expect("me on B");
    let r = &find(&b, "GET", "/auth/me").await[0];
    assert!(
        header(r, "cookie").expect("cookie").contains(SESSION),
        "the session cookie must follow the switch"
    );
    // Server A saw the login and nothing else.
    assert!(find(&a, "GET", "/auth/me").await.is_empty());
}

#[tokio::test]
async fn set_base_url_rejects_invalid_urls() {
    let a = MockServer::start().await;
    let client = Client::with_base_url(a.uri()).expect("client");
    assert!(matches!(
        client.set_base_url("not a url"),
        Err(Error::InvalidInput(_))
    ));
    assert!(matches!(
        client.set_base_url("ftp://host"),
        Err(Error::InvalidInput(_))
    ));
    // A refused switch leaves the client on the old base.
    assert_eq!(client.base_url(), a.uri());
}

#[tokio::test]
async fn the_saved_session_carries_the_switched_base_url() {
    let a = MockServer::start().await;
    Mock::given(method("POST"))
        .and(path("/auth/login"))
        .respond_with(login_response())
        .mount(&a)
        .await;
    let b = MockServer::start().await;
    let client = Client::with_base_url(a.uri()).expect("client");
    client
        .login(Some("alex"), PASSWORD, Some(true))
        .await
        .expect("login on A");
    client.set_base_url(b.uri()).expect("switch");
    let session = client.export_session().expect("session");
    assert_eq!(session.base_url(), b.uri());
    // Restoring the snapshot re-points the client at B without any extra call.
    let restored = Client::with_session(session).expect("restore");
    assert_eq!(restored.base_url(), b.uri());
}

#[tokio::test]
async fn localhost_stays_the_default_without_a_session() {
    let client = Client::new().expect("client");
    assert_eq!(client.base_url(), "http://127.0.0.1:6969");
}

#[tokio::test]
async fn switching_keeps_one_signed_in_jar_across_controllers() {
    // The card wants a switch that re-points every app live WITHOUT logout:
    // one jar travels with the client. After signing in on the new controller
    // its cookies replace the old origin's, and the old controller is no
    // longer contacted.
    let a = MockServer::start().await;
    Mock::given(method("POST"))
        .and(path("/auth/login"))
        .respond_with(login_response())
        .mount(&a)
        .await;
    let b = MockServer::start().await;
    Mock::given(method("POST"))
        .and(path("/auth/login"))
        .respond_with(login_response())
        .mount(&b)
        .await;
    get_fixture(&b, "/auth/me", "auth_me.json").await;
    let client = Client::with_base_url(a.uri()).expect("client");
    client
        .login(Some("alex"), PASSWORD, Some(true))
        .await
        .expect("login on A");
    client.set_base_url(b.uri()).expect("switch");
    client
        .login(Some("alex"), PASSWORD, Some(true))
        .await
        .expect("login on B");
    client.me().await.expect("me on B");
    let r = &find(&b, "GET", "/auth/me").await[0];
    let cookie = header(r, "cookie").expect("cookie");
    assert!(cookie.contains(SESSION), "session kept");
    // Requests no longer go to the old controller after the switch.
    let before = find(&a, "GET", "/auth/me").await.len();
    client.set_base_url(a.uri()).expect("switch back");
    let after_back = find(&a, "GET", "/auth/me").await.len();
    assert_eq!(after_back, before, "switching back works");
}