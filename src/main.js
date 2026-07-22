/**
 * Controlador principal de la interfaz de Whisper Notebook.
 *
 * Este modulo mantiene el estado efimero de la SPA, conecta los controles de
 * index.html y coordina grabacion, transcripcion, biblioteca, utilidades y
 * ajustes. La persistencia concreta se delega a HostLibrary o BrowserLibrary.
 */
import {
  ArrowDown,
  ArrowUp,
  AudioLines,
  AudioWaveform,
  BadgeCheck,
  Bell,
  Captions,
  CircleAlert,
  CircleCheck,
  CircleStop,
  Copy,
  Cloud,
  Cpu,
  Download,
  ExternalLink,
  FileAudio,
  FileAudio2,
  FileCog,
  FileDown,
  FileInput,
  FileText,
  FolderOpen,
  FolderPlus,
  Folder,
  Grid2x2,
  HardDrive,
  Headphones,
  Info,
  KeyRound,
  Library,
  List,
  ListX,
  LoaderCircle,
  Mic,
  Mic2,
  NotebookTabs,
  Package,
  Pause,
  Pencil,
  Play,
  Plus,
  RadioTower,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Settings2,
  SlidersHorizontal,
  Trash2,
  TriangleAlert,
  Upload,
  Wrench,
  X,
  createIcons,
} from "lucide";
import QRCode from "qrcode";
import "./styles.css";
import { AudioRecorder } from "./core/audio-recorder.js";
import { SoundFeedback } from "./core/sound-feedback.js";
import { createLibrary } from "./core/storage.js";
import { createWnfPackage, readWnfPackage } from "./core/wnf.js";
import {
  audioExtension,
  countWords,
  createNoteId,
  defaultNoteTitle,
  downloadBlob,
  downloadUrl,
  formatBytes,
  formatDateTime,
  formatDuration,
  getAudioDuration,
  safeFileStem,
  textBlob,
} from "./core/utils.js";

// Modelos conocidos por la UI. La disponibilidad real se recalcula con el
// estado del host local, pero estas listas permiten poblar selects de respaldo.
const OPENAI_MODELS = ["gpt-4o-mini-transcribe", "gpt-4o-transcribe", "gpt-4o-transcribe-diarize", "whisper-1"];
const FALLBACK_LOCAL_MODELS = ["tiny", "base", "small", "medium", "large-v3"];
const NOTIFICATION_STORAGE_KEY = "whisper-notebook-notifications-v1";

// Registro explicito de iconos Lucide usados por el HTML y por elementos que
// se crean dinamicamente desde JavaScript (toasts, filas, botones, etc.).
const APP_ICONS = {
  ArrowDown,
  ArrowUp,
  AudioLines,
  AudioWaveform,
  BadgeCheck,
  Bell,
  Captions,
  CircleAlert,
  CircleCheck,
  CircleStop,
  Copy,
  Cloud,
  Cpu,
  Download,
  ExternalLink,
  FileAudio,
  FileAudio2,
  FileCog,
  FileDown,
  FileInput,
  FileText,
  FolderOpen,
  FolderPlus,
  Folder,
  Grid2x2,
  HardDrive,
  Headphones,
  Info,
  KeyRound,
  Library,
  List,
  ListX,
  LoaderCircle,
  Mic,
  Mic2,
  NotebookTabs,
  Package,
  Pause,
  Pencil,
  Play,
  Plus,
  RadioTower,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Settings2,
  SlidersHorizontal,
  Trash2,
  TriangleAlert,
  Upload,
  Wrench,
  X,
};

// Mapa central de nodos de interfaz.
// Mantener estos IDs sincronizados con index.html: el resto del archivo evita
// buscar elementos sueltos y trabaja siempre a traves de este objeto.
const ui = {
  appShell: document.querySelector(".app-shell"),
  screens: Array.from(document.querySelectorAll("[data-screen]")),
  navigation: Array.from(document.querySelectorAll("[data-screen-target]")),
  storageModeLabel: document.getElementById("storageModeLabel"),
  storagePathLabel: document.getElementById("storagePathLabel"),
  libraryCount: document.getElementById("libraryCount"),
  providerStatus: document.getElementById("providerStatus"),
  providerStatusText: document.getElementById("providerStatusText"),
  notificationButton: document.getElementById("notificationButton"),
  notificationBadge: document.getElementById("notificationBadge"),
  notificationPanel: document.getElementById("notificationPanel"),
  notificationList: document.getElementById("notificationList"),
  notificationEmpty: document.getElementById("notificationEmpty"),
  clearNotificationsButton: document.getElementById("clearNotificationsButton"),
  recordModeButton: document.getElementById("recordModeButton"),
  uploadModeButton: document.getElementById("uploadModeButton"),
  recorderPanel: document.getElementById("recorderPanel"),
  levelCanvas: document.getElementById("levelCanvas"),
  recordingTimer: document.getElementById("recordingTimer"),
  recorderState: document.getElementById("recorderState"),
  recordButton: document.getElementById("recordButton"),
  pauseButton: document.getElementById("pauseButton"),
  resumeButton: document.getElementById("resumeButton"),
  stopButton: document.getElementById("stopButton"),
  audioDropZone: document.getElementById("audioDropZone"),
  audioFile: document.getElementById("audioFile"),
  audioFileLabel: document.getElementById("audioFileLabel"),
  captureTitle: document.getElementById("captureTitle"),
  captureProvider: document.getElementById("captureProvider"),
  captureModel: document.getElementById("captureModel"),
  captureModelHint: document.getElementById("captureModelHint"),
  transcribeButton: document.getElementById("transcribeButton"),
  transcriptionProgress: document.getElementById("transcriptionProgress"),
  transcriptionProgressLabel: document.getElementById("transcriptionProgressLabel"),
  transcriptionProgressBar: document.getElementById("transcriptionProgressBar"),
  transcriptionProgressDetail: document.getElementById("transcriptionProgressDetail"),
  cancelTranscriptionButton: document.getElementById("cancelTranscriptionButton"),
  copyTranscriptionButton: document.getElementById("copyTranscriptionButton"),
  exportDraftButton: document.getElementById("exportDraftButton"),
  saveLibraryButton: document.getElementById("saveLibraryButton"),
  captureMeta: document.getElementById("captureMeta"),
  captureAudioStrip: document.getElementById("captureAudioStrip"),
  captureAudioPlayer: document.getElementById("captureAudioPlayer"),
  clearAudioButton: document.getElementById("clearAudioButton"),
  transcriptionText: document.getElementById("transcriptionText"),
  transcriptStatus: document.getElementById("transcriptStatus"),
  transcriptWordCount: document.getElementById("transcriptWordCount"),
  librarySearch: document.getElementById("librarySearch"),
  importWnfButton: document.getElementById("importWnfButton"),
  wnfFileInput: document.getElementById("wnfFileInput"),
  newNoteButton: document.getElementById("newNoteButton"),
  libraryListViewButton: document.getElementById("libraryListViewButton"),
  libraryGridViewButton: document.getElementById("libraryGridViewButton"),
  createFolderButton: document.getElementById("createFolderButton"),
  trashViewButton: document.getElementById("trashViewButton"),
  folderContextLabel: document.getElementById("folderContextLabel"),
  folderList: document.getElementById("folderList"),
  noteList: document.getElementById("noteList"),
  emptyLibrary: document.getElementById("emptyLibrary"),
  emptyDetail: document.getElementById("emptyDetail"),
  noteDetailContent: document.getElementById("noteDetailContent"),
  detailTitle: document.getElementById("detailTitle"),
  detailSubtitle: document.getElementById("detailSubtitle"),
  detailDuration: document.getElementById("detailDuration"),
  detailLanguage: document.getElementById("detailLanguage"),
  detailModel: document.getElementById("detailModel"),
  detailSize: document.getElementById("detailSize"),
  detailFolder: document.getElementById("detailFolder"),
  detailAudioPlayer: document.getElementById("detailAudioPlayer"),
  detailTranscript: document.getElementById("detailTranscript"),
  deleteNoteButton: document.getElementById("deleteNoteButton"),
  restoreNoteButton: document.getElementById("restoreNoteButton"),
  exportNoteButton: document.getElementById("exportNoteButton"),
  updateNoteButton: document.getElementById("updateNoteButton"),
  exportAudioButton: document.getElementById("exportAudioButton"),
  exportTextButton: document.getElementById("exportTextButton"),
  openAfterSave: document.getElementById("openAfterSave"),
  confirmDelete: document.getElementById("confirmDelete"),
  trashEnabled: document.getElementById("trashEnabled"),
  notificationHistoryEnabled: document.getElementById("notificationHistoryEnabled"),
  settingsSoundsEnabled: document.getElementById("settingsSoundsEnabled"),
  settingsSoundVolume: document.getElementById("settingsSoundVolume"),
  soundVolumeOutput: document.getElementById("soundVolumeOutput"),
  libraryPathInput: document.getElementById("libraryPathInput"),
  libraryPathStatus: document.getElementById("libraryPathStatus"),
  selectLibraryPathButton: document.getElementById("selectLibraryPathButton"),
  moveLibrary: document.getElementById("moveLibrary"),
  modelPathList: document.getElementById("modelPathList"),
  modelPathInput: document.getElementById("modelPathInput"),
  browseModelPathButton: document.getElementById("browseModelPathButton"),
  addModelPathButton: document.getElementById("addModelPathButton"),
  settingsProvider: document.getElementById("settingsProvider"),
  settingsLanguage: document.getElementById("settingsLanguage"),
  settingsLocalModel: document.getElementById("settingsLocalModel"),
  settingsWhisperCppModel: document.getElementById("settingsWhisperCppModel"),
  settingsLocalDevice: document.getElementById("settingsLocalDevice"),
  settingsComputeType: document.getElementById("settingsComputeType"),
  settingsOpenAIModel: document.getElementById("settingsOpenAIModel"),
  localProviderDot: document.getElementById("localProviderDot"),
  localProviderLabel: document.getElementById("localProviderLabel"),
  openAIProviderDot: document.getElementById("openAIProviderDot"),
  openAIProviderLabel: document.getElementById("openAIProviderLabel"),
  openAIKey: document.getElementById("openAIKey"),
  openAISecretStatus: document.getElementById("openAISecretStatus"),
  saveOpenAIKeyButton: document.getElementById("saveOpenAIKeyButton"),
  verifyOpenAIKeyButton: document.getElementById("verifyOpenAIKeyButton"),
  deleteOpenAIKeyButton: document.getElementById("deleteOpenAIKeyButton"),
  saveSettingsButton: document.getElementById("saveSettingsButton"),
  utilityAudioFile: document.getElementById("utilityAudioFile"),
  utilityFileName: document.getElementById("utilityFileName"),
  utilityFileMeta: document.getElementById("utilityFileMeta"),
  utilityOutputFormat: document.getElementById("utilityOutputFormat"),
  utilityQuality: document.getElementById("utilityQuality"),
  convertAudioButton: document.getElementById("convertAudioButton"),
  utilityProgress: document.getElementById("utilityProgress"),
  utilityProgressLabel: document.getElementById("utilityProgressLabel"),
  utilityProgressBar: document.getElementById("utilityProgressBar"),
  utilityProgressDetail: document.getElementById("utilityProgressDetail"),
  cancelUtilityButton: document.getElementById("cancelUtilityButton"),
  utilityDownload: document.getElementById("utilityDownload"),
  startLanButton: document.getElementById("startLanButton"),
  stopLanButton: document.getElementById("stopLanButton"),
  lanStatusDot: document.getElementById("lanStatusDot"),
  lanAddressPanel: document.getElementById("lanAddressPanel"),
  lanAddress: document.getElementById("lanAddress"),
  lanAccessCode: document.getElementById("lanAccessCode"),
  openLanAddress: document.getElementById("openLanAddress"),
  lanQrImage: document.getElementById("lanQrImage"),
  copyLanAddressButton: document.getElementById("copyLanAddressButton"),
  refreshReceivedButton: document.getElementById("refreshReceivedButton"),
  receivedList: document.getElementById("receivedList"),
  receivedEmpty: document.getElementById("receivedEmpty"),
  receivedUseDialog: document.getElementById("receivedUseDialog"),
  receivedUseForm: document.getElementById("receivedUseForm"),
  receivedUseName: document.getElementById("receivedUseName"),
  receivedUsePreview: document.getElementById("receivedUsePreview"),
  toastRegion: document.getElementById("toastRegion"),
  confirmDialog: document.getElementById("confirmDialog"),
  confirmTitle: document.getElementById("confirmTitle"),
  confirmMessage: document.getElementById("confirmMessage"),
  confirmAcceptButton: document.getElementById("confirmAcceptButton"),
  folderDialog: document.getElementById("folderDialog"),
  folderDialogForm: document.getElementById("folderDialogForm"),
  folderDialogTitle: document.getElementById("folderDialogTitle"),
  folderNameInput: document.getElementById("folderNameInput"),
  folderDialogAcceptButton: document.getElementById("folderDialogAcceptButton"),
};

// Estado vivo de la pantalla. Mezcla recursos de app (biblioteca/config),
// recursos temporales de la sesion (audio, object URLs) y seleccion actual.
const soundFeedback = new SoundFeedback();

const state = {
  library: null,
  config: null,
  notes: [],
  folders: [],
  libraryFolderId: null,
  libraryScope: "library",
  libraryView: "list",
  selectedId: null,
  selectedNote: null,
  inputMode: "record",
  recorder: new AudioRecorder(),
  captureAudio: null,
  captureAudioUrl: null,
  detailAudioSource: null,
  draftId: createNoteId(),
  draftCreatedAt: new Date().toISOString(),
  draftSaved: false,
  modelPaths: [],
  transcriptionController: null,
  transcriptionBusy: false,
  notifications: [],
  notificationUnread: 0,
  utilityFile: null,
  utilityController: null,
  lanStatus: { active: false, files: [] },
  lanRefreshTimer: 0,
  lanQrValue: "",
  receivedSignature: "",
  receivedUseFile: null,
  folderDialogMode: "create",
  folderDialogId: null,
  transcriptMeta: {
    provider: "manual",
    model: "manual",
    language: "auto",
    segments: [],
  },
  animationFrame: 0,
  detailRequest: 0,
};

/**
 * Separa la identidad de una captura nueva de cualquier nota ya guardada.
 * El titulo solo se reinicia cuando realmente se reemplaza otro audio.
 */
function prepareCaptureInput() {
  const replacesExistingNote = Boolean(state.captureAudio) || state.draftSaved;
  clearCaptureAudio();
  if (replacesExistingNote) {
    state.draftId = createNoteId();
    state.draftCreatedAt = new Date().toISOString();
    ui.captureTitle.value = defaultNoteTitle();
  }
  state.draftSaved = false;
  ui.transcriptionText.value = "";
  resetTranscriptMeta();
  updateTranscriptStats();
}

/**
 * Reemplaza los <i data-lucide="..."> por SVGs.
 * Debe llamarse tambien despues de crear nodos dinamicos con iconos.
 */
function refreshIcons() {
  createIcons({ icons: APP_ICONS, attrs: { "aria-hidden": "true" } });
}

/**
 * Aplica la clase utilitaria de ocultamiento a un elemento.
 */
function setHidden(element, hidden) {
  element.classList.toggle("is-hidden", hidden);
}

/**
 * Bloquea o desbloquea un boton mientras corre una accion asincrona.
 * Conserva la etiqueta original en data-label para restaurarla al terminar.
 */
function setButtonBusy(button, busy, busyText = "Procesando...") {
  if (!button.dataset.label) button.dataset.label = button.querySelector("span")?.textContent || button.textContent;
  button.disabled = busy;
  const label = button.querySelector("span");
  if (label) label.textContent = busy ? busyText : button.dataset.label;
}

/** Recupera como maximo los 100 avisos persistidos por esta instalacion. */
function loadNotificationHistory() {
  try {
    const stored = JSON.parse(localStorage.getItem(NOTIFICATION_STORAGE_KEY) || "[]");
    state.notifications = Array.isArray(stored) ? stored.slice(0, 100) : [];
  } catch {
    state.notifications = [];
  }
  renderNotificationHistory();
}

/** Persiste el historial en localStorage sin interrumpir la app si esta bloqueado. */
function saveNotificationHistory() {
  try {
    localStorage.setItem(NOTIFICATION_STORAGE_KEY, JSON.stringify(state.notifications.slice(0, 100)));
  } catch {
    // Un navegador en modo privado puede rechazar localStorage.
  }
}

/** Registra un aviso y actualiza el contador de no leidos. */
function recordNotification(message, type) {
  if (state.config?.notificationHistoryEnabled === false) return;
  state.notifications.unshift({
    id: crypto.randomUUID(),
    message: String(message || "").slice(0, 600),
    type,
    createdAt: new Date().toISOString(),
  });
  state.notifications = state.notifications.slice(0, 100);
  if (ui.notificationPanel.classList.contains("is-hidden")) state.notificationUnread += 1;
  saveNotificationHistory();
  renderNotificationHistory();
}

/** Reconstruye el panel de notificaciones a partir de state.notifications. */
function renderNotificationHistory() {
  if (!ui.notificationList) return;
  ui.notificationList.replaceChildren();
  setHidden(ui.notificationEmpty, state.notifications.length > 0);
  const enabled = state.config?.notificationHistoryEnabled !== false;
  setHidden(ui.notificationButton, !enabled);
  const unread = Math.min(99, state.notificationUnread);
  ui.notificationBadge.textContent = String(unread);
  setHidden(ui.notificationBadge, unread <= 0);
  state.notifications.forEach((entry) => {
    const item = document.createElement("article");
    item.className = `notification-item is-${entry.type || "info"}`;
    const icon = document.createElement("i");
    icon.dataset.lucide = entry.type === "success" ? "circle-check" : entry.type === "error" ? "circle-alert" : "info";
    const body = document.createElement("div");
    const message = document.createElement("p");
    message.textContent = entry.message;
    const time = document.createElement("time");
    time.dateTime = entry.createdAt;
    time.textContent = formatDateTime(entry.createdAt);
    body.append(message, time);
    item.append(icon, body);
    ui.notificationList.append(item);
  });
  refreshIcons();
}

/** Abre o cierra el panel de avisos y marca sus entradas como leidas al abrir. */
function toggleNotificationPanel(forceOpen = null) {
  const open = forceOpen ?? ui.notificationPanel.classList.contains("is-hidden");
  setHidden(ui.notificationPanel, !open);
  ui.notificationButton.setAttribute("aria-expanded", String(open));
  if (open) {
    state.notificationUnread = 0;
    renderNotificationHistory();
  }
}

/**
 * Muestra una notificacion flotante temporal y, si está habilitado, la agrega
 * al historial local de la campana.
 */
function showToast(message, type = "info", timeout = 4200, remember = true) {
  if (remember) recordNotification(message, type);
  const toast = document.createElement("div");
  toast.className = `toast is-${type}`;
  const icon = document.createElement("i");
  icon.dataset.lucide = type === "success" ? "circle-check" : type === "error" ? "circle-alert" : "info";
  const text = document.createElement("span");
  text.textContent = message;
  const close = document.createElement("button");
  close.type = "button";
  close.title = "Cerrar";
  close.setAttribute("aria-label", "Cerrar");
  const closeIcon = document.createElement("i");
  closeIcon.dataset.lucide = "x";
  close.append(closeIcon);
  close.addEventListener("click", () => toast.remove());
  toast.append(icon, text, close);
  ui.toastRegion.append(toast);
  refreshIcons();
  window.setTimeout(() => toast.remove(), timeout);
}

/**
 * Abre el dialogo de confirmacion reusable.
 * Si <dialog> no esta soportado, usa window.confirm como respaldo.
 */
function askConfirmation(title, message, acceptLabel = "Eliminar") {
  if (!ui.confirmDialog?.showModal) return Promise.resolve(window.confirm(message));
  ui.confirmTitle.textContent = title;
  ui.confirmMessage.textContent = message;
  ui.confirmAcceptButton.textContent = acceptLabel;
  ui.confirmDialog.returnValue = "cancel";
  ui.confirmDialog.showModal();
  return new Promise((resolve) => {
    ui.confirmDialog.addEventListener("close", () => resolve(ui.confirmDialog.returnValue === "confirm"), { once: true });
  });
}

/**
 * Cambia la seccion visible de la app y sincroniza la navegacion superior.
 * Al entrar a biblioteca refresca la lista para reflejar cambios recientes.
 */
function showScreen(name) {
  toggleNotificationPanel(false);
  ui.screens.forEach((screen) => screen.classList.toggle("is-active", screen.dataset.screen === name));
  ui.navigation.forEach((button) => {
    const active = button.dataset.screenTarget === name;
    button.classList.toggle("is-active", active);
    if (button.classList.contains("tab-button")) {
      button.setAttribute("aria-current", active ? "page" : "false");
    }
  });
  if (state.library && name === "library") refreshLibrary({ selectId: state.selectedId }).catch(handleError);
  if (state.library && name === "utilities") refreshLanStatus().catch(handleError);
}

/**
 * Sustituye todas las opciones de un <select> y selecciona un valor preferido
 * cuando esta disponible en la nueva lista.
 */
function replaceOptions(select, values, selected) {
  select.replaceChildren();
  values.forEach((value) => {
    const option = document.createElement("option");
    option.value = typeof value === "object" ? value.id : value;
    option.textContent = typeof value === "object"
      ? value.label || `${value.name} · ${value.root?.split(/[\\/]/).pop() || "modelo"}`
      : value;
    select.append(option);
  });
  const direct = values.find((value) => (typeof value === "object" ? value.id : value) === selected);
  const named = values.find((value) => typeof value === "object" && (
    value.name === selected || value.name.replace(/^faster-whisper-/i, "") === selected
  ));
  const match = direct || named;
  if (match) select.value = typeof match === "object" ? match.id : match;
}

/**
 * Indica si un proveedor automatico puede transcribir en este momento.
 * "manual" devuelve false porque no dispara ninguna transcripcion remota/local.
 */
function providerReady(provider) {
  if (provider === "manual") return false;
  if (state.library?.mode !== "host") return false;
  const normalized = provider === "local" ? "faster-whisper" : provider;
  const engine = state.library.status.providers?.engines?.find((entry) => entry.id === normalized);
  return engine ? Boolean(engine.available) : Boolean(state.library.status.providers?.[provider]);
}

/** Obtiene del catalogo del host el descriptor del proveedor solicitado. */
function providerEngine(provider) {
  const normalized = provider === "local" ? "faster-whisper" : provider;
  return state.library?.status.providers?.engines?.find((entry) => entry.id === normalized) || null;
}

/** Lee de la configuracion el modelo preferido para cada tipo de proveedor. */
function preferredModelForProvider(provider) {
  if (provider === "openai") return state.config?.openaiModel;
  if (provider === "whisper-cpp") return state.config?.whisperCppModel;
  return state.config?.localModel;
}

/**
 * Rellena el selector de modelos segun el proveedor elegido en Capturar.
 * Tambien actualiza el estado visual del proveedor y acciones disponibles.
 */
function configureCaptureModels(preferred) {
  const provider = ui.captureProvider.value;
  if (provider === "manual") {
    replaceOptions(ui.captureModel, ["manual"], "manual");
  } else {
    const engine = providerEngine(provider);
    const fallback = provider === "openai" ? OPENAI_MODELS : provider === "faster-whisper" ? FALLBACK_LOCAL_MODELS : [];
    const models = engine?.models?.length ? engine.models : fallback;
    replaceOptions(ui.captureModel, models, preferred || preferredModelForProvider(provider));
  }
  updateCaptureModelHint();
  updateProviderStatus();
  updateCaptureActions();
}

/** Explica las implicaciones del modelo elegido: local, remoto o diarizado. */
function updateCaptureModelHint() {
  const provider = ui.captureProvider.value;
  const model = providerEngine(provider)?.models?.find((entry) => entry.id === ui.captureModel.value);
  if (model?.diarization) {
    ui.captureModelHint.textContent = "Diarización experimental; se procesa en partes de hasta 10 minutos.";
  } else if (provider === "openai") {
    ui.captureModelHint.textContent = "Audio remoto dividido en partes de hasta 15 minutos.";
  } else if (provider === "manual") {
    ui.captureModelHint.textContent = "Sin procesamiento automático.";
  } else {
    ui.captureModelHint.textContent = "Procesamiento local; el audio no sale del equipo.";
  }
}

/**
 * Actualiza la pastilla de estado del header para el proveedor activo.
 */
function updateProviderStatus() {
  const provider = ui.captureProvider.value;
  const dot = ui.providerStatus.querySelector(".status-dot");
  dot.classList.remove("is-ready", "is-warning", "is-error");
  if (provider === "manual") {
    dot.classList.add("is-warning");
    ui.providerStatusText.textContent = "Transcripción manual";
    return;
  }
  if (providerReady(provider)) {
    dot.classList.add("is-ready");
    ui.providerStatusText.textContent = `${providerEngine(provider)?.label || provider} listo`;
  } else {
    dot.classList.add("is-error");
    ui.providerStatusText.textContent = state.library?.mode === "host" ? "Proveedor no configurado" : "Host local desconectado";
  }
}

/**
 * Refleja en Capturar y Ajustes que proveedores/modelos reporta el host.
 * Si la app corre solo en navegador, deja claro que se requiere host local.
 */
function applyProviderAvailability() {
  const providers = state.library.status.providers || {};
  const engines = providers.engines || [];
  const selectedCapture = ui.captureProvider.value || state.config?.provider || "manual";
  const selectedSettings = ui.settingsProvider.value || state.config?.provider || "manual";
  const options = [{ id: "manual", name: "Manual", label: "Manual" }, ...engines.map((engine) => ({
    id: engine.id,
    name: engine.label,
    label: engine.label,
  }))];
  replaceOptions(ui.captureProvider, options, selectedCapture);
  replaceOptions(ui.settingsProvider, options, selectedSettings);
  [ui.captureProvider, ui.settingsProvider].forEach((select) => {
    Array.from(select.options).forEach((option) => {
      if (option.value !== "manual") option.disabled = !engines.find((engine) => engine.id === option.value)?.available;
    });
  });

  const localEngines = engines.filter((engine) => engine.kind === "local");
  const readyLocal = localEngines.filter((engine) => engine.available).length;
  const openAIEngine = engines.find((engine) => engine.id === "openai");
  ui.localProviderDot.className = `status-dot ${readyLocal ? "is-ready" : "is-warning"}`;
  ui.openAIProviderDot.className = `status-dot ${openAIEngine?.available ? "is-ready" : "is-warning"}`;
  if (state.library.mode !== "host") {
    ui.localProviderLabel.textContent = "Requiere host local";
    ui.openAIProviderLabel.textContent = "Requiere host local";
  } else {
    ui.localProviderLabel.textContent = localEngines.length
      ? `${readyLocal} de ${localEngines.length} motores listos`
      : "Sin motores registrados";
    ui.openAIProviderLabel.textContent = openAIEngine?.available ? "API key configurada" : "Sin credencial";
  }
}

/**
 * Alterna entre grabacion directa y carga de archivo.
 * Se bloquea durante grabacion/pausa para no perder el estado del recorder.
 */
function setInputMode(mode) {
  if (["recording", "paused", "stopping"].includes(state.recorder.state)) return;
  state.inputMode = mode;
  const recording = mode === "record";
  ui.recordModeButton.classList.toggle("is-active", recording);
  ui.uploadModeButton.classList.toggle("is-active", !recording);
  ui.recordModeButton.setAttribute("aria-pressed", String(recording));
  ui.uploadModeButton.setAttribute("aria-pressed", String(!recording));
  setHidden(ui.recorderPanel, !recording);
  setHidden(ui.audioDropZone, recording);
}

/**
 * Pinta el medidor de audio en canvas.
 * Con levels reales usa datos del analyser; sin levels pinta una linea base.
 */
function drawLevels(levels = null) {
  const canvas = ui.levelCanvas;
  const context = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  context.clearRect(0, 0, width, height);
  const bars = 42;
  const gap = 4;
  const barWidth = Math.max(3, (width - gap * (bars - 1)) / bars);
  for (let index = 0; index < bars; index += 1) {
    const sourceIndex = levels ? Math.floor((index / bars) * levels.length) : index;
    const normalized = levels ? levels[sourceIndex] / 255 : 0.08 + Math.abs(Math.sin(index * 0.72)) * 0.08;
    const barHeight = Math.max(5, normalized * (height - 14));
    const x = index * (barWidth + gap);
    const y = (height - barHeight) / 2;
    context.fillStyle = normalized > 0.72 ? "#f3d66f" : normalized > 0.45 ? "#6fcf79" : "#35c7d8";
    context.fillRect(x, y, barWidth, barHeight);
  }
}

/**
 * Mantiene timer y medidor actualizados mientras el recorder esta activo.
 * Usa requestAnimationFrame porque el cambio es puramente visual.
 */
function updateRecordingLoop() {
  window.cancelAnimationFrame(state.animationFrame);
  const tick = () => {
    ui.recordingTimer.textContent = formatDuration(state.recorder.elapsedMs);
    drawLevels(state.recorder.state === "recording" ? state.recorder.getLevels() : null);
    if (["recording", "paused"].includes(state.recorder.state)) {
      state.animationFrame = window.requestAnimationFrame(tick);
    }
  };
  tick();
}

/**
 * Renderiza botones, texto de estado y estilos de la grabadora segun
 * state.recorder.state.
 */
function renderRecorderState() {
  const recorderState = state.recorder.state;
  const idle = recorderState === "idle";
  const recording = recorderState === "recording";
  const paused = recorderState === "paused";
  ui.recorderPanel.classList.toggle("is-recording", recording || paused);
  setHidden(ui.recordButton, !idle);
  setHidden(ui.pauseButton, !recording);
  setHidden(ui.resumeButton, !paused);
  setHidden(ui.stopButton, !(recording || paused || recorderState === "stopping"));
  ui.recordModeButton.disabled = !idle;
  ui.uploadModeButton.disabled = !idle;
  ui.recorderState.textContent = recording
    ? "Grabando"
    : paused
      ? "Grabación pausada"
      : recorderState === "stopping"
        ? "Guardando audio"
        : "Listo para grabar";
  if (idle && !state.captureAudio) ui.recordingTimer.textContent = "00:00";
  updateCaptureActions();
}

/**
 * Inicia una grabacion nueva.
 * Limpia el borrador de audio/transcripcion anterior antes de pedir microfono.
 */
async function startRecording() {
  try {
    prepareCaptureInput();
    await state.recorder.start();
    soundFeedback.play("recordStart");
    renderRecorderState();
    updateRecordingLoop();
  } catch (error) {
    await state.recorder.cancel();
    renderRecorderState();
    if (error.name === "NotAllowedError") {
      showToast("El permiso del micrófono fue rechazado.", "error");
    } else {
      handleError(error);
    }
  }
}

/**
 * Pausa la grabacion activa y refresca controles.
 */
function pauseRecording() {
  state.recorder.pause();
  soundFeedback.play("pause");
  renderRecorderState();
}

/**
 * Reanuda la grabacion pausada y reactiva el loop visual.
 */
function resumeRecording() {
  state.recorder.resume();
  soundFeedback.play("resume");
  renderRecorderState();
  updateRecordingLoop();
}

/**
 * Detiene la grabacion y convierte el resultado en audio de captura listo para
 * reproducir, guardar, exportar o transcribir.
 */
async function stopRecording() {
  try {
    renderRecorderState();
    const result = await state.recorder.stop();
    const extension = audioExtension("", result.mimeType);
    const stamp = new Date().toISOString().replace(/[:.]/g, "-");
    await setCaptureAudio(result.blob, {
      fileName: `grabacion-${stamp}.${extension}`,
      durationMs: result.durationMs,
      sourceType: "recorded",
    });
    soundFeedback.play("recordStop");
  } catch (error) {
    handleError(error);
  } finally {
    renderRecorderState();
    drawLevels();
  }
}

/**
 * Limpia el audio cargado/grabado en el borrador actual y revoca su Object URL.
 */
function clearCaptureAudio() {
  ui.captureAudioPlayer.pause();
  ui.captureAudioPlayer.removeAttribute("src");
  ui.captureAudioPlayer.load();
  if (state.captureAudioUrl) URL.revokeObjectURL(state.captureAudioUrl);
  state.captureAudioUrl = null;
  state.captureAudio = null;
  setHidden(ui.captureAudioStrip, true);
  ui.captureMeta.textContent = "Aún no hay audio seleccionado";
  ui.audioFile.value = "";
  ui.audioFileLabel.textContent = "MP3, M4A, WAV, OGG o WebM";
  updateCaptureActions();
}

/**
 * Registra un Blob de audio como fuente del borrador actual.
 * Mide duracion si no viene dada y actualiza player/metadatos de la UI.
 */
async function setCaptureAudio(blob, { fileName, durationMs = 0, sourceType = "imported" }) {
  if (!(blob instanceof Blob) || blob.size === 0) throw new Error("El audio seleccionado está vacío.");
  clearCaptureAudio();
  const measuredDuration = durationMs || await getAudioDuration(blob);
  state.captureAudioUrl = URL.createObjectURL(blob);
  state.captureAudio = {
    blob,
    fileName,
    durationMs: measuredDuration,
    sourceType,
  };
  ui.captureAudioPlayer.src = state.captureAudioUrl;
  setHidden(ui.captureAudioStrip, false);
  ui.captureMeta.textContent = `${fileName} · ${formatDuration(measuredDuration)} · ${formatBytes(blob.size)}`;
  ui.audioFileLabel.textContent = fileName;
  updateCaptureActions();
}

/**
 * Valida un archivo elegido o arrastrado antes de usarlo como audio fuente.
 */
async function handleAudioFile(file) {
  if (!file) return;
  const supportedName = /\.(mp3|m4a|mp4|wav|ogg|webm|flac|mpeg|mpga)$/i.test(file.name);
  if (!file.type.startsWith("audio/") && !supportedName) {
    showToast("Selecciona un archivo de audio compatible.", "error");
    return;
  }
  const maximum = state.library?.mode === "host"
    ? Number(state.library.status.maxPackageBytes || 16 * 1024 ** 3) - 32 * 1024 * 1024
    : 950 * 1024 * 1024;
  if (file.size > maximum) {
    showToast(`El audio supera el límite de ${formatBytes(maximum)}.`, "error");
    return;
  }
  prepareCaptureInput();
  await setCaptureAudio(file, { fileName: file.name, sourceType: "imported" });
}

/**
 * Reinicia metadatos de transcripcion para un borrador manual/limpio.
 */
function resetTranscriptMeta() {
  state.transcriptMeta = {
    provider: "manual",
    model: "manual",
    language: state.config?.language || "auto",
    segments: [],
  };
}

/**
 * Actualiza contador de palabras y estado textual debajo del editor.
 */
function updateTranscriptStats() {
  const words = countWords(ui.transcriptionText.value);
  ui.transcriptWordCount.textContent = `${words} palabra${words === 1 ? "" : "s"}`;
  ui.transcriptStatus.textContent = ui.transcriptionText.value.trim()
    ? state.transcriptMeta.provider === "manual"
      ? "Texto manual"
      : `Transcrita con ${state.transcriptMeta.model}`
    : "Sin transcripción";
}

/**
 * Habilita/deshabilita acciones del borrador segun audio, recorder y proveedor.
 */
function updateCaptureActions() {
  const hasAudio = Boolean(state.captureAudio?.blob?.size);
  const recorderBusy = state.recorder.state !== "idle";
  const busy = recorderBusy || state.transcriptionBusy;
  ui.saveLibraryButton.disabled = !hasAudio || busy;
  ui.exportDraftButton.disabled = !hasAudio || busy;
  ui.transcribeButton.disabled = !hasAudio || busy || !providerReady(ui.captureProvider.value);
}

/**
 * Envia el audio actual al proveedor seleccionado y vuelca el resultado en el
 * editor de transcripcion.
 */
async function transcribeCapture() {
  if (!state.captureAudio) return;
  const provider = ui.captureProvider.value;
  if (!providerReady(provider)) {
    showToast(provider === "manual" ? "Escribe la transcripción directamente en el cuaderno." : "El proveedor seleccionado no está disponible.", "info");
    return;
  }
  await soundFeedback.unlock();
  state.transcriptionController = new AbortController();
  state.transcriptionBusy = true;
  setHidden(ui.transcriptionProgress, false);
  ui.transcriptionProgressBar.value = 2;
  ui.transcriptionProgressLabel.textContent = "Preparando audio";
  ui.transcriptionProgressDetail.textContent = "Creando trabajo de transcripción";
  setButtonBusy(ui.transcribeButton, true, "Transcribiendo...");
  try {
    const result = await state.library.transcribe(state.captureAudio.blob, {
      provider,
      model: ui.captureModel.value,
      language: state.config.language,
      fileName: state.captureAudio.fileName,
      signal: state.transcriptionController.signal,
      onProgress: renderTranscriptionProgress,
    });
    ui.transcriptionText.value = result.text || "";
    state.transcriptMeta = {
      provider: result.provider || provider,
      model: result.model || ui.captureModel.value,
      language: result.language || state.config.language,
      segments: Array.isArray(result.segments) ? result.segments : [],
    };
    updateTranscriptStats();
    renderTranscriptionProgress({ status: "completed", progress: 1, message: "Transcripción completada", stage: "completed" });
    soundFeedback.play("complete");
    showToast("Transcripción completada.", "success");
    (result.warnings || []).forEach((warning) => showToast(warning, "info", 6500));
  } catch (error) {
    if (error?.name === "AbortError") {
      showToast("Transcripción cancelada.", "info");
    } else {
      soundFeedback.play("error");
      handleError(error, { sound: false });
    }
  } finally {
    state.transcriptionBusy = false;
    state.transcriptionController = null;
    setButtonBusy(ui.transcribeButton, false);
    updateCaptureActions();
    window.setTimeout(() => {
      if (!state.transcriptionBusy) setHidden(ui.transcriptionProgress, true);
    }, 1600);
  }
}

/** Traduce el estado tecnico de un trabajo a progreso y mensajes visibles. */
function renderTranscriptionProgress(job) {
  setHidden(ui.transcriptionProgress, false);
  ui.transcriptionProgressLabel.textContent = job.message || "Procesando audio";
  ui.transcriptionProgressBar.value = Math.round((Number(job.progress) || 0) * 100);
  const stageLabels = {
    queued: "En cola",
    preparing: "Preparando",
    optimizing: "Comprimiendo copia temporal",
    splitting: "Dividiendo audio",
    loading_model: "Cargando modelo",
    uploading: "Enviando al proveedor",
    retrying: "Reintentando parte anómala",
    transcribing: "Transcribiendo",
    merging: "Uniendo resultados",
    completed: "Completado",
    cancelling: "Cancelando",
  };
  ui.transcriptionProgressDetail.textContent = stageLabels[job.stage] || "Trabajo en curso";
}

/** Propaga la cancelacion al polling y, mediante HostLibrary, al trabajo del host. */
function cancelTranscription() {
  state.transcriptionController?.abort();
  ui.transcriptionProgressLabel.textContent = "Cancelando transcripción";
  ui.cancelTranscriptionButton.disabled = true;
  window.setTimeout(() => { ui.cancelTranscriptionButton.disabled = false; }, 1200);
}

/**
 * Construye el paquete .wnf del borrador actual.
 * Es el paso comun entre guardar en biblioteca y exportar como archivo.
 */
function buildDraftDescriptor() {
  if (!state.captureAudio) throw new Error("Graba o importa audio antes de guardar.");
  const title = ui.captureTitle.value.trim() || defaultNoteTitle();
  return {
    id: state.draftId,
    title,
    createdAt: state.draftCreatedAt,
    updatedAt: new Date().toISOString(),
    audioName: state.captureAudio.fileName,
    durationMs: state.captureAudio.durationMs,
    transcript: ui.transcriptionText.value,
    segments: state.transcriptMeta.segments,
    language: state.transcriptMeta.language,
    provider: state.transcriptMeta.provider,
    model: state.transcriptMeta.model,
    sourceType: state.captureAudio.sourceType,
    folderId: state.libraryScope === "library" && state.libraryFolderId ? state.libraryFolderId : "",
  };
}

/** Empaqueta el descriptor y audio actuales en memoria para el modo navegador. */
async function buildDraftPackage() {
  const descriptor = buildDraftDescriptor();
  return createWnfPackage({
    ...descriptor,
    audioBlob: state.captureAudio.blob,
  });
}

/**
 * Guarda el borrador actual en la biblioteca activa.
 */
async function saveDraft() {
  setButtonBusy(ui.saveLibraryButton, true, "Guardando...");
  try {
    const descriptor = buildDraftDescriptor();
    const saved = typeof state.library.saveNote === "function"
      ? await state.library.saveNote(descriptor, state.captureAudio.blob)
      : await state.library.savePackage((await buildDraftPackage()).blob);
    if (descriptor.folderId && saved.folderId !== descriptor.folderId && typeof state.library.moveNote === "function") {
      await state.library.moveNote(saved.id, descriptor.folderId);
    }
    state.draftSaved = true;
    state.selectedId = saved.id;
    await refreshLibrary({ selectId: saved.id });
    showToast("Nota guardada en la biblioteca.", "success");
    if (state.config.openAfterSave) {
      showScreen("library");
      await openNote(saved.id);
    }
  } catch (error) {
    handleError(error);
  } finally {
    setButtonBusy(ui.saveLibraryButton, false);
    updateCaptureActions();
  }
}

/**
 * Descarga el borrador actual como archivo .wnf sin guardarlo primero.
 */
async function exportDraft() {
  try {
    const descriptor = buildDraftDescriptor();
    if (typeof state.library.createDraftPackage === "function") {
      const result = await state.library.createDraftPackage(descriptor, state.captureAudio.blob);
      downloadUrl(result.downloadUrl, result.fileName);
    } else {
      const packageResult = await buildDraftPackage();
      downloadBlob(packageResult.blob, packageResult.fileName);
    }
  } catch (error) {
    handleError(error);
  }
}

/**
 * Prepara la pantalla Capturar para una nota nueva.
 */
async function resetDraft() {
  if (state.recorder.state !== "idle") await state.recorder.cancel();
  clearCaptureAudio();
  state.draftId = createNoteId();
  state.draftCreatedAt = new Date().toISOString();
  state.draftSaved = false;
  ui.captureTitle.value = defaultNoteTitle();
  ui.transcriptionText.value = "";
  resetTranscriptMeta();
  updateTranscriptStats();
  renderRecorderState();
}

/**
 * Copia el texto del editor al portapapeles con respaldo para navegadores que
 * bloquean Clipboard API.
 */
async function copyTranscription() {
  const text = ui.transcriptionText.value;
  if (!text.trim()) return;
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    ui.transcriptionText.select();
    document.execCommand("copy");
  }
  showToast("Transcripción copiada.", "success", 2200);
}

/**
 * Comprueba si una nota debe aparecer para la busqueda actual.
 */
function noteMatchesSearch(note, query) {
  if (!query) return true;
  const folderName = state.folders.find((folder) => folder.id === note.folderId)?.name || "";
  const haystack = `${note.title || ""} ${note.transcriptPreview || ""} ${note.transcription?.model || ""} ${folderName}`.toLocaleLowerCase("es");
  return haystack.includes(query);
}

/** Cambia entre lista y cuadricula y opcionalmente guarda la preferencia. */
function setLibraryView(view, { persist = true } = {}) {
  state.libraryView = view === "grid" ? "grid" : "list";
  ui.noteList.classList.toggle("is-grid-view", state.libraryView === "grid");
  ui.noteList.closest(".library-layout")?.classList.toggle("is-grid-view", state.libraryView === "grid");
  [
    [ui.libraryListViewButton, "list"],
    [ui.libraryGridViewButton, "grid"],
  ].forEach(([button, value]) => {
    const active = state.libraryView === value;
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-pressed", String(active));
  });
  renderNoteList();
  if (persist && state.config) {
    state.config.libraryView = state.libraryView;
    state.library.saveConfig({ libraryView: state.libraryView }).catch(handleError);
  }
}

/** Renderiza ubicaciones, carpetas, conteos y acciones laterales de biblioteca. */
function renderFolderList() {
  ui.folderList.replaceChildren();
  const inTrash = state.libraryScope === "trash";
  ui.createFolderButton.disabled = inTrash;
  ui.folderContextLabel.textContent = inTrash
    ? "Papelera"
    : state.libraryFolderId === null
      ? "Todas las notas"
      : state.libraryFolderId === ""
        ? "Sin carpeta"
        : state.folders.find((folder) => folder.id === state.libraryFolderId)?.name || "Todas las notas";
  ui.trashViewButton.classList.toggle("is-active", inTrash);
  ui.trashViewButton.setAttribute("aria-pressed", String(inTrash));
  ui.trashViewButton.title = inTrash ? "Volver a biblioteca" : "Abrir papelera";
  if (inTrash) return;

  const allCount = state.folders.reduce((total, folder) => total + Number(folder.noteCount || 0), 0);
  const visibleCount = state.notes.length;
  const locations = [
    { id: null, name: "Todas", count: state.libraryFolderId === null ? visibleCount : allCount || visibleCount, icon: "library" },
    { id: "", name: "Sin carpeta", count: null, icon: "notebook-tabs" },
    ...state.folders.map((folder) => ({ ...folder, count: folder.noteCount, icon: "folder" })),
  ];
  locations.forEach((folder) => {
    const row = document.createElement("div");
    row.className = "folder-row";
    const select = document.createElement("button");
    select.type = "button";
    select.className = `folder-select${state.libraryFolderId === folder.id ? " is-active" : ""}`;
    select.dataset.folderId = folder.id === null ? "__all__" : folder.id;
    const icon = document.createElement("i");
    icon.dataset.lucide = folder.icon;
    const name = document.createElement("span");
    name.textContent = folder.name;
    const count = document.createElement("small");
    count.textContent = folder.count === null ? "" : String(folder.count || 0);
    select.append(icon, name, count);
    select.addEventListener("click", () => {
      state.libraryFolderId = folder.id;
      clearDetail();
      refreshLibrary().catch(handleError);
    });
    row.append(select);
    if (folder.id) {
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "folder-action";
      edit.title = "Renombrar carpeta";
      edit.setAttribute("aria-label", `Renombrar ${folder.name}`);
      edit.innerHTML = '<i data-lucide="pencil"></i>';
      edit.addEventListener("click", () => openFolderDialog("rename", folder));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "folder-action is-danger";
      remove.title = "Eliminar carpeta";
      remove.setAttribute("aria-label", `Eliminar ${folder.name}`);
      remove.innerHTML = '<i data-lucide="trash-2"></i>';
      remove.addEventListener("click", () => removeFolder(folder).catch(handleError));
      row.append(edit, remove);
    }
    ui.folderList.append(row);
  });
  refreshIcons();
}

/**
 * Dibuja la lista de biblioteca segun notas cargadas, busqueda y seleccion.
 */
function renderNoteList() {
  const query = ui.librarySearch.value.trim().toLocaleLowerCase("es");
  const notes = state.notes.filter((note) => noteMatchesSearch(note, query));
  ui.noteList.replaceChildren();
  setHidden(ui.emptyLibrary, notes.length > 0);
  if (!notes.length) {
    const title = ui.emptyLibrary.querySelector("strong");
    const detail = ui.emptyLibrary.querySelector("span");
    title.textContent = state.notes.length ? "Sin resultados" : "Biblioteca vacía";
    detail.textContent = state.notes.length ? "Prueba con otra búsqueda." : "Las notas guardadas aparecerán aquí.";
    return;
  }

  const fragment = document.createDocumentFragment();
  notes.forEach((note) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `note-row${note.id === state.selectedId ? " is-active" : ""}`;
    button.dataset.noteId = note.id;
    button.setAttribute("role", "option");
    button.setAttribute("aria-selected", String(note.id === state.selectedId));

    const title = document.createElement("span");
    title.className = "note-row-title";
    title.textContent = note.title || "Nota sin título";
    const duration = document.createElement("span");
    duration.className = "note-row-duration";
    duration.textContent = formatDuration(note.durationMs);
    const meta = document.createElement("span");
    meta.className = "note-row-meta";
    const date = document.createElement("span");
    date.textContent = formatDateTime(note.updatedAt || note.createdAt);
    const model = document.createElement("span");
    model.textContent = note.transcription?.model || "manual";
    meta.append(date, model);
    const preview = document.createElement("span");
    preview.className = "note-row-preview";
    preview.textContent = note.transcriptPreview || "Sin transcripción";
    button.append(title, duration, preview, meta);
    button.addEventListener("click", () => openNote(note.id).catch(handleError));
    fragment.append(button);
  });
  ui.noteList.append(fragment);
}

/**
 * Recarga resumenes de notas desde la biblioteca y vuelve a pintar la lista.
 */
async function refreshLibrary({ selectId = null } = {}) {
  const [notes, folders] = await Promise.all([
    state.library.listNotes({ scope: state.libraryScope, folderId: state.libraryFolderId }),
    typeof state.library.listFolders === "function" ? state.library.listFolders() : [],
  ]);
  state.notes = notes;
  state.folders = folders;
  ui.libraryCount.textContent = String(state.notes.length);
  ui.libraryCount.setAttribute("aria-label", `${state.notes.length} notas`);
  if (selectId && state.notes.some((note) => note.id === selectId)) state.selectedId = selectId;
  if (state.selectedId && !state.notes.some((note) => note.id === state.selectedId)) clearDetail();
  renderFolderList();
  renderNoteList();
}

/**
 * Limpia el reproductor del detalle y libera el Object URL asociado.
 */
function revokeDetailAudio() {
  ui.detailAudioPlayer.pause();
  ui.detailAudioPlayer.removeAttribute("src");
  ui.detailAudioPlayer.load();
  if (state.detailAudioSource?.revoke) URL.revokeObjectURL(state.detailAudioSource.url);
  state.detailAudioSource = null;
}

/**
 * Deja el panel de detalle en estado vacio y cancela renders pendientes.
 */
function clearDetail() {
  state.selectedId = null;
  state.selectedNote = null;
  state.detailRequest += 1;
  revokeDetailAudio();
  setHidden(ui.emptyDetail, false);
  setHidden(ui.noteDetailContent, true);
  renderNoteList();
}

/**
 * Abre una nota guardada en el panel de detalle.
 * detailRequest evita que una respuesta antigua pise una seleccion mas nueva.
 */
async function openNote(id) {
  const requestId = ++state.detailRequest;
  state.selectedId = id;
  renderNoteList();
  const [note, source, mediaInfo] = await Promise.all([
    state.library.getNote(id),
    state.library.createAudioSource(id),
    typeof state.library.getMediaInfo === "function" ? state.library.getMediaInfo(id) : null,
  ]);
  if (requestId !== state.detailRequest) {
    if (source.revoke) URL.revokeObjectURL(source.url);
    return;
  }

  revokeDetailAudio();
  state.detailAudioSource = source;
  state.selectedNote = note;
  const metadata = note.metadata;
  const summary = state.notes.find((item) => item.id === id) || metadata;
  ui.detailTitle.value = metadata.title || "Nota sin título";
  ui.detailSubtitle.textContent = `${formatDateTime(metadata.updatedAt || metadata.createdAt)} · ${metadata.source?.type === "recorded" ? "Grabación" : "Audio importado"}`;
  const durationMs = Number(metadata.durationMs || mediaInfo?.durationMs || 0);
  ui.detailDuration.textContent = formatDuration(durationMs);
  ui.detailLanguage.textContent = String(metadata.language || "auto").toUpperCase();
  ui.detailModel.textContent = metadata.transcription?.model || "manual";
  ui.detailModel.title = metadata.transcription?.model || "manual";
  ui.detailSize.textContent = formatBytes(summary.fileSize || metadata.audio?.bytes);
  ui.detailTranscript.value = note.transcript || "";
  ui.detailFolder.replaceChildren();
  const rootOption = document.createElement("option");
  rootOption.value = "";
  rootOption.textContent = "Sin carpeta";
  ui.detailFolder.append(rootOption);
  state.folders.forEach((folder) => {
    const option = document.createElement("option");
    option.value = folder.id;
    option.textContent = folder.name;
    ui.detailFolder.append(option);
  });
  ui.detailFolder.value = summary.folderId || "";
  const inTrash = state.libraryScope === "trash";
  ui.detailFolder.disabled = inTrash;
  ui.detailTitle.disabled = inTrash;
  ui.detailTranscript.disabled = inTrash;
  setHidden(ui.restoreNoteButton, !inTrash);
  setHidden(ui.updateNoteButton, inTrash);
  ui.deleteNoteButton.title = inTrash ? "Eliminar definitivamente" : state.config.trashEnabled ? "Mover a papelera" : "Eliminar nota";
  ui.deleteNoteButton.setAttribute("aria-label", ui.deleteNoteButton.title);
  ui.detailAudioPlayer.src = source.url;
  ui.detailAudioPlayer.load();
  setHidden(ui.emptyDetail, true);
  setHidden(ui.noteDetailContent, false);
}

/**
 * Reempaqueta y guarda cambios de titulo/transcripcion de la nota seleccionada.
 */
async function updateSelectedNote() {
  if (!state.selectedId || !state.selectedNote) return;
  setButtonBusy(ui.updateNoteButton, true, "Guardando...");
  try {
    if (typeof state.library.updateNote === "function") {
      await state.library.updateNote(state.selectedId, {
        title: ui.detailTitle.value.trim() || "Nota sin título",
        transcript: ui.detailTranscript.value,
        folderId: ui.detailFolder.value,
      });
    } else {
      const packageBlob = await state.library.getPackage(state.selectedId);
      const parsed = await readWnfPackage(packageBlob, { includeAudio: true });
      const metadata = parsed.metadata;
      const updated = await createWnfPackage({
        id: metadata.id,
        title: ui.detailTitle.value.trim() || "Nota sin título",
        createdAt: metadata.createdAt,
        updatedAt: new Date().toISOString(),
        audioBlob: parsed.audioBlob,
        audioName: metadata.source?.originalName,
        durationMs: metadata.durationMs,
        transcript: ui.detailTranscript.value,
        segments: parsed.segments,
        language: metadata.language,
        provider: metadata.transcription?.provider,
        model: metadata.transcription?.model,
        sourceType: metadata.source?.type,
        tags: metadata.tags,
      });
      await state.library.savePackage(updated.blob);
      if (typeof state.library.moveNote === "function") await state.library.moveNote(state.selectedId, ui.detailFolder.value);
    }
    if (state.libraryFolderId !== null && state.libraryFolderId !== ui.detailFolder.value) {
      state.libraryFolderId = ui.detailFolder.value;
    }
    await refreshLibrary({ selectId: state.selectedId });
    await openNote(state.selectedId);
    showToast("Cambios guardados.", "success");
  } catch (error) {
    handleError(error);
  } finally {
    setButtonBusy(ui.updateNoteButton, false);
  }
}

/**
 * Elimina la nota seleccionada, pidiendo confirmacion cuando la opcion esta
 * activa en Ajustes.
 */
async function deleteSelectedNote() {
  if (!state.selectedId) return;
  const title = ui.detailTitle.value || "esta nota";
  const inTrash = state.libraryScope === "trash";
  const usesTrash = state.config.trashEnabled && !inTrash;
  const confirmed = !state.config.confirmDelete || await askConfirmation(
    usesTrash ? "Mover a papelera" : "Eliminar definitivamente",
    usesTrash
      ? `“${title}” podrá restaurarse desde la papelera.`
      : `“${title}” se eliminará de forma permanente.`,
    usesTrash ? "Mover" : "Eliminar",
  );
  if (!confirmed) return;
  const deletedId = state.selectedId;
  revokeDetailAudio();
  try {
    if (usesTrash && typeof state.library.trashNote === "function") {
      await state.library.trashNote(deletedId);
    } else {
      await state.library.deleteNote(deletedId, { permanent: true });
    }
    clearDetail();
    await refreshLibrary();
    showToast(usesTrash ? "Nota movida a la papelera." : "Nota eliminada definitivamente.", "success");
  } catch (error) {
    try {
      await refreshLibrary();
      if (state.notes.some((note) => note.id === deletedId)) await openNote(deletedId);
      else clearDetail();
    } catch {
      clearDetail();
    }
    handleError(error);
  }
}

/** Devuelve una nota de la papelera a la biblioteca y vuelve a seleccionarla. */
async function restoreSelectedNote() {
  if (!state.selectedId || typeof state.library.restoreNote !== "function") return;
  const restoredId = state.selectedId;
  await state.library.restoreNote(restoredId);
  state.libraryScope = "library";
  state.libraryFolderId = null;
  clearDetail();
  await refreshLibrary({ selectId: restoredId });
  await openNote(restoredId);
  showToast("Nota restaurada.", "success");
}

/** Prepara el dialogo compartido para crear o renombrar una carpeta. */
function openFolderDialog(mode, folder = null) {
  state.folderDialogMode = mode;
  state.folderDialogId = folder?.id || null;
  ui.folderDialogTitle.textContent = mode === "rename" ? "Renombrar carpeta" : "Nueva carpeta";
  ui.folderDialogAcceptButton.textContent = mode === "rename" ? "Guardar" : "Crear";
  ui.folderNameInput.value = folder?.name || "";
  ui.folderDialog.showModal();
  window.setTimeout(() => ui.folderNameInput.focus(), 0);
}

/** Ejecuta la operacion elegida al cerrar afirmativamente el dialogo de carpeta. */
async function commitFolderDialog() {
  if (ui.folderDialog.returnValue !== "confirm") return;
  const name = ui.folderNameInput.value;
  if (state.folderDialogMode === "rename") {
    await state.library.renameFolder(state.folderDialogId, name);
    showToast("Carpeta renombrada.", "success");
  } else {
    const folder = await state.library.createFolder(name);
    state.libraryFolderId = folder.id;
    showToast("Carpeta creada.", "success");
  }
  await refreshLibrary();
}

/** Elimina una carpeta conservando sus notas en la ubicacion sin carpeta. */
async function removeFolder(folder) {
  const confirmed = await askConfirmation(
    "Eliminar carpeta",
    `Las notas de “${folder.name}” volverán a Sin carpeta. No se eliminará ningún WNF.`,
    "Eliminar carpeta",
  );
  if (!confirmed) return;
  await state.library.deleteFolder(folder.id);
  if (state.libraryFolderId === folder.id) state.libraryFolderId = null;
  await refreshLibrary();
  showToast("Carpeta eliminada; las notas se conservaron.", "success");
}

/**
 * Descarga el paquete .wnf completo de la nota seleccionada.
 */
async function exportSelectedPackage() {
  if (!state.selectedId) return;
  try {
    const fileName = `${safeFileStem(ui.detailTitle.value)}-${state.selectedId}.wnf`;
    if (typeof state.library.packageDownload === "function") {
      downloadUrl(state.library.packageDownload(state.selectedId).url, fileName);
    } else {
      const packageBlob = await state.library.getPackage(state.selectedId);
      downloadBlob(packageBlob, fileName);
    }
  } catch (error) {
    handleError(error);
  }
}

/**
 * Descarga solo el audio original de la nota seleccionada.
 */
async function exportSelectedAudio() {
  if (!state.selectedId) return;
  try {
    if (typeof state.library.audioDownload === "function") {
      const fileName = state.selectedNote?.metadata?.source?.originalName || "audio.webm";
      downloadUrl(state.library.audioDownload(state.selectedId).url, fileName);
    } else {
      const audio = await state.library.getAudio(state.selectedId);
      downloadBlob(audio.blob, audio.fileName);
    }
  } catch (error) {
    handleError(error);
  }
}

/**
 * Descarga solo la transcripcion visible del detalle como .txt.
 */
function exportSelectedText() {
  if (!state.selectedId) return;
  downloadBlob(textBlob(ui.detailTranscript.value), `${safeFileStem(ui.detailTitle.value)}.txt`);
}

/**
 * Importa un paquete .wnf externo a la biblioteca y abre su detalle.
 */
async function importWnf(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".wnf")) {
    showToast("Selecciona un archivo con extensión .wnf.", "error");
    return;
  }
  try {
    const saved = await state.library.savePackage(file);
    await refreshLibrary({ selectId: saved.id });
    showScreen("library");
    await openNote(saved.id);
    showToast("Nota importada.", "success");
  } catch (error) {
    handleError(error);
  } finally {
    ui.wnfFileInput.value = "";
  }
}

/** Selecciona el audio que se enviara al trabajo de conversion. */
function handleUtilityFile(file) {
  state.utilityFile = file || null;
  ui.utilityFileName.textContent = file?.name || "Seleccionar audio";
  ui.utilityFileMeta.textContent = file
    ? `${formatBytes(file.size)} · el original no se modificará`
    : "Convierte o reduce el tamaño sin alterar el original.";
  ui.convertAudioButton.disabled = !file || state.library?.mode !== "host";
  setHidden(ui.utilityDownload, true);
}

/** Refleja en la UI la etapa actual del trabajo FFmpeg. */
function renderUtilityProgress(job) {
  setHidden(ui.utilityProgress, false);
  ui.utilityProgressLabel.textContent = job.message || "Procesando audio";
  ui.utilityProgressBar.value = Math.round((Number(job.progress) || 0) * 100);
  const labels = {
    queued: "En cola",
    probing: "Leyendo duración y formato",
    converting: "FFmpeg está preparando el archivo",
    cancelling: "Cancelando",
    completed: "Conversión terminada",
  };
  ui.utilityProgressDetail.textContent = labels[job.stage] || "Trabajo en curso";
}

/** Crea y sigue un trabajo de conversion hasta ofrecer su descarga. */
async function convertUtilityAudio() {
  if (!state.utilityFile || typeof state.library.convertAudio !== "function") return;
  state.utilityController = new AbortController();
  setButtonBusy(ui.convertAudioButton, true, "Convirtiendo...");
  setHidden(ui.utilityDownload, true);
  renderUtilityProgress({ stage: "queued", progress: 0.02, message: "Preparando conversión" });
  try {
    const job = await state.library.convertAudio(state.utilityFile, {
      fileName: state.utilityFile.name,
      outputFormat: ui.utilityOutputFormat.value,
      quality: ui.utilityQuality.value,
      signal: state.utilityController.signal,
      onProgress: renderUtilityProgress,
    });
    ui.utilityDownload.href = job.downloadUrl;
    ui.utilityDownload.download = job.outputName || "audio-convertido";
    setHidden(ui.utilityDownload, false);
    soundFeedback.play("complete");
    showToast(`Conversión completada: ${formatBytes(job.outputBytes)}.`, "success");
  } catch (error) {
    if (error?.name === "AbortError") showToast("Conversión cancelada.", "info");
    else handleError(error);
  } finally {
    state.utilityController = null;
    setButtonBusy(ui.convertAudioButton, false);
    window.setTimeout(() => setHidden(ui.utilityProgress, true), 1200);
  }
}

/** Cancela el trabajo de conversion activo mediante su AbortController. */
function cancelUtilityAudio() {
  state.utilityController?.abort();
  ui.utilityProgressLabel.textContent = "Cancelando conversión";
}

/** Construye la URL autenticada por sesion para previsualizar un audio recibido. */
function receivedFileUrl(file) {
  return `/api/lan-transfer/files/${encodeURIComponent(file.id)}/file`;
}

/** Renderiza la bandeja LAN solo cuando cambia su firma de contenido. */
function renderReceivedFiles(files = []) {
  const signature = files.map((file) => `${file.id}:${file.bytes}:${file.receivedAt}`).join("|");
  if (signature === state.receivedSignature) return;
  state.receivedSignature = signature;
  ui.receivedList.replaceChildren();
  setHidden(ui.receivedEmpty, files.length > 0);
  files.forEach((file) => {
    const row = document.createElement("article");
    row.className = "received-file";
    const icon = document.createElement("i");
    icon.dataset.lucide = "file-audio";
    const info = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = file.name;
    const meta = document.createElement("small");
    meta.textContent = `${formatBytes(file.bytes)} · ${formatDateTime(file.receivedAt)}`;
    info.append(name, meta);
    const actions = document.createElement("div");
    actions.className = "received-file-actions";
    const use = document.createElement("button");
    use.type = "button";
    use.className = "secondary-button";
    use.setAttribute("aria-label", `Usar ${file.name}`);
    use.innerHTML = '<i data-lucide="upload"></i><span>Usar</span>';
    use.addEventListener("click", () => openReceivedUseDialog(file));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "icon-button danger-ghost";
    remove.title = "Eliminar de recibidos";
    remove.setAttribute("aria-label", `Eliminar ${file.name}`);
    remove.innerHTML = '<i data-lucide="trash-2"></i>';
    remove.addEventListener("click", () => deleteReceivedFile(file).catch(handleError));
    actions.append(use, remove);
    const preview = document.createElement("audio");
    preview.className = "received-file-preview";
    preview.controls = true;
    preview.preload = "metadata";
    preview.src = receivedFileUrl(file);
    preview.setAttribute("aria-label", `Vista previa de ${file.name}`);
    row.append(icon, info, actions, preview);
    ui.receivedList.append(row);
  });
  refreshIcons();
}

/** Genera localmente el QR de la direccion temporal y evita renders obsoletos. */
function renderLanQr(value) {
  if (state.lanQrValue === value) return;
  state.lanQrValue = value;
  if (!value) {
    ui.lanQrImage.removeAttribute("src");
    return;
  }
  QRCode.toDataURL(value, {
    errorCorrectionLevel: "M",
    width: 148,
    margin: 1,
    color: { dark: "#14171aff", light: "#fffef8ff" },
  }).then((source) => {
    if (state.lanQrValue === value) ui.lanQrImage.src = source;
  }).catch((error) => console.error("No se pudo generar el QR local.", error));
}

/** Sincroniza controles, direccion, QR y bandeja con el estado del receptor LAN. */
function renderLanStatus(status) {
  state.lanStatus = status || { active: false, files: [] };
  const active = Boolean(state.lanStatus.active);
  const shareUrl = state.lanStatus.shortUrl || state.lanStatus.url || "";
  ui.lanStatusDot.classList.toggle("is-ready", active);
  ui.lanStatusDot.classList.toggle("is-warning", !active);
  setHidden(ui.startLanButton, active);
  setHidden(ui.stopLanButton, !active);
  setHidden(ui.lanAddressPanel, !active);
  ui.lanAddress.value = shareUrl;
  ui.lanAccessCode.textContent = state.lanStatus.accessCode || "----";
  ui.openLanAddress.href = shareUrl || "#";
  renderLanQr(shareUrl);
  renderReceivedFiles(state.lanStatus.files || []);
}

/** Consulta el receptor LAN y mantiene polling solo mientras su pantalla es visible. */
async function refreshLanStatus() {
  window.clearTimeout(state.lanRefreshTimer);
  if (state.library?.mode !== "host" || typeof state.library.getLanTransferStatus !== "function") {
    ui.startLanButton.disabled = true;
    renderLanStatus({ active: false, files: [] });
    return;
  }
  const status = await state.library.getLanTransferStatus();
  renderLanStatus(status);
  const utilitiesVisible = document.querySelector('[data-screen="utilities"]')?.classList.contains("is-active");
  if (status.active && utilitiesVisible) {
    state.lanRefreshTimer = window.setTimeout(() => refreshLanStatus().catch(handleError), 3000);
  }
}

/** Abre el receptor temporal de red local y programa su primera actualizacion. */
async function startLanTransfer() {
  setButtonBusy(ui.startLanButton, true, "Abriendo...");
  try {
    renderLanStatus(await state.library.startLanTransfer());
    showToast("Recepción en red local activada.", "success");
    state.lanRefreshTimer = window.setTimeout(() => refreshLanStatus().catch(handleError), 3000);
  } finally {
    setButtonBusy(ui.startLanButton, false);
  }
}

/** Cierra el receptor LAN y detiene el polling asociado. */
async function stopLanTransfer() {
  window.clearTimeout(state.lanRefreshTimer);
  renderLanStatus(await state.library.stopLanTransfer());
  showToast("Recepción en red local cerrada.", "info");
}

/** Copia la direccion LAN con respaldo para navegadores sin Clipboard API. */
async function copyLanAddress() {
  if (!ui.lanAddress.value) return;
  try {
    await navigator.clipboard.writeText(ui.lanAddress.value);
  } catch {
    ui.lanAddress.select();
    document.execCommand("copy");
  }
  showToast("Dirección copiada.", "success", 2200);
}

/** Presenta las acciones disponibles para un archivo recibido. */
function openReceivedUseDialog(file) {
  state.receivedUseFile = file;
  ui.receivedUseName.textContent = `${file.name} · ${formatBytes(file.bytes)}`;
  ui.receivedUsePreview.src = receivedFileUrl(file);
  ui.receivedUseDialog.returnValue = "cancel";
  ui.receivedUseDialog.showModal();
}

/** Interpreta la accion del dialogo y libera su reproductor temporal. */
async function commitReceivedUse() {
  const action = ui.receivedUseDialog.returnValue;
  const file = state.receivedUseFile;
  state.receivedUseFile = null;
  ui.receivedUsePreview.pause();
  ui.receivedUsePreview.removeAttribute("src");
  ui.receivedUsePreview.load();
  if (!file || !["transcribe", "convert"].includes(action)) return;
  await useReceivedFile(file, action);
}

/** Convierte un recibido en File y lo envia a Capturar o a Conversion. */
async function useReceivedFile(file, action) {
  const received = await state.library.getReceivedFile(file.id);
  const audioFile = new File([received.blob], received.fileName, {
    type: received.blob.type || file.mimeType || "application/octet-stream",
    lastModified: Date.now(),
  });
  if (action === "convert") {
    handleUtilityFile(audioFile);
    showScreen("utilities");
    showToast("Audio recibido cargado para conversión.", "success");
    return;
  }
  prepareCaptureInput();
  setInputMode("upload");
  await setCaptureAudio(audioFile, { fileName: received.fileName, sourceType: "imported" });
  showScreen("capture");
  showToast("Audio recibido cargado para transcripción.", "success");
}

/** Confirma y elimina de forma permanente un archivo de la bandeja LAN. */
async function deleteReceivedFile(file) {
  const confirmed = await askConfirmation("Eliminar recibido", `Se eliminará “${file.name}” de la bandeja de entrada.`);
  if (!confirmed) return;
  await state.library.deleteReceivedFile(file.id);
  await refreshLanStatus();
  showToast("Archivo recibido eliminado.", "success");
}

/**
 * Copia la configuracion persistida hacia los controles de Ajustes y Capturar.
 */
function applySettingsToUi() {
  const config = state.config;
  ui.openAfterSave.checked = config.openAfterSave;
  ui.confirmDelete.checked = config.confirmDelete;
  ui.trashEnabled.checked = config.trashEnabled !== false;
  ui.notificationHistoryEnabled.checked = config.notificationHistoryEnabled !== false;
  ui.settingsSoundsEnabled.checked = config.soundsEnabled !== false;
  ui.settingsSoundVolume.value = Math.round(Number(config.soundVolume ?? 0.45) * 100);
  ui.soundVolumeOutput.textContent = `${ui.settingsSoundVolume.value}%`;
  soundFeedback.configure({
    enabled: ui.settingsSoundsEnabled.checked,
    volume: Number(ui.settingsSoundVolume.value) / 100,
  });
  ui.settingsProvider.value = config.provider;
  ui.settingsLanguage.value = config.language;
  ui.settingsLocalDevice.value = config.localDevice;
  ui.settingsComputeType.value = config.computeType;
  const fasterModels = providerEngine("faster-whisper")?.models || state.library.status.providers?.localModels || [];
  const whisperCppModels = providerEngine("whisper-cpp")?.models || state.library.status.providers?.whisperCppModels || [];
  const openAIModels = providerEngine("openai")?.models || OPENAI_MODELS;
  replaceOptions(ui.settingsOpenAIModel, openAIModels, config.openaiModel);
  const localModels = fasterModels;
  replaceOptions(ui.settingsLocalModel, localModels.length ? localModels : FALLBACK_LOCAL_MODELS, config.localModel);
  replaceOptions(ui.settingsWhisperCppModel, whisperCppModels.length ? whisperCppModels : ["Sin modelos GGML/GGUF"], config.whisperCppModel);
  ui.settingsWhisperCppModel.disabled = !whisperCppModels.length;
  const reportedPaths = state.library.status.providers?.modelPaths?.map((entry) => entry.path) || [];
  state.modelPaths = config.modelPaths?.length ? [...config.modelPaths] : reportedPaths;
  renderModelPaths();
  ui.libraryPathInput.value = config.libraryPath || state.library.status.dataPath || "";
  ui.libraryPathStatus.textContent = state.library.mode === "host" ? "Carpeta activa" : "No disponible en modo navegador";
  ui.selectLibraryPathButton.disabled = state.library.mode !== "host";
  ui.libraryPathInput.disabled = state.library.mode !== "host";
  ui.modelPathInput.disabled = state.library.mode !== "host";
  ui.browseModelPathButton.disabled = state.library.mode !== "host";
  ui.addModelPathButton.disabled = state.library.mode !== "host";
  applyOpenAISecretStatus(state.library.status.secrets?.openai);
  setLibraryView(config.libraryView || "list", { persist: false });
  renderNotificationHistory();
  ui.captureProvider.value = config.provider;
  configureCaptureModels(preferredModelForProvider(config.provider));
}

/** Normaliza una ruta solo para comparaciones visuales y deteccion de duplicados. */
function normalizePath(value) {
  return String(value || "").trim().replace(/[\\/]+$/, "").toLocaleLowerCase();
}

/** Renderiza la lista ordenada de carpetas de modelos y sus controles. */
function renderModelPaths() {
  ui.modelPathList.replaceChildren();
  if (!state.modelPaths.length) {
    const empty = document.createElement("div");
    empty.className = "model-path-empty";
    empty.textContent = "No hay carpetas configuradas";
    ui.modelPathList.append(empty);
    return;
  }
  const statuses = state.library.status.providers?.modelPaths || [];
  state.modelPaths.forEach((path, index) => {
    const row = document.createElement("div");
    row.className = "model-path-item";
    const label = document.createElement("span");
    const status = statuses.find((entry) => normalizePath(entry.path) === normalizePath(path));
    label.textContent = path;
    label.title = status
      ? `${status.modelCount} modelo${status.modelCount === 1 ? "" : "s"}${status.exists ? "" : " · no disponible"}`
      : path;
    row.append(label);
    [
      ["arrow-up", "Subir prioridad", "up", index === 0],
      ["arrow-down", "Bajar prioridad", "down", index === state.modelPaths.length - 1],
      ["trash-2", "Quitar ruta", "remove", false],
    ].forEach(([iconName, title, action, disabled]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `icon-button${action === "remove" ? " danger-ghost" : ""}`;
      button.title = title;
      button.setAttribute("aria-label", title);
      button.dataset.pathAction = action;
      button.dataset.pathIndex = String(index);
      button.disabled = disabled;
      const icon = document.createElement("i");
      icon.dataset.lucide = iconName;
      button.append(icon);
      row.append(button);
    });
    ui.modelPathList.append(row);
  });
  refreshIcons();
}

/** Agrega una carpeta de modelos cuando aun no existe en la lista. */
function addModelPath(value) {
  const path = String(value || "").trim();
  if (!path) return;
  if (state.modelPaths.some((entry) => normalizePath(entry) === normalizePath(path))) {
    showToast("Esa carpeta ya está en la lista.", "info");
    return;
  }
  state.modelPaths.push(path);
  ui.modelPathInput.value = "";
  renderModelPaths();
}

/** Atiende subir, bajar o quitar rutas mediante delegacion de eventos. */
function changeModelPathOrder(event) {
  const button = event.target.closest("[data-path-action]");
  if (!button) return;
  const index = Number(button.dataset.pathIndex);
  if (!Number.isInteger(index) || !state.modelPaths[index]) return;
  if (button.dataset.pathAction === "remove") state.modelPaths.splice(index, 1);
  if (button.dataset.pathAction === "up" && index > 0) {
    [state.modelPaths[index - 1], state.modelPaths[index]] = [state.modelPaths[index], state.modelPaths[index - 1]];
  }
  if (button.dataset.pathAction === "down" && index < state.modelPaths.length - 1) {
    [state.modelPaths[index + 1], state.modelPaths[index]] = [state.modelPaths[index], state.modelPaths[index + 1]];
  }
  renderModelPaths();
}

/** Solicita al host una carpeta y la incorpora a las rutas de modelos. */
async function browseModelPath() {
  if (state.library.mode !== "host") return;
  const selected = await state.library.selectFolder(ui.modelPathInput.value || state.modelPaths.at(-1) || "");
  if (selected.path) addModelPath(selected.path);
}

/** Solicita al host una nueva ubicacion para la biblioteca WNF. */
async function browseLibraryPath() {
  if (state.library.mode !== "host") return;
  const selected = await state.library.selectFolder(ui.libraryPathInput.value);
  if (selected.path) ui.libraryPathInput.value = selected.path;
}

/** Muestra si la credencial existe sin recibir ni exponer su valor. */
function applyOpenAISecretStatus(status = {}) {
  const configured = Boolean(status.configured);
  const sourceLabel = status.source === "environment"
    ? "Configurada desde el entorno"
    : configured
      ? status.storage === "windows-credential-manager"
        ? "Guardada en Windows Credential Manager"
        : "Guardada en el almacén seguro del sistema"
      : "No configurada";
  ui.openAISecretStatus.textContent = sourceLabel;
  ui.saveOpenAIKeyButton.disabled = state.library.mode !== "host" || status.storageAvailable === false;
  ui.verifyOpenAIKeyButton.disabled = state.library.mode !== "host" || !configured;
  ui.deleteOpenAIKeyButton.disabled = state.library.mode !== "host" || !configured || status.source === "environment";
}

/** Envia una nueva API key al almacen seguro del host y limpia el campo. */
async function saveOpenAIKey() {
  const apiKey = ui.openAIKey.value.trim();
  if (!apiKey) {
    showToast("Ingresa una API key.", "error");
    return;
  }
  setButtonBusy(ui.saveOpenAIKeyButton, true, "Guardando...");
  try {
    const status = await state.library.saveOpenAIKey(apiKey);
    ui.openAIKey.value = "";
    applyProviderAvailability();
    applyOpenAISecretStatus(status);
    configureCaptureModels();
    showToast("API key guardada de forma segura.", "success");
  } catch (error) {
    handleError(error);
  } finally {
    setButtonBusy(ui.saveOpenAIKeyButton, false);
  }
}

/** Elimina la credencial persistida despues de una confirmacion explicita. */
async function deleteOpenAIKey() {
  const confirmed = await askConfirmation("Eliminar API key", "La credencial guardada dejará de estar disponible.", "Eliminar");
  if (!confirmed) return;
  try {
    const status = await state.library.deleteOpenAIKey();
    applyProviderAvailability();
    applyOpenAISecretStatus(status);
    configureCaptureModels();
    showToast("API key eliminada.", "success");
  } catch (error) {
    handleError(error);
  }
}

/** Comprueba la credencial mediante el host sin mostrarla en el navegador. */
async function verifyOpenAIKey() {
  ui.verifyOpenAIKeyButton.disabled = true;
  try {
    await state.library.verifyOpenAIKey();
    soundFeedback.play("complete");
    showToast("La credencial fue aceptada por OpenAI.", "success");
  } catch (error) {
    handleError(error);
  } finally {
    ui.verifyOpenAIKeyButton.disabled = false;
  }
}

/**
 * Persiste los valores actuales de Ajustes y re-sincroniza la interfaz.
 */
async function saveSettings() {
  setButtonBusy(ui.saveSettingsButton, true, "Guardando...");
  try {
    state.config = await state.library.saveConfig({
      provider: ui.settingsProvider.value,
      language: ui.settingsLanguage.value,
      localModel: ui.settingsLocalModel.value,
      whisperCppModel: ui.settingsWhisperCppModel.disabled ? "" : ui.settingsWhisperCppModel.value,
      localDevice: ui.settingsLocalDevice.value,
      computeType: ui.settingsComputeType.value,
      openaiModel: ui.settingsOpenAIModel.value,
      openAfterSave: ui.openAfterSave.checked,
      confirmDelete: ui.confirmDelete.checked,
      trashEnabled: ui.trashEnabled.checked,
      notificationHistoryEnabled: ui.notificationHistoryEnabled.checked,
      libraryView: state.libraryView,
      soundsEnabled: ui.settingsSoundsEnabled.checked,
      soundVolume: Number(ui.settingsSoundVolume.value) / 100,
      libraryPath: ui.libraryPathInput.value.trim(),
      modelPaths: [...state.modelPaths],
      moveLibrary: ui.moveLibrary.checked,
    });
    ui.moveLibrary.checked = false;
    applyProviderAvailability();
    applySettingsToUi();
    ui.storagePathLabel.textContent = state.library.status.dataPath || "IndexedDB";
    clearDetail();
    await refreshLibrary();
    showToast("Ajustes guardados.", "success");
  } catch (error) {
    handleError(error);
  } finally {
    setButtonBusy(ui.saveSettingsButton, false);
  }
}

/**
 * Punto unico de manejo de errores visibles para el usuario.
 */
function handleError(error, { sound = true } = {}) {
  console.error(error);
  if (sound) soundFeedback.play("error");
  showToast(error?.message || "Ocurrió un error inesperado.", "error", 6500);
}

/**
 * Conecta todos los eventos DOM de la aplicacion.
 * Mantener este bloque al final ayuda a ver rapido que accion dispara cada UI.
 */
function bindEvents() {
  ui.navigation.forEach((button) => button.addEventListener("click", () => showScreen(button.dataset.screenTarget)));
  ui.notificationButton.addEventListener("click", (event) => {
    event.stopPropagation();
    toggleNotificationPanel();
  });
  ui.notificationPanel.addEventListener("click", (event) => event.stopPropagation());
  ui.clearNotificationsButton.addEventListener("click", () => {
    state.notifications = [];
    state.notificationUnread = 0;
    saveNotificationHistory();
    renderNotificationHistory();
  });
  document.addEventListener("click", () => toggleNotificationPanel(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") toggleNotificationPanel(false);
  });
  ui.recordModeButton.addEventListener("click", () => setInputMode("record"));
  ui.uploadModeButton.addEventListener("click", () => setInputMode("upload"));
  ui.recordButton.addEventListener("click", startRecording);
  ui.pauseButton.addEventListener("click", pauseRecording);
  ui.resumeButton.addEventListener("click", resumeRecording);
  ui.stopButton.addEventListener("click", stopRecording);
  ui.clearAudioButton.addEventListener("click", clearCaptureAudio);
  ui.audioFile.addEventListener("change", () => handleAudioFile(ui.audioFile.files?.[0]).catch(handleError));
  ["dragenter", "dragover"].forEach((eventName) => ui.audioDropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    ui.audioDropZone.classList.add("is-dragging");
  }));
  ["dragleave", "drop"].forEach((eventName) => ui.audioDropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    ui.audioDropZone.classList.remove("is-dragging");
  }));
  ui.audioDropZone.addEventListener("drop", (event) => handleAudioFile(event.dataTransfer?.files?.[0]).catch(handleError));
  ui.captureProvider.addEventListener("change", () => configureCaptureModels());
  ui.captureModel.addEventListener("change", updateCaptureModelHint);
  ui.transcribeButton.addEventListener("click", transcribeCapture);
  ui.cancelTranscriptionButton.addEventListener("click", cancelTranscription);
  ui.copyTranscriptionButton.addEventListener("click", copyTranscription);
  ui.exportDraftButton.addEventListener("click", exportDraft);
  ui.saveLibraryButton.addEventListener("click", saveDraft);
  ui.transcriptionText.addEventListener("input", () => {
    if (state.transcriptMeta.provider !== "manual" && !ui.transcriptionText.value.trim()) resetTranscriptMeta();
    updateTranscriptStats();
  });
  ui.captureAudioPlayer.addEventListener("loadedmetadata", () => {
    if (state.captureAudio && !state.captureAudio.durationMs && Number.isFinite(ui.captureAudioPlayer.duration)) {
      state.captureAudio.durationMs = Math.round(ui.captureAudioPlayer.duration * 1000);
    }
  });
  ui.librarySearch.addEventListener("input", renderNoteList);
  ui.libraryListViewButton.addEventListener("click", () => setLibraryView("list"));
  ui.libraryGridViewButton.addEventListener("click", () => setLibraryView("grid"));
  ui.createFolderButton.addEventListener("click", () => openFolderDialog("create"));
  ui.trashViewButton.addEventListener("click", () => {
    state.libraryScope = state.libraryScope === "trash" ? "library" : "trash";
    state.libraryFolderId = null;
    clearDetail();
    refreshLibrary().catch(handleError);
  });
  ui.importWnfButton.addEventListener("click", () => ui.wnfFileInput.click());
  ui.wnfFileInput.addEventListener("change", () => importWnf(ui.wnfFileInput.files?.[0]));
  ui.newNoteButton.addEventListener("click", async () => {
    await resetDraft();
    showScreen("capture");
  });
  ui.updateNoteButton.addEventListener("click", updateSelectedNote);
  ui.deleteNoteButton.addEventListener("click", deleteSelectedNote);
  ui.restoreNoteButton.addEventListener("click", () => restoreSelectedNote().catch(handleError));
  ui.exportNoteButton.addEventListener("click", exportSelectedPackage);
  ui.exportAudioButton.addEventListener("click", exportSelectedAudio);
  ui.exportTextButton.addEventListener("click", exportSelectedText);
  ui.detailAudioPlayer.addEventListener("error", () => {
    if (state.selectedId) showToast("El navegador no pudo reproducir este códec; el audio original sigue disponible para exportar.", "error", 6500);
  });
  ui.folderDialogForm.addEventListener("submit", (event) => {
    event.preventDefault();
    ui.folderDialog.close(event.submitter?.value || "confirm");
  });
  ui.folderDialog.addEventListener("close", () => commitFolderDialog().catch(handleError));
  ui.receivedUseDialog.addEventListener("close", () => commitReceivedUse().catch(handleError));
  ui.utilityAudioFile.addEventListener("change", () => handleUtilityFile(ui.utilityAudioFile.files?.[0]));
  ui.convertAudioButton.addEventListener("click", convertUtilityAudio);
  ui.cancelUtilityButton.addEventListener("click", cancelUtilityAudio);
  ui.startLanButton.addEventListener("click", () => startLanTransfer().catch(handleError));
  ui.stopLanButton.addEventListener("click", () => stopLanTransfer().catch(handleError));
  ui.copyLanAddressButton.addEventListener("click", copyLanAddress);
  ui.refreshReceivedButton.addEventListener("click", () => refreshLanStatus().catch(handleError));
  ui.settingsSoundVolume.addEventListener("input", () => {
    ui.soundVolumeOutput.textContent = `${ui.settingsSoundVolume.value}%`;
    soundFeedback.configure({ volume: Number(ui.settingsSoundVolume.value) / 100 });
  });
  ui.settingsSoundsEnabled.addEventListener("change", () => {
    soundFeedback.configure({ enabled: ui.settingsSoundsEnabled.checked });
  });
  ui.notificationHistoryEnabled.addEventListener("change", () => {
    state.config.notificationHistoryEnabled = ui.notificationHistoryEnabled.checked;
    renderNotificationHistory();
  });
  ui.selectLibraryPathButton.addEventListener("click", () => browseLibraryPath().catch(handleError));
  ui.browseModelPathButton.addEventListener("click", () => browseModelPath().catch(handleError));
  ui.addModelPathButton.addEventListener("click", () => addModelPath(ui.modelPathInput.value));
  ui.modelPathInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      addModelPath(ui.modelPathInput.value);
    }
  });
  ui.modelPathList.addEventListener("click", changeModelPathOrder);
  ui.saveOpenAIKeyButton.addEventListener("click", saveOpenAIKey);
  ui.verifyOpenAIKeyButton.addEventListener("click", verifyOpenAIKey);
  ui.deleteOpenAIKeyButton.addEventListener("click", deleteOpenAIKey);
  ui.saveSettingsButton.addEventListener("click", saveSettings);
  window.addEventListener("beforeunload", () => {
    if (state.captureAudioUrl) URL.revokeObjectURL(state.captureAudioUrl);
    if (state.detailAudioSource?.revoke) URL.revokeObjectURL(state.detailAudioSource.url);
  });
}

/**
 * Secuencia de arranque de la app:
 * iconos, eventos, biblioteca/configuracion, estado inicial y primer render.
 */
async function initialize() {
  refreshIcons();
  bindEvents();
  loadNotificationHistory();
  drawLevels();
  ui.captureTitle.value = defaultNoteTitle();
  try {
    state.library = await createLibrary();
    state.config = await state.library.getConfig();
    ui.storageModeLabel.textContent = state.library.mode === "host" ? "Biblioteca de archivos .wnf" : "Biblioteca del navegador";
    ui.storagePathLabel.textContent = state.library.status.dataPath || "IndexedDB";
    applyProviderAvailability();
    applySettingsToUi();
    resetTranscriptMeta();
    updateTranscriptStats();
    updateProviderStatus();
    updateCaptureActions();
    handleUtilityFile(ui.utilityAudioFile.files?.[0]);
    await refreshLibrary();
    renderRecorderState();
  } catch (error) {
    handleError(error);
  } finally {
    ui.appShell.inert = false;
    ui.appShell.removeAttribute("inert");
    ui.appShell.setAttribute("aria-busy", "false");
  }
}

initialize();
