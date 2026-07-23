/** Contrato del puente nativo usado por el launcher WebView2. */
import assert from "node:assert/strict";
import test from "node:test";
import { HostLibrary } from "../../src/core/storage.js";

test("el selector de carpetas usa el puente de escritorio cuando existe", async () => {
  let listener = null;
  let posted = null;
  let removed = false;
  globalThis.chrome = {
    webview: {
      addEventListener(type, callback) {
        assert.equal(type, "message");
        listener = callback;
      },
      removeEventListener(type, callback) {
        assert.equal(type, "message");
        assert.equal(callback, listener);
        removed = true;
      },
      postMessage(payload) {
        posted = payload;
        queueMicrotask(() => {
          listener({
            data: {
              type: "wn-select-folder-result",
              requestId: payload.requestId,
              path: "D:\\Models",
            },
          });
        });
      },
    },
  };

  try {
    const library = new HostLibrary({ sessionToken: "test-token" });
    const result = await library.selectFolder("D:\\");

    assert.equal(posted.type, "wn-select-folder");
    assert.equal(posted.initialPath, "D:\\");
    assert.deepEqual(result, { path: "D:\\Models" });
    assert.equal(removed, true);
  } finally {
    delete globalThis.chrome;
  }
});
