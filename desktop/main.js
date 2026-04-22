const { app, BrowserWindow, Menu, Tray, ipcMain, nativeImage, globalShortcut, shell } = require("electron");
const { spawn } = require("node:child_process");
const path = require("node:path");

const HOST = "127.0.0.1";
const PORT = Number(process.env.JARVIS_DASHBOARD_PORT || "8767");
const APP_URL = `http://${HOST}:${PORT}`;
const SHORTCUT = "CommandOrControl+Shift+Space";
const PROJECT_ROOT = __dirname ? path.resolve(__dirname, "..") : process.cwd();

let mainWindow = null;
let tray = null;
let backendProcess = null;
let quitting = false;
let launchedBackend = false;
let backendReady = false;

async function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function isBackendHealthy() {
  try {
    const healthResponse = await fetch(`${APP_URL}/api/health`);
    if (healthResponse.ok) {
      const payload = await healthResponse.json();
      return Boolean(payload.ok);
    }
  } catch {
    // Fall back to the state endpoint for older server processes.
  }

  try {
    const stateResponse = await fetch(`${APP_URL}/api/assistant/state`);
    if (!stateResponse.ok) return false;
    const payload = await stateResponse.json();
    return Boolean(payload.assistant);
  } catch {
    return false;
  }
}

function createTrayImage() {
  const svg = `
    <svg width="18" height="18" viewBox="0 0 18 18" xmlns="http://www.w3.org/2000/svg">
      <circle cx="9" cy="9" r="7" fill="none" stroke="white" stroke-width="1.4"/>
      <circle cx="9" cy="9" r="2.6" fill="white"/>
    </svg>
  `;
  return nativeImage.createFromDataURL(`data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`);
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 620,
    height: 760,
    minWidth: 520,
    minHeight: 660,
    title: "Jarvis",
    backgroundColor: "#00000000",
    transparent: true,
    frame: false,
    hasShadow: true,
    show: false,
    autoHideMenuBar: true,
    titleBarStyle: "hidden",
    alwaysOnTop: true,
    fullscreenable: false,
    maximizable: false,
    resizable: false,
    vibrancy: "hud-window",
    visualEffectState: "active",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false
    }
  });

  mainWindow.once("ready-to-show", () => {
    mainWindow.setAlwaysOnTop(true, "floating");
    mainWindow.show();
    mainWindow.focus();
  });

  mainWindow.on("close", (event) => {
    if (!quitting) {
      event.preventDefault();
      mainWindow.hide();
    }
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });

  mainWindow.loadURL(APP_URL);
}

function createTray() {
  if (!tray) {
    tray = new Tray(createTrayImage());
    tray.setToolTip("Jarvis");
    tray.on("click", () => showWindow());
  }
  const menu = Menu.buildFromTemplate([
    {
      label: "Show Jarvis",
      click: () => showWindow()
    },
    {
      label: "Hide",
      click: () => mainWindow?.hide()
    },
    {
      label: mainWindow?.isAlwaysOnTop() ? "Unpin Window" : "Pin Window",
      click: () => toggleAlwaysOnTop()
    },
    { type: "separator" },
    {
      label: "Quit",
      click: () => {
        quitting = true;
        app.quit();
      }
    }
  ]);
  tray.setContextMenu(menu);
}

function showWindow() {
  if (!mainWindow) return;
  mainWindow.show();
  if (mainWindow.isMinimized()) {
    mainWindow.restore();
  }
  mainWindow.focus();
}

function toggleAlwaysOnTop() {
  if (!mainWindow) return false;
  const next = !mainWindow.isAlwaysOnTop();
  mainWindow.setAlwaysOnTop(next, "floating");
  createTray();
  return next;
}

function startBackend() {
  backendProcess = spawn("python3", ["dashboard/server.py"], {
    cwd: PROJECT_ROOT,
    env: {
      ...process.env,
      JARVIS_DASHBOARD_HOST: HOST,
      JARVIS_DASHBOARD_PORT: String(PORT)
    },
    stdio: ["ignore", "pipe", "pipe"]
  });

  launchedBackend = true;
  backendProcess.stdout.on("data", (chunk) => {
    const line = chunk.toString();
    if (line.includes("Jarvis assistant HUD listening")) {
      backendReady = true;
    }
    process.stdout.write(`[jarvis-backend] ${line}`);
  });
  backendProcess.stderr.on("data", (chunk) => {
    process.stderr.write(`[jarvis-backend] ${chunk.toString()}`);
  });
  backendProcess.on("exit", (code) => {
    backendProcess = null;
    backendReady = false;
    if (!quitting && code !== 0) {
      console.error(`Jarvis backend exited with code ${code}`);
    }
  });
}

async function ensureBackend() {
  if (await isBackendHealthy()) {
    backendReady = true;
    return;
  }

  startBackend();
  const startedAt = Date.now();
  while (Date.now() - startedAt < 15000) {
    if (await isBackendHealthy()) {
      backendReady = true;
      return;
    }
    await sleep(250);
  }

  throw new Error("Jarvis backend did not become ready in time.");
}

function registerIpc() {
  ipcMain.handle("jarvis:get-shell-state", () => ({
    backendReady,
    alwaysOnTop: Boolean(mainWindow?.isAlwaysOnTop()),
    launchedBackend,
    shortcut: SHORTCUT,
    platform: process.platform
  }));

  ipcMain.handle("jarvis:toggle-always-on-top", () => ({
    alwaysOnTop: toggleAlwaysOnTop()
  }));

  ipcMain.handle("jarvis:hide-window", () => {
    mainWindow?.hide();
    return { ok: true };
  });

  ipcMain.handle("jarvis:quit", () => {
    quitting = true;
    app.quit();
    return { ok: true };
  });

  ipcMain.handle("jarvis:show-window", () => {
    showWindow();
    return { ok: true };
  });
}

function registerShortcuts() {
  globalShortcut.register(SHORTCUT, () => {
    showWindow();
    mainWindow?.webContents.send("jarvis:shortcut-ptt");
  });
}

async function boot() {
  await ensureBackend();
  createWindow();
  createTray();
  registerIpc();
  registerShortcuts();
}

app.whenReady().then(boot).catch((error) => {
  console.error(error);
  app.quit();
});

app.on("activate", () => {
  if (!mainWindow) {
    createWindow();
    return;
  }
  showWindow();
});

app.on("before-quit", () => {
  quitting = true;
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
  if (backendProcess) {
    backendProcess.kill("SIGTERM");
  }
});
