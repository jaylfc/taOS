# UnifiedPush distributor endpoint (operators)

This is controller configuration, so it lives here rather than in the agent manual (the compiled manual has a size cap so it fits small context windows).

Android devices receive notifications through a UnifiedPush distributor. To use a real distributor instead of dropping pushes, set the `TAOS_UNIFIEDPUSH_DISTRIBUTOR` environment variable to the distributor's endpoint URL before starting the controller:

```
TAOS_UNIFIEDPUSH_DISTRIBUTOR=https://push.example.com/distributor
```

When set, `create_app` installs `HttpUnifiedPushSender` on `app.state.unifiedpush_sender`, carrying the configured distributor endpoint, so notifications route to Android devices via the guarded HTTP client (the same SSRF-validated client used elsewhere in taOS). Loopback is refused; RFC1918 LAN addresses are allowed for self-hosted distributors; CGNAT and link-local addresses are always blocked.

When unset (the default), `app.state.unifiedpush_sender` is `NullUnifiedPushSender`: pushes are logged and dropped. No push provider is added by this change, and `HttpUnifiedPushSender.send()` validation is unchanged.
