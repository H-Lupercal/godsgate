const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("dyohelix", async (op, ...args) => {
  const reply = await ipcRenderer.invoke("dyohelix", op, ...args);
  if (reply.error) throw Error(reply.error);
  return reply.value;
});
