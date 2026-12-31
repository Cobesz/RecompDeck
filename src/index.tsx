import { callable, definePlugin, toaster, useQuickAccessVisible } from "@decky/api";
import {
  ButtonItem,
  ConfirmModal,
  DialogButton,
  Field,
  Focusable,
  GamepadButton,
  ModalRoot,
  NavEntryPositionPreferences,
  PanelSection,
  PanelSectionRow,
  ProgressBar,
  TextField,
  ToggleField,
  showModal,
} from "@decky/ui";
import type { GamepadEvent } from "@decky/ui";
import {
  createRef,
  useEffect,
  useRef,
  useState,
  type ComponentProps,
  type ComponentType,
  type CSSProperties,
  type ReactNode,
  type RefObject,
} from "react";
import {
  FaCheck,
  FaChevronDown,
  FaChevronLeft,
  FaChevronRight,
  FaChevronUp,
  FaDownload,
  FaEllipsisV,
  FaSyncAlt,
  FaTrashAlt,
} from "react-icons/fa";


type Job = {
  id: string;
  kind: string;
  target_id: string;
  name: string;
  state: "queued" | "running" | "done" | "error" | "cancelled";
  phase: string;
  progress: number;
  message: string;
  error: string | null;
  cancel_requested: boolean;
  log_tail: string[];
  result: Record<string, unknown>;
  transfer?: {
    done: number;
    total: number;
    bytes_per_second: number;
  } | null;
};

type NotificationItem = {
  category: string;
  title: string;
  body: string;
  critical?: boolean;
};

type Installed = {
  id: string;
  name: string;
  game: string;
  games?: { id: string; name: string; full_id: string; in_steam: boolean }[];
  steam_games_pending?: boolean;
  version: string;
  tag: string;
  path: string;
  pinned: boolean;
  local: boolean;
  proton: boolean;
  set_up: string;
  build_cut: boolean;
  can_rebuild?: boolean;
  prepare_opts?: Record<string, boolean>;
  update_available: boolean;
  update_status: string;
  target_tag: string | null;
  asset_name: string | null;
  update_size: number | null;
  update_notes: string | null;
  update_error: string | null;
  update_offline: boolean;
  can_update: boolean;
  in_steam: boolean;
  dump_warning?: string | null;
};

type RomMatch = {
  path: string;
  name: string;
  title: string;
  system: string;
  region: string;
  size: number;
  source?: "local" | "romm";
  romm_id?: number;
  downloadable?: boolean;
};

type LocalSave = {
  name: string;
  size: number;
  modified_at: number;
  content_hash: string;
};

type RemoteSave = {
  id: number;
  file_name: string;
  file_extension: string;
  file_size_bytes: number;
  emulator: string;
  slot: string;
  content_hash: string;
  created_at: string;
  updated_at: string;
  is_favorite: boolean;
  labels: string[];
  local_name?: string;
};

type SavesInfo = {
  game_id: string;
  romm_id: number;
  system: string;
  retrodeck_system: string;
  rom_filename: string;
  local: LocalSave[];
  remote: RemoteSave[];
  error: string | null;
  saves_dir: string | null;
  target_dir: string | null;
  auto_download: boolean;
};

type RecompSaveSpot = {
  template: string;
  source: string;
  path: string;
  kind: string;
  exists: boolean;
};

type RecompSaveFile = {
  spot: number;
  rel: string;
  path: string;
  size: number;
  modified_at: number;
};

type RecompSaveOverview = {
  recomp_id: string;
  name: string;
  save_status: "ready" | "unknown" | "unsupported";
  save_reason: string | null;
  save_source: string | null;
  romm_id: number | null;
  romm_matched: boolean;
  auto_sync: boolean;
  sync_status: "synced" | "pending" | "uploading" | "downloading" | "error" | "not_synced";
  last_sync_at: number | null;
  last_error: string | null;
  pending: boolean;
  running: boolean;
};

type RecompSavesInfo = {
  recomp_id: string;
  name: string;
  save_status: "ready" | "unknown" | "unsupported";
  save_source: string | null;
  reason: string | null;
  spots: RecompSaveSpot[];
  warnings: string[];
  file_count: number;
  total_size: number;
  files: RecompSaveFile[];
  romm_id: number | null;
  romm_matched: boolean;
  signed_in: boolean;
  auto_sync: boolean;
  sync: {
    status: string;
    last_sync_at: number | null;
    last_save_id: number | null;
    error: string | null;
    pending: boolean;
  };
  remote: RemoteSave[];
  remote_error: string | null;
  running: boolean;
};

type FirmwareItem = {
  id: number;
  file_name: string;
  file_size_bytes: number;
  md5_hash: string;
  sha1_hash: string;
  crc_hash: string;
  platform_id: number | null;
  platform_slug: string;
  platform_fs_slug: string;
  platform_name: string;
};

type FirmwareList = {
  items: FirmwareItem[];
  total: number;
  limit: number;
  bios_dir: string | null;
};

type CandidateInput = {
  id: string;
  label: string;
  role: string;
  required: boolean;
  optional: boolean;
  selected_path: string;
  matches: RomMatch[];
};

type PrepareOption = {
  id: string;
  label: string;
  note: string;
  default: boolean;
  license: { name?: string; url?: string } | null;
  gpu: string;
  os: string[];
  required: boolean;
};

type Candidate = {
  id: string;
  uid?: string;
  name: string;
  game: string;
  game_id?: string;
  game_name?: string;
  full_id?: string;
  is_multi_game?: boolean;
  game_count?: number;
  release_game?: string;
  already_installed?: boolean;
  add_game?: boolean;
  origin: string;
  repo: string;
  author: string;
  tag: string;
  version: string;
  blurb: string;
  supported: boolean;
  unsupported_reason: string | null;
  manifest_known: boolean;
  dump_mismatch?: boolean;
  easy_install: boolean;
  input_id: string;
  input_label: string;
  input_hint: string;
  selected_path: string;
  matches: RomMatch[];
  inputs?: CandidateInput[];
  prepare_options?: PrepareOption[];
  downloads?: number;
  play_score?: number | null;
  play_score_count?: number;
  released_at?: string | null;
};

type LauncherInfo = {
  found: boolean;
  data_dir: string | null;
  library_path: string | null;
  source: string;
  launcher_running: boolean;
  format: number | null;
  read_only: boolean;
  read_only_reason: string | null;
  error: string | null;
  library_dir: string | null;
  library_dirs: string[];
  rom_dirs: string[];
  roms_source: string;
  roms_count: number;
  offline: boolean;
  catalog_source: string | null;
  last_refresh: number | null;
  refresh_error: string | null;
  installed: boolean;
  launcher_path: string | null;
  launcher_kind: string;
  onboarded: boolean;
  ready: boolean;
  setup_done: boolean | null;
  gaming_mode?: boolean;
};

type RommInfo = {
  configured: boolean;
  signed_in: boolean;
  url: string;
  allow_insecure_ssl: boolean;
  download_dir: string;
  download_dir_is_override?: boolean;
  download_dir_uses_local_root?: boolean;
  user: string;
  server_version: string | null;
  error: string | null;
  offline: boolean;
  from_cache: boolean;
  last_refresh: number | null;
  platforms: number;
  roms: number;
};

type RetroDeckSystemInfo = {
  name: string;
  recomp_system: string;
  fullname: string;
  rom_dir: string | null;
  extensions: string[];
  emulator_available: boolean;
};

type RetroDeckInfo = {
  found: boolean;
  installed: boolean;
  ready: boolean;
  flatpak_available: boolean;
  home_dir: string | null;
  roms_dir: string | null;
  saves_dir: string | null;
  bios_dir: string | null;
  system_count: number;
  systems: RetroDeckSystemInfo[];
  error: string | null;
  warnings: string[];
};

type InstallGame = {
  id: string;
  name: string;
  system: string;
  retrodeck_system: string | null;
  platform_name: string;
  platform_slug: string;
  platform_fs_slug: string;
  romm_id: number | null;
  romm_ids: number[];
  selected_path: string;
  matches: RomMatch[];
  recomps: Candidate[];
  has_easy_recomp: boolean;
  has_non_easy_recomp?: boolean;
  hidden_non_easy_recomps: number;
  hidden_easy_recomps?: number;
  include_non_easy: boolean;
  installed_recomp: boolean;
  emulator_available: boolean;
  emulator_reason: string;
  emulator_label: string;
  has_local?: boolean;
  has_romm?: boolean;
  sources?: string[];
};

type InstallFilter = "easy" | "recomps" | "emulation";

type InstallFilterCount = { shown: number; hidden: number };
type InstallCategoryCounts = { easy: number; non_easy: number; emulation: number };
type InstallFilterState = { easy: boolean; nonEasy: boolean; emulation: boolean };

type InstallList = {
  items: InstallGame[];
  total: number;
  offset: number;
  limit: number;
  include_non_easy: boolean;
  mode?: string;
  filter_counts?: Record<InstallFilter, InstallFilterCount>;
  category_counts?: InstallCategoryCounts;
  available_total?: number;
  hidden_count?: number;
  romm_signed_in: boolean;
  romm_configured: boolean;
  romm_error: string | null;
  romm_games: number;
  local_rom_dirs?: string[];
  local_games?: number;
  local_warnings?: string[];
  platforms: number;
  non_easy_total: number;
};

type LocalDirScan = {
  path: string;
  exists: boolean;
  is_dir: boolean;
  writable: boolean;
  network: boolean;
  games: number;
  systems: Record<string, number>;
  warnings: string[];
};

type LocalRomsInfo = {
  dirs: string[];
  primary: string | null;
  suggested_dir: string;
  count: number;
  scan: LocalDirScan[];
  warnings: string[];
};

type RomDirCheck = {
  path: string;
  exists: boolean;
  created: boolean;
  is_dir: boolean;
  writable: boolean;
  network: boolean;
  games: number;
  systems: Record<string, number>;
  warnings: string[];
  error: string | null;
};

type EmulationShortcut = {
  id: string;
  name: string;
  system: string;
  recomp_system: string;
  rom_path: string;
  source: string;
  created_at: number;
  updated_at: number;
  in_steam: boolean;
};

type CleanupItem = {
  kind: "backup" | "rom";
  path: string;
  label: string;
  size: number;
  files: number;
  whitelisted: boolean;
  reason: string;
};

type CleanupScan = {
  items: CleanupItem[];
  total_count: number;
  total_size: number;
  whitelisted_count: number;
  whitelisted_size: number;
  categories: Record<string, { count: number; size: number }>;
  whitelist: string[];
};

type CleanupResult = {
  removed: number;
  skipped: number;
  freed_bytes: number;
  errors: string[];
};

type Snapshot = {
  version: string;
  launcher: LauncherInfo;
  installed: Installed[];
  candidates: Candidate[];
  jobs: Job[];
  settings: {
    data_dir?: string;
    romm_url?: string;
    romm_allow_insecure_ssl?: boolean;
    romm_download_dir?: string;
    romm_saves_auto_download?: boolean;
    recomp_saves_auto_sync?: boolean;
    notify_updates?: boolean;
    notify_jobs?: boolean;
    notify_save_errors?: boolean;
    local_rom_dirs?: string[];
    cleanup_whitelist?: string[];
    setup_wizard_completed?: boolean;
  };
  romm?: RommInfo;
  local_roms?: LocalRomsInfo;
  recomp_saves?: RecompSaveOverview[];
  retrodeck?: RetroDeckInfo;
  emulation?: {
    available: boolean;
    total: number;
    shortcuts: EmulationShortcut[];
  };
  summary: {
    installed: number;
    updates: number;
    candidates: number;
    candidates_supported: number;
    jobs_active: number;
  };
};

const getSnapshot = callable<[], Snapshot>("get_snapshot");
const refreshAll = callable<[boolean], Snapshot>("refresh");
const rescanRoms = callable<[], Snapshot>("rescan_roms");
const startUpdate = callable<[string, string | null], Job>("start_update");
const startInstall = callable<
  [
    string,
    string | null,
    Record<string, string> | null,
    Record<string, boolean> | null,
    boolean,
    string | null,
  ],
  Job
>("start_install");
const cancelJob = callable<[string], Job | null>("cancel_job");
const addInstalledToSteam = callable<[string], Job>("add_installed_to_steam");
const startRebuild = callable<[string], Job>("start_rebuild");
const restartSteam = callable<[], Job>("restart_steam");
const deleteInstalled = callable<[string], Job>("delete_installed");
const installRecompLauncher = callable<[], Job>("install_recomp_launcher");
const setupRecompLauncher = callable<
  [],
  {
    data_dir: string;
    library_path: string;
    library_dir: string;
    created: boolean;
    already_done: boolean;
  }
>("setup_recomp_launcher");
const openRecompLauncher = callable<[], { launched: boolean; path: string; kind: string }>(
  "open_recomp_launcher",
);
const openLocalRomFolder = callable<[], { opened: boolean; path: string }>(
  "open_local_rom_folder",
);
type SettingsPatch = {
  data_dir?: string;
  romm_url?: string;
  romm_allow_insecure_ssl?: boolean;
  romm_download_dir?: string;
  romm_saves_auto_download?: boolean;
  recomp_saves_auto_sync?: boolean;
  notify_updates?: boolean;
  notify_jobs?: boolean;
  notify_save_errors?: boolean;
  local_rom_dirs?: string[];
  cleanup_whitelist?: string[];
  setup_wizard_completed?: boolean;
};
const saveSettings = callable<[SettingsPatch], Snapshot>("save_settings");
const checkSetup = callable<[], Snapshot>("check_setup");
const checkRomDir = callable<[string, boolean], RomDirCheck>("check_rom_dir");
const rommSignInPassword = callable<
  [string, string, string, boolean],
  Snapshot
>("romm_sign_in_password");
const rommSignInToken = callable<[string, string, boolean], Snapshot>("romm_sign_in_token");
const rommSignInPairing = callable<[string, string, boolean], Snapshot>("romm_sign_in_pairing");
const rommSignOut = callable<[], Snapshot>("romm_sign_out");
const listInstallGames = callable<
  [string, number, number, boolean, string, boolean, boolean, boolean],
  InstallList
>("list_install_games");
const installRetrodeck = callable<[], Job>("install_retrodeck");
const openRetrodeck = callable<
  [],
  { launched: boolean; kind: string; app_id: string; command: string[] }
>("open_retrodeck");
const getJob = callable<[string, boolean], Job | null>("get_job");
const pollNotifications = callable<[], NotificationItem[]>("poll_notifications");
const clearJobs = callable<[], { cleared: number }>("clear_jobs");
const scanCleanup = callable<[], CleanupScan>("scan_cleanup");
const startCleanup = callable<[], Job>("start_cleanup");
const startEmulation = callable<[string, string, string], Job>("start_emulation");
const removeEmulation = callable<[string], Job>("remove_emulation");
const getEmulationSaves = callable<
  [string, string, number | null],
  SavesInfo
>("get_emulation_saves");
const startSaveUpload = callable<
  [string, string, string, number | null],
  Job
>("start_save_upload");
const startSaveDownload = callable<
  [string, string, number | null, number | null],
  Job
>("start_save_download");
const listFirmware = callable<[string, number], FirmwareList>("list_firmware");
const startFirmwareDownload = callable<[number], Job>("start_firmware_download");
const getRecompSaves = callable<[string], RecompSavesInfo>("get_recomp_saves");
const startRecompSaveUpload = callable<[string], Job>("start_recomp_save_upload");
const startRecompSaveDownload = callable<[string, number], Job>("start_recomp_save_download");

type Tab = "updates" | "install" | "settings";
const TAB_ORDER: Tab[] = ["updates", "install", "settings"];
type SettingsSectionId =
  | "connections"
  | "saves"
  | "firmware"
  | "retrodeck"
  | "launcher"
  | "notifications"
  | "advanced";
const INSTALL_PAGE_SIZE = 100;
const PLATFORM_LABELS: Record<string, string> = {
  snes: "SNES",
  nes: "NES",
  n64: "N64",
  gb: "Game Boy",
  gbc: "Game Boy Color",
  gba: "GBA",
  nds: "DS",
  "3ds": "3DS",
  gc: "GameCube",
  wii: "Wii",
  wiiu: "Wii U",
  switch: "Switch",
  switch2: "Switch 2",
  ps1: "PlayStation",
  ps2: "PS2",
  ps3: "PS3",
  ps4: "PS4",
  psp: "PSP",
  xbox: "Xbox",
  x360: "Xbox 360",
  genesis: "Genesis",
  dc: "Dreamcast",
  saturn: "Saturn",
  arcade: "Arcade",
  pc: "PC",
};

function platformLabel(origin: string): string {
  const key = (origin || "").toLowerCase();
  return PLATFORM_LABELS[key] ?? (key ? key.toUpperCase() : "Other");
}

function truncate(text: string, max: number): string {
  const clean = text.replace(/\s+/g, " ").trim();
  return clean.length > max ? `${clean.slice(0, max).trimEnd()}…` : clean;
}

function errorText(err: unknown): string {
  if (err instanceof Error) return err.message;
  if (typeof err === "string") return err;
  try {
    return JSON.stringify(err);
  } catch {
    return String(err);
  }
}


function baseName(path: string): string {
  const parts = path.replace(/\\/g, "/").split("/");
  return parts[parts.length - 1] || path;
}

function humanSize(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) return "";
  let value = bytes;
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return i === 0 ? `${Math.round(value)} ${units[i]}` : `${value.toFixed(1)} ${units[i]}`;
}

function transferText(transfer: Job["transfer"]): string {
  if (!transfer) return "";
  const done = transfer.done > 0 ? humanSize(transfer.done) || "0 B" : "0 B";
  const total = transfer.total > 0 ? humanSize(transfer.total) : "";
  const size = total ? `${done} / ${total}` : done;
  const speed =
    transfer.bytes_per_second > 0 ? `${humanSize(transfer.bytes_per_second)}/s` : "";
  return speed ? `${size} · ${speed}` : size;
}

const PHASE_LABELS: Record<string, string> = {
  apply: "Installing",
  delete: "Removing files",
  download: "Downloading",
  extract: "Extracting",
  install: "Installing",
  metadata: "Checking",
  prepare: "Preparing",
  release: "Checking release",
  restore: "Restoring saves",
  save: "Downloading save",
  scan: "Scanning",
  setup: "Setting up",
  shortcut: "Creating launcher",
  snapshot: "Preparing snapshot",
  steam: "Updating Steam",
  unpack: "Extracting",
  upload: "Uploading",
};

function phaseLabel(phase: string): string {
  if (!phase) return "Working";
  return PHASE_LABELS[phase] || phase;
}

function jobDetailText(job: Job): string {
  const message = job.message && job.message !== job.error ? job.message : "";
  if (job.state === "running") {
    const transfer = transferText(job.transfer);
    if (transfer) return transfer;
  }
  if (!message) return "";
  if (job.state === "running") {
    const label = phaseLabel(job.phase).toLowerCase();
    const plain = message.replace(/[.…]+$/g, "").trim().toLowerCase();
    if (plain === label) return "";
  }
  return message;
}

function compactNumber(value: number | null | undefined): string {
  const n = Number(value || 0);
  if (!Number.isFinite(n) || n <= 0) return "0";
  if (n >= 1_000_000_000) return `${(n / 1_000_000_000).toFixed(1).replace(/\.0$/, "")}B`;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, "")}k`;
  return String(Math.round(n));
}

function recompStatsLine(recomp: {
  downloads?: number;
  play_score?: number | null;
  play_score_count?: number;
}): string {
  const parts: string[] = [];
  if (Number(recomp.downloads || 0) > 0) {
    parts.push(`${compactNumber(recomp.downloads)} downloads`);
  }
  if (typeof recomp.play_score === "number") {
    const count = Number(recomp.play_score_count || 0);
    parts.push(
      `Playability ${Math.round(recomp.play_score)}%${
        count > 0 ? ` (${compactNumber(count)} ratings)` : " (no ratings yet)"
      }`,
    );
  }
  return parts.join(" · ");
}

function updatedLabel(releasedAt: string | null | undefined): {
  text: string;
  color?: string;
} | null {
  if (!releasedAt) return null;
  const timestamp = Date.parse(releasedAt);
  if (!Number.isFinite(timestamp)) return null;
  const days = Math.floor(Math.max(0, Date.now() - timestamp) / 86_400_000);
  if (days < 1) return { text: "Updated today" };
  if (days === 1) return { text: "Updated 1 day ago" };
  if (days < 30) return { text: `Updated ${days} days ago` };
  const months = Math.floor(days / 30);
  if (months >= 12) {
    const years = Math.max(1, Math.floor(months / 12));
    return {
      text: `Last update ${years} year${years === 1 ? "" : "s"} ago`,
      color: "#ffb4ab",
    };
  }
  return {
    text: `Last update ${months} month${months === 1 ? "" : "s"} ago`,
    color: "#ffd27f",
  };
}

function RecompStats({
  recomp,
  style,
}: {
  recomp: {
    downloads?: number;
    play_score?: number | null;
    play_score_count?: number;
    released_at?: string | null;
  };
  style?: CSSProperties;
}) {
  const stats = recompStatsLine(recomp);
  const updated = updatedLabel(recomp.released_at);
  if (!stats && !updated) return null;
  return (
    <div style={style}>
      {stats}
      {stats && updated ? " · " : ""}
      {updated && (
        <span style={updated.color ? { color: updated.color } : undefined}>
          {updated.text}
        </span>
      )}
    </div>
  );
}

function timeText(ts: number | null): string {
  if (!ts) return "not yet";
  try {
    return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "unknown";
  }
}

function previewText(text: string, max = 240): string {
  const plain = text
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^#{1,6}\s*/gm, "")
    .replace(/(\*\*|__|`)/g, "")
    .replace(/^[ \t]*[-*+]\s+/gm, "• ")
    .replace(/\r/g, "")
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return plain.length > max ? `${plain.slice(0, max).trimEnd()}…` : plain;
}

const cardStyle = {
  padding: "8px 12px",
  borderBottom: "1px solid rgba(255,255,255,0.08)",
};

const muted = { fontSize: "12px", opacity: 0.75 };
const errorStyle = { fontSize: "12px", color: "#ffb4ab", overflowWrap: "anywhere" as const };
const warningStyle = { fontSize: "12px", color: "#ffd27f", overflowWrap: "anywhere" as const };
const pillStyle = {
  flexShrink: 0,
  padding: "1px 5px",
  borderRadius: 999,
  background: "rgba(255,255,255,0.11)",
  color: "#b9c8d5",
  fontSize: 9,
  fontWeight: 700,
  letterSpacing: "0.03em",
  textTransform: "uppercase" as const,
};
const smallButtonStyle = {
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  gap: 6,
  marginTop: 5,
  padding: "5px 9px",
  border: "1px solid rgba(255,255,255,0.14)",
  borderRadius: 4,
  background: "rgba(255,255,255,0.07)",
  color: "#dce8f2",
  fontSize: 11,
  cursor: "pointer",
};
const inlineButtonStyle = { ...smallButtonStyle, marginTop: 0 };
const destructiveButtonStyle = {
  ...inlineButtonStyle,
  border: "1px solid rgba(255,112,112,0.55)",
  background: "rgba(178,42,42,0.35)",
  color: "#ffd9d9",
};
const actionRowStyle = {
  display: "flex",
  alignItems: "center",
  flexWrap: "wrap" as const,
  gap: 6,
  marginTop: 6,
};
const easyPillStyle = {
  ...pillStyle,
  background: "rgba(72,199,116,0.18)",
  color: "#90e5b2",
};
const manualPillStyle = {
  ...pillStyle,
  background: "rgba(255,178,83,0.16)",
  color: "#ffd08a",
};
const unsupportedPillStyle = {
  ...pillStyle,
  background: "rgba(255,107,107,0.16)",
  color: "#ffb4ab",
};
const choiceBoxStyle = {
  marginTop: 8,
  padding: "8px 9px 10px",
  borderRadius: 8,
  border: "1px solid rgba(255,255,255,0.09)",
  background: "rgba(255,255,255,0.03)",
};
const compactFilterStyle = {
  flex: "1 1 0",
  minWidth: 0,
  display: "flex",
  alignItems: "center",
  gap: 7,
  minHeight: 32,
  padding: "5px 8px",
  border: "1px solid rgba(255,255,255,0.10)",
  borderRadius: 6,
  background: "rgba(255,255,255,0.04)",
  color: "#9fb0be",
  fontSize: 11,
  fontWeight: 600,
  lineHeight: 1.2,
  cursor: "pointer",
  boxSizing: "border-box" as const,
};
const compactFilterActiveStyle = {
  ...compactFilterStyle,
  border: "1px solid rgba(102,192,244,0.58)",
  background: "rgba(38,111,158,0.25)",
  color: "#eaf2f8",
};
const compactFilterBoxStyle = {
  flexShrink: 0,
  width: 15,
  height: 15,
  borderRadius: 3,
  border: "1px solid rgba(255,255,255,0.30)",
  background: "rgba(0,0,0,0.20)",
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  color: "#0b1a26",
  boxSizing: "border-box" as const,
};
const compactFilterBoxCheckedStyle = {
  ...compactFilterBoxStyle,
  border: "1px solid #66c0f4",
  background: "#66c0f4",
};
const settingsRowStyle = {
  display: "flex",
  alignItems: "center",
  gap: 8,
  padding: "10px 4px",
  minHeight: 48,
  borderBottom: "1px solid rgba(255,255,255,0.08)",
  borderRadius: 6,
  cursor: "pointer",
};
const inSteamStyle = {
  ...inlineButtonStyle,
  cursor: "default",
  border: "1px solid rgba(72,199,116,0.32)",
  background: "rgba(40,120,76,0.22)",
  color: "#9be6bb",
};
const kebabButtonStyle = {
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  width: 32,
  height: 32,
  padding: 0,
  flexShrink: 0,
  border: "1px solid rgba(255,255,255,0.14)",
  borderRadius: 6,
  background: "rgba(255,255,255,0.05)",
  color: "#dce6ef",
  cursor: "pointer",
  boxSizing: "border-box" as const,
};
const keyboardFocusCss = `
.recompdeck-focus-ring:focus,
.recompdeck-focus-ring:focus-visible,
.recompdeck-focus-ring.gpfocus,
.recompdeck-focus-ring:has(.gpfocus) {
  outline: none !important;
  box-shadow: 0 0 0 2px #66c0f4, 0 0 0 4px rgba(102,192,244,0.20) !important;
  filter: brightness(1.14);
  position: relative;
  z-index: 2;
}
.recompdeck-row-focus:focus,
.recompdeck-row-focus:focus-visible,
.recompdeck-row-focus.gpfocus,
.recompdeck-row-focus:has(.gpfocus) {
  background-color: rgba(102,192,244,0.14) !important;
  background-image: linear-gradient(90deg, rgba(102,192,244,0.22), rgba(102,192,244,0.10)) !important;
}
.recompdeck-danger-focus:focus,
.recompdeck-danger-focus:focus-visible,
.recompdeck-danger-focus.gpfocus {
  box-shadow: 0 0 0 2px #ff8b8b, 0 0 0 4px rgba(255,107,107,0.25) !important;
  filter: brightness(1.16);
  position: relative;
  z-index: 2;
}
`;

function confirmInstallSteam(name: string, needsDownload = false): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const modal = showModal(
      <ConfirmModal
        strTitle={`Install ${name}?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0 }}>
              RecompDeck downloads and installs <b>{name}</b>.
              {needsDownload ? " Needed ROM files are downloaded from RomM first." : ""}
            </p>
            <p style={{ marginBottom: 0 }}>
              The game is added to Steam&apos;s <b>Non-Steam Games</b> tab. Afterwards
              you can restart Steam to load the shortcut, or restart it yourself later.
            </p>
          </div>
        }
        strOKButtonText="Install"
        strCancelButtonText="Cancel"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

function confirmEmulationSteam(
  name: string,
  systemLabel: string,
  needsDownload: boolean,
): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const modal = showModal(
      <ConfirmModal
        strTitle={`Add ${name} with RetroDECK?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0 }}>
              RecompDeck adds a Steam shortcut that starts <b>{name}</b> through RetroDECK (
              {systemLabel}).
              {needsDownload ? " Its ROM file is downloaded from RomM first." : ""}
            </p>
            <p style={{ marginBottom: 0 }}>
              The shortcut appears in Steam&apos;s <b>Non-Steam Games</b> tab. Afterwards
              you can restart Steam to load it, or restart it yourself later.
            </p>
          </div>
        }
        strOKButtonText="Add to Steam"
        strCancelButtonText="Cancel"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

function confirmInstallRetrodeck(): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const modal = showModal(
      <ConfirmModal
        strTitle="Install RetroDECK from Flathub?"
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0 }}>
              RecompDeck installs <b>RetroDECK</b> as a Flatpak from Flathub. This is a large
              download and needs an internet connection.
            </p>
            <p style={{ marginBottom: 0 }}>
              Open RetroDECK once afterwards to finish its first-run setup. Discover or
              Bazaar works as an alternative.
            </p>
          </div>
        }
        strOKButtonText="Install from Flathub"
        strCancelButtonText="Cancel"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

function confirmRemoveEmulation(name: string, source = "local"): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const modal = showModal(
      <ConfirmModal
        strTitle={`Remove emulated game ${name}?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0, marginBottom: 0 }}>
              RecompDeck removes the RetroDECK shortcut and launcher script. Saves and
              RetroDECK stay intact. {source === "romm" ? "The downloaded RomM ROM is also deleted when no other installed game uses it and it is not whitelisted; you can download it again from RomM." : "The local ROM file is kept."} Afterwards
              you can restart Steam to load the change, or restart it yourself later.
            </p>
          </div>
        }
        strOKButtonText="Remove emulated game"
        strCancelButtonText="Cancel"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

function confirmAddToSteam(name: string, update = false): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const modal = showModal(
      <ConfirmModal
        strTitle={update ? `Update ${name} in Steam?` : `Add ${name} to Steam?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0, marginBottom: 0 }}>
              {update
                ? `RecompDeck updates ${name}'s Steam shortcut with the original game name and artwork.`
                : `RecompDeck adds ${name} to Steam's Non-Steam Games tab.`}{" "}
              Afterwards you can restart Steam to load it, or restart it yourself later.
            </p>
          </div>
        }
        strOKButtonText={update ? "Update shortcut" : "Add to Steam"}
        strCancelButtonText="Cancel"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

function confirmRebuildGame(name: string): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const modal = showModal(
      <ConfirmModal
        strTitle={`Rebuild ${name}?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0 }}>
              RecompDeck reruns the local setup/build for <b>{name}</b> using your
              existing inputs and options. The release is not downloaded again.
            </p>
            <p style={{ marginBottom: 0 }}>
              Saves and user files are kept. This can take a while, and progress can
              be followed in Activity.
            </p>
          </div>
        }
        strOKButtonText="Rebuild game"
        strCancelButtonText="Cancel"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

function promptSteamRestart(completed: string): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const modal = showModal(
      <ConfirmModal
        strTitle="Restart Steam now?"
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0 }}>{completed}</p>
            <p style={{ marginBottom: 0 }}>
              Restart Steam to load the change in <b>Non-Steam Games</b>, or choose{" "}
              <b>Later</b> to restart Steam yourself.
            </p>
          </div>
        }
        strOKButtonText="Restart Steam now"
        strCancelButtonText="Later"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

function confirmCleanup(scan: CleanupScan): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const removable = scan.items.filter((item) => !item.whitelisted);
    const removableSize = removable.reduce((sum, item) => sum + Number(item.size || 0), 0);
    const backupCount = removable.filter((item) => item.kind === "backup").length;
    const romCount = removable.filter((item) => item.kind === "rom").length;
    const modal = showModal(
      <ConfirmModal
        bDestructiveWarning
        strTitle="Clean up leftovers?"
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0 }}>
              Permanently delete {removable.length} leftover item(s) and free{" "}
              {humanSize(removableSize)}?
            </p>
            <p>
              {backupCount > 0
                ? `${backupCount} uninstall backup folder(s) will be removed; these may contain saves or mods. `
                : ""}
              {romCount > 0
                ? `${romCount} downloaded RomM ROM(s) no longer used by any installed game will be removed; you can download them again from RomM. `
                : ""}
              {scan.whitelisted_count > 0
                ? `${scan.whitelisted_count} whitelisted item(s) are kept. `
                : ""}
              Installed games outside uninstall backups are not touched.
            </p>
            <p style={{ marginBottom: 0 }}>
              <b>Delete these leftovers?</b> This cannot be undone.
            </p>
          </div>
        }
        strOKButtonText="Clean leftovers"
        strCancelButtonText="Cancel"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

function confirmDelete(name: string, inSteam: boolean, local: boolean): Promise<boolean> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (value: boolean) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    const modal = showModal(
      <ConfirmModal
        bDestructiveWarning
        strTitle={`Delete ${name}?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0 }}>
              {local
                ? "Removes the local build from RecompLauncher's library; its folder is kept."
                : "Removes the recomp from RecompLauncher's library and deletes its installed files."}{" "}
              {local
                ? "ROMs and other games are untouched."
                : "ROMs downloaded from RomM are also deleted when no other installed game uses them and they are not whitelisted; local ROMs and other games are untouched."}
            </p>
            {inSteam && (
              <p>
                Its Steam shortcut is also removed. Afterwards you can restart Steam to
                load the change, or restart it yourself later.
              </p>
            )}
            <p style={{ marginBottom: 0 }}>
              <b>Delete it?</b> This cannot be undone.
            </p>
          </div>
        }
        strOKButtonText="Delete"
        strCancelButtonText="Cancel"
        onOK={() => finish(true)}
        onCancel={() => finish(false)}
        onEscKeypress={() => finish(false)}
      />,
      undefined,
      { bNeverPopOut: true },
    );
    modal.ClosedPromise.then(() => finish(false));
  });
}

type ModalShellProps = {
  title: string;
  error?: string | null;
  note?: string | null;
  busy?: boolean;
  submitLabel?: string;
  submitDisabled?: boolean;
  onSubmit?: () => void;
  closeModal?: () => void;
  children?: ReactNode;
};

function ModalShell({
  title,
  error,
  note,
  busy = false,
  submitLabel = "Save",
  submitDisabled = false,
  onSubmit,
  closeModal,
  children,
}: ModalShellProps) {
  const cancel = () => {
    if (!busy) closeModal?.();
  };
  return (
    <ModalRoot
      {...(closeModal !== undefined ? { closeModal } : {})}
      onCancel={cancel}
      onEscKeypress={cancel}
      bDisableBackgroundDismiss={busy}
      {...(onSubmit
        ? {
            onOK: () => {
              if (!submitDisabled && !busy) onSubmit();
            },
            bOKDisabled: Boolean(submitDisabled || busy),
            bCloseAfterOK: false,
          }
        : {})}
    >
      <div style={{ padding: 16, minWidth: 300, maxWidth: 520, boxSizing: "border-box" }}>
        <div style={{ fontSize: 16, fontWeight: 700, marginBottom: 10, color: "#fff" }}>
          {title}
        </div>
        {children}
        {error && (
          <div
            role="alert"
            style={{
              color: "#ffb4ab",
              fontSize: 12,
              marginTop: 10,
              overflowWrap: "anywhere",
            }}
          >
            {error}
          </div>
        )}
        {note && <div style={{ ...muted, marginTop: 8 }}>{note}</div>}
        <Focusable flow-children="right" style={{ display: "flex", gap: 8, marginTop: 14 }}>
          {onSubmit ? (
            <>
              <DialogButton
                style={{ flex: 1, minWidth: 0 }}
                disabled={Boolean(submitDisabled || busy)}
                onClick={() => {
                  if (!submitDisabled && !busy) onSubmit();
                }}
              >
                {busy ? "Please wait..." : submitLabel}
              </DialogButton>
              <DialogButton style={{ flex: 1, minWidth: 0 }} disabled={busy} onClick={cancel}>
                Cancel
              </DialogButton>
            </>
          ) : (
            <DialogButton style={{ flex: 1, minWidth: 0 }} disabled={busy} onClick={cancel}>
              Close
            </DialogButton>
          )}
        </Focusable>
      </div>
    </ModalRoot>
  );
}

function InstalledActionsModal({
  item,
  onUpdateShortcut,
  onAddMissing,
  onRebuild,
  onDelete,
  closeModal,
}: {
  item: Installed;
  onUpdateShortcut?: () => void;
  onAddMissing?: () => void;
  onRebuild?: () => void;
  onDelete?: () => void;
  closeModal?: () => void;
}) {
  const run = (action?: () => void) => {
    if (!action) return;
    closeModal?.();
    action();
  };
  const hasSecondary = Boolean(item.in_steam || item.steam_games_pending || item.can_rebuild);
  return (
    <ModalShell title={item.name} closeModal={closeModal}>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {item.in_steam && (
          <DialogButton
            style={{ width: "100%", minWidth: 0 }}
            onClick={() => run(onUpdateShortcut)}
          >
            Update Steam shortcut
          </DialogButton>
        )}
        {item.steam_games_pending && (
          <DialogButton
            style={{ width: "100%", minWidth: 0 }}
            onClick={() => run(onAddMissing)}
          >
            Add missing shortcuts
          </DialogButton>
        )}
        {item.can_rebuild && (
          <DialogButton
            style={{ width: "100%", minWidth: 0 }}
            onClick={() => run(onRebuild)}
          >
            Rebuild game
          </DialogButton>
        )}
        {hasSecondary && (
          <div style={{ height: 1, background: "rgba(255,255,255,0.10)", margin: "2px 0" }} />
        )}
        <DialogButton
          style={{
            width: "100%",
            minWidth: 0,
            color: "#ffb4ab",
            borderColor: "rgba(255,112,112,0.55)",
          }}
          onClick={() => run(onDelete)}
        >
          Delete
        </DialogButton>
      </div>
    </ModalShell>
  );
}

function TextInputModal({
  title,
  label,
  initial,
  placeholder,
  description,
  allowEmpty = false,
  password = false,
  submitLabel = "Save",
  onSave,
  closeModal,
}: {
  title: string;
  label?: string;
  initial: string;
  placeholder?: string;
  description?: string;
  allowEmpty?: boolean;
  password?: boolean;
  submitLabel?: string;
  onSave: (value: string) => Promise<void>;
  closeModal?: () => void;
}) {
  const [value, setValue] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canSubmit = allowEmpty || value.trim() !== "";
  const submit = async () => {
    if (!canSubmit || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSave(value.trim());
      closeModal?.();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <ModalShell
      title={title}
      error={error}
      busy={busy}
      submitDisabled={!canSubmit}
      submitLabel={submitLabel}
      onSubmit={() => void submit()}
      closeModal={closeModal}
    >
      <TextField
        focusOnMount={true}
        label={label ?? title}
        description={description}
        placeholder={placeholder}
        value={value}
        bIsPassword={password}
        onChange={(e) => setValue(e.currentTarget.value)}
      />
    </ModalShell>
  );
}

type SignInMode = "pairing" | "password" | "token";

function ConnectRommModal({
  url,
  allowInsecureSsl,
  onConnectPassword,
  onConnectToken,
  onConnectPairing,
  closeModal,
}: {
  url: string;
  allowInsecureSsl: boolean;
  onConnectPassword: (
    username: string,
    password: string,
    url: string,
    ssl: boolean,
  ) => Promise<void>;
  onConnectToken: (token: string, url: string, ssl: boolean) => Promise<void>;
  onConnectPairing: (code: string, url: string, ssl: boolean) => Promise<void>;
  closeModal?: () => void;
}) {
  const [mode, setMode] = useState<SignInMode>("pairing");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [pairing, setPairing] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hasUrl = url.trim() !== "";
  const ready =
    hasUrl &&
    (mode === "pairing"
      ? pairing.trim() !== ""
      : mode === "token"
        ? token.trim() !== ""
        : username.trim() !== "" && password !== "");
  const submit = async () => {
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (mode === "pairing") {
        await onConnectPairing(pairing.trim(), url, allowInsecureSsl);
      } else if (mode === "token") {
        await onConnectToken(token.trim(), url, allowInsecureSsl);
      } else {
        await onConnectPassword(username.trim(), password, url, allowInsecureSsl);
      }
      closeModal?.();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const modeButton = (id: SignInMode, label: string) => {
    const active = mode === id;
    return (
      <Focusable
        role="button"
        aria-pressed={active}
        className="recompdeck-focus-ring"
        onClick={() => {
          if (busy) return;
          setMode(id);
          setError(null);
        }}
        onActivate={() => {
          if (busy) return;
          setMode(id);
          setError(null);
        }}
        style={{
          flex: 1,
          minWidth: 0,
          textAlign: "center",
          padding: "6px 4px",
          borderRadius: 5,
          border: active
            ? "1px solid rgba(102,192,244,0.72)"
            : "1px solid rgba(255,255,255,0.10)",
          background: active ? "rgba(38,111,158,0.55)" : "rgba(255,255,255,0.04)",
          color: active ? "#ffffff" : "#a7b7c5",
          fontSize: 11,
          fontWeight: 600,
          cursor: "pointer",
        }}
      >
        {label}
      </Focusable>
    );
  };
  return (
    <ModalShell
      title="Sign in to RomM"
      error={error}
      busy={busy}
      submitLabel="Sign in"
      submitDisabled={!ready}
      onSubmit={() => void submit()}
      closeModal={closeModal}
      note={
        hasUrl
          ? `Server: ${url}${allowInsecureSsl ? " · insecure SSL allowed" : ""}`
          : "Set the RomM server URL first in Settings → RomM connection."
      }
    >
      <Focusable flow-children="right" style={{ display: "flex", gap: 5, marginBottom: 10 }}>
        {modeButton("pairing", "Pairing code")}
        {modeButton("password", "Password")}
        {modeButton("token", "API token")}
      </Focusable>
      {mode === "pairing" && (
        <TextField
          focusOnMount={true}
          label="Pairing code"
          description="Create a short-lived code in RomM under Settings → API Tokens → Pair."
          placeholder="ABCD-EFGH"
          value={pairing}
          onChange={(e) => setPairing(e.currentTarget.value)}
        />
      )}
      {mode === "password" && (
        <>
          <TextField
            focusOnMount={true}
            label="Username"
            value={username}
            onChange={(e) => setUsername(e.currentTarget.value)}
          />
          <TextField
            bIsPassword={true}
            label="Password"
            description="Used once to create a token; the password is never stored."
            value={password}
            onChange={(e) => setPassword(e.currentTarget.value)}
          />
        </>
      )}
      {mode === "token" && (
        <TextField
          focusOnMount={true}
          bIsPassword={true}
          label="Client API token"
          description="For OIDC/SSO accounts. Stored only on this device."
          value={token}
          onChange={(e) => setToken(e.currentTarget.value)}
        />
      )}
    </ModalShell>
  );
}

function SaveManagerModal({
  gameId,
  name,
  romPath,
  rommId,
  closeModal,
}: {
  gameId: string;
  name: string;
  romPath: string;
  rommId: number | null;
  closeModal?: () => void;
}) {
  const [info, setInfo] = useState<SavesInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [pendingDownload, setPendingDownload] = useState<RemoteSave | null>(null);

  const load = async () => {
    try {
      const next = await getEmulationSaves(gameId, romPath, rommId);
      setInfo(next);
      setError(null);
    } catch (err) {
      setError(errorText(err));
      setInfo(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gameId, romPath, rommId]);

  const waitForJob = async (job: Job) => {
    if (!job || !job.id) return;
    for (let attempt = 0; attempt < 240; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 500));
      const current = await getJob(job.id, false);
      if (!current) return;
      if (current.state === "error") {
        throw new Error(current.error || "The save sync job failed.");
      }
      if (current.state === "cancelled") {
        throw new Error("The save sync job was cancelled.");
      }
      if (current.state === "done") return;
      setMessage(current.message || `${Math.round(current.progress * 100)}%`);
    }
    throw new Error("The save sync job did not finish in time.");
  };

  const run = async (start: () => Promise<Job>, initialMessage: string) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    setMessage(initialMessage);
    try {
      const job = await start();
      await waitForJob(job);
      await load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
      setMessage(null);
      setPendingDownload(null);
    }
  };

  const upload = (localName: string) => {
    void run(
      () => startSaveUpload(gameId, romPath, localName, rommId),
      `Uploading ${localName}...`,
    );
  };
  const download = (save: RemoteSave) => {
    void run(
      () => startSaveDownload(gameId, romPath, save.id, rommId),
      `Downloading ${save.file_name}...`,
    );
  };

  return (
    <ModalShell title={`Saves · ${name}`} error={error} busy={busy} note={message} closeModal={closeModal}>
      <div style={{ maxHeight: "52vh", overflowY: "auto", paddingRight: 2 }}>
        {loading ? (
          <div style={muted}>Loading saves...</div>
        ) : info ? (
          <>
            {info.error && <div style={warningStyle}>{info.error}</div>}
            <div style={{ fontSize: 11, fontWeight: 600, color: "#dce6ef", marginBottom: 4 }}>
              Local saves{info.target_dir ? ` · ${info.target_dir}` : ""}
            </div>
            {info.local.length === 0 ? (
              <div style={muted}>No local saves found for this ROM.</div>
            ) : (
              info.local.map((localSave) => (
                <div
                  key={localSave.name}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                    flexWrap: "wrap",
                    marginBottom: 5,
                  }}
                >
                  <div style={{ flex: 1, minWidth: 120 }}>
                    <div style={{ fontSize: 11, color: "#dce6ef", overflowWrap: "anywhere" }}>
                      {localSave.name}
                    </div>
                    <div style={muted}>
                      {humanSize(localSave.size)}
                      {localSave.content_hash ? ` · ${localSave.content_hash.slice(0, 8)}` : ""}
                    </div>
                  </div>
                  <Focusable
                    role="button"
                    aria-label={`Upload ${localSave.name} to RomM`}
                    className="recompdeck-focus-ring"
                    onClick={() => upload(localSave.name)}
                    onActivate={() => upload(localSave.name)}
                    style={{ ...smallButtonStyle, opacity: busy ? 0.45 : 1 }}
                  >
                    Upload to RomM
                  </Focusable>
                </div>
              ))
            )}
            <div
              style={{
                fontSize: 11,
                fontWeight: 600,
                color: "#dce6ef",
                marginTop: 8,
                marginBottom: 4,
              }}
            >
              RomM saves
            </div>
            {info.remote.length === 0 ? (
              <div style={muted}>No RomM saves yet. Upload a local save to back it up.</div>
            ) : (
              info.remote.map((remoteSave) => {
                const confirming = pendingDownload?.id === remoteSave.id;
                return (
                  <div key={remoteSave.id} style={{ marginBottom: 6 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <div style={{ flex: 1, minWidth: 120 }}>
                        <div style={{ fontSize: 11, color: "#dce6ef", overflowWrap: "anywhere" }}>
                          {remoteSave.file_name}
                        </div>
                        <div style={muted}>
                          {remoteSave.emulator || "save"}
                          {remoteSave.slot ? ` · ${remoteSave.slot}` : ""}
                          {remoteSave.file_size_bytes
                            ? ` · ${humanSize(remoteSave.file_size_bytes)}`
                            : ""}
                          {remoteSave.updated_at ? ` · ${remoteSave.updated_at.slice(0, 10)}` : ""}
                        </div>
                        {remoteSave.local_name && (
                          <div style={muted}>Restores as {remoteSave.local_name}</div>
                        )}
                      </div>
                      <Focusable
                        role="button"
                        aria-label={`Download ${remoteSave.file_name} from RomM`}
                        className="recompdeck-focus-ring"
                        onClick={() => setPendingDownload(remoteSave)}
                        onActivate={() => setPendingDownload(remoteSave)}
                        style={{ ...smallButtonStyle, opacity: busy ? 0.45 : 1 }}
                      >
                        Download save
                      </Focusable>
                    </div>
                    {confirming && (
                      <div
                        style={{
                          marginTop: 5,
                          padding: "6px 8px",
                          borderRadius: 6,
                          background: "rgba(255,178,83,0.10)",
                          border: "1px solid rgba(255,178,83,0.30)",
                        }}
                      >
                        <div style={{ ...muted, marginBottom: 5 }}>
                          Download into RetroDECK&apos;s save folder? A different local save is
                          backed up first.
                        </div>
                        <Focusable flow-children="right" style={{ display: "flex", gap: 6 }}>
                          <Focusable
                            role="button"
                            className="recompdeck-focus-ring"
                            onClick={() => download(remoteSave)}
                            onActivate={() => download(remoteSave)}
                            style={{ ...smallButtonStyle, marginTop: 0 }}
                          >
                            Confirm download
                          </Focusable>
                          <Focusable
                            role="button"
                            className="recompdeck-focus-ring"
                            onClick={() => setPendingDownload(null)}
                            onActivate={() => setPendingDownload(null)}
                            style={{ ...smallButtonStyle, marginTop: 0 }}
                          >
                            Cancel
                          </Focusable>
                        </Focusable>
                      </div>
                    )}
                  </div>
                );
              })
            )}
            <div style={{ ...muted, marginTop: 8 }}>
              Uploads create a new RomM backup. Downloads back up a different local save first.
            </div>
          </>
        ) : (
          <div style={muted}>Saves could not be loaded.</div>
        )}
      </div>
    </ModalShell>
  );
}

function recompSyncLabel(status: string): string {
  switch (status) {
    case "synced":
      return "Synced";
    case "pending":
      return "Pending upload";
    case "uploading":
      return "Uploading...";
    case "downloading":
      return "Downloading...";
    case "error":
      return "Sync error";
    default:
      return "Not synced yet";
  }
}

function recompSaveSourceLabel(source: string | null): string {
  switch (source) {
    case "developer":
      return "recomp manifest";
    case "catalog":
      return "RecompLauncher catalog";
    case "player":
      return "player folder";
    default:
      return "unknown";
  }
}

function RecompSaveManagerModal({
  recompId,
  name,
  onSnapshot,
  closeModal,
}: {
  recompId: string;
  name: string;
  onSnapshot: (next: Snapshot) => void;
  closeModal?: () => void;
}) {
  const [info, setInfo] = useState<RecompSavesInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [pendingRestore, setPendingRestore] = useState<RemoteSave | null>(null);

  const load = async () => {
    try {
      const next = await getRecompSaves(recompId);
      setInfo(next);
      setError(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recompId]);

  const waitForJob = async (job: Job) => {
    if (!job || !job.id) return;
    for (let attempt = 0; attempt < 240; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 500));
      const current = await getJob(job.id, false);
      if (!current) return;
      if (current.state === "error") {
        throw new Error(current.error || "The save sync job failed.");
      }
      if (current.state === "cancelled") {
        throw new Error("The save sync job was cancelled.");
      }
      if (current.state === "done") return;
      setMessage(current.message || `${Math.round(current.progress * 100)}%`);
    }
    throw new Error("The save sync job did not finish in time.");
  };

  const run = async (start: () => Promise<Job>, initialMessage: string) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    setMessage(initialMessage);
    try {
      const job = await start();
      await waitForJob(job);
      await load();
      const snapshot = await getSnapshot();
      onSnapshot(snapshot);
      setPendingRestore(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
      setMessage(null);
    }
  };

  const upload = () =>
    void run(() => startRecompSaveUpload(recompId), "Uploading save snapshot...");
  const restore = (remote: RemoteSave) =>
    void run(
      () => startRecompSaveDownload(recompId, remote.id),
      `Restoring ${remote.file_name}...`,
    );

  return (
    <ModalShell
      title={`Saves · ${name}`}
      error={error}
      busy={busy}
      note={message}
      closeModal={closeModal}
    >
      <div style={{ maxHeight: "55vh", overflowY: "auto", paddingRight: 2 }}>
        {loading ? (
          <div style={muted}>Loading recomp saves...</div>
        ) : info ? (
          <>
            {info.reason && (
              <div style={{ ...warningStyle, marginBottom: 8 }}>{info.reason}</div>
            )}
            {info.remote_error && (
              <div style={{ ...warningStyle, marginBottom: 8 }}>{info.remote_error}</div>
            )}
            <div style={{ fontSize: 11, fontWeight: 600, color: "#dce6ef", marginBottom: 4 }}>
              Save locations
            </div>
            {info.spots.length === 0 ? (
              <div style={muted}>No save location known.</div>
            ) : (
              info.spots.map((spot, index) => (
                <div
                  key={`${spot.template}-${index}`}
                  style={{
                    marginBottom: 5,
                    padding: "6px 8px",
                    borderRadius: 6,
                    background: "rgba(255,255,255,0.04)",
                    border: "1px solid rgba(255,255,255,0.08)",
                  }}
                >
                  <div style={{ fontSize: 11, color: "#dce6ef", overflowWrap: "anywhere" }}>
                    {spot.path}
                  </div>
                  <div style={muted}>
                    {spot.template} · {recompSaveSourceLabel(spot.source)}
                  </div>
                </div>
              ))
            )}
            <div style={{ marginTop: 8, ...muted }}>
              {info.file_count} local save file{info.file_count === 1 ? "" : "s"}
              {info.total_size ? ` · ${humanSize(info.total_size)}` : ""}
              {info.romm_matched
                ? ` · RomM ROM #${info.romm_id}`
                : " · no RomM ROM match"}
            </div>
            {info.files.length > 0 && (
              <div style={{ ...muted, marginTop: 4, overflowWrap: "anywhere" }}>
                {info.files
                  .slice(0, 6)
                  .map((file) => `${file.spot}/${file.rel}`)
                  .join(", ")}
                {info.file_count > 6 ? ` +${info.file_count - 6} more` : ""}
              </div>
            )}
            <div style={{ marginTop: 8, ...muted }}>
              Auto-sync {info.auto_sync ? "on" : "off"} ·{" "}
              {recompSyncLabel(info.sync.status)}
              {info.sync.last_sync_at ? ` · ${timeText(info.sync.last_sync_at)}` : ""}
            </div>
            {info.sync.error && (
              <div style={{ ...errorStyle, marginTop: 4 }}>{info.sync.error}</div>
            )}
            {info.running && (
              <div style={{ ...warningStyle, marginTop: 4 }}>
                Close the game before uploading or restoring saves.
              </div>
            )}
            <Focusable flow-children="right" style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
              <Focusable
                role="button"
                className="recompdeck-focus-ring"
                onClick={() => {
                  if (!busy && info.file_count > 0 && info.romm_matched && !info.running) upload();
                }}
                onActivate={() => {
                  if (!busy && info.file_count > 0 && info.romm_matched && !info.running) upload();
                }}
                style={{
                  ...smallButtonStyle,
                  marginTop: 0,
                  opacity:
                    busy || info.file_count === 0 || !info.romm_matched || info.running
                      ? 0.45
                      : 1,
                }}
              >
                Upload snapshot now
              </Focusable>
            </Focusable>
            <div
              style={{
                fontSize: 11,
                fontWeight: 600,
                color: "#dce6ef",
                marginTop: 10,
                marginBottom: 4,
              }}
            >
              RomM snapshots
            </div>
            {info.remote.length === 0 ? (
              <div style={muted}>No RomM snapshots for this recomp yet.</div>
            ) : (
              info.remote.map((remoteSave) => {
                const confirming = pendingRestore?.id === remoteSave.id;
                const canRestore =
                  info.save_status === "ready" && info.romm_matched && !info.running;
                return (
                  <div key={remoteSave.id} style={{ marginBottom: 6 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                      <div style={{ flex: 1, minWidth: 120 }}>
                        <div style={{ fontSize: 11, color: "#dce6ef", overflowWrap: "anywhere" }}>
                          {remoteSave.file_name}
                        </div>
                        <div style={muted}>
                          {humanSize(remoteSave.file_size_bytes)}
                          {remoteSave.updated_at
                            ? ` · ${remoteSave.updated_at.slice(0, 10)}`
                            : ""}
                        </div>
                      </div>
                      <Focusable
                        role="button"
                        className="recompdeck-focus-ring"
                        onClick={() => {
                          if (!busy && canRestore) setPendingRestore(remoteSave);
                        }}
                        onActivate={() => {
                          if (!busy && canRestore) setPendingRestore(remoteSave);
                        }}
                        style={{
                          ...smallButtonStyle,
                          marginTop: 0,
                          opacity: busy || !canRestore ? 0.45 : 1,
                        }}
                      >
                        Download &amp; restore
                      </Focusable>
                    </div>
                    {confirming && (
                      <div
                        style={{
                          marginTop: 5,
                          padding: "6px 8px",
                          borderRadius: 6,
                          background: "rgba(255,178,83,0.10)",
                          border: "1px solid rgba(255,178,83,0.30)",
                        }}
                      >
                        <div style={{ ...muted, marginBottom: 5 }}>
                          Restore this snapshot into the recomp&apos;s save folders? Existing
                          different files are backed up first.
                        </div>
                        <Focusable flow-children="right" style={{ display: "flex", gap: 6 }}>
                          <Focusable
                            role="button"
                            className="recompdeck-focus-ring"
                            onClick={() => restore(remoteSave)}
                            onActivate={() => restore(remoteSave)}
                            style={{ ...smallButtonStyle, marginTop: 0 }}
                          >
                            Confirm restore
                          </Focusable>
                          <Focusable
                            role="button"
                            className="recompdeck-focus-ring"
                            onClick={() => setPendingRestore(null)}
                            onActivate={() => setPendingRestore(null)}
                            style={{ ...smallButtonStyle, marginTop: 0 }}
                          >
                            Cancel
                          </Focusable>
                        </Focusable>
                      </div>
                    )}
                  </div>
                );
              })
            )}
            <div style={{ ...muted, marginTop: 8 }}>
              Newer RomM snapshots are downloaded before play; saves upload automatically
              after the game closes.
            </div>
          </>
        ) : (
          <div style={muted}>Recomp saves could not be loaded.</div>
        )}
      </div>
    </ModalShell>
  );
}

function SettingsNavRow({
  title,
  summary,
  onOpen,
}: {
  title: string;
  summary: string;
  onOpen: () => void;
}) {
  return (
    <Focusable
      role="button"
      aria-label={`${title}: ${summary}`}
      className="recompdeck-focus-ring recompdeck-row-focus"
      onClick={onOpen}
      onActivate={onOpen}
      style={settingsRowStyle}
    >
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ color: "#f0f6fa", fontSize: 13, fontWeight: 600 }}>{title}</div>
        <div
          style={{
            color: "#9fb0be",
            fontSize: 11,
            marginTop: 2,
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {summary}
        </div>
      </div>
      <span style={{ color: "#8fa4b5", flexShrink: 0 }} aria-hidden="true">
        <FaChevronRight size={11} />
      </span>
    </Focusable>
  );
}

function RomFolderModal({
  currentDirs,
  initialPath = "",
  onSnapshot,
  closeModal,
}: {
  currentDirs: string[];
  initialPath?: string;
  onSnapshot: (next: Snapshot) => void;
  closeModal?: () => void;
}) {
  const [path, setPath] = useState(initialPath);
  const [create, setCreate] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    if (busy) return;
    if (!path.trim()) {
      setError("Enter a ROM folder path.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const checked = await checkRomDir(path.trim(), create);
      if (checked.error) throw new Error(checked.error);
      if (!checked.exists) {
        throw new Error("This folder does not exist. Enable “Create folder” or enter another path.");
      }
      if (!checked.is_dir) throw new Error("This path is not a folder.");
      if (!checked.writable) throw new Error("This folder is not writable.");
      if (checked.network) {
        throw new Error("Network shares are skipped by the local ROM scanner. Choose a local folder.");
      }
      const nextDirs = [...currentDirs];
      if (!nextDirs.includes(checked.path)) nextDirs.push(checked.path);
      const snapshot = await saveSettings({ local_rom_dirs: nextDirs });
      onSnapshot(snapshot);
      closeModal?.();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <ModalShell
      title="Add ROM folder"
      error={error}
      busy={busy}
      submitLabel="Add folder"
      submitDisabled={!path.trim()}
      onSubmit={() => void submit()}
      closeModal={closeModal}
      note="Use ES-DE folders like snes, psx or switch. Other layouts are scanned best-effort."
    >
      <TextField
        focusOnMount={true}
        label="ROM folder"
        description="Example: ~/ROMs"
        placeholder="~/ROMs"
        value={path}
        onChange={(e) => setPath(e.currentTarget.value)}
      />
      <ToggleField
        label="Create this folder if it does not exist"
        checked={create}
        onChange={setCreate}
      />
    </ModalShell>
  );
}

const WIZARD_STEPS = [
  "Welcome",
  "RecompLauncher",
  "RetroDECK",
  "RomM",
  "Finish",
] as const;
const WIZARD_STEP_KEY = "recompdeck.wizardStep";

function readWizardStep(): number {
  try {
    const raw = window.sessionStorage.getItem(WIZARD_STEP_KEY);
    if (raw !== null) {
      const value = Number(raw);
      if (Number.isInteger(value) && value >= 0 && value < WIZARD_STEPS.length) {
        return value;
      }
    }
  } catch {
    /* session storage is optional */
  }
  return 0;
}

function SetupWizard({
  snapshot,
  onSnapshot,
  onCancelJob,
  onOpenRommUrl,
  onOpenRommSignIn,
}: {
  snapshot: Snapshot;
  onSnapshot: (next: Snapshot) => void;
  onCancelJob: (id: string) => void;
  onOpenRommUrl: () => void;
  onOpenRommSignIn: () => void;
}) {
  const [step, setStep] = useState<number>(() => readWizardStep());
  const [localBusy, setLocalBusy] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const launcherReady = Boolean(snapshot.launcher?.ready);
  const retrodeck = snapshot.retrodeck;
  const retrodeckInstalled = Boolean(retrodeck?.installed);
  const retrodeckReady = Boolean(retrodeck?.ready);
  const romm = snapshot.romm;
  const signedIn = Boolean(romm?.signed_in);
  const activeJobs = (snapshot.jobs ?? []).filter(
    (job) => job.state === "queued" || job.state === "running",
  );
  const failedJobs = (snapshot.jobs ?? [])
    .filter((job) => job.state === "error" || job.state === "cancelled")
    .slice(-2);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(WIZARD_STEP_KEY, String(step));
    } catch {
      /* session storage is optional */
    }
  }, [step]);

  const refreshSetup = async () => {
    const next = await checkSetup();
    onSnapshot(next);
  };

  useEffect(() => {
    if (step !== 1 && step !== 2) return;
    if (step === 1 && launcherReady) return;
    if (step === 2 && retrodeckReady) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      checkSetup()
        .then((next) => {
          if (!cancelled) onSnapshot(next);
        })
        .catch(() => {
          /* next poll tries again */
        });
    }, 2500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, launcherReady, retrodeckReady, retrodeckInstalled]);

  const run = async (fn: () => Promise<void>) => {
    if (localBusy) return;
    setLocalBusy(true);
    setLocalError(null);
    try {
      await fn();
    } catch (err) {
      setLocalError(errorText(err));
    } finally {
      setLocalBusy(false);
    }
  };

  const installLauncher = () =>
    run(async () => {
      await installRecompLauncher();
      await refreshSetup();
    });
  const setupLauncher = () =>
    run(async () => {
      await setupRecompLauncher();
      await refreshSetup();
    });
  const openLauncher = () =>
    run(async () => {
      await openRecompLauncher();
      await refreshSetup();
    });
  const installRetrodeckAction = async () => {
    const confirmed = await confirmInstallRetrodeck();
    if (!confirmed) return;
    await run(async () => {
      await installRetrodeck();
      await refreshSetup();
    });
  };
  const openRetrodeckAction = () =>
    run(async () => {
      await openRetrodeck();
      await refreshSetup();
    });

  const finishWizard = () =>
    run(async () => {
      const next = await saveSettings({ setup_wizard_completed: true });
      try {
        window.sessionStorage.removeItem(WIZARD_STEP_KEY);
      } catch {
        /* session storage is optional */
      }
      onSnapshot(next);
    });

  const next = () => setStep((current) => Math.min(WIZARD_STEPS.length - 1, current + 1));
  const back = () => setStep((current) => Math.max(0, current - 1));
  const canContinue = step === 1 ? launcherReady : true;

  const jobsView = (activeJobs.length > 0 || failedJobs.length > 0) && (
    <PanelSection title="Activity">
      {activeJobs.map((job) => (
        <div key={job.id} style={cardStyle}>
          <b>
            {job.kind === "launcher"
              ? "RecompLauncher"
              : job.kind === "retrodeck-install"
                ? "RetroDECK"
                : job.kind}
          </b>
          <div style={muted}>
            {job.state === "running"
              ? `${phaseLabel(job.phase)} · ${Math.round(job.progress * 100)}%`
              : job.state === "queued"
                ? "Queued"
                : phaseLabel(job.phase)}{" "}
            {jobDetailText(job) ? ` — ${jobDetailText(job)}` : ""}
          </div>
          <div style={{ margin: "5px 0" }}>
            <ProgressBar nProgress={job.progress * 100} focusable={false} />
          </div>
          <Focusable
            role="button"
            className="recompdeck-focus-ring"
            onClick={() => onCancelJob(job.id)}
            onActivate={() => onCancelJob(job.id)}
            style={{ ...destructiveButtonStyle, opacity: job.cancel_requested ? 0.5 : 1 }}
          >
            {job.cancel_requested ? "Cancelling..." : "Cancel"}
          </Focusable>
        </div>
      ))}
      {activeJobs.length === 0 &&
        failedJobs.map((job) => (
          <div key={job.id} style={cardStyle}>
            <b>{job.kind === "retrodeck-install" ? "RetroDECK" : job.kind}</b>
            <div style={errorStyle}>{job.error || "The job did not finish."}</div>
          </div>
        ))}
    </PanelSection>
  );

  let content: ReactNode;
  if (step === 0) {
    content = (
      <PanelSection title="Welcome">
        <PanelSectionRow>
          <div style={{ fontSize: 13, color: "#f0f6fa", fontWeight: 600 }}>
            Let&apos;s set up RecompDeck
          </div>
          <div style={{ ...muted, marginTop: 8, lineHeight: 1.5 }}>
            RecompDeck installs and updates native RecompLauncher recomps. RetroDECK emulation is
            an optional fallback when a game has no recomp; RomM is an optional ROM library.
          </div>
          <div style={{ ...muted, marginTop: 8, lineHeight: 1.5 }}>
            RecompLauncher is required. Optional parts can be changed later in Settings.
          </div>
        </PanelSectionRow>
      </PanelSection>
    );
  } else if (step === 1) {
    const launcher = snapshot.launcher;
    content = (
      <PanelSection title="RecompLauncher">
        <PanelSectionRow>
          <div style={{ fontSize: 13, color: "#f0f6fa", fontWeight: 600 }}>
            {launcherReady
              ? "RecompLauncher is ready"
              : launcher?.installed
                ? "Finish RecompLauncher setup"
                : "Install RecompLauncher"}
          </div>
          <div style={{ ...muted, marginTop: 8, lineHeight: 1.5 }}>
            {launcherReady
              ? "RecompLauncher is installed and its welcome setup is complete."
              : launcher?.installed
                ? "RecompLauncher is installed. Finish its setup here with default folders, or open its welcome setup window."
                : "RecompDeck downloads the official Linux AppImage to ~/Applications."}
          </div>
        </PanelSectionRow>
        {localError && (
          <PanelSectionRow>
            <div role="alert" style={errorStyle}>{localError}</div>
          </PanelSectionRow>
        )}
        {!launcherReady && launcher?.installed && (
          <PanelSectionRow>
            <div style={{ ...muted, lineHeight: 1.5 }}>
              {launcher.gaming_mode
                ? "Finish setup in Game Mode to create RecompLauncher's default library folder without a separate setup window. Opening the setup window in Game Mode adds RecompLauncher to Steam so it can appear above Steam. You can change folders and settings later in RecompLauncher."
                : "Finish setup with defaults to create RecompLauncher's default library folder and skip its welcome screens. You can change folders and settings later in RecompLauncher."}
            </div>
          </PanelSectionRow>
        )}
        {!launcherReady && launcher?.installed && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={localBusy || activeJobs.length > 0}
              onClick={() => void setupLauncher()}
            >
              {launcher.gaming_mode
                ? "Finish setup in Game Mode"
                : "Finish setup with defaults"}
            </ButtonItem>
          </PanelSectionRow>
        )}
        {!launcherReady && (
          <PanelSectionRow>
            {!launcher?.installed ? (
              <ButtonItem
                layout="below"
                disabled={localBusy || activeJobs.length > 0}
                onClick={() => void installLauncher()}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <FaDownload size={12} aria-hidden="true" />
                  {activeJobs.some((j) => j.kind === "launcher")
                    ? "Installing RecompLauncher..."
                    : "Install RecompLauncher"}
                </span>
              </ButtonItem>
            ) : (
              <ButtonItem
                layout="below"
                disabled={localBusy || activeJobs.length > 0}
                onClick={() => void openLauncher()}
              >
                Open RecompLauncher setup window
              </ButtonItem>
            )}
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={localBusy}
            onClick={() => void run(async () => { await refreshSetup(); })}
          >
            Check again
          </ButtonItem>
        </PanelSectionRow>
        {!launcherReady && (
          <PanelSectionRow>
            <div style={{ ...muted, lineHeight: 1.5 }}>
              This step is required. Complete RecompLauncher setup to continue.
              {launcher?.installed && launcher.launcher_path
                ? ` Installed: ${baseName(launcher.launcher_path)}`
                : ""}
            </div>
          </PanelSectionRow>
        )}
        {launcher?.error && (
          <PanelSectionRow>
            <div style={warningStyle}>{launcher.error}</div>
          </PanelSectionRow>
        )}
      </PanelSection>
    );
  } else if (step === 2) {
    content = (
      <PanelSection title="RetroDECK">
        <PanelSectionRow>
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <span style={{ fontSize: 13, color: "#f0f6fa", fontWeight: 600 }}>
              RetroDECK
            </span>
            <span style={pillStyle}>Optional · emulation</span>
          </div>
          <div style={{ ...muted, marginTop: 8, lineHeight: 1.5 }}>
            {retrodeckReady
              ? `RetroDECK is ready with ${retrodeck?.system_count ?? 0} systems. Games can use RetroDECK emulation when their emulator is installed.`
              : retrodeckInstalled
                ? "RetroDECK is installed. Open it once to finish its first-run setup; RecompDeck detects when it is ready."
                : "RetroDECK is optional and only used as a fallback for games without a recomp. You can install it later from Settings."}
          </div>
        </PanelSectionRow>
        {localError && (
          <PanelSectionRow>
            <div role="alert" style={errorStyle}>{localError}</div>
          </PanelSectionRow>
        )}
        {retrodeck?.error && (
          <PanelSectionRow>
            <div style={warningStyle}>{retrodeck.error}</div>
          </PanelSectionRow>
        )}
        {!retrodeckInstalled ? (
          <>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={localBusy || activeJobs.length > 0 || !retrodeck?.flatpak_available}
                onClick={() => void installRetrodeckAction()}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <FaDownload size={12} aria-hidden="true" />
                  {activeJobs.some((j) => j.kind === "retrodeck-install")
                    ? "Installing RetroDECK..."
                    : "Install RetroDECK from Flathub"}
                </span>
              </ButtonItem>
            </PanelSectionRow>
            {!retrodeck?.flatpak_available && (
              <PanelSectionRow>
                <div style={warningStyle}>
                  Flatpak was not found. On Bazzite you can install RetroDECK from Discover or
                  Bazaar, then select Check again.
                </div>
              </PanelSectionRow>
            )}
          </>
        ) : (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={localBusy || activeJobs.length > 0}
              onClick={() => void openRetrodeckAction()}
            >
              {retrodeckReady ? "Open RetroDECK" : "Open RetroDECK to finish setup"}
            </ButtonItem>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={localBusy}
            onClick={() => void run(async () => { await refreshSetup(); })}
          >
            Check again
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <div style={{ ...muted, lineHeight: 1.5 }}>
            Large download. Open RetroDECK once after installing.
          </div>
        </PanelSectionRow>
      </PanelSection>
    );
  } else if (step === 3) {
    content = (
      <PanelSection title="RomM">
        <PanelSectionRow>
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <span style={{ fontSize: 13, color: "#f0f6fa", fontWeight: 600 }}>
              RomM connection
            </span>
            <span style={pillStyle}>Optional</span>
          </div>
          {!signedIn && (
            <div style={{ ...muted, marginTop: 8, lineHeight: 1.5 }}>
              Optional: connect RomM for games, ROM downloads, saves and firmware.
            </div>
          )}
        </PanelSectionRow>
        <PanelSectionRow>
          <div style={{ ...muted, marginTop: signedIn ? 4 : 0, lineHeight: 1.5 }}>
            {signedIn
              ? `Connected to RomM · ${romm?.roms ?? 0} ROMs · ${romm?.platforms ?? 0} platforms`
              : romm?.configured
                ? `Server configured: ${romm.url}. Sign in to load the RomM library.`
                : "No RomM server configured yet."}
          </div>
        </PanelSectionRow>
        {localError && (
          <PanelSectionRow>
            <div role="alert" style={errorStyle}>{localError}</div>
          </PanelSectionRow>
        )}
        {romm?.error && (
          <PanelSectionRow>
            <div style={warningStyle}>{romm.error}</div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <Focusable flow-children="right" style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <Focusable
              role="button"
              className="recompdeck-focus-ring"
              onClick={onOpenRommUrl}
              onActivate={onOpenRommUrl}
              style={{ ...smallButtonStyle, marginTop: 0 }}
            >
              {romm?.configured ? "Edit RomM URL" : "Set RomM URL"}
            </Focusable>
            <Focusable
              role="button"
              className="recompdeck-focus-ring"
              onClick={onOpenRommSignIn}
              onActivate={onOpenRommSignIn}
              style={{
                ...smallButtonStyle,
                marginTop: 0,
                opacity: romm?.configured ? (localBusy ? 0.45 : 1) : 0.45,
              }}
            >
              {signedIn ? "Sign in again" : "Sign in to RomM"}
            </Focusable>
          </Focusable>
        </PanelSectionRow>
        {signedIn && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={localBusy}
              onClick={() => void run(async () => { await refreshSetup(); })}
            >
              Refresh RomM status
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
    );
  } else {
    content = (
      <PanelSection title="Setup complete">
        <PanelSectionRow>
          <div style={{ fontSize: 13, color: "#f0f6fa", fontWeight: 600 }}>
            RecompDeck is ready
          </div>
          <div style={{ ...muted, marginTop: 8, lineHeight: 1.5 }}>
            You can change these options at any time in Settings. The wizard can be opened
            again from Settings → Advanced & library.
          </div>
        </PanelSectionRow>
        <div style={{ ...cardStyle, marginTop: 8 }}>
          <b>RecompLauncher</b>
          <div style={muted}>Ready</div>
        </div>
        <div style={{ ...cardStyle, marginTop: 8 }}>
          <b>RetroDECK</b>
          <div style={muted}>
            {retrodeckReady
              ? `Ready · ${retrodeck?.system_count ?? 0} systems`
              : "Skipped — optional, install later from Settings → RetroDECK"}
          </div>
        </div>
        <div style={{ ...cardStyle, marginTop: 8 }}>
          <b>RomM</b>
          <div style={muted}>
            {signedIn
              ? `Connected${romm?.user ? ` as ${romm.user}` : ""}`
              : "Skipped — optional, connect later in Settings → RomM connection"}
          </div>
        </div>
        {localError && (
          <PanelSectionRow>
            <div role="alert" style={errorStyle}>{localError}</div>
          </PanelSectionRow>
        )}
      </PanelSection>
    );
  }

  return (
    <Focusable flow-children="down">
      <PanelSection title="RecompDeck setup">
        <PanelSectionRow>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <span style={{ fontSize: 11, color: "#9fb0be", fontWeight: 600 }}>
              Step {step + 1} of {WIZARD_STEPS.length} · {WIZARD_STEPS[step]}
            </span>
            <span style={{ fontSize: 10, color: "#8fa4b5" }}>
              {step + 1}/{WIZARD_STEPS.length}
            </span>
          </div>
          <div style={{ marginTop: 6 }}>
            <ProgressBar
              nProgress={((step + 1) / WIZARD_STEPS.length) * 100}
              focusable={false}
            />
          </div>
        </PanelSectionRow>
        {step > 0 && (
          <PanelSectionRow>
            <div style={{ marginTop: 8 }}>
              <Focusable
                role="button"
                aria-label="Previous setup step"
                className="recompdeck-focus-ring"
                onClick={back}
                onActivate={back}
                style={{ ...smallButtonStyle, marginTop: 0 }}
              >
                <FaChevronLeft size={9} aria-hidden="true" /> Back
              </Focusable>
            </div>
          </PanelSectionRow>
        )}
      </PanelSection>
      {jobsView}
      {content}
      <PanelSection title="Continue">
        {step < WIZARD_STEPS.length - 1 ? (
          <>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={!canContinue || localBusy}
                onClick={next}
              >
                {step === 0 ? "Get started" : "Next"}
              </ButtonItem>
            </PanelSectionRow>
            {!canContinue && (
              <PanelSectionRow>
                <div style={warningStyle}>
                  Complete RecompLauncher setup first. This step is required for RecompDeck.
                </div>
              </PanelSectionRow>
            )}
          </>
        ) : (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={!launcherReady || localBusy}
              onClick={() => void finishWizard()}
            >
              Finish setup
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
    </Focusable>
  );
}

type SteamFocusableHandle = {
  TakeFocus: (button?: GamepadButton) => boolean;
};

type SteamFocusableProps = ComponentProps<typeof Focusable> & {
  navRef?: RefObject<SteamFocusableHandle | null>;
  resetNavOnEntry?: boolean;
};

const SteamFocusable = Focusable as unknown as ComponentType<SteamFocusableProps>;

type ControllerGlyphSet = {
  leftSrc: string;
  rightSrc: string;
  leftLabel: string;
  rightLabel: string;
};

type ControllerPrompt = ControllerGlyphSet & { connected: boolean };

const CONTROLLER_GLYPHS: Record<string, ControllerGlyphSet> = {
  xbox: {
    leftSrc: "/steaminputglyphs/xbox_lb.svg",
    rightSrc: "/steaminputglyphs/xbox_rb.svg",
    leftLabel: "LB",
    rightLabel: "RB",
  },
  ps4: {
    leftSrc: "/steaminputglyphs/ps4_l1.svg",
    rightSrc: "/steaminputglyphs/ps4_r1.svg",
    leftLabel: "L1",
    rightLabel: "R1",
  },
  ps5: {
    leftSrc: "/steaminputglyphs/ps5_l1.svg",
    rightSrc: "/steaminputglyphs/ps5_r1.svg",
    leftLabel: "L1",
    rightLabel: "R1",
  },
  switch: {
    leftSrc: "/steaminputglyphs/switchpro_l.svg",
    rightSrc: "/steaminputglyphs/switchpro_r.svg",
    leftLabel: "L",
    rightLabel: "R",
  },
  switchJoycon: {
    leftSrc: "/steaminputglyphs/switchpro_sl.svg",
    rightSrc: "/steaminputglyphs/switchpro_sr.svg",
    leftLabel: "SL",
    rightLabel: "SR",
  },
  steam: {
    leftSrc: "/steaminputglyphs/sc_lb.svg",
    rightSrc: "/steaminputglyphs/sc_rb.svg",
    leftLabel: "LB",
    rightLabel: "RB",
  },
  triton: {
    leftSrc: "/steaminputglyphs/sc_l1.svg",
    rightSrc: "/steaminputglyphs/sc_r1.svg",
    leftLabel: "L1",
    rightLabel: "R1",
  },
  deck: {
    leftSrc: "/steaminputglyphs/sd_l1.svg",
    rightSrc: "/steaminputglyphs/sd_r1.svg",
    leftLabel: "L1",
    rightLabel: "R1",
  },
};

function controllerGlyphSet(controllerType: number): ControllerGlyphSet {
  switch (controllerType) {
    case 33:
    case 34:
    case 47:
      return CONTROLLER_GLYPHS.ps4;
    case 45:
    case 48:
      return CONTROLLER_GLYPHS.ps5;
    case 38:
    case 41:
    case 44:
    case 51:
      return CONTROLLER_GLYPHS.switch;
    case 39:
    case 40:
      return CONTROLLER_GLYPHS.switchJoycon;
    case 2:
    case 21:
      return CONTROLLER_GLYPHS.steam;
    case 10:
      return CONTROLLER_GLYPHS.triton;
    case 4:
    case 49:
    case 100:
    case 101:
    case 102:
    case 120:
    case 130:
      return CONTROLLER_GLYPHS.deck;
    default:
      return CONTROLLER_GLYPHS.xbox;
  }
}

type ControllerStoreSnapshot = {
  GetControllers?: () => Array<{ eControllerType?: number; nControllerIndex?: number }>;
};

type SteamUIStoreSnapshot = {
  ActiveControllerIndex?: number;
  MostRecentlyActiveController?: { eControllerType?: number; nControllerIndex?: number } | null;
};

function readControllerPrompt(): { connected: boolean; controllerType: number } {
  const steamUI = (window as unknown as { SteamUIStore?: SteamUIStoreSnapshot }).SteamUIStore;
  const store = (window as unknown as { ControllerStore?: ControllerStoreSnapshot }).ControllerStore;
  let controllers: Array<{ eControllerType?: number; nControllerIndex?: number }> = [];
  try {
    controllers = store?.GetControllers?.() ?? [];
  } catch {
    controllers = [];
  }
  const recent = steamUI?.MostRecentlyActiveController;
  const activeIndex = steamUI?.ActiveControllerIndex ?? recent?.nControllerIndex ?? -1;
  const active =
    (activeIndex >= 0
      ? controllers.find((controller) => controller.nControllerIndex === activeIndex)
      : undefined) ??
    controllers.find(
      (controller) =>
        recent?.eControllerType !== undefined &&
        controller.eControllerType === recent.eControllerType,
    ) ??
    controllers.find((controller) => (controller.eControllerType ?? 0) > 0) ??
    controllers[0];
  const controllerType = active?.eControllerType ?? recent?.eControllerType ?? 0;
  return { connected: controllers.length > 0 || controllerType > 0, controllerType };
}

function useControllerPrompt(): ControllerPrompt {
  const [state, setState] = useState(() => readControllerPrompt());
  useEffect(() => {
    const update = () => {
      const next = readControllerPrompt();
      setState((current) =>
        current.connected === next.connected && current.controllerType === next.controllerType
          ? current
          : next,
      );
    };
    update();
    const timer = window.setInterval(update, 1000);
    window.addEventListener("focus", update);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", update);
    };
  }, []);
  return { connected: state.connected, ...controllerGlyphSet(state.controllerType) };
}

function ControllerButtonGlyph({
  src,
  label,
}: {
  src: string;
  label: string;
}) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return (
      <span
        role="img"
        aria-label={label}
        style={{
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          minWidth: 20,
          height: 16,
          padding: "0 4px",
          boxSizing: "border-box",
          borderRadius: 4,
          background: "rgba(255,255,255,0.14)",
          color: "#e4edf4",
          fontSize: 9,
          fontWeight: 700,
          lineHeight: 1,
        }}
      >
        {label}
      </span>
    );
  }
  return (
    <img
      src={src}
      alt={label}
      draggable={false}
      onError={() => setFailed(true)}
      style={{ display: "block", width: 16, height: 16, flexShrink: 0 }}
    />
  );
}

function PluginTabs({
  active,
  onChange,
  updateCount,
  installCount,
  tabNavRefs,
}: {
  active: Tab;
  onChange: (tab: Tab) => void;
  updateCount: number;
  installCount: number;
  tabNavRefs: Record<Tab, RefObject<SteamFocusableHandle | null>>;
}) {
  const controllerPrompt = useControllerPrompt();
  const items: { id: Tab; label: string; badge?: number }[] = [
    { id: "updates", label: "Updates", badge: updateCount },
    { id: "install", label: "Install", badge: installCount },
    { id: "settings", label: "Settings" },
  ];
  const showBumpers = controllerPrompt.connected;
  return (
    <PanelSectionRow>
      <Focusable
        className="recompdeck-tabs"
        role="tablist"
        aria-label="RecompDeck sections"
        flow-children="right"
        style={{
          display: "grid",
          gridTemplateColumns: showBumpers
            ? "18px repeat(3, minmax(0, 1fr)) 18px"
            : "repeat(3, minmax(0, 1fr))",
          alignItems: "stretch",
          gap: 3,
          padding: 3,
          borderRadius: 10,
          border: "1px solid rgba(255,255,255,0.08)",
          background: "rgba(0,0,0,0.22)",
          boxSizing: "border-box",
          width: "100%",
        }}
      >
        {showBumpers && (
          <span
            className="recompdeck-bumper-hint"
            title="Previous tab"
            style={{
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              alignSelf: "center",
              width: 18,
              height: 36,
            }}
          >
            <ControllerButtonGlyph
              key={controllerPrompt.leftSrc}
              src={controllerPrompt.leftSrc}
              label={controllerPrompt.leftLabel}
            />
          </span>
        )}
        {items.map((item) => {
          const isActive = active === item.id;
          return (
            <SteamFocusable
              key={item.id}
              data-tab={item.id}
              role="tab"
              aria-selected={isActive}
              aria-label={item.label}
              flow-children="right"
              navRef={tabNavRefs[item.id]}
              onClick={() => onChange(item.id)}
              onActivate={() => onChange(item.id)}
              className="recompdeck-focus-ring"
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: 3,
                minWidth: 0,
                height: 36,
                padding: "0 3px",
                borderRadius: 6,
                border: isActive
                  ? "1px solid rgba(102,192,244,0.72)"
                  : "1px solid transparent",
                background: isActive
                  ? "linear-gradient(180deg, rgba(38,111,158,0.78), rgba(25,73,107,0.86))"
                  : "transparent",
                color: isActive ? "#ffffff" : "#a7b7c5",
                fontSize: 11,
                fontWeight: 600,
                cursor: "pointer",
                boxSizing: "border-box",
              }}
            >
              <span
                style={{
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                {item.label}
              </span>
              {item.badge !== undefined && item.badge > 0 && (
                <span
                  style={{
                    minWidth: 15,
                    height: 15,
                    padding: "0 3px",
                    boxSizing: "border-box",
                    borderRadius: 999,
                    background: isActive ? "rgba(255,255,255,0.24)" : "rgba(255,255,255,0.12)",
                    color: isActive ? "#ffffff" : "#c7d4df",
                    fontSize: 8,
                    lineHeight: "15px",
                    textAlign: "center",
                    flexShrink: 0,
                  }}
                >
                  {item.badge}
                </span>
              )}
            </SteamFocusable>
          );
        })}
        {showBumpers && (
          <span
            className="recompdeck-bumper-hint"
            title="Next tab"
            style={{
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              alignSelf: "center",
              width: 18,
              height: 36,
            }}
          >
            <ControllerButtonGlyph
              key={controllerPrompt.rightSrc}
              src={controllerPrompt.rightSrc}
              label={controllerPrompt.rightLabel}
            />
          </span>
        )}
      </Focusable>
    </PanelSectionRow>
  );
}

function JobView({
  job,
  onCancel,
}: {
  job: Job;
  onCancel: (id: string) => void;
}) {
  const active = job.state === "queued" || job.state === "running";
  const steamError =
    job.result && typeof job.result.steam_error === "string" ? job.result.steam_error : null;
  return (
    <div style={cardStyle}>
      <div>
        <b>
          {job.kind === "update"
            ? "Update"
            : job.kind === "steam"
              ? "Add to Steam"
              : job.kind === "delete"
                ? "Delete"
                : job.kind === "launcher"
                  ? "RecompLauncher"
                  : job.kind === "emulation"
                    ? "Emulated game (RetroDECK)"
                    : job.kind === "emulation-remove"
                      ? "Remove emulated game"
                      : job.kind === "steam-restart"
                        ? "Restart Steam"
                        : job.kind === "rebuild"
                          ? "Rebuild game"
                        : job.kind === "cleanup"
                          ? "Cleanup leftovers"
                          : job.kind === "retrodeck-install"
                            ? "RetroDECK install"
                            : job.kind === "recomp-save-upload"
                              ? "Recomp save upload"
                              : job.kind === "recomp-save-download"
                                ? "Recomp save restore"
                                : "Install"}
          : {job.name}
        </b>
      </div>
      <div style={muted}>
        {job.state === "queued"
          ? "Queued"
          : job.state === "running"
            ? `${phaseLabel(job.phase)} · ${Math.round(job.progress * 100)}%`
            : job.state === "done"
              ? "Done"
              : job.state === "cancelled"
                ? "Cancelled"
                : "Error"}
        {jobDetailText(job) ? ` — ${jobDetailText(job)}` : ""}
      </div>
      {active && (
        <div style={{ margin: "6px 0" }}>
          <ProgressBar nProgress={job.progress * 100} focusable={false} />
        </div>
      )}
      {job.error && <div style={errorStyle}>{job.error}</div>}
      {steamError && (
        <div style={warningStyle}>
          {job.kind === "delete" || job.kind === "emulation-remove"
            ? "Steam cleanup failed: "
            : "Steam shortcut was not added: "}
          {steamError}
        </div>
      )}
      {active && (
        <ButtonItem layout="below" onClick={() => onCancel(job.id)} disabled={job.cancel_requested}>
          {job.cancel_requested ? "Cancelling..." : "Cancel"}
        </ButtonItem>
      )}
    </div>
  );
}

const TAB_STORAGE_KEY = "recompdeck.tab";
const SETTINGS_STORAGE_KEY = "recompdeck.settingsSection";

function initialTab(): Tab {
  try {
    const value = window.sessionStorage.getItem(TAB_STORAGE_KEY);
    if (value === "updates" || value === "install" || value === "settings") {
      return value;
    }
  } catch {
    /* session storage is optional */
  }
  return "updates";
}

function initialSettingsSection(): SettingsSectionId | null {
  try {
    const value = window.sessionStorage.getItem(SETTINGS_STORAGE_KEY);
    if (
      value === "connections" ||
      value === "saves" ||
      value === "firmware" ||
      value === "retrodeck" ||
      value === "launcher" ||
      value === "notifications" ||
      value === "advanced"
    ) {
      return value;
    }
  } catch {
    /* session storage is optional */
  }
  return null;
}

function CompactFilterToggle({
  label,
  checked,
  onToggle,
}: {
  label: string;
  checked: boolean;
  onToggle: () => void;
}) {
  return (
    <Focusable
      role="checkbox"
      aria-checked={checked}
      aria-label={label}
      className="recompdeck-focus-ring"
      onClick={onToggle}
      onActivate={onToggle}
      style={checked ? compactFilterActiveStyle : compactFilterStyle}
    >
      <span style={checked ? compactFilterBoxCheckedStyle : compactFilterBoxStyle}>
        {checked && <FaCheck size={8} aria-hidden="true" />}
      </span>
      <span
        style={{
          minWidth: 0,
          overflow: "hidden",
          textOverflow: "ellipsis",
          whiteSpace: "nowrap",
        }}
      >
        {label}
      </span>
    </Focusable>
  );
}

function Content() {
  const initialTabValue = useRef<Tab>(initialTab());
  const initialSectionValue = useRef<SettingsSectionId | null>(initialSettingsSection());
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [tab, setTab] = useState<Tab>(initialTabValue.current);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [cleanupScan, setCleanupScan] = useState<CleanupScan | null>(null);
  const [cleanupLoading, setCleanupLoading] = useState(false);
  const [cleanupError, setCleanupError] = useState<string | null>(null);
  const [cleanupNotice, setCleanupNotice] = useState<string | null>(null);
  const [settingsSection, setSettingsSection] = useState<SettingsSectionId | null>(
    initialSectionValue.current,
  );
  const [firmwareQuery, setFirmwareQuery] = useState("");
  const [firmwareItems, setFirmwareItems] = useState<FirmwareItem[]>([]);
  const [firmwareTotal, setFirmwareTotal] = useState(0);
  const [firmwareBiosDir, setFirmwareBiosDir] = useState<string | null>(null);
  const [firmwareLoading, setFirmwareLoading] = useState(false);
  const [firmwareError, setFirmwareError] = useState<string | null>(null);
  const [firmwareLoaded, setFirmwareLoaded] = useState(false);
  const [installQuery, setInstallQuery] = useState("");
  const [installLimit, setInstallLimit] = useState(INSTALL_PAGE_SIZE);
  const [installGames, setInstallGames] = useState<InstallGame[]>([]);
  const [installTotal, setInstallTotal] = useState(0);
  const [installMeta, setInstallMeta] = useState<{
    romm_games: number;
    local_games: number;
    local_rom_dirs: string[];
    local_warnings: string[];
    platforms: number;
    non_easy_total: number;
    filter_counts: Record<InstallFilter, InstallFilterCount> | null;
    category_counts: InstallCategoryCounts | null;
    hidden_count: number;
    romm_error: string | null;
  } | null>(null);
  const [installLoading, setInstallLoading] = useState(false);
  const [installError, setInstallError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [expandedNotesId, setExpandedNotesId] = useState<string | null>(null);
  const [installFilters, setInstallFilters] = useState<InstallFilterState>({
    easy: true,
    nonEasy: false,
    emulation: false,
  });
  const [selectedMatches, setSelectedMatches] = useState<Record<string, string>>({});
  const [selectedRecomps, setSelectedRecomps] = useState<Record<string, string>>({});
  const [prepareChoices, setPrepareChoices] = useState<Record<string, boolean>>({});
  const activeRef = useRef(0);
  const pollingRef = useRef(false);
  const initialTabChosen = useRef(initialTabValue.current !== "updates");
  const tabNavRefs = useRef<Record<Tab, RefObject<SteamFocusableHandle | null>>>({
    updates: createRef<SteamFocusableHandle>(),
    install: createRef<SteamFocusableHandle>(),
    settings: createRef<SteamFocusableHandle>(),
  });
  const pendingTabFocus = useRef<GamepadButton | null>(null);
  const launcherReady = Boolean(snapshot?.launcher?.installed && snapshot?.launcher?.onboarded);
  const retrodeckReady = Boolean(snapshot?.retrodeck?.ready);
  const retrodeckInstalled = Boolean(snapshot?.retrodeck?.installed);
  const localDirsKey = (snapshot?.local_roms?.dirs ?? snapshot?.settings?.local_rom_dirs ?? []).join("|");
  const jobStatesKey = (snapshot?.jobs ?? [])
    .map((job) => `${job.id}:${job.state}`)
    .join("|");

  const installSnapshot = (next: Snapshot) => {
    setSnapshot(next);
    const active = next.jobs.filter((j) => j.state === "queued" || j.state === "running").length;
    if (activeRef.current > 0 && active === 0) {
      void doRefresh(false, true);
    }
    activeRef.current = active;
  };

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const first = await getSnapshot();
        if (!cancelled) {
          setLoading(false);
          installSnapshot(first);
          void doRefresh(false, true);
        }
      } catch (err) {
        if (!cancelled) {
          setLoading(false);
          setActionError(errorText(err));
        }
      }
    };
    void load();
    const timer = window.setInterval(async () => {
      if (pollingRef.current || cancelled) return;
      pollingRef.current = true;
      try {
        const next = await getSnapshot();
        if (!cancelled) installSnapshot(next);
      } catch {
        /* next poll tries again */
      } finally {
        pollingRef.current = false;
      }
    }, 1500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(TAB_STORAGE_KEY, tab);
    } catch {
      /* session storage is optional */
    }
  }, [tab]);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(
        SETTINGS_STORAGE_KEY,
        settingsSection ?? "none",
      );
    } catch {
      /* session storage is optional */
    }
  }, [settingsSection]);

  useEffect(() => {
    if (!snapshot || initialTabChosen.current) return;
    if (!launcherReady) {
      initialTabChosen.current = true;
      setTab("install");
    }
  }, [snapshot, launcherReady]);

  useEffect(() => {
    if (!snapshot) return;
    let cancelled = false;
    const onInstallTab = tab === "install";
    if (onInstallTab) {
      setInstallLoading(true);
      setInstallError(null);
    }
    listInstallGames(
      onInstallTab ? installQuery.trim() : "",
      0,
      onInstallTab ? installLimit : 1,
      false,
      "",
      onInstallTab ? installFilters.easy : true,
      onInstallTab ? installFilters.nonEasy : false,
      onInstallTab ? installFilters.emulation : false,
    )
      .then((result) => {
        if (cancelled) return;
        setInstallTotal(result.total);
        setInstallMeta({
          romm_games: result.romm_games,
          local_games: result.local_games ?? 0,
          local_rom_dirs: result.local_rom_dirs ?? [],
          local_warnings: result.local_warnings ?? [],
          platforms: result.platforms,
          non_easy_total: result.non_easy_total,
          filter_counts: result.filter_counts ?? null,
          category_counts: result.category_counts ?? null,
          hidden_count: result.hidden_count ?? 0,
          romm_error: result.romm_error,
        });
        if (onInstallTab) setInstallGames(result.items);
      })
      .catch((err) => {
        if (cancelled) return;
        if (onInstallTab) setInstallError(errorText(err));
      })
      .finally(() => {
        if (!cancelled && onInstallTab) setInstallLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [
    tab,
    snapshot?.romm?.signed_in,
    snapshot?.romm?.url,
    snapshot?.romm?.last_refresh,
    localDirsKey,
    installQuery,
    installLimit,
    installFilters.easy,
    installFilters.nonEasy,
    installFilters.emulation,
    snapshot?.launcher?.last_refresh,
    snapshot?.launcher?.ready,
    snapshot?.retrodeck?.installed,
    snapshot?.retrodeck?.ready,
    jobStatesKey,
  ]);

  const cleanupWhitelistKey = (snapshot?.settings.cleanup_whitelist ?? []).join("|");
  useEffect(() => {
    if (settingsSection !== "advanced") return;
    void loadCleanupScan();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    settingsSection,
    snapshot?.installed.length,
    snapshot?.emulation?.shortcuts?.length,
    cleanupWhitelistKey,
  ]);

  useEffect(() => {
    const button = pendingTabFocus.current;
    if (button === null) return;
    pendingTabFocus.current = null;
    tabNavRefs.current[tab].current?.TakeFocus(button);
  }, [tab]);

  const stepTab = (direction: number, button: GamepadButton) => {
    pendingTabFocus.current = button;
    setTab((current) => {
      const index = TAB_ORDER.indexOf(current);
      return TAB_ORDER[(index + direction + TAB_ORDER.length) % TAB_ORDER.length];
    });
  };

  const onGamepadButtonDown = (event: GamepadEvent) => {
    const button = event.detail.button;
    if (button !== GamepadButton.BUMPER_LEFT && button !== GamepadButton.BUMPER_RIGHT) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.detail.is_repeat) return;
    stepTab(button === GamepadButton.BUMPER_LEFT ? -1 : 1, button);
  };

  async function doRefresh(force: boolean, silent = false) {
    if (!silent) {
      setBusy(true);
      setActionError(null);
    }
    try {
      const next = await refreshAll(force);
      installSnapshot(next);
      if (!silent) setActionError(next.launcher.refresh_error ?? null);
    } catch (err) {
      if (!silent) setActionError(errorText(err));
    } finally {
      if (!silent) setBusy(false);
    }
  }

  async function withAction<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    setActionError(null);
    setActionNotice(null);
    try {
      const result = await fn();
      const next = await getSnapshot();
      installSnapshot(next);
      return result;
    } catch (err) {
      setActionError(errorText(err));
      return undefined;
    } finally {
      setBusy(false);
    }
  }

  async function waitForJobDone(jobId: string): Promise<Job | null> {
    for (let attempt = 0; attempt < 7200; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 1000));
      const current = await getJob(jobId, false);
      if (!current) return null;
      if (current.state !== "queued" && current.state !== "running") return current;
    }
    return null;
  }

  async function runSteamAction(fn: () => Promise<Job>, completed: string): Promise<void> {
    const job = await withAction(fn);
    if (!job || !job.id) return;
    const done = await waitForJobDone(job.id);
    if (!done || done.state !== "done") return;
    const result = done.result as
      | { steam_restart_required?: boolean; steam_error?: string }
      | undefined;
    if (!result || result.steam_error || result.steam_restart_required !== true) return;
    const shouldRestart = await promptSteamRestart(completed);
    if (shouldRestart) {
      void (async () => {
        const restartJob = await withAction(() => restartSteam());
        if (!restartJob || !restartJob.id) return;
        const finished = await waitForJobDone(restartJob.id);
        if (finished && finished.state === "error") {
          setActionError(
            finished.error ||
              "Steam did not restart. Restart Steam yourself later to see the change.",
          );
        }
      })();
    } else {
      setActionNotice("Restart Steam later to see the change in Non-Steam Games.");
    }
  }

  async function applySettings(patch: Parameters<typeof saveSettings>[0]) {
    const next = await saveSettings(patch);
    installSnapshot(next);
  }

  const loadFirmwareList = async () => {
    setFirmwareLoading(true);
    setFirmwareError(null);
    try {
      const result = await listFirmware(firmwareQuery.trim(), 100);
      setFirmwareItems(result.items);
      setFirmwareTotal(result.total);
      setFirmwareBiosDir(result.bios_dir);
      setFirmwareLoaded(true);
    } catch (err) {
      setFirmwareError(errorText(err));
      setFirmwareLoaded(true);
    } finally {
      setFirmwareLoading(false);
    }
  };

  async function loadCleanupScan() {
    setCleanupLoading(true);
    setCleanupError(null);
    try {
      const scan = await scanCleanup();
      setCleanupScan(scan);
    } catch (err) {
      setCleanupError(errorText(err));
    } finally {
      setCleanupLoading(false);
    }
  }

  const switchTab = (next: Tab) => {
    if (next === "settings" && tab !== "settings") {
      setSettingsSection(null);
    }
    setTab(next);
  };

  const goSettings = (section: SettingsSectionId | null) => {
    setSettingsSection(section);
    setTab("settings");
  };

  const requestInstallRetrodeck = async () => {
    if (busy || activeJobs.length > 0) return;
    const ok = await confirmInstallRetrodeck();
    if (!ok) return;
    await withAction(() => installRetrodeck());
  };

  const launcher = snapshot?.launcher;
  const romm = snapshot?.romm;
  const retrodeck = snapshot?.retrodeck;
  const launcherBlocked = Boolean(launcher?.launcher_running || launcher?.read_only);
  const jobs = snapshot?.jobs ?? [];
  const activeJobs = jobs.filter((j) => j.state === "queued" || j.state === "running");
  const recentJobs = jobs
    .filter(
      (j) =>
        !activeJobs.includes(j) &&
        (j.state === "error" ||
          j.state === "cancelled" ||
          (j.state === "done" && j.result && typeof j.result.steam_error === "string")),
    )
    .slice(0, 2);
  const installed = snapshot?.installed ?? [];
  const updates = installed.filter((i) => i.update_available);
  const shortcuts = snapshot?.emulation?.shortcuts ?? [];
  const signedIn = Boolean(romm?.signed_in);
  const rommUrl = snapshot?.settings.romm_url ?? "";
  const settings = snapshot?.settings ?? {};
  const installingRetrodeck = activeJobs.some((j) => j.kind === "retrodeck-install");
  const installCount = installTotal;

  if (loading && !snapshot) {
    return (
      <PanelSection title="RecompDeck">
        <PanelSectionRow>
          <div style={muted}>Loading RecompDeck data...</div>
        </PanelSectionRow>
      </PanelSection>
    );
  }

  const openAddRomFolder = () =>
    showModal(
      <RomFolderModal
        currentDirs={snapshot?.local_roms?.dirs ?? snapshot?.settings.local_rom_dirs ?? []}
        initialPath={snapshot?.local_roms?.suggested_dir ?? ""}
        onSnapshot={installSnapshot}
      />,
      undefined,
      { bNeverPopOut: true },
    );

  const statusBanner = (
    <PanelSection title="RecompDeck">
      {launcher?.found && launcher.launcher_running && (
        <PanelSectionRow>
          <div style={warningStyle}>
            RecompLauncher is running. Close it before updating or installing recomps.
          </div>
        </PanelSectionRow>
      )}
      {launcher?.read_only && (
        <PanelSectionRow>
          <div style={warningStyle}>{launcher.read_only_reason || "Read-only mode."}</div>
        </PanelSectionRow>
      )}
      {launcher?.found && launcher.offline && (
        <PanelSectionRow>
          <div style={warningStyle}>
            Offline: using the last cached catalog and release information.
          </div>
        </PanelSectionRow>
      )}
      {launcher?.refresh_error && (
        <PanelSectionRow>
          <div style={errorStyle}>Refresh failed: {launcher.refresh_error}</div>
        </PanelSectionRow>
      )}
      {actionError && (
        <PanelSectionRow>
          <div role="alert" style={errorStyle}>
            {actionError}
          </div>
        </PanelSectionRow>
      )}
      {actionNotice && (
        <PanelSectionRow>
          <div role="status" style={muted}>
            {actionNotice}
          </div>
        </PanelSectionRow>
      )}
      <PluginTabs
        active={tab}
        onChange={switchTab}
        updateCount={updates.length}
        installCount={installCount}
        tabNavRefs={tabNavRefs.current}
      />
      {!launcherReady && retrodeckReady && (
        <PanelSectionRow>
          <div style={muted}>
            RetroDECK ready · {retrodeck?.system_count ?? 0} systems ·{" "}
            {snapshot?.emulation?.total ?? 0} game{(snapshot?.emulation?.total ?? 0) === 1 ? "" : "s"}
            {" · "}checked: {timeText(launcher?.last_refresh ?? null)}
          </div>
        </PanelSectionRow>
      )}
    </PanelSection>
  );

  const activeJobsPanel = activeJobs.length > 0 && (
    <Focusable flow-children="down">
      <PanelSection title="Active job">
        {activeJobs.map((job) => (
          <JobView
            key={job.id}
            job={job}
            onCancel={(id) => void withAction(() => cancelJob(id))}
          />
        ))}
      </PanelSection>
    </Focusable>
  );

  const jobsPanel = recentJobs.length > 0 && (
    <Focusable flow-children="down">
      <PanelSection title="Activity">
        <PanelSectionRow>
          <Focusable
            role="button"
            aria-label="Clear finished activity"
            className="recompdeck-focus-ring"
            onClick={() => void withAction(() => clearJobs())}
            onActivate={() => void withAction(() => clearJobs())}
            style={{ ...inlineButtonStyle, opacity: busy ? 0.45 : 1 }}
          >
            <FaTrashAlt size={10} aria-hidden="true" /> Clear finished
          </Focusable>
        </PanelSectionRow>
        {recentJobs.map((job) => (
          <JobView key={job.id} job={job} onCancel={(id) => void withAction(() => cancelJob(id))} />
        ))}
      </PanelSection>
    </Focusable>
  );

  const renderEmulationShortcuts = (emptyText: string) => {
    if (shortcuts.length === 0) {
      return (
        <PanelSectionRow>
          <div style={muted}>{emptyText}</div>
        </PanelSectionRow>
      );
    }
    return shortcuts.map((item) => {
      const removing = activeJobs.some(
        (j) => j.target_id === item.id && j.kind === "emulation-remove",
      );
      const disabled = busy || activeJobs.length > 0;
      const remove = () => {
        if (disabled) return;
        void confirmRemoveEmulation(item.name, item.source).then((ok) => {
          if (ok) {
            void runSteamAction(
              () => removeEmulation(item.id),
              `${item.name} was removed from Steam.`,
            );
          }
        });
      };
      return (
        <div key={item.id} style={cardStyle}>
          <div>
            <b>{item.name}</b>{" "}
            <span style={pillStyle}>RetroDECK emulation</span>
          </div>
          <div style={muted}>
            {platformLabel(item.recomp_system || item.system)} ·{" "}
            {item.source === "romm" ? "RomM" : "Local"}
          </div>
          <div style={muted}>{item.in_steam ? "In Steam" : "Not in Steam anymore"}</div>
          <Focusable
            role="button"
            aria-label={`Remove emulated game ${item.name}`}
            className="recompdeck-focus-ring recompdeck-danger-focus"
            onClick={remove}
            onActivate={remove}
            style={{ ...destructiveButtonStyle, opacity: disabled ? 0.45 : 1 }}
          >
            <FaTrashAlt size={10} aria-hidden="true" />
            {removing ? "Removing..." : "Remove emulated game"}
          </Focusable>
        </div>
      );
    });
  };

  const updatesTab = (
    <Focusable flow-children="down">
      <PanelSection title="Updates">
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy || !launcher?.found} onClick={() => void doRefresh(true)}>
            {busy ? "Checking for updates..." : "Check for updates"}
          </ButtonItem>
        </PanelSectionRow>
        {updates.length === 0 && (
          <PanelSectionRow>
            <div style={muted}>
              {launcher?.last_refresh ? "All installed recomps are up to date." : "No update check yet."}
            </div>
          </PanelSectionRow>
        )}
        {updates.map((item) => {
          const disabled = busy || !item.can_update || launcherBlocked || activeJobs.length > 0;
          const notesOpen = expandedNotesId === item.id;
          return (
            <Focusable key={item.id} flow-children="down" style={cardStyle}>
              <div>
                <b>{item.name}</b>
              </div>
              <div style={muted}>
                {item.tag} → {item.target_tag}
                {item.update_size ? ` · ${humanSize(item.update_size)}` : ""}
                {item.update_offline ? " · offline" : ""}
              </div>
              {item.update_notes && (
                <div style={{ marginTop: 5 }}>
                  <Focusable
                    role="button"
                    aria-expanded={notesOpen}
                    aria-label={`${notesOpen ? "Hide" : "Show"} release notes for ${item.name}`}
                    className="recompdeck-focus-ring"
                    onClick={() => setExpandedNotesId(notesOpen ? null : item.id)}
                    onActivate={() => setExpandedNotesId(notesOpen ? null : item.id)}
                    style={{
                      ...inlineButtonStyle,
                      padding: "3px 7px",
                      fontSize: 10,
                      color: "#b8c7d4",
                    }}
                  >
                    <FaChevronDown
                      size={9}
                      aria-hidden="true"
                      style={{
                        transform: notesOpen ? "rotate(180deg)" : undefined,
                        transition: "transform 120ms ease",
                      }}
                    />
                    {notesOpen ? "Hide release notes" : "Release notes"}
                  </Focusable>
                  {notesOpen && (
                    <div
                      style={{
                        ...muted,
                        marginTop: 5,
                        whiteSpace: "pre-wrap",
                        overflowWrap: "anywhere",
                      }}
                    >
                      {previewText(item.update_notes, 600)}
                    </div>
                  )}
                </div>
              )}
              <ButtonItem
                layout="below"
                disabled={disabled}
                onClick={() => void withAction(() => startUpdate(item.id, item.target_tag))}
              >
                {activeJobs.some((j) => j.target_id === item.id)
                  ? "Working..."
                  : `Update to ${item.target_tag}`}
              </ButtonItem>
            </Focusable>
          );
        })}
      </PanelSection>
      <PanelSection title="Installed recomps">
        {installed.length === 0 && (
          <PanelSectionRow>
            <div style={muted}>No recomps installed yet.</div>
          </PanelSectionRow>
        )}
        {installed.map((item) => {
          let note = "";
          if (item.local) note = "local build";
          else if (item.proton) note = "Proton build · updates not supported";
          else if (item.pinned) note = "pinned";
          else if (item.update_status === "update") note = `update ${item.target_tag} available`;
          else if (item.update_status === "up-to-date") note = "up-to-date";
          else if (item.update_status === "error") note = item.update_error || "check failed";
          else if (item.update_status === "unknown") note = "not checked yet";
          else note = item.update_status;
          const addingSteam = activeJobs.some((j) => j.kind === "steam" && j.target_id === item.id);
          const actionsDisabled = busy || launcherBlocked || activeJobs.length > 0;
          const requestAddToSteam = () => {
            if (actionsDisabled) return;
            void confirmAddToSteam(item.name, item.in_steam).then((ok) => {
              if (ok) {
                void runSteamAction(
                  () => addInstalledToSteam(item.id),
                  item.in_steam
                    ? `${item.name}'s Steam shortcut was updated.`
                    : `${item.name} was added to Steam.`,
                );
              }
            });
          };
          const requestRebuild = () => {
            if (actionsDisabled) return;
            void confirmRebuildGame(item.name).then((ok) => {
              if (!ok) return;
              void (async () => {
                const job = await withAction(() => startRebuild(item.id));
                if (!job || !job.id) return;
                const done = await waitForJobDone(job.id);
                if (!done) return;
                if (done.state === "done") {
                  setActionNotice(`${item.name} was rebuilt.`);
                  const next = await getSnapshot();
                  installSnapshot(next);
                } else if (done.state === "error" && done.error) {
                  setActionError(done.error);
                }
              })();
            });
          };
          const requestDelete = () => {
            if (actionsDisabled) return;
            void confirmDelete(item.name, item.in_steam, item.local).then((ok) => {
              if (ok) {
                void runSteamAction(
                  () => deleteInstalled(item.id),
                  `${item.name} was deleted.`,
                );
              }
            });
          };
          const openItemActions = () => {
            if (actionsDisabled) return;
            showModal(
              <InstalledActionsModal
                item={item}
                onUpdateShortcut={item.in_steam ? requestAddToSteam : undefined}
                onAddMissing={item.steam_games_pending ? requestAddToSteam : undefined}
                onRebuild={item.can_rebuild ? requestRebuild : undefined}
                onDelete={requestDelete}
              />,
              undefined,
              { bNeverPopOut: true },
            );
          };
          return (
            <Focusable key={item.id} flow-children="down" style={cardStyle}>
              <div
                style={{
                  display: "flex",
                  alignItems: "flex-start",
                  justifyContent: "space-between",
                  gap: 8,
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div>
                    <b>{item.name}</b> <span style={muted}>{item.tag}</span>
                  </div>
                  <div style={muted}>{note}</div>
                </div>
                <Focusable
                  role="button"
                  aria-label={`More actions for ${item.name}`}
                  className="recompdeck-focus-ring"
                  onClick={openItemActions}
                  onActivate={openItemActions}
                  style={{
                    ...kebabButtonStyle,
                    opacity: actionsDisabled ? 0.45 : 1,
                  }}
                >
                  <FaEllipsisV size={14} aria-hidden="true" />
                </Focusable>
              </div>
              {item.games && item.games.length > 0 && (
                <div style={{ ...muted, overflowWrap: "anywhere" }}>
                  {item.games.length} game{item.games.length === 1 ? "" : "s"}:{" "}
                  {item.games.map((g) => g.name).join(", ")}
                </div>
              )}
              {item.update_error && item.update_status === "error" && (
                <div style={errorStyle}>{item.update_error}</div>
              )}
              {item.build_cut && (
                <div style={warningStyle}>Setup unfinished · RecompLauncher will rebuild on launch.</div>
              )}
              {item.dump_warning && <div style={warningStyle}>{item.dump_warning}</div>}
              {(item.in_steam || !item.steam_games_pending) && (
                <SteamFocusable
                  flow-children="right"
                  navEntryPreferPosition={NavEntryPositionPreferences.FIRST}
                  resetNavOnEntry
                  style={actionRowStyle}
                >
                  {item.in_steam ? (
                    <span style={inSteamStyle}>
                      <FaCheck size={10} aria-hidden="true" /> In Steam
                    </span>
                  ) : (
                    <Focusable
                      role="button"
                      aria-label={`Add ${item.name} to Steam`}
                      className="recompdeck-focus-ring"
                      onClick={requestAddToSteam}
                      onActivate={requestAddToSteam}
                      style={{
                        ...inlineButtonStyle,
                        opacity: actionsDisabled ? 0.45 : 1,
                      }}
                    >
                      {addingSteam ? "Adding to Steam..." : "Add to Steam"}
                    </Focusable>
                  )}
                </SteamFocusable>
              )}
            </Focusable>
          );
        })}
      </PanelSection>
      <PanelSection title="Emulated games">
        {renderEmulationShortcuts(
          "No emulated games yet. Add one from Install → RetroDECK emulation.",
        )}
      </PanelSection>
    </Focusable>
  );

  const hasLocalRomDirs =
    (installMeta?.local_rom_dirs ?? snapshot?.local_roms?.dirs ?? snapshot?.settings.local_rom_dirs ?? []).length > 0;
  const hasLocalSource =
    hasLocalRomDirs ||
    (snapshot?.launcher?.rom_dirs?.length ?? 0) > 0 ||
    (snapshot?.launcher?.roms_count ?? 0) > 0;
  const hasGameSource = signedIn || hasLocalSource;

  const installTab = (
    <Focusable flow-children="down">
      <PanelSection title="Install games">
        {!hasGameSource ? (
          <>
            <PanelSectionRow>
              <div style={muted}>
                {romm?.configured
                  ? "Connect RomM or add a ROM folder to see games."
                  : "Add a ROM folder or connect RomM to see games."}
              </div>
            </PanelSectionRow>
            {romm?.error && (
              <PanelSectionRow>
                <div style={warningStyle}>{romm.error}</div>
              </PanelSectionRow>
            )}
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={busy} onClick={openAddRomFolder}>
                Add ROM folder
              </ButtonItem>
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem layout="below" onClick={() => goSettings("connections")}>
                {romm?.configured ? "Open RomM connection" : "Connect RomM"}
              </ButtonItem>
            </PanelSectionRow>
            <PanelSectionRow>
              <div style={muted}>
                ROM folders use the ES-DE per-system layout. RetroDECK emulation is an optional
                fallback.
              </div>
            </PanelSectionRow>
          </>
        ) : (
          <>
            <PanelSectionRow>
              <div style={{ ...muted, marginBottom: 4 }}>
                Show options · {installMeta?.hidden_count ?? 0} game
                {(installMeta?.hidden_count ?? 0) === 1 ? "" : "s"} hidden by current filters
              </div>
              <Focusable flow-children="down" style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                <Focusable flow-children="right" style={{ display: "flex", gap: 5 }}>
                  <CompactFilterToggle
                    label={`Easy Install recomps (${installMeta?.category_counts?.easy ?? 0})`}
                    checked={installFilters.easy}
                    onToggle={() => {
                      setInstallFilters((prev) => ({ ...prev, easy: !prev.easy }));
                      setInstallLimit(INSTALL_PAGE_SIZE);
                    }}
                  />
                  <CompactFilterToggle
                    label={`Non-Easy recomps (${installMeta?.category_counts?.non_easy ?? 0})`}
                    checked={installFilters.nonEasy}
                    onToggle={() => {
                      setInstallFilters((prev) => ({ ...prev, nonEasy: !prev.nonEasy }));
                      setInstallLimit(INSTALL_PAGE_SIZE);
                    }}
                  />
                </Focusable>
                <Focusable flow-children="right" style={{ display: "flex", gap: 5 }}>
                  <CompactFilterToggle
                    label={`Emulated games (${installMeta?.category_counts?.emulation ?? 0})`}
                    checked={installFilters.emulation}
                    onToggle={() => {
                      setInstallFilters((prev) => ({ ...prev, emulation: !prev.emulation }));
                      setInstallLimit(INSTALL_PAGE_SIZE);
                    }}
                  />
                  <CompactFilterToggle
                    label="Show all"
                    checked={
                      installFilters.easy &&
                      installFilters.nonEasy &&
                      installFilters.emulation
                    }
                    onToggle={() => {
                      const showAll =
                        installFilters.easy &&
                        installFilters.nonEasy &&
                        installFilters.emulation;
                      setInstallFilters(
                        showAll
                          ? { easy: true, nonEasy: false, emulation: false }
                          : { easy: true, nonEasy: true, emulation: true },
                      );
                      setInstallLimit(INSTALL_PAGE_SIZE);
                    }}
                  />
                </Focusable>
              </Focusable>
            </PanelSectionRow>
            <PanelSectionRow>
              <Focusable flow-children="right" style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <TextField
                    {...({ "aria-label": "Search games" } as any)}
                    placeholder="Search games"
                    value={installQuery}
                    onChange={(e) => {
                      setInstallQuery(e.currentTarget.value);
                      setInstallLimit(INSTALL_PAGE_SIZE);
                    }}
                  />
                </div>
                <Focusable
                  role="button"
                  aria-label="Refresh games"
                  className="recompdeck-focus-ring"
                  onClick={() => void doRefresh(true)}
                  onActivate={() => void doRefresh(true)}
                  style={{ ...inlineButtonStyle, flexShrink: 0, height: 36 }}
                >
                  <FaSyncAlt size={11} aria-hidden="true" /> Refresh
                </Focusable>
              </Focusable>
            </PanelSectionRow>
            <PanelSectionRow>
              <div style={muted}>
                {installLoading
                  ? "Loading games..."
                  : `${installTotal} game${installTotal === 1 ? "" : "s"}${
                      installQuery.trim() ? ` matching “${installQuery.trim()}”` : ""
                    }${
                      installMeta
                        ? ` · ${installMeta.local_games} local${
                            installMeta.romm_games ? ` · ${installMeta.romm_games} RomM` : ""
                          }`
                        : ""
                    }${installMeta?.platforms ? ` · ${installMeta.platforms} platform${installMeta.platforms === 1 ? "" : "s"}` : ""} · installed games hidden`}
                {signedIn && romm?.offline ? " · offline cache" : ""}
              </div>
            </PanelSectionRow>
            {!signedIn && hasLocalSource && (
              <PanelSectionRow>
                <div style={{ ...muted, lineHeight: 1.5 }}>
                  Showing local ROMs. RomM is not connected.
                  <Focusable
                    flow-children="right"
                    style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}
                  >
                    <Focusable
                      role="button"
                      className="recompdeck-focus-ring"
                      onClick={() => void withAction(() => openLocalRomFolder())}
                      onActivate={() => void withAction(() => openLocalRomFolder())}
                      style={{ ...smallButtonStyle, marginTop: 0, opacity: busy ? 0.45 : 1 }}
                    >
                      Open local ROMs folder
                    </Focusable>
                    <Focusable
                      role="button"
                      className="recompdeck-focus-ring"
                      onClick={() => goSettings("connections")}
                      onActivate={() => goSettings("connections")}
                      style={{ ...smallButtonStyle, marginTop: 0 }}
                    >
                      Connect RomM
                    </Focusable>
                  </Focusable>
                </div>
              </PanelSectionRow>
            )}
            {installMeta?.romm_error && (
              <PanelSectionRow>
                <div style={warningStyle}>{installMeta.romm_error}</div>
              </PanelSectionRow>
            )}
            {(installMeta?.local_warnings ?? []).slice(0, 3).map((warning) => (
              <PanelSectionRow key={warning}>
                <div style={warningStyle}>{warning}</div>
              </PanelSectionRow>
            ))}
            {installError && (
              <PanelSectionRow>
                <div style={errorStyle}>{installError}</div>
              </PanelSectionRow>
            )}
            {!installLoading && !installError && installGames.length === 0 && (
              <PanelSectionRow>
                <div style={muted}>
                  {installQuery.trim()
                    ? `No games match “${installQuery.trim()}”.`
                    : installTotal === 0 && (installMeta?.hidden_count ?? 0) > 0
                      ? `No games shown (${
                          installMeta?.hidden_count ?? 0
                        } hidden by current filters). Enable an option or Show all.`
                      : "No games found. Add a ROM folder or connect RomM."}
                </div>
              </PanelSectionRow>
            )}
            {installGames.map((game) => {
              const expanded = expandedId === game.id;
              const gamePath = selectedMatches[`game:${game.id}`] ?? game.selected_path;
              const gameMatch =
                game.matches.find((m) => m.path === gamePath) ?? game.matches[0];
              const gameIdx = Math.max(
                0,
                game.matches.findIndex((m) => m.path === gamePath),
              );
              const rdNeedsDownload = gamePath.startsWith("romm://");
              const rdBlockedByDownload =
                rdNeedsDownload && gameMatch?.downloadable === false;
              const rdRunning = activeJobs.some(
                (j) => j.target_id === game.id && j.kind === "emulation",
              );
              const rdDisabled =
                busy ||
                activeJobs.length > 0 ||
                !retrodeckReady ||
                !game.emulator_available ||
                rdBlockedByDownload;
              const platformText = game.platform_name || platformLabel(game.system);
              const recompKey = (r: Candidate) => r.uid || r.id;
              const selectedRecompId =
                selectedRecomps[game.id] ??
                (game.recomps[0] ? recompKey(game.recomps[0]) : "");
              const selectedRecomp =
                game.recomps.find((r) => recompKey(r) === selectedRecompId) ??
                game.recomps[0];
              const switchGameMatch = () => {
                if (game.matches.length < 2) return;
                const next = game.matches[(gameIdx + 1) % game.matches.length];
                setSelectedMatches((prev) => ({ ...prev, [`game:${game.id}`]: next.path }));
              };
              const addRetrodeck = async () => {
                if (rdDisabled) return;
                const ok = await confirmEmulationSteam(
                  game.name,
                  platformText,
                  rdNeedsDownload,
                );
                if (!ok) return;
                void runSteamAction(
                  () => startEmulation(gamePath, game.name, game.system),
                  `${game.name} was added to Steam.`,
                );
              };
              const showRecompBox =
                (installFilters.easy && game.has_easy_recomp) ||
                (installFilters.nonEasy && Boolean(game.has_non_easy_recomp));
              return (
                <Focusable
                  key={game.id}
                  flow-children="down"
                  style={{ borderBottom: "1px solid rgba(255,255,255,0.08)" }}
                >
                  <Focusable
                    role="button"
                    aria-expanded={expanded}
                    aria-label={`${game.name}${expanded ? ", collapse" : ", expand"}`}
                    className="recompdeck-focus-ring recompdeck-row-focus"
                    onClick={() => setExpandedId(expanded ? null : game.id)}
                    onActivate={() => setExpandedId(expanded ? null : game.id)}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 8,
                      padding: "8px 4px",
                      minHeight: 44,
                      borderRadius: 6,
                      cursor: "pointer",
                    }}
                  >
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          gap: 5,
                          minWidth: 0,
                          flexWrap: "wrap",
                        }}
                      >
                        <span
                          style={{
                            color: "#f0f6fa",
                            fontSize: 13,
                            fontWeight: 600,
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {game.name}
                        </span>
                        <span style={pillStyle}>{platformText}</span>
                        <span style={pillStyle}>
                          {game.has_local && game.has_romm
                            ? "Local + RomM"
                            : game.has_local
                              ? "Local"
                              : "RomM"}
                        </span>
                        {installFilters.easy && game.has_easy_recomp && (
                          <span style={easyPillStyle}>Easy Install</span>
                        )}
                        {installFilters.nonEasy &&
                          !(installFilters.easy && game.has_easy_recomp) &&
                          game.has_non_easy_recomp && (
                            <span style={manualPillStyle}>Non-Easy recomp</span>
                          )}
                      </div>
                      <div
                        style={{
                          color: "#9fb0be",
                          fontSize: 11,
                          marginTop: 2,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {gameMatch?.name || baseName(gamePath)}
                        {gameMatch?.source === "romm" ? " · RomM" : " · Local"}
                        {showRecompBox &&
                          (game.recomps.length > 0
                            ? ` · ${game.recomps.length} recomp${game.recomps.length === 1 ? "" : "s"}`
                            : game.hidden_non_easy_recomps > 0 && !installFilters.nonEasy
                              ? ` · ${game.hidden_non_easy_recomps} non-Easy hidden`
                              : " · no recomp")}
                        {installFilters.emulation && game.emulator_available
                          ? " · RetroDECK emulation"
                          : ""}
                      </div>
                    </div>
                    <span style={{ color: "#8fa4b5", flexShrink: 0 }} aria-hidden="true">
                      {expanded ? <FaChevronUp size={11} /> : <FaChevronDown size={11} />}
                    </span>
                  </Focusable>
                  {expanded && (
                    <div style={{ padding: "0 2px 10px" }}>
                      {showRecompBox && (
                      <div style={choiceBoxStyle}>
                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 6,
                            flexWrap: "wrap",
                            marginBottom: 4,
                          }}
                        >
                          <b style={{ fontSize: 12, color: "#eaf2f8" }}>Recomp</b>
                          {game.recomps.length === 0 && (
                            <span style={pillStyle}>None</span>
                          )}
                        </div>
                        {game.recomps.length === 0 ? (
                          <div style={muted}>
                            {game.hidden_non_easy_recomps > 0 && !installFilters.nonEasy
                              ? `${game.hidden_non_easy_recomps} non-Easy recomp${
                                  game.hidden_non_easy_recomps === 1 ? "" : "s"
                                } hidden. Enable Non-Easy recomps to show them.`
                              : (game.hidden_easy_recomps ?? 0) > 0 && !installFilters.easy
                                ? `${game.hidden_easy_recomps} Easy Install recomp${
                                    game.hidden_easy_recomps === 1 ? "" : "s"
                                  } hidden. Enable Easy Install recomps to show them.`
                                : "No recomp available for this game."}
                          </div>
                        ) : (
                          <>
                            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                              {game.recomps.map((recomp) => {
                                const active =
                                  selectedRecomp !== undefined &&
                                  recompKey(selectedRecomp) === recompKey(recomp);
                                const label = !recomp.supported
                                  ? recomp.dump_mismatch
                                    ? "Wrong ROM dump"
                                    : "Unsupported"
                                  : recomp.easy_install
                                    ? "Easy Install"
                                    : "Manual";
                                const labelStyle = !recomp.supported
                                  ? unsupportedPillStyle
                                  : recomp.easy_install
                                    ? easyPillStyle
                                    : manualPillStyle;
                                return (
                                  <Focusable
                                    key={recompKey(recomp)}
                                    role="button"
                                    aria-pressed={active}
                                    className="recompdeck-focus-ring"
                                    onClick={() =>
                                      setSelectedRecomps((prev) => ({
                                        ...prev,
                                        [game.id]: recompKey(recomp),
                                      }))
                                    }
                                    onActivate={() =>
                                      setSelectedRecomps((prev) => ({
                                        ...prev,
                                        [game.id]: recompKey(recomp),
                                      }))
                                    }
                                    style={{
                                      width: "100%",
                                      boxSizing: "border-box",
                                      textAlign: "left",
                                      padding: "6px 8px",
                                      borderRadius: 6,
                                      border: active
                                        ? "1px solid rgba(102,192,244,0.72)"
                                        : "1px solid rgba(255,255,255,0.10)",
                                      background: active
                                        ? "rgba(38,111,158,0.28)"
                                        : "rgba(255,255,255,0.04)",
                                      cursor: "pointer",
                                      opacity: recomp.supported ? 1 : 0.72,
                                    }}
                                  >
                                    <div
                                      style={{
                                        display: "flex",
                                        alignItems: "center",
                                        gap: 5,
                                        flexWrap: "wrap",
                                      }}
                                    >
                                      <span style={{ fontSize: 12, fontWeight: 600, color: "#eaf2f8" }}>
                                        {recomp.name}
                                      </span>
                                      <span style={labelStyle}>{label}</span>
                                      {recomp.is_multi_game && recomp.game_name && (
                                        <span style={pillStyle}>{recomp.game_name}</span>
                                      )}
                                    </div>
                                    <div
                                      style={{
                                        ...muted,
                                        marginTop: 2,
                                        overflow: "hidden",
                                        textOverflow: "ellipsis",
                                        whiteSpace: "nowrap",
                                      }}
                                    >
                                      {[
                                        recomp.author,
                                        recomp.version ? `v${recomp.version}` : "",
                                        recomp.game,
                                      ]
                                        .filter(Boolean)
                                        .join(" · ") || recomp.id}
                                    </div>
                                    <RecompStats
                                      recomp={recomp}
                                      style={{
                                        ...muted,
                                        fontSize: 10,
                                        marginTop: 1,
                                        overflowWrap: "anywhere",
                                      }}
                                    />
                                  </Focusable>
                                );
                              })}
                            </div>
                            {selectedRecomp && (() => {
                              const candidate = selectedRecomp;
                              const candidateInputs: CandidateInput[] =
                                candidate.inputs && candidate.inputs.length > 0
                                  ? candidate.inputs
                                  : [
                                      {
                                        id: candidate.input_id || "game",
                                        label: candidate.input_label,
                                        role: "game",
                                        required: true,
                                        optional: false,
                                        selected_path: candidate.selected_path,
                                        matches: candidate.matches,
                                      },
                                    ];
                              const candidateKey = candidate.uid || candidate.id;
                              const chosenFor = (input: CandidateInput) =>
                                selectedMatches[`${candidateKey}:${input.id}`] ??
                                input.selected_path;
                              const paths: Record<string, string> = {};
                              let missingRequired = false;
                              for (const input of candidateInputs) {
                                const path = chosenFor(input);
                                if (path) paths[input.id] = path;
                                else if (input.required) missingRequired = true;
                              }
                              const prepareOptions = candidate.prepare_options ?? [];
                              const prepareValue = (option: PrepareOption) =>
                                prepareChoices[`${candidateKey}:${option.id}`] ??
                                option.default;
                              const prepareOpts: Record<string, boolean> = {};
                              for (const option of prepareOptions) {
                                prepareOpts[option.id] = prepareValue(option);
                              }
                              const missingRequiredOptions = prepareOptions.filter(
                                (option) => option.required && !prepareValue(option),
                              );
                              const mainInput = candidateInputs[0];
                              const mainPath = mainInput
                                ? chosenFor(mainInput)
                                : candidate.selected_path;
                              const needsRemoteDownload = Object.values(paths).some(
                                (path) =>
                                  typeof path === "string" && path.startsWith("romm://"),
                              );
                              const disabled =
                                busy ||
                                !candidate.supported ||
                                missingRequired ||
                                missingRequiredOptions.length > 0 ||
                                !launcherReady ||
                                launcherBlocked ||
                                activeJobs.length > 0;
                              const installing = activeJobs.some(
                                (j) => j.target_id === candidate.id,
                              );
                              const switchMatch = (input: CandidateInput) => {
                                if (input.matches.length < 2) return;
                                const current = chosenFor(input);
                                const idx = Math.max(
                                  0,
                                  input.matches.findIndex((m) => m.path === current),
                                );
                                const next = input.matches[(idx + 1) % input.matches.length];
                                setSelectedMatches((prev) => ({
                                  ...prev,
                                  [`${candidateKey}:${input.id}`]: next.path,
                                }));
                              };
                              const candidateLabel = candidate.is_multi_game && candidate.game_name
                                ? `${candidate.name} — ${candidate.game_name}`
                                : candidate.name;
                              const installCandidate = async () => {
                                const confirmed = await confirmInstallSteam(
                                  candidateLabel,
                                  needsRemoteDownload,
                                );
                                if (!confirmed) return;
                                await runSteamAction(
                                  () =>
                                    startInstall(
                                      candidate.id,
                                      mainPath || null,
                                      Object.keys(paths).length ? paths : null,
                                      prepareOptions.length ? prepareOpts : null,
                                      true,
                                      candidate.game_id || null,
                                    ),
                                  candidate.add_game
                                    ? `${candidateLabel} was added and added to Steam.`
                                    : `${candidateLabel} was installed and added to Steam.`,
                                );
                              };
                              return (
                                <div style={{ marginTop: 8 }}>
                                  {candidate.blurb && (
                                    <div style={{ ...muted, marginBottom: 5 }}>
                                      {truncate(candidate.blurb, 220)}
                                    </div>
                                  )}
                                  <RecompStats
                                    recomp={candidate}
                                    style={{ ...muted, marginBottom: 5 }}
                                  />
                                  {candidate.is_multi_game && candidate.game_name && (
                                    <div style={{ ...muted, marginBottom: 4 }}>
                                      Game: <b style={{ color: "#dce6ef" }}>{candidate.game_name}</b>
                                      {candidate.game_count
                                        ? ` · part of ${candidate.name} (${candidate.game_count} games)`
                                        : ""}
                                      {candidate.add_game
                                        ? " · adds this game to the existing install"
                                        : ""}
                                    </div>
                                  )}
                                  <div style={muted}>
                                    {!candidate.manifest_known
                                      ? "Manifest not checked yet."
                                      : candidate.input_hint}
                                  </div>
                                  {candidateInputs.map((input) => {
                                    const chosen = chosenFor(input);
                                    const chosenMatch =
                                      input.matches.find((m) => m.path === chosen) ??
                                      input.matches[0];
                                    const idx = Math.max(
                                      0,
                                      input.matches.findIndex((m) => m.path === chosen),
                                    );
                                    return (
                                      <div key={input.id} style={{ marginTop: 7 }}>
                                        <div style={{ fontSize: 12, color: "#dce6ef" }}>
                                          {truncate(input.label, 140)}
                                        </div>
                                        <div
                                          style={{
                                            fontSize: 11,
                                            color: chosenMatch?.path
                                              ? "#a9bccd"
                                              : input.required
                                                ? "#ffb4ab"
                                                : "#9fb0be",
                                            overflowWrap: "anywhere",
                                          }}
                                        >
                                          {chosenMatch?.path
                                            ? `${chosenMatch.name || baseName(chosenMatch.path)}${
                                                chosenMatch.size
                                                  ? ` (${humanSize(chosenMatch.size)})`
                                                  : ""
                                              }${
                                                chosenMatch.source === "romm"
                                                  ? " · RomM download"
                                                  : ""
                                              }`
                                            : input.required
                                              ? "Missing required file"
                                              : "Optional file not selected"}
                                        </div>
                                        {chosenMatch?.source === "romm" && (
                                          <div style={{ ...muted, marginTop: 2 }}>
                                            {chosenMatch.downloadable === false
                                              ? "Multi-file RomM entries cannot be downloaded yet."
                                              : "Will be downloaded from RomM to your local ES-DE library first."}
                                          </div>
                                        )}
                                        {input.matches.length > 1 && (
                                          <Focusable
                                            role="button"
                                            className="recompdeck-focus-ring"
                                            onClick={() => switchMatch(input)}
                                            onActivate={() => switchMatch(input)}
                                            style={smallButtonStyle}
                                          >
                                            Change ROM ({idx + 1}/{input.matches.length})
                                          </Focusable>
                                        )}
                                      </div>
                                    );
                                  })}
                                  {prepareOptions.map((option) => {
                                    const licenseText = option.license?.name
                                      ? `License: ${option.license.name}${
                                          option.license.url
                                            ? ` (${option.license.url})`
                                            : ""
                                        }`
                                      : "";
                                    const description = [option.note, licenseText]
                                      .filter(Boolean)
                                      .join(" ");
                                    return (
                                      <ToggleField
                                        key={option.id}
                                        label={option.label}
                                        description={description || undefined}
                                        checked={prepareValue(option)}
                                        onChange={(value) =>
                                          setPrepareChoices((prev) => ({
                                            ...prev,
                                            [`${candidateKey}:${option.id}`]: value,
                                          }))
                                        }
                                      />
                                    );
                                  })}
                                  {candidate.supported && missingRequiredOptions.length > 0 && (
                                    <div style={{ ...warningStyle, marginTop: 6 }}>
                                      Turn on{" "}
                                      {missingRequiredOptions.map((option) => option.label).join(", ")} to
                                      set this game up.
                                    </div>
                                  )}
                                  {candidate.supported && !candidate.easy_install && (
                                    <div style={{ ...warningStyle, marginTop: 6 }}>
                                      Manual install: its launcher may ask for files afterwards.
                                    </div>
                                  )}
                                  {!candidate.supported && candidate.unsupported_reason && (
                                    <div style={{ ...warningStyle, marginTop: 6 }}>
                                      {candidate.unsupported_reason}
                                    </div>
                                  )}
                                  {!launcherReady && (
                                    <div style={{ ...warningStyle, marginTop: 6 }}>
                                      RecompLauncher is not set up yet.
                                      <div>
                                        <Focusable
                                          role="button"
                                          className="recompdeck-focus-ring"
                                          onClick={() => goSettings("launcher")}
                                          onActivate={() => goSettings("launcher")}
                                          style={smallButtonStyle}
                                        >
                                          Open RecompLauncher settings
                                        </Focusable>
                                      </div>
                                    </div>
                                  )}
                                  {candidate.supported && launcher?.launcher_running && (
                                    <div style={warningStyle}>
                                      Close RecompLauncher before installing.
                                    </div>
                                  )}
                                  {candidate.supported && launcher?.read_only && (
                                    <div style={warningStyle}>
                                      {launcher.read_only_reason || "Read-only mode."}
                                    </div>
                                  )}
                                  <ButtonItem
                                    layout="below"
                                    disabled={disabled}
                                    onClick={() => void installCandidate()}
                                  >
                                    {installing
                                      ? "Working..."
                                      : candidate.supported
                                        ? candidate.add_game
                                          ? "Add game & add to Steam"
                                          : "Install recomp & add to Steam"
                                        : candidate.dump_mismatch
                                          ? "Wrong ROM dump"
                                          : "Unsupported recomp"}
                                  </ButtonItem>
                                </div>
                              );
                            })()}
                            {!installFilters.nonEasy && game.hidden_non_easy_recomps > 0 && (
                              <div style={{ ...muted, marginTop: 6 }}>
                                {game.hidden_non_easy_recomps} non-Easy recomp
                                {game.hidden_non_easy_recomps === 1 ? "" : "s"} hidden. Enable
                                Non-Easy recomps to show them.
                              </div>
                            )}
                            {!installFilters.easy && (game.hidden_easy_recomps ?? 0) > 0 && (
                              <div style={{ ...muted, marginTop: 6 }}>
                                {game.hidden_easy_recomps} Easy Install recomp
                                {(game.hidden_easy_recomps ?? 0) === 1 ? "" : "s"} hidden. Enable
                                Easy Install recomps to show them.
                              </div>
                            )}
                          </>
                        )}
                      </div>
                      )}
                      {!showRecompBox && !installFilters.emulation && (
                        <div style={{ ...muted, marginBottom: 6 }}>
                          No install options shown for this game with the current filters.
                        </div>
                      )}
                      {installFilters.emulation && (
                      <div style={choiceBoxStyle}>
                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 6,
                            flexWrap: "wrap",
                            marginBottom: 4,
                          }}
                        >
                          <b style={{ fontSize: 12, color: "#eaf2f8" }}>
                            RetroDECK emulation · fallback
                          </b>
                          {retrodeckReady && game.emulator_available && (
                            <span style={easyPillStyle}>{game.emulator_label}</span>
                          )}
                        </div>
                        <div style={{ ...muted, marginBottom: 6 }}>
                          Optional fallback when no recomp is available.
                        </div>
                        {!retrodeckReady ? (
                          <>
                            <div style={muted}>
                              {retrodeckInstalled
                                ? "RetroDECK setup is unfinished. Open it once, then refresh."
                                : "RetroDECK is not installed."}
                            </div>
                            <Focusable
                              role="button"
                              className="recompdeck-focus-ring"
                              onClick={() => goSettings("retrodeck")}
                              onActivate={() => goSettings("retrodeck")}
                              style={smallButtonStyle}
                            >
                              {retrodeckInstalled
                                ? "Open RetroDECK setup"
                                : "Install RetroDECK"}
                            </Focusable>
                          </>
                        ) : game.emulator_available ? (
                          <>
                            <div style={{ fontSize: 12, color: "#dce6ef" }}>
                              {gameMatch?.name || baseName(gamePath)}
                            </div>
                            <div style={muted}>
                              RetroDECK system: {game.retrodeck_system}
                              {gameMatch?.size ? ` · ${humanSize(gameMatch.size)}` : ""}
                              {` · ${gameMatch?.source === "romm" ? "RomM" : "local"}`}
                            </div>
                            {game.matches.length > 1 && (
                              <Focusable
                                role="button"
                                className="recompdeck-focus-ring"
                                onClick={switchGameMatch}
                                onActivate={switchGameMatch}
                                style={smallButtonStyle}
                              >
                                Change ROM ({gameIdx + 1}/{game.matches.length})
                              </Focusable>
                            )}
                            {rdNeedsDownload && (
                              <div
                                style={{
                                  ...(rdBlockedByDownload ? warningStyle : muted),
                                  marginTop: 6,
                                }}
                              >
                                {rdBlockedByDownload
                                  ? "Multi-file RomM entries cannot be downloaded yet."
                                  : `Will be downloaded to RetroDECK's ${game.retrodeck_system} folder first.`}
                              </div>
                            )}
                            <ButtonItem
                              layout="below"
                              disabled={rdDisabled}
                              onClick={() => void addRetrodeck()}
                            >
                              {rdRunning
                                ? "Adding..."
                                : "Add to Steam with RetroDECK"}
                            </ButtonItem>
                          </>
                        ) : (
                          <div style={muted}>
                            {game.emulator_reason === "unsupported_type"
                              ? "This ROM file type is not accepted by RetroDECK for this system."
                              : `No ${
                                  game.platform_name || platformLabel(game.system)
                                } emulator installed in RetroDECK. Install it, then refresh.`}
                          </div>
                        )}
                      </div>
                      )}
                    </div>
                  )}
                </Focusable>
              );
            })}
            {installTotal > installLimit && (
              <PanelSectionRow>
                <ButtonItem
                  layout="below"
                  onClick={() => setInstallLimit((current) => current + INSTALL_PAGE_SIZE)}
                >
                  Show more ({installTotal - installLimit} remaining)
                </ButtonItem>
              </PanelSectionRow>
            )}
          </>
        )}
      </PanelSection>
    </Focusable>
  );

  const settingsNavRow = (
    id: SettingsSectionId,
    title: string,
    summary: string,
  ) => (
    <SettingsNavRow
      key={id}
      title={title}
      summary={summary}
      onOpen={() => setSettingsSection(id)}
    />
  );

  const editRommUrl = () =>
    showModal(
      <TextInputModal
        title="RomM URL"
        label="RomM server URL"
        description="Address of your RomM server, for example http://192.168.1.10:8080."
        initial={settings.romm_url ?? ""}
        placeholder="http://192.168.1.10:8080"
        allowEmpty={true}
        onSave={async (value) => {
          await applySettings({ romm_url: value });
        }}
      />,
      undefined,
      { bNeverPopOut: true },
    );

  const openConnectModal = () =>
    showModal(
      <ConnectRommModal
        url={rommUrl}
        allowInsecureSsl={Boolean(settings.romm_allow_insecure_ssl)}
        onConnectPassword={async (username, password, url, ssl) => {
          const next = await rommSignInPassword(username, password, url, ssl);
          installSnapshot(next);
        }}
        onConnectToken={async (token, url, ssl) => {
          const next = await rommSignInToken(token, url, ssl);
          installSnapshot(next);
        }}
        onConnectPairing={async (code, url, ssl) => {
          const next = await rommSignInPairing(code, url, ssl);
          installSnapshot(next);
        }}
      />,
      undefined,
      { bNeverPopOut: true },
    );

  const requestRommSignOut = () => {
    if (busy) return;
    showModal(
      <ConfirmModal
        strTitle="Sign out of RomM?"
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0, marginBottom: 0 }}>
              This forgets the stored RomM token on this device. Your RomM account and server
              are not changed.
            </p>
          </div>
        }
        strOKButtonText="Sign out"
        strCancelButtonText="Cancel"
        onOK={() => {
          void withAction(async () => {
            const next = await rommSignOut();
            installSnapshot(next);
          });
        }}
        onCancel={() => {}}
      />,
      undefined,
      { bNeverPopOut: true },
    );
  };

  const editDownloadDir = () =>
    showModal(
      <TextInputModal
        title="ROM download folder"
        label="Folder for downloaded ROM files"
        description="Leave empty to use the ES-DE system folder in your local ROM library."
        initial={settings.romm_download_dir ?? ""}
        placeholder="Automatic"
        allowEmpty={true}
        onSave={async (value) => {
          await applySettings({ romm_download_dir: value });
        }}
      />,
      undefined,
      { bNeverPopOut: true },
    );

  const openCleanupWhitelistModal = () =>
    showModal(
      <TextInputModal
        title="Add cleanup whitelist path"
        label="File or folder to protect"
        description="Cleanup never deletes this path. Folder paths protect everything inside; wildcards like * are supported."
        initial=""
        placeholder="~/Games/roms/My Game.iso"
        submitLabel="Add to whitelist"
        onSave={async (value) => {
          const current = snapshot?.settings.cleanup_whitelist ?? [];
          await applySettings({ cleanup_whitelist: [...current, value] });
        }}
      />,
      undefined,
      { bNeverPopOut: true },
    );

  const editDataDir = () =>
    showModal(
      <TextInputModal
        title="RecompLauncher data folder"
        label="Data folder"
        description={
          launcher?.data_dir
            ? `Detected: ${launcher.data_dir} (${launcher.source}). Leave empty to detect automatically.`
            : "Leave empty to detect automatically."
        }
        initial={settings.data_dir ?? ""}
        placeholder="Automatic"
        allowEmpty={true}
        onSave={async (value) => {
          await applySettings({ data_dir: value });
        }}
      />,
      undefined,
      { bNeverPopOut: true },
    );

  const sectionBackRow = (
    <PanelSectionRow>
      <Focusable
        role="button"
        aria-label="Back to settings"
        className="recompdeck-focus-ring"
        onClick={() => setSettingsSection(null)}
        onActivate={() => setSettingsSection(null)}
        style={{ ...inlineButtonStyle, marginTop: 0 }}
      >
        <FaChevronLeft size={9} aria-hidden="true" /> Settings
      </Focusable>
    </PanelSectionRow>
  );

  let settingsContent: ReactNode;
  if (settingsSection === null) {
    const rommSummary = signedIn
      ? `Connected${romm?.user ? ` as ${romm.user}` : ""}${
          romm?.server_version ? ` · RomM ${romm.server_version}` : ""
        }`
      : romm?.configured
        ? `Not connected · ${rommUrl}`
        : "Not connected";
    const recompSaveCount = snapshot?.recomp_saves?.length ?? 0;
    const savesSummary = `${
      settings.romm_saves_auto_download ? "Auto-download on" : "Auto-download off"
    } · ${shortcuts.length} shortcut${shortcuts.length === 1 ? "" : "s"} · ${recompSaveCount} recomp${
      recompSaveCount === 1 ? "" : "s"
    }`;
    const firmwareSummary =
      firmwareBiosDir || retrodeck?.bios_dir
        ? `BIOS folder: ${firmwareBiosDir || retrodeck?.bios_dir}`
        : "BIOS folder not configured";
    const retrodeckSummary = retrodeckReady
      ? `Ready · ${retrodeck?.system_count ?? 0} systems`
      : retrodeckInstalled
        ? "Optional · Installed · finish setup"
        : "Optional · Not installed";
    const launcherSummary = launcherReady
      ? `Ready · ${installed.length} installed recomp${installed.length === 1 ? "" : "s"}`
      : launcher?.installed
        ? "Installed · finish setup"
        : "Not installed";
    const notificationLabels = [
      settings.notify_updates !== false ? "Updates" : "",
      settings.notify_jobs !== false ? "Jobs" : "",
      settings.notify_save_errors !== false ? "Save errors" : "",
    ].filter(Boolean);
    const notificationsSummary = notificationLabels.length
      ? notificationLabels.join(" · ")
      : "Off";
    const advancedSummary = `Version ${snapshot?.version ?? ""} · ${
      launcher?.roms_count ?? 0
    } ROMs`;
    settingsContent = (
      <PanelSection title="Settings">
        <PanelSectionRow>
          <div style={muted}>
            Choose a section to view and change settings.
          </div>
        </PanelSectionRow>
        {settingsNavRow("connections", "RomM connection", rommSummary)}
        {settingsNavRow("saves", "Save Sync", savesSummary)}
        {settingsNavRow("firmware", "Firmware & BIOS", firmwareSummary)}
        {settingsNavRow("retrodeck", "RetroDECK", retrodeckSummary)}
        {settingsNavRow("launcher", "RecompLauncher", launcherSummary)}
        {settingsNavRow("notifications", "Notifications", notificationsSummary)}
        {settingsNavRow("advanced", "Advanced & library", advancedSummary)}
      </PanelSection>
    );
  } else if (settingsSection === "connections") {
    settingsContent = (
      <PanelSection title="RomM connection">
        {sectionBackRow}
        {romm?.error && (
          <PanelSectionRow>
            <div style={warningStyle}>{romm.error}</div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <Field
            label="Status"
            description={
              signedIn
                ? `Connected${romm?.user ? ` as ${romm.user}` : ""}${
                    romm?.server_version ? ` · RomM ${romm.server_version}` : ""
                  }${romm?.offline ? " · offline cache" : ""}`
                : romm?.configured
                  ? "Configured · not connected"
                  : "Not configured"
            }
            focusable={true}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <Field
            label="RomM URL"
            description={rommUrl || "Not set"}
            bottomSeparator="standard"
          >
            <DialogButton
              style={{ minWidth: "auto", width: "auto", whiteSpace: "nowrap" }}
              onClick={editRommUrl}
            >
              Edit
            </DialogButton>
          </Field>
        </PanelSectionRow>
        <PanelSectionRow>
          <Field
            label="RomM account"
            description={signedIn ? "Stored on this device" : "Not connected"}
          >
            <DialogButton
              style={{ minWidth: "auto", width: "auto", whiteSpace: "nowrap" }}
              disabled={!rommUrl || busy}
              onClick={openConnectModal}
            >
              {signedIn ? "Sign in again" : "Sign in"}
            </DialogButton>
          </Field>
        </PanelSectionRow>
        {signedIn && (
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy} onClick={requestRommSignOut}>
              Sign out of RomM
            </ButtonItem>
          </PanelSectionRow>
        )}
        {rommUrl.startsWith("https://") && (
          <PanelSectionRow>
            <ToggleField
              label="Allow insecure SSL"
              description="Skip certificate checks for self-signed HTTPS. Only use on a trusted network."
              checked={Boolean(settings.romm_allow_insecure_ssl)}
              onChange={(value) =>
                void withAction(async () => {
                  await saveSettings({ romm_allow_insecure_ssl: value });
                })
              }
            />
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <Field
            label="ROM download folder"
            description={
              settings.romm_download_dir
                ? `${settings.romm_download_dir} (override)`
                : `Automatic: ${romm?.download_dir ?? "~/ROMs"}/<system folder>`
            }
          >
            <DialogButton
              style={{ minWidth: "auto", width: "auto", whiteSpace: "nowrap" }}
              onClick={editDownloadDir}
            >
              Edit
            </DialogButton>
          </Field>
        </PanelSectionRow>
        {signedIn && (
          <PanelSectionRow>
            <div style={muted}>
              {romm?.platforms ?? 0} platform{(romm?.platforms ?? 0) === 1 ? "" : "s"} ·{" "}
              {romm?.roms ?? 0} ROM{(romm?.roms ?? 0) === 1 ? "" : "s"} · checked{" "}
              {timeText(romm?.last_refresh ?? null)}
            </div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy || !signedIn}
            onClick={() => void doRefresh(true)}
          >
            Sync RomM library
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    );
  } else if (settingsSection === "saves") {
    const recompSaves = snapshot?.recomp_saves ?? [];
    settingsContent = (
      <Focusable flow-children="down">
        <PanelSection title="Save Sync">
          {sectionBackRow}
          <PanelSectionRow>
            <ToggleField
              label="Download a RomM save when adding a RetroDECK shortcut"
              description="Only if no local save exists. Existing local saves are not overwritten."
              checked={Boolean(settings.romm_saves_auto_download)}
              onChange={(value) =>
                void withAction(async () => {
                  await saveSettings({ romm_saves_auto_download: value });
                })
              }
            />
          </PanelSectionRow>
          <PanelSectionRow>
            <div style={muted}>
              {signedIn
                ? "Choose a RetroDECK shortcut to manage its saves."
                : "Connect RomM to manage saves."}
            </div>
          </PanelSectionRow>
          {shortcuts.length === 0 ? (
            <PanelSectionRow>
              <div style={muted}>
                No RetroDECK shortcuts yet. Add one from the Install tab.
              </div>
            </PanelSectionRow>
          ) : (
            shortcuts.map((shortcut) => (
              <PanelSectionRow key={shortcut.id}>
                <Field
                  label={shortcut.name}
                  description={`${platformLabel(
                    shortcut.recomp_system || shortcut.system,
                  )} · ${shortcut.in_steam ? "In Steam" : "Not in Steam"}`}
                >
                  <DialogButton
                    style={{ minWidth: "auto", width: "auto", whiteSpace: "nowrap" }}
                    disabled={!signedIn}
                    onClick={() =>
                      showModal(
                        <SaveManagerModal
                          gameId={shortcut.id}
                          name={shortcut.name}
                          romPath={shortcut.rom_path}
                          rommId={null}
                        />,
                        undefined,
                        { bNeverPopOut: true },
                      )
                    }
                  >
                    Saves
                  </DialogButton>
                </Field>
              </PanelSectionRow>
            ))
          )}
        </PanelSection>
        <PanelSection title="Recomps">
          <PanelSectionRow>
            <ToggleField
              label="Automatically sync recomp saves with RomM"
              description="Download newer snapshots before play and upload saves after the game closes."
              checked={Boolean(settings.recomp_saves_auto_sync ?? true)}
              onChange={(value) =>
                void withAction(async () => {
                  await saveSettings({ recomp_saves_auto_sync: value });
                })
              }
            />
          </PanelSectionRow>
          {recompSaves.length === 0 ? (
            <PanelSectionRow>
              <div style={muted}>No installed recomps yet.</div>
            </PanelSectionRow>
          ) : (
            recompSaves.map((item) => {
              const location =
                item.save_status === "ready"
                  ? "Save location found"
                  : item.save_status === "unknown"
                    ? "Save location unknown"
                    : "Save location unsupported";
              const description = `${location} · ${
                item.romm_matched ? "RomM matched" : "No RomM match"
              } · ${recompSyncLabel(item.sync_status)}${item.running ? " · playing" : ""}`;
              return (
                <PanelSectionRow key={item.recomp_id}>
                  <Field label={item.name} description={description}>
                    <DialogButton
                      style={{ minWidth: "auto", width: "auto", whiteSpace: "nowrap" }}
                      onClick={() =>
                        showModal(
                          <RecompSaveManagerModal
                            recompId={item.recomp_id}
                            name={item.name}
                            onSnapshot={installSnapshot}
                          />,
                          undefined,
                          { bNeverPopOut: true },
                        )
                      }
                    >
                      Saves
                    </DialogButton>
                  </Field>
                </PanelSectionRow>
              );
            })
          )}
        </PanelSection>
      </Focusable>
    );
  } else if (settingsSection === "firmware") {
    settingsContent = (
      <Focusable flow-children="down">
        <PanelSection title="Firmware & BIOS">
          {sectionBackRow}
          <PanelSectionRow>
            <div style={muted}>
              {signedIn
                ? `Downloads go to RetroDECK's BIOS folder${
                    firmwareBiosDir || retrodeck?.bios_dir
                      ? `: ${firmwareBiosDir || retrodeck?.bios_dir}`
                      : " (not configured)"
                  }. Existing files are backed up first.`
                : "Connect RomM to list and download firmware or BIOS files."}
            </div>
          </PanelSectionRow>
          <PanelSectionRow>
            <TextField
              label="Search firmware"
              placeholder="File name or platform"
              value={firmwareQuery}
              onChange={(e) => setFirmwareQuery(e.currentTarget.value)}
            />
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy || firmwareLoading || !signedIn}
              onClick={() => void loadFirmwareList()}
            >
              {firmwareLoading ? "Loading..." : "Load firmware from RomM"}
            </ButtonItem>
          </PanelSectionRow>
          {firmwareError && (
            <PanelSectionRow>
              <div style={errorStyle}>{firmwareError}</div>
            </PanelSectionRow>
          )}
          {firmwareLoaded &&
            !firmwareError &&
            (firmwareItems.length === 0 ? (
              <PanelSectionRow>
                <div style={muted}>No firmware files found in RomM.</div>
              </PanelSectionRow>
            ) : (
              firmwareItems.map((item) => {
                const downloading = activeJobs.some(
                  (j) =>
                    j.target_id === `firmware:${item.id}` &&
                    (j.state === "queued" || j.state === "running"),
                );
                const disabled =
                  busy ||
                  activeJobs.length > 0 ||
                  !(firmwareBiosDir ?? retrodeck?.bios_dir);
                return (
                  <div key={item.id} style={cardStyle}>
                    <div>
                      <b>{item.file_name}</b>{" "}
                      <span style={pillStyle}>
                        {item.platform_name || item.platform_slug || "firmware"}
                      </span>
                    </div>
                    <div style={muted}>
                      {humanSize(item.file_size_bytes)}
                      {item.md5_hash ? ` · MD5 ${item.md5_hash.slice(0, 8)}` : ""}
                      {item.sha1_hash ? ` · SHA1 ${item.sha1_hash.slice(0, 8)}` : ""}
                    </div>
                    {downloading ? (
                      <span style={inSteamStyle}>Downloading...</span>
                    ) : (
                      <Focusable
                        role="button"
                        aria-label={`Download ${item.file_name} to RetroDECK BIOS`}
                        className="recompdeck-focus-ring"
                        onClick={() => {
                          if (!disabled) {
                            void withAction(() => startFirmwareDownload(item.id));
                          }
                        }}
                        onActivate={() => {
                          if (!disabled) {
                            void withAction(() => startFirmwareDownload(item.id));
                          }
                        }}
                        style={{ ...smallButtonStyle, opacity: disabled ? 0.45 : 1 }}
                      >
                        Download to BIOS
                      </Focusable>
                    )}
                  </div>
                );
              })
            ))}
          {firmwareLoaded && firmwareTotal > firmwareItems.length && (
            <PanelSectionRow>
              <div style={muted}>
                Showing {firmwareItems.length} of {firmwareTotal} · search to narrow.
              </div>
            </PanelSectionRow>
          )}
        </PanelSection>
      </Focusable>
    );
  } else if (settingsSection === "retrodeck") {
    settingsContent = (
      <Focusable flow-children="down">
        <PanelSection title="RetroDECK">
          {sectionBackRow}
          {retrodeck?.error && (
            <PanelSectionRow>
              <div style={warningStyle}>{retrodeck.error}</div>
            </PanelSectionRow>
          )}
          <PanelSectionRow>
            <Field
              label="Status"
              description={
                retrodeckReady
                  ? `Ready · ${retrodeck?.system_count ?? 0} systems`
                  : retrodeckInstalled
                    ? "Installed · first-run setup not finished"
                    : "Not installed"
              }
              focusable={true}
            />
          </PanelSectionRow>
          {retrodeckInstalled && (
            <PanelSectionRow>
              <div style={{ ...muted, overflowWrap: "anywhere" }}>
                <div>ROM folder: {retrodeck?.roms_dir || "not configured"}</div>
                <div>Saves folder: {retrodeck?.saves_dir || "not configured"}</div>
                <div>BIOS folder: {retrodeck?.bios_dir || "not configured"}</div>
              </div>
            </PanelSectionRow>
          )}
          {!retrodeckInstalled ? (
            <>
              <PanelSectionRow>
                <ButtonItem
                  layout="below"
                  disabled={
                    busy || activeJobs.length > 0 || !retrodeck?.flatpak_available
                  }
                  onClick={() => void requestInstallRetrodeck()}
                >
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <FaDownload size={12} aria-hidden="true" />
                    {installingRetrodeck
                      ? "Installing RetroDECK..."
                      : "Install RetroDECK from Flathub"}
                  </span>
                </ButtonItem>
              </PanelSectionRow>
              {!retrodeck?.flatpak_available && (
                <PanelSectionRow>
                  <div style={warningStyle}>
                    Flatpak was not found. On Bazzite you can install RetroDECK from Discover
                    or Bazaar, then check again.
                  </div>
                </PanelSectionRow>
              )}
            </>
          ) : (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy || activeJobs.length > 0}
                onClick={() => void withAction(() => openRetrodeck())}
              >
                {retrodeckReady ? "Open RetroDECK" : "Open RetroDECK to finish setup"}
              </ButtonItem>
            </PanelSectionRow>
          )}
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy} onClick={() => void doRefresh(false)}>
              Check again
            </ButtonItem>
          </PanelSectionRow>
          {(retrodeck?.warnings ?? []).slice(0, 3).map((warning) => (
            <PanelSectionRow key={warning}>
              <div style={muted}>{warning}</div>
            </PanelSectionRow>
          ))}
        </PanelSection>
        <PanelSection title="Emulated games">
          {renderEmulationShortcuts("No emulated games yet. Add one from the Install tab.")}
        </PanelSection>
      </Focusable>
    );
  } else if (settingsSection === "launcher") {
    settingsContent = (
      <Focusable flow-children="down">
        <PanelSection title="RecompLauncher">
          {sectionBackRow}
          {launcher?.error && (
            <PanelSectionRow>
              <div style={warningStyle}>{launcher.error}</div>
            </PanelSectionRow>
          )}
          <PanelSectionRow>
            <Field
              label="Status"
              description={
                launcherReady
                  ? "Ready"
                  : launcher?.installed
                    ? "Installed · setup unfinished"
                    : "Not installed"
              }
              focusable={true}
            />
          </PanelSectionRow>
          {launcher?.installed && launcher.launcher_path && (
            <PanelSectionRow>
              <Field
                label="Application"
                description={baseName(launcher.launcher_path)}
                focusable={true}
              />
            </PanelSectionRow>
          )}
          {launcher?.installed && !launcherReady && (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy || activeJobs.length > 0}
                onClick={() => void withAction(() => setupRecompLauncher())}
              >
                {launcher.gaming_mode
                  ? "Finish setup in Game Mode"
                  : "Finish setup with defaults"}
              </ButtonItem>
            </PanelSectionRow>
          )}
          {!launcher?.installed ? (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy || activeJobs.length > 0}
                onClick={() => void withAction(() => installRecompLauncher())}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <FaDownload size={12} aria-hidden="true" />
                  {activeJobs.some((j) => j.kind === "launcher")
                    ? "Downloading RecompLauncher..."
                    : "Install RecompLauncher"}
                </span>
              </ButtonItem>
            </PanelSectionRow>
          ) : (
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy || activeJobs.length > 0}
                onClick={() => void withAction(() => openRecompLauncher())}
              >
                {launcherReady ? "Open RecompLauncher" : "Open RecompLauncher setup window"}
              </ButtonItem>
            </PanelSectionRow>
          )}
          <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy} onClick={() => void doRefresh(false)}>
              Check again
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <Field
              label="Data folder"
              description={
                launcher?.data_dir
                  ? `${launcher.data_dir}${launcher.source ? ` (${launcher.source})` : ""}`
                  : "Automatic"
              }
            >
              <DialogButton style={{ minWidth: "auto", width: "auto", whiteSpace: "nowrap" }} onClick={editDataDir}>
                Edit
              </DialogButton>
            </Field>
          </PanelSectionRow>
          {!launcherReady && (
            <PanelSectionRow>
              <div style={muted}>
                {!launcher?.installed
                  ? "Installs to ~/Applications. After installing, finish setup here or open RecompLauncher's setup window."
                  : launcher.gaming_mode
                    ? "Finish setup here with RecompLauncher's default library folder, or open its welcome setup window through a RecompLauncher shortcut in Steam. You can change folders and settings later in RecompLauncher."
                    : "Finish setup here with RecompLauncher's default library folder, or open its welcome setup window. You can change folders and settings later in RecompLauncher."}
              </div>
            </PanelSectionRow>
          )}
        </PanelSection>
      </Focusable>
    );
  } else if (settingsSection === "notifications") {
    settingsContent = (
      <PanelSection title="Notifications">
        {sectionBackRow}
        <PanelSectionRow>
          <div style={muted}>
            Steam notifications for background changes and finished jobs.
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Recomp updates"
            description="Notify once when installed recomps have a new release."
            checked={settings.notify_updates !== false}
            onChange={(value) =>
              void withAction(async () => {
                await saveSettings({ notify_updates: value });
              })
            }
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Finished jobs"
            description="Notify when an install, update, rebuild or download finishes or fails while the menu is closed."
            checked={settings.notify_jobs !== false}
            onChange={(value) =>
              void withAction(async () => {
                await saveSettings({ notify_jobs: value });
              })
            }
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Save Sync problems"
            description="Notify when automatic save upload or download fails."
            checked={settings.notify_save_errors !== false}
            onChange={(value) =>
              void withAction(async () => {
                await saveSettings({ notify_save_errors: value });
              })
            }
          />
        </PanelSectionRow>
      </PanelSection>
    );
  } else {
    const localInfo = snapshot?.local_roms;
    const dirs = localInfo?.dirs ?? snapshot?.settings.local_rom_dirs ?? [];
    const cleanupWhitelist = snapshot?.settings.cleanup_whitelist ?? [];
    const cleanupItems = cleanupScan?.items ?? [];
    const removableCleanup = cleanupItems.filter((item) => !item.whitelisted);
    const removableCleanupSize = removableCleanup.reduce(
      (sum, item) => sum + Number(item.size || 0),
      0,
    );
    const runCleanup = async () => {
      if (!cleanupScan || busy || activeJobs.length > 0) return;
      const ok = await confirmCleanup(cleanupScan);
      if (!ok) return;
      setCleanupNotice(null);
      setCleanupError(null);
      const job = await withAction(() => startCleanup());
      if (!job || !job.id) return;
      const done = await waitForJobDone(job.id);
      if (done && done.state === "done") {
        const result = done.result as unknown as CleanupResult;
        const freed = Number(result?.freed_bytes ?? 0);
        const removed = Number(result?.removed ?? 0);
        const errors = Array.isArray(result?.errors) ? result.errors.length : 0;
        setCleanupNotice(
          `Removed ${removed} leftover item(s), freed ${humanSize(freed)}.${
            errors ? ` ${errors} error(s).` : ""
          }`,
        );
      } else if (done && done.state === "error") {
        setCleanupError(done.error || "Cleanup failed.");
      }
      await loadCleanupScan();
    };
    const scans = localInfo?.scan ?? [];
    const localRoot =
      dirs[0] ??
      snapshot?.launcher?.rom_dirs?.[0] ??
      localInfo?.suggested_dir ??
      "~/ROMs";
    settingsContent = (
      <>
      <PanelSection title="Advanced & library">
        {sectionBackRow}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy || (!launcher?.found && !retrodeckReady)}
            onClick={() => void doRefresh(true)}
          >
            {busy ? "Working..." : "Refresh everything"}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy || (!launcher?.found && !retrodeckReady)}
            onClick={() => void withAction(rescanRoms)}
          >
            Rescan ROM folders
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <div style={{ ...muted, marginTop: 8, marginBottom: 2, overflowWrap: "anywhere", lineHeight: 1.5 }}>
            Local ROMs: {localRoot}
          </div>
        </PanelSectionRow>
        {(localInfo?.warnings ?? []).map((warning) => (
          <PanelSectionRow key={warning}>
            <div style={warningStyle}>{warning}</div>
          </PanelSectionRow>
        ))}
        <PanelSectionRow>
          <Focusable
            flow-children="right"
            style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4, marginBottom: 4 }}
          >
            <Focusable
              role="button"
              className="recompdeck-focus-ring"
              onClick={openAddRomFolder}
              onActivate={openAddRomFolder}
              style={{ ...smallButtonStyle, marginTop: 0 }}
            >
              Add ROM folder
            </Focusable>
            <Focusable
              role="button"
              className="recompdeck-focus-ring"
              onClick={() => void withAction(() => openLocalRomFolder())}
              onActivate={() => void withAction(() => openLocalRomFolder())}
              style={{ ...smallButtonStyle, marginTop: 0, opacity: busy ? 0.45 : 1 }}
            >
              Open local ROMs folder
            </Focusable>
          </Focusable>
        </PanelSectionRow>
        {dirs.map((dir, index) => {
          const info = scans.find((item) => item.path === dir);
          const systems = info?.systems ? Object.keys(info.systems) : [];
          return (
            <div key={dir} style={{ ...cardStyle, marginTop: 8 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <b style={{ overflowWrap: "anywhere" }}>{dir}</b>
                {index === 0 && <span style={pillStyle}>Primary</span>}
              </div>
              <div style={muted}>
                {info
                  ? `${info.games} game${info.games === 1 ? "" : "s"} · ${systems.length} system${systems.length === 1 ? "" : "s"}${systems.length ? ` (${systems.slice(0, 4).join(", ")}${systems.length > 4 ? "…" : ""})` : ""}`
                  : "Scan details unavailable."}
              </div>
              {info?.warnings?.map((warning) => (
                <div key={warning} style={warningStyle}>{warning}</div>
              ))}
              <Focusable flow-children="right" style={actionRowStyle}>
                {index > 0 && (
                  <Focusable
                    role="button"
                    aria-label={`Make ${dir} primary ROM folder`}
                    className="recompdeck-focus-ring"
                    onClick={() =>
                      void withAction(async () => {
                        const next = [dir, ...dirs.filter((item) => item !== dir)];
                        await saveSettings({ local_rom_dirs: next });
                      })
                    }
                    onActivate={() =>
                      void withAction(async () => {
                        const next = [dir, ...dirs.filter((item) => item !== dir)];
                        await saveSettings({ local_rom_dirs: next });
                      })
                    }
                    style={{ ...inlineButtonStyle, opacity: busy ? 0.45 : 1 }}
                  >
                    Make primary
                  </Focusable>
                )}
                <Focusable
                  role="button"
                  aria-label={`Remove ${dir}`}
                  className="recompdeck-focus-ring recompdeck-danger-focus"
                  onClick={() =>
                    void withAction(async () => {
                      await saveSettings({ local_rom_dirs: dirs.filter((item) => item !== dir) });
                    })
                  }
                  onActivate={() =>
                    void withAction(async () => {
                      await saveSettings({ local_rom_dirs: dirs.filter((item) => item !== dir) });
                    })
                  }
                  style={{ ...destructiveButtonStyle, marginTop: 0, opacity: busy ? 0.45 : 1 }}
                >
                  <FaTrashAlt size={10} aria-hidden="true" /> Remove
                </Focusable>
              </Focusable>
            </div>
          );
        })}
        {launcher?.found && launcher.library_dir && (
          <PanelSectionRow>
            <div style={{ ...muted, marginTop: 8, marginBottom: 2, overflowWrap: "anywhere", lineHeight: 1.5 }}>
              Library: {launcher.library_dir}
            </div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy}
            onClick={() =>
              void withAction(async () => {
                try {
                  window.sessionStorage.removeItem("recompdeck.wizardStep");
                } catch {
                  /* session storage is optional */
                }
                await saveSettings({ setup_wizard_completed: false });
              })
            }
          >
            Restart setup wizard
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>
      <PanelSection title="Cleanup leftovers">
        <PanelSectionRow>
          <div style={muted}>
            Remove uninstall backups and downloaded RomM ROMs that no installed recomp or
            emulated game uses anymore. Whitelisted files and folders are never deleted.
          </div>
        </PanelSectionRow>
        <PanelSectionRow>
          <div style={{ ...muted, marginTop: 4, marginBottom: 2 }}>
            Whitelist ({cleanupWhitelist.length})
          </div>
          {cleanupWhitelist.length === 0 && (
            <div style={muted}>No whitelisted paths yet.</div>
          )}
        </PanelSectionRow>
        {cleanupWhitelist.map((entry) => (
          <div key={entry} style={{ ...cardStyle, marginTop: 6 }}>
            <div style={{ ...muted, overflowWrap: "anywhere", color: "#dce6ef" }}>{entry}</div>
            <Focusable
              role="button"
              aria-label={`Remove whitelist path ${entry}`}
              className="recompdeck-focus-ring recompdeck-danger-focus"
              onClick={() =>
                void withAction(() =>
                  applySettings({
                    cleanup_whitelist: cleanupWhitelist.filter((item) => item !== entry),
                  }),
                )
              }
              onActivate={() =>
                void withAction(() =>
                  applySettings({
                    cleanup_whitelist: cleanupWhitelist.filter((item) => item !== entry),
                  }),
                )
              }
              style={{ ...destructiveButtonStyle, marginTop: 6 }}
            >
              <FaTrashAlt size={10} aria-hidden="true" /> Remove
            </Focusable>
          </div>
        ))}
        <PanelSectionRow>
          <Focusable
            flow-children="right"
            style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4, marginBottom: 4 }}
          >
            <Focusable
              role="button"
              className="recompdeck-focus-ring"
              onClick={openCleanupWhitelistModal}
              onActivate={openCleanupWhitelistModal}
              style={{ ...smallButtonStyle, marginTop: 0 }}
            >
              Add whitelist path
            </Focusable>
            <Focusable
              role="button"
              className="recompdeck-focus-ring"
              onClick={() => void loadCleanupScan()}
              onActivate={() => void loadCleanupScan()}
              style={{ ...smallButtonStyle, marginTop: 0, opacity: cleanupLoading ? 0.45 : 1 }}
            >
              {cleanupLoading ? "Scanning..." : "Scan leftovers"}
            </Focusable>
          </Focusable>
        </PanelSectionRow>
        {cleanupError && (
          <PanelSectionRow>
            <div style={errorStyle}>{cleanupError}</div>
          </PanelSectionRow>
        )}
        {cleanupNotice && (
          <PanelSectionRow>
            <div role="status" style={muted}>{cleanupNotice}</div>
          </PanelSectionRow>
        )}
        {cleanupScan && (
          <PanelSectionRow>
            <div style={muted}>
              {cleanupScan.total_count === 0
                ? "No leftovers found."
                : `${cleanupScan.total_count} leftover item(s) · ${humanSize(cleanupScan.total_size)}${
                    cleanupScan.whitelisted_count
                      ? ` · ${cleanupScan.whitelisted_count} protected`
                      : ""
                  }`}
            </div>
          </PanelSectionRow>
        )}
        {cleanupItems.slice(0, 8).map((item) => (
          <div key={item.path} style={{ ...cardStyle, marginTop: 6 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <b>{item.label}</b>
              {item.whitelisted && <span style={pillStyle}>Whitelisted</span>}
            </div>
            <div style={muted}>
              {humanSize(item.size)}
              {item.files > 1 ? ` · ${item.files} files` : ""}
            </div>
            <div style={{ ...muted, overflowWrap: "anywhere" }}>{item.path}</div>
          </div>
        ))}
        {cleanupItems.length > 8 && (
          <PanelSectionRow>
            <div style={muted}>+ {cleanupItems.length - 8} more item(s)</div>
          </PanelSectionRow>
        )}
        {cleanupScan && removableCleanup.length > 0 && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy || activeJobs.length > 0 || cleanupLoading}
              onClick={() => void runCleanup()}
            >
              {`Clean leftovers (${removableCleanup.length} · ${humanSize(removableCleanupSize)})`}
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
      </>
    );
  }

  const settingsTab = <Focusable flow-children="down">{settingsContent}</Focusable>;
  if (!snapshot) {
    return (
      <PanelSection title="RecompDeck">
        <PanelSectionRow>
          <div role="alert" style={errorStyle}>
            {actionError || "RecompDeck could not load its status. Try again."}
          </div>
        </PanelSectionRow>
      </PanelSection>
    );
  }
  const wizardActive = !launcherReady || !Boolean(snapshot.settings.setup_wizard_completed);

  return (
    <Focusable flow-children="down" onButtonDown={onGamepadButtonDown}>
      <style>{keyboardFocusCss}</style>
      {wizardActive ? (
        <>
          {actionError && (
            <PanelSection title="RecompDeck">
              <PanelSectionRow>
                <div role="alert" style={errorStyle}>{actionError}</div>
              </PanelSectionRow>
            </PanelSection>
          )}
          <SetupWizard
            snapshot={snapshot}
            onSnapshot={installSnapshot}
            onCancelJob={(id) => void withAction(() => cancelJob(id))}
            onOpenRommUrl={editRommUrl}
            onOpenRommSignIn={openConnectModal}
          />
        </>
      ) : (
        <>
          {statusBanner}
          {activeJobsPanel}
          {tab === "updates" && updatesTab}
          {tab === "install" && installTab}
          {tab === "settings" && settingsTab}
          {jobsPanel}
        </>
      )}
    </Focusable>
  );
}

let qamVisible = false;

function QuickAccessVisibility() {
  const visible = useQuickAccessVisible();
  useEffect(() => {
    qamVisible = Boolean(visible);
    return () => {
      qamVisible = false;
    };
  }, [visible]);
  return null;
}

function AppContent() {
  return (
    <>
      <QuickAccessVisibility />
      <Content />
    </>
  );
}

export default definePlugin(() => {
  let stopped = false;
  let polling = false;
  const showNotifications = async () => {
    if (stopped || polling) return;
    polling = true;
    try {
      const items = await pollNotifications();
      if (!stopped && Array.isArray(items) && toaster && typeof toaster.toast === "function") {
        for (const item of items) {
          if (!item || !item.title) continue;
          if (item.category === "job" && qamVisible) continue;
          try {
            toaster.toast({
              title: item.title,
              body: item.body || "",
              critical: Boolean(item.critical),
              duration: item.critical ? 10000 : 6000,
            });
          } catch {
            /* ignore toast failures */
          }
        }
      }
    } catch {
      /* next poll retries */
    } finally {
      polling = false;
    }
  };
  const initialTimer = window.setTimeout(() => void showNotifications(), 2500);
  const interval = window.setInterval(() => void showNotifications(), 10000);
  return {
    name: "RecompDeck",
    titleView: <>RecompDeck</>,
    content: <AppContent />,
    icon: <FaSyncAlt />,
    onDismount() {
      stopped = true;
      window.clearTimeout(initialTimer);
      window.clearInterval(interval);
    },
  };
});
