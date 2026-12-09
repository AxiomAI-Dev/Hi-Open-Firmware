"use strict";

const $ = (id) => document.getElementById(id);
const pages = {home: "Resumen", cfs: "Simulador CFS", monitor: "Monitor RS485", recovery: "Recovery Lab", tests: "Centro de pruebas", klippy: "Klippy Lab"};
const labels = {
  ready: "Disponible", paused: "En pausa", disconnected: "Desconectado", shutdown: "Enclavado",
  idle: "En espera", running: "En curso", done: "Terminada", blocked: "Bloqueada",
  failed: "Fallida", cancelled: "Cancelada", stopped: "Parada enclavada", finished: "Respuesta recibida",
  "native-no-reply": "Sin respuesta",
  pending: "Pendiente", unknown: "Desconocido", empty: "Vacía", present: "Con filamento",
  select: "Selección", cut: "Corte", retract: "Retracción", feed: "Alimentación",
  prime: "Avance", purge: "Purga", insert: "Insertar", remove: "Retirar", load: "Carga", unload: "Descarga",
  change: "Cambio", selected: "Ranura seleccionada", "cut-complete": "Corte confirmado",
  "path-clear": "Ruta despejada", "at-toolhead": "Llegada al cabezal", primed: "Avance confirmado",
  purged: "Purga confirmada", timeout: "Plazo vencido", interrupted: "Interrupción",
  "unexpected-response": "Respuesta inesperada", jam: "Atasco", "sensor-conflict": "Sensores contradictorios",
  "safety-stop": "Parada de seguridad", recovered: "Recuperada", "slot-empty": "Ranura vacía",
  "unexpected-toolhead-state": "Estado del cabezal inesperado", "ambiguous-confirmation": "Confirmación ambigua",
};
const lang = (value) => labels[value] ?? value;
const date = (stamp) => new Date(stamp).toLocaleString("es-CL");
let page = "home", cfs, monitor, recovery, tests, boot;
let monitorMode = "live", selectedRun = 0, selectedFrame = 0;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}
function put(id, text) { $(id).textContent = text ?? "—"; }
function msg(error) {
  $("message").hidden = !error;
  put("message", error?.message);
}
function options(id, data) {
  const select = $(id), value = select.value;
  select.replaceChildren(...data.map(([key, text]) => {
    const opt = node("option", text); opt.value = key; return opt;
  }));
  if (data.some(([key]) => key === value)) select.value = value;
}
async function api(name, data) {
  const response = await fetch("/api/" + name, data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json", "X-Hi-Open-Lab": "1"},
    body: JSON.stringify(data),
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "Error del laboratorio");
  return body;
}
function overview(value) {
  put("hardware", value.hardware); put("family", value.family); put("official", value.official);
  put("revision", value.revision); put("version", value.cfs);
  const latest = value.tests.runs.find((run) => run.suite === "Proyecto");
  put("total", latest?.passed ?? "Sin ejecución");
  put("test-reference", latest ? date(latest.at) + " · Código " + latest.code : "Ejecuta la suite Proyecto en el centro de pruebas");
  $("activity").replaceChildren(...(value.activity.length ? value.activity.map((row) =>
    node("li", date(row.at) + " · " + (pages[row.module] || row.module) + " · " + lang(row.action))) :
    [node("li", "Sin operaciones en esta sesión")]));
}
function cfsView(value) {
  cfs = value;
  put("cfs-phase", lang(value.phase) + " · " + lang(value.bus));
  $("head").value = value.head;
  put("command", value.command ? "#" + value.command.token + " · " + lang(value.command.step) + " · " + value.command.slot : "Sin paso activo");
  for (const action of ["confirm", "jam", "conflict"]) {
    document.querySelector('[data-act="' + action + '"]').disabled = !value.command;
  }
  document.querySelector('[data-act="native-sample"]').disabled = !value.sample_available;
  const feedback = value.sample_feedback;
  put("sample-feedback", feedback ?
    lang(feedback.reason) + " · " + feedback.caller + " · El paso sigue activo" :
    "Disponible durante el paso de alimentación. La muestra solo aporta diagnóstico.");
  $("cfs-evidence").replaceChildren(...value.evidence.map((row) => {
    const tr = node("tr"); tr.append(...row.map((cell) => node("td", cell))); return tr;
  }));
  $("slots").replaceChildren(...Object.entries(value.slots).map(([slot, state]) => {
    const card = node("article", null, "slot" + (value.selected === slot ? " chosen" : ""));
    card.append(node("div", null, "spool " + state), node("strong", "Ranura " + slot), node("small", lang(state)));
    for (const action of ["select", state === "present" ? "remove" : "insert"]) {
      const button = node("button", lang(action)); button.dataset.act = action; button.dataset.slot = slot;
      button.setAttribute("aria-label", lang(action) + " en ranura " + slot); card.append(button);
    }
    return card;
  }));
  $("cfs-log").replaceChildren(...value.diagnostics.toReversed().map((d) =>
    node("li", [lang(d.phase), lang(d.reason), d.command ? "#" + d.command.token + " · " + d.command.slot : ""].filter(Boolean).join(" / "))));
}
function showFrame(row) {
  const parent = $("inspector");
  parent.replaceChildren();
  if (!row) return void parent.append(node("p", "Selecciona una trama."));
  parent.append(node("p", [row.direction, row.kind, row.address && "Dirección 0x" + row.address,
    row.function && "Función 0x" + row.function].filter(Boolean).join(" · ")));
  if (row.error) parent.append(node("p", row.error));
  if (row.raw) parent.append(node("pre", row.raw));
  if (row.crc) {
    const correct = row.crc === row.calculated;
    const crc = node("p", "CRC recibido " + row.crc + " · calculado " + row.calculated);
    if (correct) crc.className = "byte confirmado";
    parent.append(crc);
  }
  const rowBytes = node("div", null, "bytes");
  for (const field of row.fields || []) {
    const chip = node("div", field.position + " · " + field.hex + " · " + field.name, "byte " + field.evidence);
    chip.title = field.evidence + " · " + field.detail; rowBytes.append(chip);
  }
  if (row.fields) {
    parent.append(node("p", "Envoltura y CRC verificados · ámbar: proyección parcial · gris: campo opaco"), rowBytes);
  }
  if (row.decoded) parent.append(node("pre", JSON.stringify(row.decoded, null, 2)));
  if (row.observation) parent.append(node("p", "Observación pasiva: " + row.observation));
}
function monitorView(value) {
  monitor = value;
  put("bus", value.session ? lang(value.session.state) + " · " + lang(value.state?.state ?? (value.steer_periodic ? "Periódica" : "—")) +
      " · cola " + value.session.pending + " · reintentos " + value.retries + " · inválidas " + value.session.invalid_responses : "Sin consulta");
  const steerLive = Boolean(value.steer) && monitorMode === "live";
  document.querySelector('[data-act="advance"]').textContent = value.steer_periodic ?
    "Avanzar 5,025 s" : "Avanzar 25 ms";
  document.querySelector('[data-act="cancel-steer"]').hidden = !steerLive ||
    (!value.steer_periodic && value.state?.state !== "pending");
  $("steer-scope").hidden = !steerLive;
  put("steer-scope", "Solicitudes cotejadas con el ELF .79. Las respuestas son sintéticas y el payload se conserva opaco." +
    (value.companion ? " CFS " + lang(value.companion.state) + "." : "") +
    (value.steer_periodic ? " Último ACK periódico válido: " + (value.steer.state ? "sí" : "sin confirmar") + "." : ""));
  const rack = monitorMode === "live" ? value.rack : null;
  $("rack-evidence").hidden = !rack;
  if (rack) {
    put("rack-result", "Lectura RFID: " + lang(rack.read.state) +
      ". Solicitud verificada en QEMU tras auto_addr:start simulado. Respuesta del rack sin confirmar.");
    put("rack-plan", "Plan numérico F018: " + rack.plan.segments.join(" + ") + " mm y " +
      rack.plan.clean_calls + " limpiezas. Estado y valores de referencia sin actuación.");
    put("rack-status", JSON.stringify({estado_inicial: rack.initial_status,
      valores_configurados_sin_catalogo: rack.fallback}, null, 2));
  }
  const slider = $("replay-range");
  slider.max = value.replay.length;
  slider.disabled = !value.replay.length;
  put("replay-position", slider.value + " / " + slider.max);
  const rows = monitorMode === "replay" ? value.replay.slice(0, Number(slider.value)) : value.rows;
  $("frames").replaceChildren(...rows.slice(-250).map((row, index) => {
    const tr = node("tr");
    tr.append(...[row.at.toFixed(3), row.direction, row.function || "—", row.raw || "—"].map((item) => node("td", item, "mono")));
    const cell = node("td"), button = node("button", row.error || row.kind);
    button.dataset.frame = Math.max(0, rows.length - 250) + index;
    cell.append(button); tr.append(cell); return tr;
  }));
  if (!rows[selectedFrame]) selectedFrame = Math.max(0, rows.length - 1);
  showFrame(rows[selectedFrame]);
}
function recoveryView(value) {
  recovery = value;
  const metrics = [["Lado virtual activo", value.active], ["Línea base íntegra", value.matches ? "Coincide" : "Diferente"],
    ["Calibraciones del modelo", value.calibrations ? "Conservadas" : "Diferentes"], ["Particiones lógicas", Object.keys(value.partitions).length]];
  $("recovery-status").replaceChildren(...metrics.map(([label, value]) => {
    const card = node("article"); card.append(node("small", label), node("strong", value)); return card;
  }));
  const names = {install:"Instalación virtual", restore:"Restauración", "boot-fail":"Arranque fallido",
    "power-cut":"Corte de energía", "bad-image":"Imagen corrupta", corrupt:"Corrupción virtual", boot:"Arranque",
    "restore-cut":"Interrupción de restauración", reset:"Modelo reiniciado"};
  put("recovery-last", value.last ? names[value.last.action] + " · " + (value.last.ok ? "Completado" : value.last.detail) : "Línea base virtual disponible.");
  put("vault", value.vault ? "Bóveda local configurada." : "Para verificar una copia, inicia con --vault y selecciona una bóveda local.");
  $("verify-backup").disabled = !value.vault;
  options("image", value.images.map((name) => [name, name]));
  $("partitions").replaceChildren(...Object.entries(value.partitions).map(([key, bytes]) =>
    node("span", key + " · " + (bytes / 1024).toLocaleString("es-CL") + " KiB")));
  $("hashes").replaceChildren(...Object.entries(value.hashes).map(([region, hash]) => {
    const tr = node("tr"); tr.append(node("td", region), node("td", hash, "mono"), node("td", value.baseline[region], "mono")); return tr;
  }));
}
function testView(value) {
  tests = value;
  options("suite", value.suites.map((name) => [name, name]));
  put("test-active", value.active ? "Ejecutando " + value.active : "Sin ejecución en curso");
  document.querySelector('[data-act="test"]').disabled = Boolean(value.active);
  $("runs").replaceChildren(...value.runs.map((run, index) => {
    const tr = node("tr"), cell = node("td"), button = node("button", run.suite + " · " + date(run.at));
    button.dataset.run = index; cell.append(button); tr.append(cell);
    for (const item of [run.duration + " s", run.passed ?? "—", run.failed ?? "—", run.code]) tr.append(node("td", item));
    return tr;
  }));
  const selected = value.runs[selectedRun], chart = $("run-chart");
  chart.replaceChildren();
  chart.hidden = !Number.isInteger(selected?.passed) || !Number.isInteger(selected?.failed);
  if (!chart.hidden) {
    const meter = node("meter");
    meter.min = 0; meter.max = Math.max(1, selected.passed + selected.failed);
    meter.low = meter.max * .8; meter.high = meter.max; meter.optimum = meter.max;
    meter.value = selected.passed; meter.setAttribute("aria-label", "Pruebas superadas");
    chart.append(node("small", selected.passed + " superadas · " + selected.failed + " fallidas"), meter);
  }
  if (selected?.differential) {
    const result = selected.differential;
    chart.hidden = false;
    const rejected = result.invalid_parameter_checks ?? result.invalid_slot_checks;
    chart.append(node("small", result.matching_call_cases + " llamadas coincidentes · " +
      result.matching_synthetic_replies + " respuestas cotejadas · " + rejected + " rechazos cotejados"));
    if (result.matching_transport_envelopes != null) {
      chart.append(node("small", result.matching_transport_envelopes + " solicitudes lógicas · " +
        result.intentional_ack_differences + " diferencia intencional de ACK"));
    }
  }
  if (selected?.steer_differential) {
    const result = selected.steer_differential;
    chart.hidden = false;
    chart.append(node("small", result.native_read_cases + " lecturas nativas · " +
      result.parser_labels + " etiquetas cotejadas · " + result.matching_poll_projections + " estados de sondeo coincidentes"));
  }
  if (selected?.rack_differential) {
    const result = selected.rack_differential;
    chart.hidden = false;
    chart.append(node("small", result.matching_status_cases + " proyecciones de estado · " +
      result.matching_fallback_cases + " fallbacks · " + result.matching_purge_plans + " planes cotejados"));
  }
  put("run-output", selected?.output || "No hay ejecuciones seleccionadas.");
}
const mcuScenarios = {identify: "Identificación", incomplete: "Diccionario incompleto",
  incompatible: "Diccionario incompatible", crc: "CRC incorrecto", sequence: "Secuencia inesperada",
  truncated: "Trama truncada", silent: "Sin respuesta", delay: "Retardo", loss: "Pérdida de enlace", shutdown: "Apagado"};
function mcuView(data, stock) {
  $("mcu-report").hidden = !data;
  if (!data) return;
  const dictionary = data.dictionary;
  const stages = (stock.events || []).filter(({kind, name}) => kind === "stage" && name.startsWith("mcu-main"));
  const labels = {"mcu-main-guest-pty": "PTY abierto", "mcu-main-dictionary-accepted": "Diccionario aceptado",
    "mcu-main-identify-returned": "Identificación principal terminada",
    "mcu-main-session-timeout": "Sesión agotada por Klippy"};
  const states = {waiting: "En espera", identifying: "Identificando",
    "dictionary-sent": "Fin del diccionario enviado", "clock-sync": "Sincronización de reloj",
    "link-lost": "Enlace perdido", shutdown: "Apagada"};
  put("mcu-state", [mcuScenarios[data.scenario], states[data.state], labels[stages.at(-1)?.name]].filter(Boolean).join(" · "));
  const blocked = (stock.events || []).find(({kind, path}) => kind === "blocked-io" && path?.startsWith("/dev/"));
  put("mcu-next", blocked ? "Siguiente enlace bloqueado en el huésped · " + blocked.path : stock.message);
  put("mcu-dictionary", [
    dictionary.path, dictionary.version, dictionary.mcu,
    "SHA-256 " + dictionary.sha256,
    dictionary.commands + " comandos · " + dictionary.responses + " respuestas · " + dictionary.bytes + " bytes comprimidos",
    data.dictionary_modified ? "Fuente oficial modificada para el escenario de rechazo."
      : "Fuente del escenario: diccionario oficial sin modificación.",
    stages.some((stage) => stage.official_match === true) ? "Klippy reconstruyó el JSON con SHA-256 coincidente." : "",
    "", ...(data.contracts || []),
  ].join("\n"));
  put("mcu-trace", data.trace.map((row) => [
    row.at.toFixed(3), row.kind, row.message, row.offset === undefined || row.offset === null ? "" : "offset=" + row.offset,
    row.bytes === undefined ? "" : "bytes=" + row.bytes, row.sequence === undefined ? "" : "seq=" + row.sequence,
    row.reason, row.raw,
  ].filter((part) => part !== "" && part !== undefined).join(" · ")).join("\n"));
}
function bootView(value) {
  const active = ["preparing", "running", "adapters", "stopping"].includes(value.current.status);
  const statuses = {preparing: "Preparando imagen efímera", running: "QEMU activo",
    adapters: "Ejecutando adaptadores", stopping: "Deteniendo", complete: "Finalizada",
    blocked: "Bloqueo de arranque", failed: "Error de ejecución", cancelled: "Cancelada", idle: "En espera"};
  const modeName = {original: "Original", hybrid: "Hi Open Hybrid", mcu: "MCU virtual F018"};
  const selected = $("boot-mode").value;
  const report = value.reports[selected];
  $("mcu-scenario-label").hidden = selected !== "mcu";
  options("mcu-scenario", (value.mcu_scenarios || []).map((mode) => [mode, mcuScenarios[mode]]));
  const stock = report?.stock;
  $("boot-start").disabled = active;
  $("boot-stop").disabled = !active || value.current.status === "stopping";
  put("boot-active", statuses[value.current.status]);
  $("boot-compare").replaceChildren(...Object.keys(modeName).map((mode) => {
    const run = value.reports[mode], native = run?.stock, row = node("tr");
    for (const cell of [modeName[mode], statuses[run?.status] || "Sin ejecución",
      native?.klippy_state || "—", native?.config_validated ? "Validada" : native?.config_loaded ? "Leída" : "—",
      native?.objects?.length ?? "—", run?.status === "complete" ? "Sí" : native ? "Sin ready verificado" : "—"]) {
      row.append(node("td", cell));
    }
    return row;
  }));
  const facets = {rootfs: "imagen", state: "estado", validated: "validación", sections: "secciones",
    objects: "objetos", milestones: "hitos"};
  const delta = Object.entries(value.comparison || {});
  const match = delta.filter(([, same]) => same).map(([key]) => facets[key]);
  const mismatch = delta.filter(([, same]) => !same).map(([key]) => facets[key]);
  put("boot-delta", delta.length ? [
    match.length ? "Coinciden " + match.join(", ") + "." : "",
    mismatch.length ? "Difieren " + mismatch.join(", ") + "." : "",
  ].filter(Boolean).join(" ") : "Ejecuta ambos modos para cotejar sus resultados.");
  const events = stock?.events || [];
  const eventLine = (event) => [event.tick ?? "", event.kind, event.name, event.target, event.path, event.error,
    event.wake === undefined ? undefined : "wake=" + event.wake, event.message || event.detail]
    .filter((value) => value !== undefined && value !== "").join(" · ");
  const milestones = events.filter((event) => ["stage", "printer-event", "state", "module-error",
    "callback-error", "stock-log", "blocked-io"].includes(event.kind)).map(eventLine);
  const error = report?.error || stock?.error;
  if (error) milestones.push(error.type + " · " + error.detail);
  const objects = (stock?.objects || []).map(({name, owner}) => name + " · " + owner + " · imagen oficial");
  const opened = (report?.open?.stages || []).map((stage) => {
    const result = stage.rack?.read || stage.result;
    const outcome = result.exact_reply === undefined ? lang(result.transport === "timeout" ? "timeout" : result.state)
      : result.exact_reply ? "Respuesta exacta" : "Respuesta distinta";
    return [stage.component, stage.scope, stage.frames + " tramas", outcome,
      stage.companion ? "CFS " + lang(stage.companion.state) : undefined].filter(Boolean).join(" · ");
  });
  if (report?.open) {
    for (const [name, outcome] of Object.entries(report.open.rejects)) opened.push(name + " · " + lang(outcome));
    opened.push("Parada de prueba · " + report.open.stop + " · " + report.open.safety_transmissions + " envíos");
  }
  put("boot-stages", milestones.join("\n") || "Sin eventos registrados para este modo.");
  put("boot-modules", [...opened, ...objects].join("\n") || "Sin módulos registrados para este modo.");
  put("boot-events", events.map(eventLine).join("\n") || "Sin traza registrada.");
  mcuView(stock?.virtual_mcu, stock);
}
const views = {home: overview, cfs: cfsView, monitor: monitorView, recovery: recoveryView, tests: testView, klippy: (value) => { boot = value; bootView(value); }};
async function openPage(id) {
  page = id;
  for (const panel of document.querySelectorAll("[data-page]")) panel.hidden = panel.id !== id;
  for (const button of document.querySelectorAll("nav [data-nav]")) {
    if (button.dataset.nav === id) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  put("section-name", pages[id]); msg(null);
  const result = await api(id === "home" ? "overview" : id);
  if (page === id) views[id](result);
}
async function loadReplay(action, document) {
  const value = await api("monitor", {action, document});
  monitorMode = "replay"; selectedFrame = 0;
  $("replay-range").max = value.replay.length; $("replay-range").value = value.replay.length;
  monitorView(value);
}
function actionData(button) {
  let action = button.dataset.act;
  const data = {action, slot: button.dataset.slot};
  if (action === "start") {
    data.operation = $("operation").value;
    if (data.operation === "change") data.target = $("target").value;
  }
  if (["confirm", "jam", "conflict"].includes(action)) {
    data.action = "signal";
    data.token = cfs.command?.token;
    data.epoch = cfs.epoch;
    data.signal = {jam: "jam", conflict: "sensor-conflict"}[action] || $("signal").value;
    data.head = $("head").value;
  }
  if (action === "native-sample") {
    data.token = cfs.command?.token;
    data.epoch = cfs.epoch;
    data.sample = $("native-sample").value;
  }
  return data;
}
let busy = false;
document.addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button || busy) return;
  busy = true;
  try {
    msg(null);
    const action = button.dataset.act;
    if (button.dataset.nav) await openPage(button.dataset.nav);
    else if (button.dataset.klippy) {
      const data = {action: button.dataset.klippy};
      if (data.action === "start") {
        data.mode = $("boot-mode").value;
        if (data.mode === "mcu") data.scenario = $("mcu-scenario").value;
      }
      views.klippy(await api("klippy", data));
    } else if (button.dataset.frame !== undefined) {
      selectedFrame = Number(button.dataset.frame); monitorView(monitor);
    } else if (button.dataset.run !== undefined) {
      selectedRun = Number(button.dataset.run); testView(tests);
    } else if (button.dataset.rec) recoveryView(await api("recovery", {action: button.dataset.rec}));
    else if (["query", "advance", "cancel-steer"].includes(action)) {
      monitorMode = "live"; selectedFrame = Infinity;
      monitorView(await api("monitor", {action, function: $("function").value, scenario: $("scenario").value, profile: $("profile").value}));
    } else if (action === "example") await loadReplay("example");
    else if (action === "image" || action === "backup") {
      $("recovery-result").hidden = false; put("recovery-result", "Verificando…");
      put("recovery-result", JSON.stringify(await api(action, {name: $("image").value}), null, 2));
    } else if (action === "test") {
      selectedRun = 0; testView(await api("tests", {suite: $("suite").value}));
    } else if (action) cfsView(await api("cfs", actionData(button)));
  } catch (error) {
    msg(error);
    if (["image", "backup"].includes(button.dataset.act)) put("recovery-result", error.message);
  } finally { busy = false; }
});
$("operation").addEventListener("change", () => { $("target-label").hidden = $("operation").value !== "change"; });
$("head").addEventListener("change", async () => {
  // La señal incluye la lectura del cabezal. Entre pasos sólo cambia el sensor simulado.
  try { cfsView(await api("cfs", {action: "head", head: $("head").value})); } catch (error) { msg(error); }
});
$("capture").addEventListener("change", async () => {
  try {
    const file = $("capture").files[0];
    if (!file) return;
    if (file.size > 1_900_000) throw new Error("La captura excede el límite de 1,9 MB");
    await loadReplay("replay", JSON.parse(await file.text())); msg(null);
  } catch (error) { msg(error); }
});
$("replay-range").addEventListener("input", () => {
  monitorMode = "replay"; selectedFrame = Infinity; monitorView(monitor);
});
options("signal", ["selected", "cut-complete", "path-clear", "at-toolhead", "primed", "purged",
  "timeout", "interrupted", "unexpected-response"].map((item) => [item, lang(item)]));
$("boot-mode").addEventListener("change", () => { if (boot) bootView(boot); });
setInterval(async () => {
  if (page !== "klippy" || busy || !["preparing", "running", "adapters", "stopping"].includes(boot?.current.status)) return;
  try {
    const value = await api("klippy");
    if (page === "klippy" && !busy) views.klippy(value);
  } catch (error) { msg(error); }
}, 1000);
setInterval(async () => {
  if (page !== "tests" || busy || !tests?.active) return;
  try { const value = await api("tests"); if (page === "tests" && !busy) testView(value); } catch (error) { msg(error); }
}, 900);
openPage("home").catch(msg);
