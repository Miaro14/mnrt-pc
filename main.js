const {app, BrowserWindow, powerSaveBlocker} = require('electron')
for (const f of ['disable-renderer-backgrounding', 'disable-background-timer-throttling', 'disable-backgrounding-occluded-windows']) app.commandLine.appendSwitch(f)
app.whenReady().then(() => {
  const w = new BrowserWindow({width: 1280, height: 820, autoHideMenuBar: true,
    webPreferences: {nodeIntegration: true, contextIsolation: false, webviewTag: true, backgroundThrottling: false}})
  w.loadFile('index.html')
  powerSaveBlocker.start('prevent-app-suspension')
})
app.on('window-all-closed', () => app.quit())
