import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

type Settings = {
  planner_model: string;
  fast_model: string;
  dry_run: boolean;
  action_cap: number;
};

const root = document.querySelector("#app")!;

root.innerHTML = `
  <div class="shell">
    <header>
      <div class="brand">
        <h1>Solus</h1>
        <span>Henlistic · Phase 1 Windows MVP</span>
      </div>
      <div class="pills">
        <div class="pill on" id="dry-pill">Test mode on</div>
        <div class="pill" id="key-pill">No API key</div>
      </div>
    </header>
    <main>
      <section>
        <label for="task">Task</label>
        <textarea id="task" placeholder="Try: open Notepad   or   screenshot"></textarea>
        <div class="row">
          <button id="run">Run task</button>
          <button class="danger" id="stop">Stop</button>
          <button class="secondary" id="shot">Screenshot</button>
        </div>
        <div class="confirm" id="confirm" hidden>
          <p id="confirm-text"></p>
          <div class="row">
            <button id="approve">Approve</button>
            <button class="secondary" id="deny">Deny</button>
          </div>
        </div>
        <div class="plan">
          <strong>Plan</strong>
          <ol id="plan"></ol>
        </div>
      </section>
      <section>
        <div class="settings">
          <strong>Settings</strong>
          <p class="hint">The xAI key is stored in the OS keychain / Windows Credential Manager. It is never written to disk in plain text.</p>
          <div>
            <label for="api-key">xAI API key</label>
            <input id="api-key" type="password" autocomplete="off" placeholder="Paste key, then Save" />
          </div>
          <div>
            <label for="planner">Planner model</label>
            <input id="planner" />
          </div>
          <div>
            <label for="fast">Fast model</label>
            <input id="fast" />
          </div>
          <div>
            <label for="cap">Action cap</label>
            <input id="cap" type="number" min="1" max="200" />
          </div>
          <label class="check"><input id="dry" type="checkbox" checked /> Test mode (show actions without doing them)</label>
          <div class="row">
            <button id="save">Save settings</button>
          </div>
        </div>
        <div class="log" id="log">Waiting for the brain…</div>
      </section>
    </main>
    <footer>
      <span>Esc twice stops everything. No confirmation answer = deny.</span>
      <span id="status">starting</span>
    </footer>
  </div>
`;

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const logEl = $("log");
const planEl = $("plan");
const confirmBox = $("confirm");
let pendingConfirmId: string | null = null;

function appendLog(line: string) {
  if (logEl.textContent === "Waiting for the brain…") logEl.textContent = "";
  logEl.textContent += (logEl.textContent ? "\n" : "") + line;
  logEl.scrollTop = logEl.scrollHeight;
}

function setDry(on: boolean) {
  const pill = $("dry-pill");
  pill.textContent = on ? "Test mode on" : "Live mode";
  pill.className = on ? "pill on" : "pill live";
  ($("dry") as HTMLInputElement).checked = on;
}

async function refreshSettings() {
  const settings = await invoke<Settings>("get_settings");
  ($("planner") as HTMLInputElement).value = settings.planner_model;
  ($("fast") as HTMLInputElement).value = settings.fast_model;
  ($("cap") as HTMLInputElement).value = String(settings.action_cap);
  setDry(settings.dry_run);
  const hasKey = await invoke<boolean>("has_api_key");
  $("key-pill").textContent = hasKey ? "API key in keychain" : "No API key";
}

$("run").onclick = async () => {
  const task = ($("task") as HTMLTextAreaElement).value.trim();
  if (!task) return;
  planEl.innerHTML = "";
  const dry = ($("dry") as HTMLInputElement).checked;
  await invoke("brain_call", { method: "run_task", params: { task, dry_run: dry } });
};

$("stop").onclick = async () => {
  await invoke("stop_all");
};

$("shot").onclick = async () => {
  await invoke("brain_call", { method: "screenshot", params: {} });
};

$("approve").onclick = async () => {
  confirmBox.hidden = true;
  const id = pendingConfirmId;
  pendingConfirmId = null;
  await invoke("brain_call", { method: "confirm", params: { allow: true, id } });
};
$("deny").onclick = async () => {
  confirmBox.hidden = true;
  const id = pendingConfirmId;
  pendingConfirmId = null;
  await invoke("brain_call", { method: "confirm", params: { allow: false, id } });
};

($("dry") as HTMLInputElement).onchange = () => {
  setDry(($("dry") as HTMLInputElement).checked);
};

$("save").onclick = async () => {
  const key = ($("api-key") as HTMLInputElement).value;
  if (key) {
    await invoke("set_api_key", { key });
    ($("api-key") as HTMLInputElement).value = "";
  }
  const settings: Settings = {
    planner_model: ($("planner") as HTMLInputElement).value.trim() || "grok-4.5",
    fast_model: ($("fast") as HTMLInputElement).value.trim() || "grok-4.20-0309-non-reasoning",
    dry_run: ($("dry") as HTMLInputElement).checked,
    action_cap: Number(($("cap") as HTMLInputElement).value || 25),
  };
  await invoke("update_settings", { settings });
  await invoke("brain_call", { method: "save_settings", params: settings });
  await refreshSettings();
  appendLog("settings saved");
};

window.addEventListener("keydown", async (ev) => {
  if (ev.key === "Escape") {
    await invoke("brain_call", { method: "escape", params: {} });
  }
});

await listen<Record<string, unknown>>("solus://event", (event) => {
  const payload = event.payload;
  const kind = String(payload.event || "");
  if (kind === "ready") {
    $("status").textContent = `brain ready · MCP 127.0.0.1:${payload.mcp_port}`;
    appendLog("brain ready");
  } else if (kind === "log") {
    appendLog(String(payload.message || ""));
  } else if (kind === "plan") {
    const steps = (payload.steps as Array<Record<string, unknown>>) || [];
    planEl.innerHTML = steps
      .map((step) => `<li>${String(step.kind)} ${String(step.app || step.target || step.keys || "")}</li>`)
      .join("");
  } else if (kind === "confirm") {
    pendingConfirmId = String(payload.id || "");
    confirmBox.hidden = false;
    $("confirm-text").textContent = `${payload.reason}: ${payload.action}`;
  } else if (kind === "done") {
    pendingConfirmId = null;
    confirmBox.hidden = true;
    appendLog(`done: ${payload.summary}`);
    $("status").textContent = String(payload.summary || "done");
  } else if (kind === "error") {
    appendLog(`error: ${payload.message}`);
  } else if (payload.result) {
    const result = payload.result as Record<string, unknown>;
    if (result.png_b64) appendLog(`screenshot ${result.width}x${result.height} (password fields blacked out)`);
  }
});

await refreshSettings();
