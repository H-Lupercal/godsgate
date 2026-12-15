const { contextBridge, ipcRenderer } = require("electron");
contextBridge.exposeInMainWorld("fieldkit", async (op, ...args) => {
  const reply = await ipcRenderer.invoke("fieldkit", op, ...args);
  if (reply.error) throw Error(reply.error);
  return reply.value;
});
