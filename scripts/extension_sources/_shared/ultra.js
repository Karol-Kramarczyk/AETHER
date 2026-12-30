    // Shared by the Ultra extensions: messages to AETHER and texts in the language of the interface.
    const $ = (id) => document.getElementById(id);
    const el = (tag, props = {}, ...children) => {
      const node = Object.assign(document.createElement(tag), props);
      node.append(...children);
      return node;
    };
    let lang = "pl";
    const t = (key, ...values) => {
      const text = (TEXT[lang] || TEXT.pl)[key] ?? key;
      return values.reduce((done, value, index) => done.replaceAll(`{${index}}`, value), text);
    };
    const aether = (() => {
      const waiting = new Map();
      let count = 0;
      let saving = 0;
      const post = (type, payload, requestId) =>
        parent.postMessage({ type: `aether:ext:${type}`, extensionId: EXTENSION_ID, payload, requestId }, "*");
      addEventListener("message", (event) => {
        const data = event.data;
        if (event.source !== parent || !data || typeof data !== "object") return;
        if (data.type === "aether:host:init") {
          lang = data.lang === "en" ? "en" : "pl";
          document.documentElement.lang = lang;
          document.documentElement.dataset.theme = data.theme || "";
          for (const node of document.querySelectorAll("[data-t]")) node.textContent = t(node.dataset.t);
          for (const node of document.querySelectorAll("[data-label]")) {
            node.setAttribute("aria-label", t(node.dataset.label));
            if ("placeholder" in node) node.placeholder = t(node.dataset.label);
          }
          start(data.state && typeof data.state === "object" ? data.state : {}, data);
        } else if (data.type === "aether:host:action_result" && waiting.has(data.requestId)) {
          const { resolve, reject } = waiting.get(data.requestId);
          waiting.delete(data.requestId);
          if (data.ok) resolve(data.result);
          else reject(new Error(data.error || t("failed")));
        }
      });
      return {
        ready: () => post("ready"),
        /** Something only AETHER may do. It describes the action itself and asks the user where needed. */
        act: (action, args = {}) =>
          new Promise((resolve, reject) => {
            waiting.set(++count, { resolve, reject });
            post("host_action", { action, args }, count);
          }),
        save: (state) => {
          clearTimeout(saving);
          saving = setTimeout(() => post("save_state", { state }), 300);
        },
        chat: (prompt) => post("send_to_chat", { prompt: prompt.slice(0, 1000) }),
      };
    })();
    const say = (text, kind = "") => {
      $("status").textContent = text;
      $("status").dataset.kind = kind;
    };
