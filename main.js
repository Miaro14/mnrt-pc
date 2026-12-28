const {app, BrowserWindow} = require('electron')
app.whenReady().then(() => {
  const w = new BrowserWindow({width: 1280, height: 820, autoHideMenuBar: true,
    webPreferences: {nodeIntegration: true, contextIsolation: false, webviewTag: true, backgroundThrottling: false}})
  w.loadFile('index.html')
})
app.on('window-all-closed', () => app.quit())
