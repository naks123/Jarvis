const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("jarvisDesktop", {
  getShellState: () => ipcRenderer.invoke("jarvis:get-shell-state"),
  toggleAlwaysOnTop: () => ipcRenderer.invoke("jarvis:toggle-always-on-top"),
  hideWindow: () => ipcRenderer.invoke("jarvis:hide-window"),
  quit: () => ipcRenderer.invoke("jarvis:quit"),
  showWindow: () => ipcRenderer.invoke("jarvis:show-window"),
  onShortcutPtt: (callback) => {
    const handler = () => callback();
    ipcRenderer.on("jarvis:shortcut-ptt", handler);
    return () => ipcRenderer.removeListener("jarvis:shortcut-ptt", handler);
  }
});
