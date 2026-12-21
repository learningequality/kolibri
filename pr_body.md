## Summary

Pins `postMessage` target origins and validates `event.origin` on both ends of the `kolibri-sandbox` message bridge instead of using wildcard `'*'` and accepting messages from any origin.

**Changes:**
- `packages/kolibri-sandbox/src/mediator.js`: Added `targetOrigin` (defaulting to `window.location.origin`) and `allowedOrigins` options to `Mediator`. Replaced all `'*'` `postMessage` targets in `sendLocalMessage`, `sendMessage`, and `request`, and filtered incoming events in `handleMessage` against `allowedOrigins` when configured.
- `packages/kolibri-sandbox/src/mainClient.js`, `packages/kolibri/composables/internal/useSandbox.js`, `kolibri/plugins/learn/frontend/views/ChannelRenderer/CustomContentRenderer.vue`: Pass `urls.zipContentOrigin()` as `targetOrigin` to `MainClient`, which configures its mediator to only accept messages from and post to that origin.
- `packages/kolibri/urls.js`, `packages/kolibri-sandbox/src/iframe.js`, `packages/kolibri-sandbox/src/iframeClient.js`: Append Kolibri's `window.location.origin` as the `origin` query parameter on `urls.sandbox()`, read and validate it in `iframe.js` / `SandboxEnvironment`, restrict `SandboxEnvironment.mediator` to the Kolibri origin and the sandbox's own origin (for the nested content frame), and restrict `SandboxEnvironment.hostMediator` to the Kolibri origin only.
- Updated existing unit tests and added origin-filtering and `targetOrigin` coverage in `mediator.spec.js`, `mainClient.spec.js`, `iframeClient.spec.js`, `useSandbox.spec.js`, and `CustomContentRenderer.spec.js`.

## References

Closes #16152

## Reviewer guidance

- Ran `kolibri-format` on all 15 modified files (0 errors, 0 warnings).
- Ran Jest across all 25 sandbox, viewer, URL, and handler test suites (`packages/kolibri-sandbox/test/`, `useSandbox.spec.js`, `SandboxedContentViewer.spec.js`, `urls.spec.js`, `CustomContentRenderer.spec.js`, and the `html5_viewer`, `h5p_viewer`, and `bloompub_viewer` sandbox handler specs): 765/765 tests passed.
- To test manually, run Kolibri with zipcontent on a separate port and open an HTML5 app, an H5P resource, and a custom channel to confirm they load, receive user data, and save progress, while messages dispatched from another origin are ignored.

## AI usage

I used an AI coding assistant to trace the `kolibri-sandbox` callers and draft the initial origin-filtering changes and Jest test cases. I reviewed how `urls.zipContentOrigin()`, `SandboxEnvironment.mediator`, and `hostMediator` interact with the nested content frame, kept `allowedOrigins` optional on `Mediator` to match the existing `source` pattern so unrelated shim tests continue to work under jsdom, edited the diff and tests, and verified everything passes with `kolibri-format` and Jest.