/** All that the windows can do outside of themselves */

import { contextBridge, ipcRenderer } from 'electron'
import type { Bridge } from '../shared/protocol'

const bridge: Bridge = {
  call: (name, ...args) => ipcRenderer.invoke('call', name, args),
  desktop: (name, ...args) => ipcRenderer.invoke('desktop', name, args),
  listen(heard) {
    ipcRenderer.on('news', (_, event, data) => heard(event, data))
    ipcRenderer.send('listening')
  },
  rendered: () => ipcRenderer.send('rendered'),
}
contextBridge.exposeInMainWorld('lazycat', bridge)
