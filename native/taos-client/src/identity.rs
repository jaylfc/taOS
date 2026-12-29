//! Which machine a row is about. A newer controller sends these three fields on
//! every such row; an older one sends none, and they are then left out again.

use serde::{Deserialize, Serialize};

/// The fixed id, the present name and whether it is the controller.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize, Default)]
pub struct Identity {
    /// The machine's fixed id.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub device_id: Option<String>,
    /// Its name today, for display.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub device_name: Option<String>,
    /// True for the controller.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub is_controller: Option<bool>,
}

#[cfg(test)]
mod tests {
    use crate::{agents::Agent, models::Worker};

    #[test]
    fn identity_fields_are_passed_on_and_an_old_answer_gains_none() {
        let new =
            r#"{"name":"local","device_id":"dl-1","device_name":"hearth","is_controller":true}"#;
        let w: Worker = serde_json::from_str(new).unwrap();
        let out = serde_json::to_value(&w).unwrap();
        assert_eq!(out["device_id"], "dl-1");
        assert_eq!(out["device_name"], "hearth");
        assert_eq!(out["is_controller"], true);
        let old: Agent = serde_json::from_str(r#"{"name":"scribe"}"#).unwrap();
        let out = serde_json::to_value(&old).unwrap();
        assert!(out.get("device_id").is_none() && out.get("is_controller").is_none());
    }
}
