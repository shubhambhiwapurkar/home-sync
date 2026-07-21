# PC agent (gaming PC)

Exposes this PC's media state so the phone hub can react to play/pause. Detects
anything using Windows System Media Transport Controls: **VLC, mpv, MPC-HC,
Spotify, and browser video (Netflix / YouTube / Prime / Disney+)** in Edge,
Chrome, or Firefox.

No Python, no installs — it's pure PowerShell using Windows' built-in media API.

## Run

```powershell
powershell -ExecutionPolicy Bypass -File pc_media_agent.ps1
```

It prints the URL the phone should poll, e.g. `http://192.168.1.19:8787/state`.

Test it from any browser: open that URL. While a video plays you'll see
`{"state":"playing","title":"...","app":"..."}`; pause and it flips to `paused`.

## First-run binding

Binding to the LAN (`http://+:8787/`) may need **one** of:

- Run PowerShell **as Administrator** once, **or**
- Reserve the URL once (as admin), then it runs as a normal user forever:
  ```powershell
  netsh http add urlacl url=http://+:8787/ user=Everyone
  ```

Also allow it through the firewall the first time Windows asks (Private network).

## Autostart at logon (optional)

Task Scheduler → Create Task:
- Trigger: **At log on**
- Action: `powershell.exe`
  Arguments: `-WindowStyle Hidden -ExecutionPolicy Bypass -File "D:\New folder (2)\home-sync\pc-agent\pc_media_agent.ps1"`
- Check "Run with highest privileges" if you didn't do the urlacl step.

## In the hub config

`config.json` on the phone already points at this PC:
```json
"pc_agent": { "enabled": true, "url": "http://192.168.1.19:8787/state", "poll_seconds": 1.0 }
```
If the PC's IP changes, update that URL (or give the PC a DHCP reservation on the
router so it stays 192.168.1.19).
