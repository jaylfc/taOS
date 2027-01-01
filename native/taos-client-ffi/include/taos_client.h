// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * taos_client.h: C ABI over the Rust taos-client crate.
 *
 * Hand maintained (cbindgen is not available in the build environment);
 * tests/header.rs fails if a symbol or constant drifts from src/lib.rs.
 * Qt code should not include this directly: use the taosqt library.
 *
 * Model
 *   One callback per client, registered at creation. Requests and streams are
 *   identified by caller-chosen uint64 ids. All strings are UTF-8, NUL
 *   terminated; payloads are JSON. The json pointer given to the callback is
 *   valid only during the call.
 *
 * Threading
 *   The callback runs on a library worker thread, one call at a time, with an
 *   internal lock held. It must copy what it needs, hand it to the UI thread
 *   and return. It must not call any taos_* function (taos_client_free
 *   detects this and refuses; the others would deadlock).
 *
 * Lifetime guarantees
 *   - A request gets exactly one terminal event: TAOS_EV_RESULT or TAOS_EV_FAILED.
 *   - A stream gets TAOS_EV_STREAM_CONNECTED on every (re)connection, then any
 *     number of TAOS_EV_STREAM_EVENT / TAOS_EV_STREAM_RETRYING
 *     and then at most one TAOS_EV_STREAM_ENDED (fatal error).
 *   - After taos_cancel(id) returns, no callback for id is running or will run.
 *   - After taos_client_free returns, no callback is running or will run, so
 *     the user pointer may be freed.
 */
#ifndef TAOS_CLIENT_H
#define TAOS_CLIENT_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Callback event kinds. */
#define TAOS_EV_RESULT 1          /* request done; json = response value */
#define TAOS_EV_FAILED 2          /* request failed; json = error object */
#define TAOS_EV_STREAM_EVENT 3    /* json = {"event","id","data"} */
#define TAOS_EV_STREAM_RETRYING 4 /* connection lost, reconnecting; json = error object */
#define TAOS_EV_STREAM_ENDED 5    /* stream is over (fatal); json = error object */
#define TAOS_EV_STREAM_CONNECTED 6 /* (re)connected: response headers arrived; json = null */

/* Return codes of the taos_* functions. */
#define TAOS_OK 0
#define TAOS_ERR_ARGS 1           /* null or malformed argument */
#define TAOS_ERR_ID_IN_USE 2
#define TAOS_ERR_CLOSED 3
#define TAOS_ERR_INTERNAL 4       /* a panic was caught */
#define TAOS_ERR_IN_CALLBACK 5    /* taos_client_free called from a callback */

/*
 * Error object (json of TAOS_EV_FAILED, _RETRYING, _ENDED):
 *   {"kind": "unauthenticated"|"forbidden"|"not_found"|"conflict"|"rate_limited"|
 *            "validation"|"bad_request"|"http"|"server"|"network"|"decode"|
 *            "stream"|"unsupported"|"invalid_input"|"protocol"|"io"|"internal",
 *    "message": "<the controller's own words, or a transport detail>",
 *    "status": 401,                     (when there was an HTTP status)
 *    "retry_after_ms": 1500,            (rate_limited, when known)
 *    "csrf": true,                      (forbidden)
 *    "fields": [{"location","message"}] (validation)}
 */

typedef struct TaosClient TaosClient;

typedef void (*TaosCallback)(void *user, uint64_t id, int kind, const char *json, size_t len);

typedef struct TaosConfig {
    const char *base_url;       /* required */
    const char *session_json;   /* from taos_session_export, or NULL */
    const char *bearer_token;   /* host-local token, or NULL */
    uint32_t request_timeout_ms;   /* 0 = 30000 */
    uint32_t connect_timeout_ms;   /* 0 = 10000 */
    uint32_t sse_backoff_base_ms;  /* 0 = 500 */
    uint32_t sse_backoff_cap_ms;   /* 0 = 30000 */
    uint32_t sse_idle_timeout_ms;  /* 0 = 60000 */
} TaosConfig;

const char *taos_version(void); /* static, do not free */

/* NULL on failure; then *error_json_out (if non-NULL) is an error object to
 * release with taos_string_free. */
TaosClient *taos_client_new(const TaosConfig *cfg, TaosCallback cb, void *user,
                            char **error_json_out);

/* Abort everything and free. See "Lifetime guarantees". */
int taos_client_free(TaosClient *c);

/*
 * Start an operation. op is one of:
 *   http                     {method, path, query?{}, body?}  -> raw JSON
 *   files.upload             {location, dir, path}  -> {name, path, size, status, stored_as}
 *       location: workspace | agent:<name> | project:<slug> | <shared folder>;
 *       dir: folder inside it ("" = root); path: absolute local file, streamed
 *       from disk. There is no progress: one call, one answer.
 *   files.download           {location, path, dest, overwrite?} -> {bytes, content_type, dest}
 *   http.download            {path, dest, overwrite?}           -> {bytes, content_type, dest}
 *       dest: absolute local file. Written to a temporary file beside it, then
 *       renamed into place. An existing dest is refused ("conflict") unless
 *       overwrite is true. A broken or cancelled transfer leaves dest as it was.
 *       Local file trouble is "io". http.download takes only paths starting
 *       with /api/ (no full URL, no ".."), so the session stays on the controller.
 *   auth.login               {username?, password, remember?} -> {user, needs_onboarding}
 *   auth.pin_login           {username?, pin}
 *   auth.logout | auth.me
 *   notifications.list       {unread_only?}
 *   notifications.mark_read  {id}      notifications.archive {id} -> {outcome}
 *   notifications.mark_all_read -> {marked}   notifications.clear -> {archived, kept}
 *   decisions.list           {status?, project_id?, limit?}
 *   decisions.get | .history {id}
 *   decisions.answer         {id, value?: string|[string], other?, note?}
 *   decisions.add_note       {id, text}
 *   agents.list              {with_owners?} -> [agent], live state applied
 *   agents.directory         {with_owners?, include_hidden?, include_archived?} -> {agents, groups, labels, revision, hidden_count, other_owners_count, unresolved_count, incomplete, fallback?}
 *   agents.get               {name}
 *   agents.act               {name, action: start|stop|restart|pause|resume} -> {ok, message}
 *   agents.taos_agent
 *   dashboard.activity | .loaded_models | .scheduler_stats | .workers | .snapshot
 *   dashboard.scheduler_tasks {limit?}
 *   models.catalog | .workers | .providers | .downloads
 *   providers.types | .list | .test {type, url}
 *   providers.add {name, type, url?, api_key_secret?} -> {status, name, models_source?}
 *   providers.patch {name, patch: {enabled?, auto_manage?, keep_alive_minutes?, url?, api_key_secret?}}
 *   providers.remove {name} | .start {name} | .stop {name, force?}
 *   secrets.create {name, value, description?} | .replace {name, value} | .delete {name}
 *   channels.list | .kinds | .live | .secret_names
 *   channels.secret_create {name, value} | .secret_delete {name}
 *   channels.add {agent, type, config} -> {id} | .set_enabled {id, enabled} | .remove {agent, type}
 *     (`value` is a key: it is sent and never comes back, and a refusal of these two
 *     calls carries no text from the controller)
 *   memory.capabilities | .stats | .catalog_stats | .settings | .settings_schema | .model | .endpoint
 *   memory.sessions_on {date} | .search {query} | .session {id} -> {..., archive_lines}
 *   memory.index {date} or {start_date, end_date} | .rebuild -> [day results]; both can take minutes
 *   memory.set_settings {changes} | .set_model {model} or {clear: true} | .set_endpoint {url}
 *   memory.agent_config {name} | .set_agent_config {name, config} (the whole object is replaced)
 *   routines.list | .presets   (admin only, reads included)
 *   routines.create {name, schedule, command, agent_name?, description?} -> {id}
 *   routines.update {id, patch: {name?, schedule?, command?, description?, enabled?}}
 *   routines.delete {id} | .apply_preset {id, agent_name} -> {tasks_created}
 *   chat.channels {archived?, project_id?} | chat.unread | chat.messages {channel_id, limit?, before?}
 *   chat.send {channel_id, content, thread_id?} | chat.mark_read {channel_id, message_id?}
 *   chat.agents | chat.archived_agents | chat.typing {channel_id} | chat.join {channel_ids}
 *   (stream path /ws/chat is the chat socket, not SSE; see taos-client chat.rs)
 *   models.start_download    {app_id, variant_id}
 *   models.download_progress {download_id}      models.delete {model_id}
 *   calendar.calendars | .create_calendar {body} | .events {start, end} | .event {id}
 *   calendar.create_event {body} | .update_event {id, body} | .move_event {id, body}
 *   calendar.delete_event {id, occurrence?, version?} | .restore_event {id, occurrence?}
 *     (the delete and restore answer is the event itself)
 * The result JSON is the serialised typed result of taos-client.
 */
int taos_call(TaosClient *c, uint64_t id, const char *op, const char *args_json);

/* Reconnecting SSE stream; query_json = {"k":"v"} or NULL. A path ending in
 * /files/watch has no idle timeout and no resume: those routes send nothing
 * while the folder is unchanged. */
int taos_stream_open(TaosClient *c, uint64_t id, const char *path, const char *query_json);

int taos_cancel(TaosClient *c, uint64_t id);

/* Replace or (NULL) remove the bearer token. */
int taos_set_bearer(TaosClient *c, const char *token);
int taos_has_credentials(TaosClient *c);

/* Re-point every request at another controller (Switch controller flow).
   TAOS_ERR_ARGS for a null/malformed/non-http(s) url; the client keeps its
   old base then. */
int taos_set_base_url(TaosClient *c, const char *url);

/* The controller base url every request goes to (no trailing slash). Free
   with taos_string_free. */
char *taos_base_url(TaosClient *c);

/* NULL when there is no cookie session. Contains the live token. */
char *taos_session_export(TaosClient *c);
int taos_session_forget(TaosClient *c);

void taos_string_free(char *s);

#ifdef __cplusplus
}
#endif

#endif /* TAOS_CLIENT_H */
