import { callable, definePlugin } from "@decky/api";
import {
  ButtonItem,
  ConfirmModal,
  Focusable,
  GamepadButton,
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
  type RefObject,
} from "react";
import { FaCheck, FaChevronDown, FaChevronUp, FaDownload, FaSyncAlt, FaTrashAlt } from "react-icons/fa";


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
};

type Installed = {
  id: string;
  name: string;
  game: string;
  version: string;
  tag: string;
  path: string;
  pinned: boolean;
  local: boolean;
  proton: boolean;
  set_up: string;
  build_cut: boolean;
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
  name: string;
  game: string;
  origin: string;
  repo: string;
  author: string;
  tag: string;
  version: string;
  blurb: string;
  supported: boolean;
  unsupported_reason: string | null;
  manifest_known: boolean;
  easy_install: boolean;
  input_id: string;
  input_label: string;
  input_hint: string;
  selected_path: string;
  matches: RomMatch[];
  inputs?: CandidateInput[];
  prepare_options?: PrepareOption[];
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
};

type RommInfo = {
  configured: boolean;
  signed_in: boolean;
  url: string;
  allow_insecure_ssl: boolean;
  download_dir: string;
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
};

type RetroDeckInfo = {
  found: boolean;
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

type EmulationGame = {
  id: string;
  name: string;
  system: string;
  retrodeck_system: string;
  selected_path: string;
  matches: RomMatch[];
  has_recomp: boolean;
  recomp_candidates: { id: string; name: string; supported?: boolean }[];
  installed_recomps: { id: string; name: string; installed?: boolean }[];
  romm_id?: number | null;
  romm_ids?: number[];
  in_steam: boolean;
  in_steam_via: "recompdeck" | "tender" | null;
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

type EmulationList = {
  items: EmulationGame[];
  total: number;
  offset: number;
  limit: number;
  available: boolean;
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
  };
  romm?: RommInfo;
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
  ],
  Job
>("start_install");
const cancelJob = callable<[string], Job | null>("cancel_job");
const addInstalledToSteam = callable<[string], Job>("add_installed_to_steam");
const deleteInstalled = callable<[string], Job>("delete_installed");
const installRecompLauncher = callable<[], Job>("install_recomp_launcher");
const openRecompLauncher = callable<[], { launched: boolean; path: string; kind: string }>(
  "open_recomp_launcher",
);
const saveSettings = callable<
  [
    {
      data_dir?: string;
      romm_url?: string;
      romm_allow_insecure_ssl?: boolean;
      romm_download_dir?: string;
      romm_saves_auto_download?: boolean;
    },
  ],
  Snapshot
>("save_settings");
const rommSignInPassword = callable<
  [string, string, string, boolean],
  Snapshot
>("romm_sign_in_password");
const rommSignInToken = callable<[string, string, boolean], Snapshot>("romm_sign_in_token");
const rommSignInPairing = callable<[string, string, boolean], Snapshot>("romm_sign_in_pairing");
const rommSignOut = callable<[], Snapshot>("romm_sign_out");
const listEmulation = callable<[string, number, number], EmulationList>("list_emulation");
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

type Tab = "updates" | "install" | "emulation" | "settings";
const TAB_ORDER: Tab[] = ["updates", "install", "emulation", "settings"];
const INSTALL_PAGE_SIZE = 8;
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

function candidateHaystack(candidate: Candidate): string {
  const parts = [candidate.name, candidate.game, candidate.author, candidate.origin, candidate.blurb || ""];
  for (const input of candidate.inputs ?? []) {
    parts.push(input.label, input.id, baseName(input.selected_path || ""));
    for (const match of input.matches ?? []) {
      parts.push(match.name, match.title, baseName(match.path || ""));
    }
  }
  parts.push(candidate.input_label || "", baseName(candidate.selected_path || ""));
  return parts.join(" ").toLowerCase();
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


function romSourceText(source: string | undefined): string {
  if (!source || source === "none") return "none";
  const names: Record<string, string> = {
    "recomp-launcher": "RecompLauncher scan",
    "plugin-scan": "plugin scan",
    retrodeck: "RetroDECK scan",
    romm: "RomM",
  };
  return source
    .split("+")
    .map((part) => names[part] || part)
    .join(" + ");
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
const inSteamStyle = {
  ...inlineButtonStyle,
  cursor: "default",
  border: "1px solid rgba(72,199,116,0.32)",
  background: "rgba(40,120,76,0.22)",
  color: "#9be6bb",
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
              RecompDeck will download, verify and install <b>{name}</b>.
            </p>
            {needsDownload && (
              <p>The needed ROM files will be downloaded from RomM first.</p>
            )}
            <p style={{ marginBottom: 0 }}>
              It will then be added to Steam&apos;s <b>Non-Steam Games</b> tab.{" "}
              <b>Steam will restart</b> to load the new shortcut.
            </p>
          </div>
        }
        strOKButtonText="Install & restart Steam"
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
              RecompDeck will add a Steam shortcut that starts <b>{name}</b> through
              RetroDECK ({systemLabel}).
            </p>
            {needsDownload && (
              <p>The needed ROM file will be downloaded from RomM into RetroDECK&apos;s ROM folder first.</p>
            )}
            <p style={{ marginBottom: 0 }}>
              It will appear in Steam&apos;s <b>Non-Steam Games</b> tab.{" "}
              <b>Steam will restart</b> to load the new shortcut.
            </p>
          </div>
        }
        strOKButtonText="Add & restart Steam"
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

function confirmRemoveEmulation(name: string): Promise<boolean> {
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
        strTitle={`Remove ${name} from Steam?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0, marginBottom: 0 }}>
              This removes RecompDeck&apos;s RetroDECK Steam shortcut and launcher script.
              Your ROM, saves and RetroDECK are not changed. Steam restarts if it is running.
            </p>
          </div>
        }
        strOKButtonText="Remove shortcut"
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

function confirmDownloadSave(
  serverName: string,
  localName: string,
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
        strTitle={`Download ${serverName}?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0 }}>
              RecompDeck will download this RomM save into RetroDECK&apos;s save folder as{" "}
              <b>{localName || serverName}</b>.
            </p>
            <p style={{ marginBottom: 0 }}>
              If a different local save with that name exists, it is backed up first. A local
              save that matches the download is left unchanged.
            </p>
          </div>
        }
        strOKButtonText="Download save"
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

function confirmAddToSteam(name: string): Promise<boolean> {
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
        strTitle={`Add ${name} to Steam?`}
        strDescription={
          <div style={{ textAlign: "left" }}>
            <p style={{ marginTop: 0, marginBottom: 0 }}>
              RecompDeck will add <b>{name}</b> to Steam&apos;s <b>Non-Steam Games</b> tab.{" "}
              <b>Steam will restart</b> to load the new shortcut.
            </p>
          </div>
        }
        strOKButtonText="Add & restart Steam"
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
                ? "This removes the local build from RecompLauncher's library. Its folder is kept."
                : "This removes the recomp from RecompLauncher's library and deletes its installed files."}{" "}
              Your ROMs and other games are not touched.
            </p>
            {inSteam && (
              <p>
                Its Steam shortcut will also be removed; Steam restarts if it is running.
              </p>
            )}
            <p style={{ marginBottom: 0 }}>
              <b>Are you sure?</b> This cannot be undone.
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
  emulationCount,
  tabNavRefs,
}: {
  active: Tab;
  onChange: (tab: Tab) => void;
  updateCount: number;
  installCount: number;
  emulationCount: number;
  tabNavRefs: Record<Tab, RefObject<SteamFocusableHandle | null>>;
}) {
  const controllerPrompt = useControllerPrompt();
  const items: { id: Tab; label: string; badge?: number }[] = [
    { id: "updates", label: "Updates", badge: updateCount },
    { id: "install", label: "Install", badge: installCount },
    { id: "emulation", label: "Emulation", badge: emulationCount },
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
            ? "18px repeat(4, minmax(0, 1fr)) 18px"
            : "repeat(4, minmax(0, 1fr))",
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
                    ? "RetroDECK shortcut"
                    : job.kind === "emulation-remove"
                      ? "Remove RetroDECK shortcut"
                      : "Install"}
          : {job.name}
        </b>
      </div>
      <div style={muted}>
        {job.state === "queued"
          ? "Queued"
          : job.state === "running"
            ? `${job.phase || "running"} · ${Math.round(job.progress * 100)}%`
            : job.state === "done"
              ? "Done"
              : job.state === "cancelled"
                ? "Cancelled"
                : "Error"}
        {job.message ? ` — ${job.message}` : ""}
      </div>
      {active && (
        <div style={{ margin: "6px 0" }}>
          <ProgressBar nProgress={job.progress} focusable={false} />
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

function Content() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [tab, setTab] = useState<Tab>("updates");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [settingsText, setSettingsText] = useState("");
  const [settingsTouched, setSettingsTouched] = useState(false);
  const [rommUrlText, setRommUrlText] = useState("");
  const [rommDownloadText, setRommDownloadText] = useState("");
  const [rommSsl, setRommSsl] = useState(false);
  const [rommTouched, setRommTouched] = useState(false);
  const [rommUsername, setRommUsername] = useState("");
  const [rommPassword, setRommPassword] = useState("");
  const [rommToken, setRommToken] = useState("");
  const [rommPairing, setRommPairing] = useState("");
  const [rommAutoSaves, setRommAutoSaves] = useState(false);
  const [savesFor, setSavesFor] = useState<string | null>(null);
  const [savesInfo, setSavesInfo] = useState<SavesInfo | null>(null);
  const [savesLoading, setSavesLoading] = useState(false);
  const [savesError, setSavesError] = useState<string | null>(null);
  const [firmwareQuery, setFirmwareQuery] = useState("");
  const [firmwareItems, setFirmwareItems] = useState<FirmwareItem[]>([]);
  const [firmwareTotal, setFirmwareTotal] = useState(0);
  const [firmwareBiosDir, setFirmwareBiosDir] = useState<string | null>(null);
  const [firmwareLoading, setFirmwareLoading] = useState(false);
  const [firmwareError, setFirmwareError] = useState<string | null>(null);
  const [firmwareLoaded, setFirmwareLoaded] = useState(false);
  const [emulationQuery, setEmulationQuery] = useState("");
  const [emulationLimit, setEmulationLimit] = useState(INSTALL_PAGE_SIZE);
  const [emulationGames, setEmulationGames] = useState<EmulationGame[]>([]);
  const [emulationTotal, setEmulationTotal] = useState(0);
  const [emulationLoading, setEmulationLoading] = useState(false);
  const [emulationError, setEmulationError] = useState<string | null>(null);
  const [expandedEmulationId, setExpandedEmulationId] = useState<string | null>(null);
  const [emulationSelected, setEmulationSelected] = useState<Record<string, string>>({});
  const [showAllRecomps, setShowAllRecomps] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [installLimit, setInstallLimit] = useState(INSTALL_PAGE_SIZE);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [expandedNotesId, setExpandedNotesId] = useState<string | null>(null);
  const [selectedMatches, setSelectedMatches] = useState<Record<string, string>>({});
  const [prepareChoices, setPrepareChoices] = useState<Record<string, boolean>>({});
  const activeRef = useRef(0);
  const pollingRef = useRef(false);
  const initialTabChosen = useRef(false);
  const tabNavRefs = useRef<Record<Tab, RefObject<SteamFocusableHandle | null>>>({
    updates: createRef<SteamFocusableHandle>(),
    install: createRef<SteamFocusableHandle>(),
    emulation: createRef<SteamFocusableHandle>(),
    settings: createRef<SteamFocusableHandle>(),
  });
  const pendingTabFocus = useRef<GamepadButton | null>(null);
  const launcherReady = Boolean(snapshot?.launcher?.installed && snapshot?.launcher?.onboarded);
  const retrodeckReady = Boolean(snapshot?.retrodeck?.ready);
  const hasAnyMode = launcherReady || retrodeckReady;
  const emulationJobsKey = (snapshot?.jobs ?? [])
    .map((job) => `${job.id}:${job.state}`)
    .join("|");

  const installSnapshot = (next: Snapshot) => {
    setSnapshot(next);
    if (!settingsTouched) {
      setSettingsText(next.settings.data_dir ?? "");
    }
    if (!rommTouched) {
      setRommUrlText(next.settings.romm_url ?? "");
      setRommDownloadText(next.settings.romm_download_dir ?? "");
      setRommSsl(Boolean(next.settings.romm_allow_insecure_ssl));
      setRommAutoSaves(Boolean(next.settings.romm_saves_auto_download));
    }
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

  const loadEmulationSaves = async (
    gameId: string,
    path: string,
    rommId: number | null,
  ) => {
    setSavesLoading(true);
    setSavesError(null);
    try {
      const info = await getEmulationSaves(gameId, path, rommId);
      setSavesInfo(info);
    } catch (err) {
      setSavesError(errorText(err));
      setSavesInfo(null);
    } finally {
      setSavesLoading(false);
    }
  };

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

  useEffect(() => {
    if (!snapshot || initialTabChosen.current) return;
    if (launcherReady) {
      initialTabChosen.current = true;
      return;
    }
    if (retrodeckReady) {
      initialTabChosen.current = true;
      setTab("emulation");
    }
  }, [snapshot, launcherReady, retrodeckReady]);

  useEffect(() => {
    if (tab !== "emulation" || !retrodeckReady) return;
    let cancelled = false;
    setEmulationLoading(true);
    setEmulationError(null);
    listEmulation(emulationQuery.trim(), 0, emulationLimit)
      .then((result) => {
        if (cancelled) return;
        setEmulationGames(result.items);
        setEmulationTotal(result.total);
      })
      .catch((err) => {
        if (cancelled) return;
        setEmulationError(errorText(err));
      })
      .finally(() => {
        if (!cancelled) setEmulationLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [
    tab,
    emulationQuery,
    emulationLimit,
    retrodeckReady,
    snapshot?.launcher?.last_refresh,
    snapshot?.romm?.last_refresh,
    emulationJobsKey,
  ]);

  useEffect(() => {
    if (!savesFor) return;
    const active = (snapshot?.jobs ?? []).some(
      (job) =>
        job.target_id === savesFor &&
        (job.kind === "save-upload" || job.kind === "save-download") &&
        (job.state === "queued" || job.state === "running"),
    );
    if (active) return;
    const game = emulationGames.find((item) => item.id === savesFor);
    if (!game) return;
    const chosenPath = emulationSelected[game.id] ?? game.selected_path;
    const match = game.matches.find((item) => item.path === chosenPath) ?? game.matches[0];
    const rommId = match?.romm_id ?? game.romm_id ?? null;
    if (!rommId) return;
    void loadEmulationSaves(savesFor, chosenPath, rommId);
    // Intentionally tied to save job state changes; the button handlers also
    // reload when the selected ROM changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [emulationJobsKey]);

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

  const launcher = snapshot?.launcher;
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
  const candidates = snapshot?.candidates ?? [];
  const supportedCandidates = candidates.filter((c) => c.supported);
  const easyCandidates = candidates.filter((c) => c.supported && c.easy_install);
  const otherCandidates = candidates.filter((c) => !(c.supported && c.easy_install));
  const visibleCandidates = showAllRecomps ? candidates : easyCandidates;
  const installCount = showAllRecomps ? supportedCandidates.length : easyCandidates.length;
  const normalizedQuery = searchQuery.trim().toLowerCase();
  const queryTokens = normalizedQuery ? normalizedQuery.split(/\s+/).filter(Boolean) : [];
  const filteredCandidates = queryTokens.length
    ? visibleCandidates.filter((candidate) => {
        const haystack = candidateHaystack(candidate);
        return queryTokens.every((token) => haystack.includes(token));
      })
    : visibleCandidates;
  const limitedCandidates = filteredCandidates.slice(0, installLimit);

  if (loading && !snapshot) {
    return (
      <PanelSection title="RecompDeck">
        <PanelSectionRow>
          <div style={muted}>Loading RecompLauncher data...</div>
        </PanelSectionRow>
      </PanelSection>
    );
  }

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
          <div style={warningStyle}>Offline: using the last cached catalog and release information.</div>
        </PanelSectionRow>
      )}
      {launcher?.refresh_error && (
        <PanelSectionRow>
          <div style={errorStyle}>Refresh failed: {launcher.refresh_error}</div>
        </PanelSectionRow>
      )}
      {actionError && (
        <PanelSectionRow>
          <div role="alert" style={errorStyle}>{actionError}</div>
        </PanelSectionRow>
      )}
      {hasAnyMode && (
        <PluginTabs
          active={tab}
          onChange={setTab}
          updateCount={updates.length}
          installCount={installCount}
          emulationCount={snapshot?.emulation?.shortcuts?.filter((item) => item.in_steam).length ?? 0}
          tabNavRefs={tabNavRefs.current}
        />
      )}
      {launcherReady && launcher?.found && (
        <PanelSectionRow>
          <div style={muted}>
            {launcher.format !== null ? `library.json format ${launcher.format} · ` : ""}
            {launcher.roms_count} ROM{launcher.roms_count === 1 ? "" : "s"} found · last checked:{" "}
            {timeText(launcher.last_refresh)}
          </div>
        </PanelSectionRow>
      )}
      {!launcherReady && retrodeckReady && (
        <PanelSectionRow>
          <div style={muted}>
            RetroDECK ready · {snapshot?.retrodeck?.system_count ?? 0} systems ·{" "}
            {snapshot?.emulation?.total ?? 0} game{(snapshot?.emulation?.total ?? 0) === 1 ? "" : "s"} · last checked:{" "}
            {timeText(launcher?.last_refresh ?? null)}
          </div>
        </PanelSectionRow>
      )}
    </PanelSection>
  );

  const launcherSetupPanel = (
    <Focusable flow-children="down">
      <PanelSection title="RecompLauncher setup">
        <PanelSectionRow>
          <div style={{ fontSize: 13, color: "#f0f6fa", fontWeight: 600 }}>
            {!launcher?.installed ? "RecompLauncher is not installed" : "Finish RecompLauncher setup"}
          </div>
          <div style={{ ...muted, marginTop: 4 }}>
            {!launcher?.installed
              ? retrodeckReady
                ? "RetroDECK is ready, so the Emulation tab works without RecompLauncher. Install and set up RecompLauncher to also install recomps."
                : "RecompDeck needs RecompLauncher to install recomps and launch games."
              : "RecompLauncher is installed, but its one-time welcome setup is not finished yet."}
          </div>
        </PanelSectionRow>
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
          <>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy || activeJobs.length > 0}
                onClick={() => void withAction(() => openRecompLauncher())}
              >
                Open RecompLauncher
              </ButtonItem>
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem layout="below" disabled={busy} onClick={() => void withAction(() => getSnapshot())}>
                Check again
              </ButtonItem>
            </PanelSectionRow>
          </>
        )}
        <PanelSectionRow>
          <div style={muted}>
            {!launcher?.installed
              ? "Downloads the official Linux AppImage to ~/Applications and verifies its SHA-256. No root needed. After installing, open it once to finish its welcome setup."
              : "Open RecompLauncher and complete its welcome screens once (language, ROM folders and library folder). RecompDeck continues automatically when setup is done."}
          </div>
        </PanelSectionRow>
        {launcher?.installed && launcher.launcher_path && (
          <PanelSectionRow>
            <div style={{ ...muted, overflowWrap: "anywhere" }}>
              Installed: {baseName(launcher.launcher_path)}
            </div>
          </PanelSectionRow>
        )}
        {snapshot?.retrodeck?.found && !snapshot.retrodeck.ready && snapshot.retrodeck.error && (
          <PanelSectionRow>
            <div style={warningStyle}>RetroDECK: {snapshot.retrodeck.error}</div>
          </PanelSectionRow>
        )}
      </PanelSection>
    </Focusable>
  );

  const jobsPanel = (activeJobs.length > 0 || recentJobs.length > 0) && (
    <Focusable flow-children="down">
      <PanelSection title="Activity">
        {activeJobs.map((job) => (
          <JobView
            key={job.id}
            job={job}
            onCancel={(id) => void withAction(() => cancelJob(id))}
          />
        ))}
        {activeJobs.length === 0 &&
          recentJobs.map((job) => (
            <JobView key={job.id} job={job} onCancel={(id) => void withAction(() => cancelJob(id))} />
          ))}
      </PanelSection>
    </Focusable>
  );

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
              {launcher?.last_refresh ? "All installed recomps are up to date." : "Not checked yet."}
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
      <PanelSection title="Installed">
        {installed.length === 0 && (
          <PanelSectionRow>
            <div style={muted}>No recomps found in library.json.</div>
          </PanelSectionRow>
        )}
        {installed.map((item) => {
          let note = "";
          if (item.local) note = "local build";
          else if (item.proton) note = "Windows/Proton (updates not supported)";
          else if (item.pinned) note = "pinned";
          else if (item.update_status === "update") note = `update ${item.target_tag} available`;
          else if (item.update_status === "up-to-date") note = "up-to-date";
          else if (item.update_status === "error") note = item.update_error || "check failed";
          else if (item.update_status === "unknown") note = "not checked yet";
          else note = item.update_status;
          const addingSteam = activeJobs.some((j) => j.kind === "steam" && j.target_id === item.id);
          const deleting = activeJobs.some((j) => j.kind === "delete" && j.target_id === item.id);
          const actionsDisabled = busy || launcherBlocked || activeJobs.length > 0;
          const requestAddToSteam = () => {
            if (actionsDisabled) return;
            void confirmAddToSteam(item.name).then((ok) => {
              if (ok) void withAction(() => addInstalledToSteam(item.id));
            });
          };
          const requestDelete = () => {
            if (actionsDisabled) return;
            void confirmDelete(item.name, item.in_steam, item.local).then((ok) => {
              if (ok) void withAction(() => deleteInstalled(item.id));
            });
          };
          return (
            <Focusable key={item.id} flow-children="down" style={cardStyle}>
              <div>
                <b>{item.name}</b> <span style={muted}>{item.tag}</span>
              </div>
              <div style={muted}>{note}</div>
              {item.update_error && item.update_status === "error" && (
                <div style={errorStyle}>{item.update_error}</div>
              )}
              {item.build_cut && (
                <div style={warningStyle}>The last setup did not finish; RecompLauncher will rebuild on launch.</div>
              )}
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
                <Focusable
                  role="button"
                  aria-label={`Delete ${item.name}`}
                  className="recompdeck-focus-ring recompdeck-danger-focus"
                  onClick={requestDelete}
                  onActivate={requestDelete}
                  style={{
                    ...destructiveButtonStyle,
                    opacity: actionsDisabled ? 0.45 : 1,
                  }}
                >
                  <FaTrashAlt size={10} aria-hidden="true" />
                  {deleting ? "Deleting..." : "Delete"}
                </Focusable>
              </SteamFocusable>
            </Focusable>
          );
        })}
      </PanelSection>
    </Focusable>
  );

  const installTab = (
    <Focusable flow-children="down">
      <PanelSection title="New recomps">
        <PanelSectionRow>
          <Focusable flow-children="right" style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <TextField
                {...({ "aria-label": "Search recomps" } as any)}
                placeholder="Search recomps"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.currentTarget.value);
                  setInstallLimit(INSTALL_PAGE_SIZE);
                }}
              />
            </div>
            <Focusable
              role="button"
              aria-label="Refresh list"
              className="recompdeck-focus-ring"
              onClick={() => void doRefresh(false)}
              onActivate={() => void doRefresh(false)}
              style={{ ...inlineButtonStyle, flexShrink: 0, height: 36 }}
            >
              <FaSyncAlt size={11} aria-hidden="true" /> Refresh
            </Focusable>
          </Focusable>
        </PanelSectionRow>
        {candidates.length === 0 && (
          <PanelSectionRow>
            <div style={muted}>
              {launcher?.found
                ? "No new recomps found for the ROMs RecompLauncher discovered on this machine."
                : "No RecompLauncher data folder found."}
            </div>
          </PanelSectionRow>
        )}
        {candidates.length > 0 && (
          <PanelSectionRow>
            <div style={muted}>
              {showAllRecomps
                ? `${supportedCandidates.length} installable recomp${supportedCandidates.length === 1 ? "" : "s"}`
                : `${easyCandidates.length} Easy Setup recomp${easyCandidates.length === 1 ? "" : "s"}`}
              {queryTokens.length ? ` · ${filteredCandidates.length} matching` : ""}
              {" · "}select to expand
            </div>
          </PanelSectionRow>
        )}
        {otherCandidates.length > 0 && (
          <PanelSectionRow>
            <ToggleField
              label={`Show all recomps (${otherCandidates.length})`}
              description="Include recomps without Easy Setup or with unsupported profile features."
              checked={showAllRecomps}
              onChange={(value) => {
                setShowAllRecomps(value);
                setInstallLimit(INSTALL_PAGE_SIZE);
              }}
            />
          </PanelSectionRow>
        )}
        {!showAllRecomps && easyCandidates.length === 0 && otherCandidates.length > 0 && (
          <PanelSectionRow>
            <div style={muted}>
              No Easy Setup recomps match your ROMs. Turn on Show all recomps to see {otherCandidates.length} more.
            </div>
          </PanelSectionRow>
        )}
        {visibleCandidates.length > 0 && filteredCandidates.length === 0 && queryTokens.length > 0 && (
          <PanelSectionRow>
            <div style={muted}>No recomps match “{searchQuery.trim()}”.</div>
          </PanelSectionRow>
        )}
        {limitedCandidates.map((candidate) => {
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
          const chosenFor = (input: CandidateInput) =>
            selectedMatches[`${candidate.id}:${input.id}`] ?? input.selected_path;
          const paths: Record<string, string> = {};
          let missingRequired = false;
          for (const input of candidateInputs) {
            const path = chosenFor(input);
            if (path) paths[input.id] = path;
            else if (input.required) missingRequired = true;
          }
          const prepareOptions = candidate.prepare_options ?? [];
          const prepareValue = (option: PrepareOption) =>
            prepareChoices[`${candidate.id}:${option.id}`] ?? option.default;
          const prepareOpts: Record<string, boolean> = {};
          for (const option of prepareOptions) {
            prepareOpts[option.id] = prepareValue(option);
          }
          const mainInput = candidateInputs[0];
          const mainPath = mainInput ? chosenFor(mainInput) : candidate.selected_path;
          const mainMatch =
            mainInput?.matches.find((m) => m.path === mainPath) ?? mainInput?.matches[0];
          const needsRemoteDownload = Object.values(paths).some(
            (path) => typeof path === "string" && path.startsWith("romm://"),
          );
          const disabled =
            busy ||
            !candidate.supported ||
            missingRequired ||
            launcherBlocked ||
            activeJobs.length > 0;
          const expanded = expandedId === candidate.id;
          const installing = activeJobs.some((j) => j.target_id === candidate.id);
          const switchMatch = (input: CandidateInput) => {
            if (input.matches.length < 2) return;
            const current = chosenFor(input);
            const idx = Math.max(0, input.matches.findIndex((m) => m.path === current));
            const next = input.matches[(idx + 1) % input.matches.length];
            setSelectedMatches((prev) => ({ ...prev, [`${candidate.id}:${input.id}`]: next.path }));
          };
          const installCandidate = async () => {
            const confirmed = await confirmInstallSteam(candidate.name, needsRemoteDownload);
            if (!confirmed) return;
            await withAction(() =>
              startInstall(
                candidate.id,
                mainPath || null,
                Object.keys(paths).length ? paths : null,
                prepareOptions.length ? prepareOpts : null,
                true,
              ),
            );
          };
          const optionSummary = prepareOptions.length
            ? ` · ${prepareOptions.length} option${prepareOptions.length === 1 ? "" : "s"}`
            : "";
          const inputSummary =
            candidateInputs.length > 1 ? ` · ${candidateInputs.length} inputs` : "";
          return (
            <Focusable
              key={candidate.id}
              flow-children="down"
              style={{ borderBottom: "1px solid rgba(255,255,255,0.08)" }}
            >
              <Focusable
                role="button"
                aria-expanded={expanded}
                aria-label={`${candidate.name}${expanded ? ", collapse" : ", expand"}`}
                className="recompdeck-focus-ring recompdeck-row-focus"
                onClick={() => setExpandedId(expanded ? null : candidate.id)}
                onActivate={() => setExpandedId(expanded ? null : candidate.id)}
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
                  <div style={{ display: "flex", alignItems: "center", gap: 5, minWidth: 0, flexWrap: "wrap" }}>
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
                      {candidate.name}
                    </span>
                    <span style={pillStyle}>{platformLabel(candidate.origin)}</span>
                    {candidate.supported && candidate.easy_install && showAllRecomps && (
                      <span style={easyPillStyle}>Easy</span>
                    )}
                    {candidate.supported && !candidate.easy_install && (
                      <span style={manualPillStyle}>Manual</span>
                    )}
                    {!candidate.supported && <span style={unsupportedPillStyle}>Unsupported</span>}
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
                    {mainPath ? `${mainMatch?.name || baseName(mainPath)}${mainMatch?.source === "romm" ? " · RomM" : ""}` : "No ROM selected"}
                    {candidate.author ? ` · ${candidate.author}` : ""}
                    {optionSummary}
                    {inputSummary}
                  </div>
                </div>
                <span style={{ color: "#8fa4b5", flexShrink: 0 }} aria-hidden="true">
                  {expanded ? <FaChevronUp size={11} /> : <FaChevronDown size={11} />}
                </span>
              </Focusable>
              {expanded && (
                <div style={{ padding: "0 2px 10px" }}>
                  {candidate.blurb && (
                    <div style={{ ...muted, marginBottom: 5 }}>{truncate(candidate.blurb, 220)}</div>
                  )}
                  <div style={{ ...muted, marginBottom: 2 }}>
                    {candidate.game}
                    {candidate.version ? ` · v${candidate.version}` : ""}
                  </div>
                  <div style={muted}>
                    {!candidate.manifest_known
                      ? "Manifest will be checked after download."
                      : candidate.input_hint}
                  </div>
                  {candidateInputs.map((input) => {
                    const chosen = chosenFor(input);
                    const chosenMatch =
                      input.matches.find((m) => m.path === chosen) ?? input.matches[0];
                    const idx = Math.max(0, input.matches.findIndex((m) => m.path === chosen));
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
                            ? `${chosenMatch.name || baseName(chosenMatch.path)}${chosenMatch.size ? ` (${humanSize(chosenMatch.size)})` : ""}${chosenMatch.source === "romm" ? " · RomM download" : ""}`
                            : input.required
                              ? "Missing required file"
                              : "Optional file not selected"}
                        </div>
                        {chosenMatch?.source === "romm" && (
                          <div style={{ ...muted, marginTop: 2 }}>
                            {chosenMatch.downloadable === false
                              ? "This multi-file RomM entry cannot be downloaded yet."
                              : "Will be downloaded from RomM when installing."}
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
                      ? `License: ${option.license.name}${option.license.url ? ` (${option.license.url})` : ""}`
                      : "";
                    const description = [option.note, licenseText].filter(Boolean).join(" ");
                    return (
                      <ToggleField
                        key={option.id}
                        label={option.label}
                        description={description || undefined}
                        checked={prepareValue(option)}
                        onChange={(value) =>
                          setPrepareChoices((prev) => ({
                            ...prev,
                            [`${candidate.id}:${option.id}`]: value,
                          }))
                        }
                      />
                    );
                  })}
                  {candidate.supported && !candidate.easy_install && (
                    <div style={{ ...warningStyle, marginTop: 6 }}>
                      Not Easy Setup: this recomp&apos;s own launcher may ask for files after installing.
                    </div>
                  )}
                  {!candidate.supported && candidate.unsupported_reason && (
                    <div style={{ ...warningStyle, marginTop: 6 }}>{candidate.unsupported_reason}</div>
                  )}
                  {candidate.supported && launcher?.launcher_running && (
                    <div style={warningStyle}>Close RecompLauncher before installing.</div>
                  )}
                  {candidate.supported && launcher?.read_only && (
                    <div style={warningStyle}>{launcher.read_only_reason || "Read-only mode."}</div>
                  )}
                  <ButtonItem
                    layout="below"
                    disabled={disabled}
                    onClick={() => void installCandidate()}
                  >
                    {installing ? "Working..." : "Install & add to Steam"}
                  </ButtonItem>
                </div>
              )}
            </Focusable>
          );
        })}
        {filteredCandidates.length > installLimit && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              onClick={() => setInstallLimit((current) => current + INSTALL_PAGE_SIZE)}
            >
              Show more ({filteredCandidates.length - installLimit} remaining)
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
    </Focusable>
  );

  const emulationTab = (
    <Focusable flow-children="down">
      <PanelSection title="Play with RetroDECK">
        <PanelSectionRow>
          <div style={muted}>
            {retrodeckReady
              ? `RetroDECK ready · ${snapshot?.retrodeck?.system_count ?? 0} systems · ${emulationTotal} game${emulationTotal === 1 ? "" : "s"}`
              : snapshot?.retrodeck?.found
                ? "RetroDECK was found, but it is not ready yet."
                : "RetroDECK was not detected on this device."}
          </div>
        </PanelSectionRow>
        {snapshot?.retrodeck?.error && (
          <PanelSectionRow>
            <div style={warningStyle}>{snapshot.retrodeck.error}</div>
          </PanelSectionRow>
        )}
        {retrodeckReady && (
          <>
            {snapshot?.retrodeck?.warnings && snapshot.retrodeck.warnings.length > 0 && (
              <PanelSectionRow>
                <div style={muted}>{snapshot.retrodeck.warnings[0]}</div>
              </PanelSectionRow>
            )}
            <PanelSectionRow>
              <TextField
                label="Search games"
                placeholder="Search RomM, RetroDECK and RecompLauncher ROMs"
                value={emulationQuery}
                onChange={(e) => {
                  setEmulationQuery(e.currentTarget.value);
                  setEmulationLimit(INSTALL_PAGE_SIZE);
                }}
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <div style={muted}>
                {emulationLoading
                  ? "Loading games..."
                  : `${emulationTotal} game${emulationTotal === 1 ? "" : "s"}`}
                {emulationQuery.trim() ? ` matching “${emulationQuery.trim()}”` : ""}
                {" · "}choose a row to add a RetroDECK shortcut or install a recomp from the Install tab
              </div>
            </PanelSectionRow>
            {emulationError && (
              <PanelSectionRow>
                <div style={errorStyle}>{emulationError}</div>
              </PanelSectionRow>
            )}
            {!emulationLoading && !emulationError && emulationGames.length === 0 && (
              <PanelSectionRow>
                <div style={muted}>
                  {emulationQuery.trim()
                    ? `No games match “${emulationQuery.trim()}”.`
                    : "No ROMs found for systems RetroDECK supports. Add ROMs to RetroDECK or connect RomM, then select Refresh everything in Settings."}
                </div>
              </PanelSectionRow>
            )}
            {emulationGames.map((game) => {
              const chosenPath = emulationSelected[game.id] ?? game.selected_path;
              const chosenMatch =
                game.matches.find((m) => m.path === chosenPath) ?? game.matches[0];
              const chosenSource = chosenMatch?.source === "romm" ? "RomM" : "local";
              const idx = Math.max(
                0,
                game.matches.findIndex((m) => m.path === chosenPath),
              );
              const expanded = expandedEmulationId === game.id;
              const inSteam = game.in_steam;
              const viaTender = game.in_steam_via === "tender";
              const running = activeJobs.some(
                (j) => j.target_id === game.id && j.kind === "emulation",
              );
              const needsDownload = chosenPath.startsWith("romm://");
              const blockedByDownload = needsDownload && chosenMatch?.downloadable === false;
              const rowDisabled =
                busy || activeJobs.length > 0 || !retrodeckReady || blockedByDownload;
              const rommId = chosenMatch?.romm_id ?? game.romm_id ?? null;
              const savingUpload = activeJobs.some(
                (j) =>
                  j.target_id === game.id &&
                  j.kind === "save-upload" &&
                  (j.state === "queued" || j.state === "running"),
              );
              const savingDownload = activeJobs.some(
                (j) =>
                  j.target_id === game.id &&
                  j.kind === "save-download" &&
                  (j.state === "queued" || j.state === "running"),
              );
              const saveDisabled = busy || activeJobs.length > 0;
              const switchMatch = () => {
                if (game.matches.length < 2) return;
                const next = game.matches[(idx + 1) % game.matches.length];
                setEmulationSelected((prev) => ({ ...prev, [game.id]: next.path }));
                if (savesFor === game.id) {
                  setSavesInfo(null);
                  void loadEmulationSaves(
                    game.id,
                    next.path,
                    next.romm_id ?? game.romm_id ?? null,
                  );
                }
              };
              const toggleSaves = () => {
                if (savesFor === game.id) {
                  setSavesFor(null);
                  return;
                }
                setSavesFor(game.id);
                setSavesInfo(null);
                setSavesError(null);
                void loadEmulationSaves(game.id, chosenPath, rommId);
              };
              const uploadSave = (name: string) => {
                if (saveDisabled || !rommId) return;
                void withAction(() =>
                  startSaveUpload(game.id, chosenPath, name, rommId),
                );
              };
              const downloadSave = async (save: RemoteSave) => {
                if (saveDisabled || !rommId) return;
                const ok = await confirmDownloadSave(
                  save.file_name,
                  save.local_name || save.file_name,
                );
                if (!ok) return;
                void withAction(() =>
                  startSaveDownload(game.id, chosenPath, save.id, rommId),
                );
              };
              const addShortcut = async () => {
                if (rowDisabled) return;
                const ok = await confirmEmulationSteam(
                  game.name,
                  platformLabel(game.system),
                  needsDownload,
                );
                if (!ok) return;
                void withAction(() => startEmulation(chosenPath, game.name, game.system));
              };
              const recompNames = [
                ...game.recomp_candidates.map((c) => c.name),
                ...game.installed_recomps.map((c) => c.name),
              ];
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
                    onClick={() => setExpandedEmulationId(expanded ? null : game.id)}
                    onActivate={() => setExpandedEmulationId(expanded ? null : game.id)}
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
                        <span style={pillStyle}>{platformLabel(game.system)}</span>
                        {game.has_recomp && <span style={manualPillStyle}>Recomp</span>}
                        {inSteam && <span style={easyPillStyle}>In Steam</span>}
                        {viaTender && <span style={easyPillStyle}>Tender</span>}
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
                        {chosenMatch?.name || baseName(chosenPath)} · {chosenSource}
                        {needsDownload && !blockedByDownload ? " · download" : ""}
                      </div>
                    </div>
                    <span style={{ color: "#8fa4b5", flexShrink: 0 }} aria-hidden="true">
                      {expanded ? <FaChevronUp size={11} /> : <FaChevronDown size={11} />}
                    </span>
                  </Focusable>
                  {expanded && (
                    <div style={{ padding: "0 2px 10px" }}>
                      <div style={{ fontSize: 12, color: "#dce6ef" }}>
                        {chosenMatch?.name || baseName(chosenPath)}
                      </div>
                      <div style={muted}>
                        RetroDECK system: {game.retrodeck_system}
                        {chosenMatch?.size ? ` · ${humanSize(chosenMatch.size)}` : ""}
                        {` · ${chosenSource}`}
                      </div>
                      {game.matches.length > 1 && (
                        <Focusable
                          role="button"
                          className="recompdeck-focus-ring"
                          onClick={switchMatch}
                          onActivate={switchMatch}
                          style={smallButtonStyle}
                        >
                          Change ROM ({idx + 1}/{game.matches.length})
                        </Focusable>
                      )}
                      {game.has_recomp && (
                        <div style={{ ...muted, marginTop: 6 }}>
                          {game.installed_recomps.length > 0
                            ? `Installed recomp: ${game.installed_recomps.map((c) => c.name).join(", ")}. You can still add a RetroDECK shortcut instead.`
                            : `A recomp is available in the Install tab (${recompNames.join(", ")}). You can install that or add a RetroDECK shortcut instead.`}
                        </div>
                      )}
                      {needsDownload && (
                        <div
                          style={{
                            ...(blockedByDownload ? warningStyle : muted),
                            marginTop: 6,
                          }}
                        >
                          {blockedByDownload
                            ? "This multi-file RomM entry cannot be downloaded yet. Choose another ROM or add it locally."
                            : `Will be downloaded to RetroDECK's ${game.retrodeck_system} folder when adding the shortcut.`}
                        </div>
                      )}
                      {viaTender ? (
                        <div style={{ ...muted, marginTop: 6 }}>
                          A Tender shortcut named “{game.name}” already exists in Steam. RecompDeck
                          will not add a duplicate.
                        </div>
                      ) : inSteam ? (
                        <div style={actionRowStyle}>
                          <span style={inSteamStyle}>
                            <FaCheck size={10} aria-hidden="true" /> In Steam
                          </span>
                        </div>
                      ) : (
                        <ButtonItem
                          layout="below"
                          disabled={rowDisabled}
                          onClick={() => void addShortcut()}
                        >
                          {running ? "Adding..." : "Add to Steam with RetroDECK"}
                        </ButtonItem>
                      )}
                      {rommId ? (
                        <div style={{ marginTop: 8 }}>
                          <ButtonItem layout="below" onClick={toggleSaves}>
                            {savesFor === game.id ? "Hide RomM saves" : "RomM saves"}
                          </ButtonItem>
                          {savesFor === game.id && (
                            <div style={{ marginTop: 6 }}>
                              {savesLoading ? (
                                <div style={muted}>Loading saves...</div>
                              ) : savesError ? (
                                <div style={errorStyle}>{savesError}</div>
                              ) : savesInfo ? (
                                <>
                                  {savesInfo.error && (
                                    <div style={warningStyle}>{savesInfo.error}</div>
                                  )}
                                  <div
                                    style={{
                                      fontSize: 11,
                                      fontWeight: 600,
                                      color: "#dce6ef",
                                    }}
                                  >
                                    Local saves
                                    {savesInfo.target_dir ? ` · ${savesInfo.target_dir}` : ""}
                                  </div>
                                  {savesInfo.local.length === 0 ? (
                                    <div style={muted}>No local saves found for this ROM.</div>
                                  ) : (
                                    savesInfo.local.map((localSave) => (
                                      <div
                                        key={localSave.name}
                                        style={{
                                          display: "flex",
                                          alignItems: "center",
                                          gap: 6,
                                          flexWrap: "wrap",
                                          marginTop: 4,
                                        }}
                                      >
                                        <div style={{ flex: 1, minWidth: 120 }}>
                                          <div style={{ fontSize: 11, color: "#dce6ef", overflowWrap: "anywhere" }}>
                                            {localSave.name}
                                          </div>
                                          <div style={muted}>
                                            {humanSize(localSave.size)}
                                            {localSave.content_hash
                                              ? ` · ${localSave.content_hash.slice(0, 8)}`
                                              : ""}
                                          </div>
                                        </div>
                                        <Focusable
                                          role="button"
                                          aria-label={`Upload ${localSave.name} to RomM`}
                                          className="recompdeck-focus-ring"
                                          onClick={() => uploadSave(localSave.name)}
                                          onActivate={() => uploadSave(localSave.name)}
                                          style={{
                                            ...smallButtonStyle,
                                            opacity: saveDisabled ? 0.45 : 1,
                                          }}
                                        >
                                          {savingUpload ? "Uploading..." : "Upload to RomM"}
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
                                    }}
                                  >
                                    RomM saves
                                  </div>
                                  {savesInfo.remote.length === 0 ? (
                                    <div style={muted}>
                                      No RomM saves for this ROM yet. Upload a local save to
                                      create a backup on RomM.
                                    </div>
                                  ) : (
                                    savesInfo.remote.map((remoteSave) => (
                                      <div
                                        key={remoteSave.id}
                                        style={{
                                          display: "flex",
                                          alignItems: "center",
                                          gap: 6,
                                          flexWrap: "wrap",
                                          marginTop: 4,
                                        }}
                                      >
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
                                            {remoteSave.updated_at
                                              ? ` · ${remoteSave.updated_at.slice(0, 10)}`
                                              : ""}
                                          </div>
                                          {remoteSave.local_name && (
                                            <div style={muted}>
                                              Restores as {remoteSave.local_name}
                                            </div>
                                          )}
                                        </div>
                                        <Focusable
                                          role="button"
                                          aria-label={`Download ${remoteSave.file_name} from RomM`}
                                          className="recompdeck-focus-ring"
                                          onClick={() => void downloadSave(remoteSave)}
                                          onActivate={() => void downloadSave(remoteSave)}
                                          style={{
                                            ...smallButtonStyle,
                                            opacity: saveDisabled ? 0.45 : 1,
                                          }}
                                        >
                                          {savingDownload ? "Downloading..." : "Download save"}
                                        </Focusable>
                                      </div>
                                    ))
                                  )}
                                  <div style={{ ...muted, marginTop: 6 }}>
                                    Uploading creates a new backup version on RomM. Downloading
                                    backs up a different local save before replacing it.
                                  </div>
                                </>
                              ) : null}
                            </div>
                          )}
                        </div>
                      ) : (
                        <div style={{ ...muted, marginTop: 6 }}>
                          RomM saves unavailable: this game is not matched to a RomM ROM.
                        </div>
                      )}
                    </div>
                  )}
                </Focusable>
              );
            })}
            {emulationTotal > emulationLimit && (
              <PanelSectionRow>
                <ButtonItem
                  layout="below"
                  onClick={() => setEmulationLimit((current) => current + INSTALL_PAGE_SIZE)}
                >
                  Show more ({emulationTotal - emulationLimit} remaining)
                </ButtonItem>
              </PanelSectionRow>
            )}
          </>
        )}
      </PanelSection>
      <PanelSection title="RecompDeck RetroDECK shortcuts">
        {(snapshot?.emulation?.shortcuts?.length ?? 0) === 0 ? (
          <PanelSectionRow>
            <div style={muted}>No RetroDECK shortcuts added by RecompDeck yet.</div>
          </PanelSectionRow>
        ) : (
          snapshot?.emulation?.shortcuts?.map((item) => {
            const removing = activeJobs.some(
              (j) => j.target_id === item.id && j.kind === "emulation-remove",
            );
            const disabled = busy || activeJobs.length > 0;
            const remove = () => {
              if (disabled) return;
              void confirmRemoveEmulation(item.name).then((ok) => {
                if (ok) void withAction(() => removeEmulation(item.id));
              });
            };
            return (
              <div key={item.id} style={cardStyle}>
                <div>
                  <b>{item.name}</b>{" "}
                  <span style={muted}>
                    {platformLabel(item.recomp_system || item.system)}
                    {item.source === "romm" ? " · RomM" : ""}
                  </span>
                </div>
                <div style={muted}>{item.in_steam ? "In Steam" : "Not in Steam anymore"}</div>
                <Focusable
                  role="button"
                  aria-label={`Remove ${item.name} from Steam`}
                  className="recompdeck-focus-ring recompdeck-danger-focus"
                  onClick={remove}
                  onActivate={remove}
                  style={{ ...destructiveButtonStyle, opacity: disabled ? 0.45 : 1 }}
                >
                  <FaTrashAlt size={10} aria-hidden="true" />
                  {removing ? "Removing..." : "Remove shortcut"}
                </Focusable>
              </div>
            );
          })
        )}
      </PanelSection>
    </Focusable>
  );

  const settingsTab = (
    <Focusable flow-children="down">
      <PanelSection title="Settings">
        <PanelSectionRow>
          <TextField
            label="RecompLauncher data folder"
            description={
              launcher?.data_dir
                ? `Detected automatically: ${launcher.data_dir} (${launcher.source})`
                : "Leave empty to detect automatically."
            }
            value={settingsText}
            placeholder="Automatic"
            onChange={(e) => {
              setSettingsText(e.currentTarget.value);
              setSettingsTouched(true);
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy}
            onClick={() =>
              void withAction(async () => {
                await saveSettings({ data_dir: settingsText });
                setSettingsTouched(false);
              })
            }
          >
            Save data folder
          </ButtonItem>
        </PanelSectionRow>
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
            Rescan ROM folders (plugin scan)
          </ButtonItem>
        </PanelSectionRow>
        {launcher?.found && (
          <PanelSectionRow>
            <div style={{ ...muted, overflowWrap: "anywhere" }}>
              <div>Source: {launcher.source}</div>
              <div>Library: {launcher.library_dir || "unknown"}</div>
              {launcher.library_dirs.length > 0 && (
                <div>Additional library folders: {launcher.library_dirs.length}</div>
              )}
              <div>ROM folders: {launcher.rom_dirs.length}</div>
              <div>ROM source: {romSourceText(launcher.roms_source)}</div>
              <div>Catalog: {launcher.catalog_source === "recomp-launcher" ? "RecompLauncher cache" : launcher.catalog_source === "plugin-cache" ? "plugin cache" : "not loaded"}</div>
              <div>Version: {snapshot?.version}</div>
            </div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <div style={muted}>
            RecompLauncher must be closed while updating or installing recomps. RecompDeck writes to
            the RecompLauncher library and library.json, adds Steam shortcuts, and keeps its own
            caches and RetroDECK launcher scripts in the Decky plugin folder.
          </div>
        </PanelSectionRow>
      </PanelSection>
      <PanelSection title="RetroDECK">
        <PanelSectionRow>
          <div style={muted}>
            {snapshot?.retrodeck?.found
              ? snapshot.retrodeck.ready
                ? `Ready · ${snapshot.retrodeck.system_count} systems · ROM folder: ${snapshot.retrodeck.roms_dir}`
                : snapshot.retrodeck.error || "RetroDECK was found, but it is not ready."
              : "RetroDECK was not detected. Install and start RetroDECK once to use the Emulation tab."}
          </div>
        </PanelSectionRow>
        {snapshot?.retrodeck?.found && snapshot.retrodeck.error && (
          <PanelSectionRow>
            <div style={warningStyle}>{snapshot.retrodeck.error}</div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <div style={muted}>
            RecompDeck only reads RetroDECK and ES-DE settings; it never edits them. Refresh
            everything re-detects RetroDECK and rescans its ROM folders.
          </div>
        </PanelSectionRow>
      </PanelSection>
      <PanelSection title="RomM">
        <PanelSectionRow>
          <div style={muted}>
            {snapshot?.romm?.signed_in
              ? `Signed in${snapshot.romm.user ? ` as ${snapshot.romm.user}` : ""}${snapshot.romm.server_version ? ` · RomM ${snapshot.romm.server_version}` : ""}`
              : snapshot?.romm?.configured
                ? "Not signed in"
                : "Connect a RomM server to use its ROM library when installing recomps."}
            {snapshot?.romm?.platforms ? ` · ${snapshot.romm.platforms} platforms, ${snapshot.romm.roms} ROMs` : ""}
          </div>
        </PanelSectionRow>
        {snapshot?.romm?.error && (
          <PanelSectionRow>
            <div style={warningStyle}>{snapshot.romm.error}</div>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <TextField
            label="RomM server URL"
            placeholder="http://192.168.1.10:8080"
            value={rommUrlText}
            onChange={(e) => {
              setRommUrlText(e.currentTarget.value);
              setRommTouched(true);
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Allow insecure SSL"
            description="Only for a self-signed HTTPS RomM server on a network you trust."
            checked={rommSsl}
            onChange={(value) => {
              setRommSsl(value);
              setRommTouched(true);
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <TextField
            label="ROM download folder"
            description={
              snapshot?.romm?.download_dir
                ? `Currently: ${snapshot.romm.download_dir}`
                : "Defaults to RecompLauncher's first ROM folder."
            }
            placeholder="Automatic"
            value={rommDownloadText}
            onChange={(e) => {
              setRommDownloadText(e.currentTarget.value);
              setRommTouched(true);
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ToggleField
            label="Download a RomM save when adding a RetroDECK shortcut"
            description="Only when no local save exists for that game. Local saves are never overwritten automatically."
            checked={rommAutoSaves}
            onChange={(value) => {
              setRommAutoSaves(value);
              setRommTouched(true);
            }}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy}
            onClick={() =>
              void withAction(async () => {
                await saveSettings({
                  data_dir: settingsText,
                  romm_url: rommUrlText,
                  romm_download_dir: rommDownloadText,
                  romm_allow_insecure_ssl: rommSsl,
                  romm_saves_auto_download: rommAutoSaves,
                });
                setSettingsTouched(false);
                setRommTouched(false);
              })
            }
          >
            Save RomM settings
          </ButtonItem>
        </PanelSectionRow>
        {snapshot?.romm?.signed_in ? (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() =>
                void withAction(async () => {
                  await rommSignOut();
                  setRommPassword("");
                  setRommToken("");
                  setRommPairing("");
                })
              }
            >
              Sign out of RomM
            </ButtonItem>
          </PanelSectionRow>
        ) : (
          <>
            <PanelSectionRow>
              <TextField
                label="RomM username"
                value={rommUsername}
                onChange={(e) => setRommUsername(e.currentTarget.value)}
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <TextField
                bIsPassword={true}
                label="RomM password"
                description="Used once to create a token; never stored."
                value={rommPassword}
                onChange={(e) => setRommPassword(e.currentTarget.value)}
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy || !rommUsername.trim() || !rommPassword}
                onClick={() =>
                  void withAction(async () => {
                    await rommSignInPassword(
                      rommUsername,
                      rommPassword,
                      rommUrlText,
                      rommSsl,
                    );
                    setRommPassword("");
                    setRommTouched(false);
                  })
                }
              >
                Sign in with password
              </ButtonItem>
            </PanelSectionRow>
            <PanelSectionRow>
              <TextField
                bIsPassword={true}
                label="RomM API token"
                description="Alternative for OIDC/SSO accounts. Stored only on this device."
                value={rommToken}
                onChange={(e) => setRommToken(e.currentTarget.value)}
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy || !rommToken.trim()}
                onClick={() =>
                  void withAction(async () => {
                    await rommSignInToken(rommToken, rommUrlText, rommSsl);
                    setRommToken("");
                    setRommTouched(false);
                  })
                }
              >
                Use API token
              </ButtonItem>
            </PanelSectionRow>
            <PanelSectionRow>
              <TextField
                label="RomM pairing code"
                description="Code from Settings → API Tokens → Pair in RomM."
                value={rommPairing}
                onChange={(e) => setRommPairing(e.currentTarget.value)}
              />
            </PanelSectionRow>
            <PanelSectionRow>
              <ButtonItem
                layout="below"
                disabled={busy || !rommPairing.trim()}
                onClick={() =>
                  void withAction(async () => {
                    await rommSignInPairing(rommPairing, rommUrlText, rommSsl);
                    setRommPairing("");
                    setRommTouched(false);
                  })
                }
              >
                Pair with RomM
              </ButtonItem>
            </PanelSectionRow>
          </>
        )}
      </PanelSection>
      <PanelSection title="RomM firmware">
        <PanelSectionRow>
          <div style={muted}>
            {snapshot?.romm?.signed_in
              ? `Firmware/BIOS files are downloaded to RetroDECK's BIOS folder${
                  firmwareBiosDir ?? snapshot?.retrodeck?.bios_dir
                    ? `: ${firmwareBiosDir ?? snapshot?.retrodeck?.bios_dir}`
                    : " (not configured)"
                }. Existing different files are backed up first.`
              : "Sign in to RomM to list and download firmware or BIOS files."}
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
            disabled={busy || firmwareLoading || !snapshot?.romm?.signed_in}
            onClick={() => void loadFirmwareList()}
          >
            {firmwareLoading ? "Checking..." : "Check RomM firmware"}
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
                !(firmwareBiosDir ?? snapshot?.retrodeck?.bios_dir);
              return (
                <div key={item.id} style={cardStyle}>
                  <div>
                    <b>{item.file_name}</b>{" "}
                    <span style={pillStyle}>{item.platform_name || item.platform_slug || "firmware"}</span>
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
              Showing {firmwareItems.length} of {firmwareTotal} files; search to narrow the
              list.
            </div>
          </PanelSectionRow>
        )}
      </PanelSection>
    </Focusable>
  );

  return (
    <Focusable flow-children="down" onButtonDown={onGamepadButtonDown}>
      <style>{keyboardFocusCss}</style>
      {statusBanner}
      {jobsPanel}
      {!hasAnyMode ? (
        launcherSetupPanel
      ) : (
        <>
          {tab === "updates" && (launcherReady ? updatesTab : launcherSetupPanel)}
          {tab === "install" && (launcherReady ? installTab : launcherSetupPanel)}
          {tab === "emulation" && emulationTab}
          {tab === "settings" && settingsTab}
        </>
      )}
    </Focusable>
  );
}

export default definePlugin(() => ({
  name: "RecompDeck",
  titleView: <>RecompDeck</>,
  content: <Content />,
  icon: <FaSyncAlt />,
}));
