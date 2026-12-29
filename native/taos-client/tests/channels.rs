// SPDX-License-Identifier: AGPL-3.0-or-later
//! Channels. Answers are copied from `tinyagentos/routes/channels.py`,
//! `channels.py`, `routes/channel_hub.py` and `routes/secrets.py`. Failure
//! messages are fixed sentences: a dump would print the test token.
mod common;

use common::*;
use taos_client::Error;
use wiremock::matchers::{method, path};
use wiremock::{Mock, ResponseTemplate};

const TOKEN: &str = "tok-NOT-A-TOKEN-5e1b77";

const LIST: &str = r#"[
 {"id":4,"agent_name":"mira","type":"telegram","config":{"bot_token_secret":"tok-NOT-A-TOKEN-5e1b77"},
  "enabled":true,"name":"Telegram","difficulty":"easy","description":"Telegram bot",
  "config_fields":[{"name":"bot_token_secret","label":"Bot Token (from Secrets)","type":"secret-select","required":true}]},
 {"id":5,"agent_name":"scout","type":"email","config":{"smtp_port":587},"enabled":false}]"#;

const TYPES: &str = r#"{"web-chat":{"name":"Web Chat","difficulty":"easy","description":"Built in","config_fields":[]},
 "email":{"name":"Email","difficulty":"easy","description":"Send and receive","config_fields":[
  {"name":"smtp_port","label":"SMTP Port","type":"number","required":true,"default":587}]}}"#;

#[tokio::test]
async fn answers_parse_and_nothing_dumps_a_config_value() {
    let (server, client) = signed_in().await;
    mount(&server, "GET", "/api/channels", LIST).await;
    mount(&server, "GET", "/api/channels/types", TYPES).await;
    mount(
        &server,
        "GET",
        "/api/channel-hub/status",
        r#"{"connectors":{"telegram:mira":{"platform":"telegram","agent":"mira"}},"adapters":{},
            "channel_assignments":{"telegram:tok-NOT-A-TOKEN-5e1b77":"mira"}}"#,
    )
    .await;
    mount(
        &server,
        "GET",
        "/api/secrets",
        r#"[{"id":1,"name":"tg-bot","category":"channel","value":"***","agents":["mira"]}]"#,
    )
    .await;
    let c = client.channels();
    let list = c.list().await.expect("list");
    assert_eq!(list.len(), 2);
    assert_eq!((list[0].id, list[0].enabled), (4, true));
    assert_eq!(list[1].kind, "email");
    assert_eq!(list[1].config["smtp_port"], 587);
    let dump = format!("{list:?} {list:#?}");
    assert!(!dump.contains(TOKEN), "a config value was printed");

    let kinds = c.kinds().await.expect("kinds");
    let email = kinds.iter().find(|k| k.id == "email").expect("email");
    assert_eq!(email.name, "Email");
    assert!(email.fields[0].required);
    assert_eq!(email.fields[0].kind, "number");
    assert_eq!(email.fields[0].default, Some(587.into()));

    let live = c.live().await.expect("live");
    assert_eq!(live.len(), 1);
    assert_eq!((live[0].platform.as_str(), live[0].agent.as_str()), ("telegram", "mira"));
    assert!(!format!("{live:?}").contains(TOKEN), "an assignment was kept");

    assert_eq!(c.secret_names().await.expect("names"), ["tg-bot"]);
}

#[tokio::test]
async fn an_answer_without_connectors_is_not_read_as_nothing_running() {
    let (server, client) = signed_in().await;
    mount(&server, "GET", "/api/channel-hub/status", r#"{"adapters":{}}"#).await;
    assert!(matches!(client.channels().live().await, Err(Error::Decode { .. })));
}

#[tokio::test]
async fn every_change_uses_its_route_and_body() {
    let (server, client) = signed_in().await;
    mount(&server, "POST", "/api/secrets", r#"{"id":2,"status":"created"}"#).await;
    mount(&server, "DELETE", "/api/secrets/channel-telegram-mira", r#"{"status":"deleted"}"#).await;
    mount(&server, "POST", "/api/channels", r#"{"id":9,"status":"added"}"#).await;
    mount(&server, "POST", "/api/channels/9/toggle", r#"{"status":"toggled","enabled":false}"#).await;
    mount(&server, "DELETE", "/api/channels/mira/web-chat", r#"{"status":"removed"}"#).await;
    let c = client.channels();
    c.create_secret("channel-telegram-mira", TOKEN)
        .await
        .expect("secret");
    c.delete_secret("channel-telegram-mira").await.expect("delete secret");
    let mut config = serde_json::Map::new();
    config.insert("bot_token_secret".into(), "channel-telegram-mira".into());
    assert_eq!(c.add("mira", "telegram", &config).await.expect("add"), 9);
    c.set_enabled(9, false).await.expect("off");
    c.remove("mira", "web-chat").await.expect("remove");

    let sent = find(&server, "POST", "/api/secrets").await;
    let body: serde_json::Value = serde_json::from_slice(&sent[0].body).expect("json");
    assert!(body["value"] == TOKEN, "the token was not sent");
    assert_eq!(body["name"], "channel-telegram-mira");
    assert_eq!(body["category"], "tokens");
    assert!(
        body.get("agents").is_none(),
        "a grant lets the agent's owner read the token back"
    );
    let toggle = find(&server, "POST", "/api/channels/9/toggle").await;
    assert_eq!(toggle[0].body, br#"{"enabled":false}"#);
}

#[tokio::test]
async fn a_refused_token_leaves_no_server_text_and_bad_names_stay_home() {
    let (server, client) = signed_in().await;
    Mock::given(method("POST"))
        .and(path("/api/secrets"))
        .respond_with(ResponseTemplate::new(400).set_body_raw(
            format!(r#"{{"error":"bad value {TOKEN}"}}"#),
            "application/json",
        ))
        .mount(&server)
        .await;
    let c = client.channels();
    let refused = c.create_secret("n", TOKEN).await.expect_err("refused");
    let said = format!("{refused} {refused:?}");
    assert!(!said.contains(TOKEN), "the token came back in an error");
    assert!(matches!(c.remove("..", "email").await, Err(Error::InvalidInput(_))));
    assert!(matches!(c.create_secret("n", "").await, Err(Error::InvalidInput(_))));
}
