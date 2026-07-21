import sys

NEW_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Home Sync</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
  :root { 
    --bg: #0a0a0f; 
    --glass: rgba(25, 30, 45, 0.4); 
    --glass-border: rgba(255, 255, 255, 0.08); 
    --accent: #5e6ad2;
    --accent-hover: #6c78e6;
    --text: #e2e8f0; 
    --text-dim: #94a3b8; 
    --success: #10b981; 
    --danger: #ef4444; 
  }
  * { box-sizing: border-box; margin: 0; }
  body { 
    background: var(--bg) radial-gradient(circle at 50% 0%, rgba(94, 106, 210, 0.15), transparent 60%);
    color: var(--text); 
    font-family: 'Inter', system-ui, sans-serif; 
    padding: 1.5rem; 
    max-width: 1200px; 
    margin: 0 auto; 
    min-height: 100vh;
  }
  
  .panel { 
    background: var(--glass); 
    backdrop-filter: blur(12px); 
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid var(--glass-border); 
    border-radius: 16px; 
    padding: 1.5rem; 
    margin-bottom: 1.5rem; 
    box-shadow: 0 8px 32px rgba(0, 0, 0, 0.2);
  }
  
  header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 1rem; margin-bottom: 2rem; }
  h1 { font-size: 1.5rem; font-weight: 600; display: flex; align-items: center; gap: 0.5rem; }
  h1 span { font-size: 1rem; color: var(--text-dim); font-weight: 400; }
  
  .mode-toggle { display: flex; background: rgba(0,0,0,0.3); border-radius: 12px; padding: 4px; border: 1px solid var(--glass-border); }
  .mode-btn { 
    padding: 0.6rem 1.2rem; border-radius: 8px; cursor: pointer; border: none; background: transparent; 
    color: var(--text-dim); font-weight: 500; font-size: 0.9rem; transition: all 0.3s ease;
  }
  .mode-btn.active { background: var(--glass); color: #fff; box-shadow: 0 4px 12px rgba(0,0,0,0.1); }
  .mode-btn.active-music { background: linear-gradient(135deg, #8b5cf6, #3b82f6); color: #fff; box-shadow: 0 0 15px rgba(139, 92, 246, 0.4); }
  
  .dashboard-grid { display: grid; grid-template-columns: 1fr; gap: 1.5rem; }
  @media(min-width: 800px) { .dashboard-grid { grid-template-columns: 3fr 1fr; } }
  
  .section-title { font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.1em; color: var(--text-dim); margin-bottom: 1rem; font-weight: 600; }
  
  button { 
    background: rgba(255,255,255,0.05); color: var(--text); border: 1px solid var(--glass-border); 
    border-radius: 8px; padding: 0.5rem 1rem; font-size: 0.85rem; cursor: pointer; transition: all 0.2s; font-family: 'Inter', sans-serif;
  }
  button:hover { background: rgba(255,255,255,0.1); }
  button.active { background: var(--accent); border-color: var(--accent-hover); }
  button.danger { background: rgba(239, 68, 68, 0.1); border-color: rgba(239, 68, 68, 0.3); color: #f87171; }
  button.danger:hover { background: rgba(239, 68, 68, 0.2); }
  
  .fx-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 0.8rem; max-height: 400px; overflow-y: auto; padding-right: 5px; }
  .fx-grid::-webkit-scrollbar { width: 6px; }
  .fx-grid::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.2); border-radius: 3px; }
  .fx-btn { padding: 0.8rem; text-align: left; background: rgba(0,0,0,0.2); border-radius: 10px; display: flex; flex-direction: column; gap: 0.3rem; }
  .fx-btn:hover { background: rgba(255,255,255,0.08); transform: translateY(-2px); }
  .fx-btn.active { background: linear-gradient(135deg, rgba(139, 92, 246, 0.2), rgba(59, 130, 246, 0.2)); border-color: rgba(139, 92, 246, 0.5); }
  
  .led-preview-wrapper { width: 100%; height: 24px; background: #000; border-radius: 12px; margin-bottom: 1.5rem; overflow: hidden; position: relative; border: 1px solid var(--glass-border); box-shadow: 0 0 20px rgba(0,0,0,0.5) inset; }
  .led-preview { width: 100%; height: 100%; background: linear-gradient(90deg, #ff0055, #ffaa00, #00ffaa, #0055ff, #ff00aa); background-size: 200% 100%; animation: moveGradient 2s linear infinite; opacity: 0.8; filter: blur(2px); }
  @keyframes moveGradient { 0% { background-position: 0% 50%; } 100% { background-position: -200% 50%; } }
  
  .settings-list { display: flex; flex-direction: column; gap: 1rem; }
  .setting-item { display: flex; flex-direction: column; gap: 0.4rem; }
  .setting-header { display: flex; justify-content: space-between; font-size: 0.85rem; color: var(--text-dim); }
  .setting-val { color: #fff; font-weight: 500; font-family: monospace; font-size: 0.8rem; }
  
  input[type=range] { width: 100%; -webkit-appearance: none; background: transparent; }
  input[type=range]::-webkit-slider-thumb { -webkit-appearance: none; height: 16px; width: 16px; border-radius: 50%; background: #fff; cursor: pointer; margin-top: -6px; box-shadow: 0 0 10px rgba(255,255,255,0.5); }
  input[type=range]::-webkit-slider-runnable-track { width: 100%; height: 4px; cursor: pointer; background: rgba(255,255,255,0.2); border-radius: 2px; }
  
  input[type=color] { border: none; width: 30px; height: 30px; border-radius: 4px; background: none; cursor: pointer; padding: 0; }
  input[type=color]::-webkit-color-swatch-wrapper { padding: 0; }
  input[type=color]::-webkit-color-swatch { border: 1px solid var(--glass-border); border-radius: 4px; }
  select, input[type=checkbox] { background: rgba(0,0,0,0.2); color: #fff; border: 1px solid var(--glass-border); padding: 0.4rem; border-radius: 6px; font-family: 'Inter'; }
  
  .card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 1rem; }
  .card { background: rgba(0,0,0,0.2); border: 1px solid var(--glass-border); border-radius: 12px; padding: 1rem; display: flex; flex-direction: column; gap: 0.5rem; transition: 0.3s; }
  .card.off { opacity: 0.5; }
  .card-header { display: flex; justify-content: space-between; align-items: center; }
  .card-title { font-weight: 600; font-size: 0.95rem; display: flex; align-items: center; gap: 0.5rem; }
  .status-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--danger); }
  .on .status-dot { background: var(--success); box-shadow: 0 0 8px var(--success); }
  .card-detail { font-size: 0.75rem; color: var(--text-dim); font-family: monospace; }
  
  .switch { position: relative; display: inline-block; width: 36px; height: 20px; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider { position: absolute; cursor: pointer; top: 0; left: 0; right: 0; bottom: 0; background-color: rgba(255,255,255,0.1); transition: .4s; border-radius: 34px; border: 1px solid var(--glass-border); }
  .slider:before { position: absolute; content: ""; height: 12px; width: 12px; left: 3px; bottom: 3px; background-color: #fff; transition: .4s; border-radius: 50%; }
  input:checked + .slider { background-color: var(--success); border-color: transparent; }
  input:checked + .slider:before { transform: translateX(16px); }
  
  .hide { display: none !important; }
  
  .events { max-height: 200px; overflow-y: auto; }
  .events div { padding: 4px 0; border-bottom: 1px solid rgba(255,255,255,0.05); }
</style>
</head>
<body>

<header>
  <h1>Home Sync <span>v2.0</span></h1>
  <div class="mode-toggle">
    <button id="btn-theatre" class="mode-btn active" onclick="api('music/off')">🎬 Theatre</button>
    <button id="btn-music" class="mode-btn" onclick="api('music/on')">🎵 Music</button>
  </div>
</header>

<div class="dashboard-grid">
  
  <div class="main-column">
    
    <div id="music-panel" class="panel hide">
      <div class="led-preview-wrapper">
        <div class="led-preview" id="led-preview-bar"></div>
      </div>
      
      <div style="display: grid; grid-template-columns: 2fr 1fr; gap: 1.5rem;">
        <div>
          <div class="section-title">LedFx Effects</div>
          <div class="fx-grid" id="fx-grid"></div>
        </div>
        <div>
          <div class="section-title">Settings</div>
          <div class="settings-list" id="settings-list"></div>
        </div>
      </div>
    </div>
    
    <div id="theatre-panel" class="panel">
      <div class="section-title">Scenes</div>
      <div class="chips" id="scene-chips" style="display:flex; gap:0.5rem; flex-wrap:wrap;"></div>
      <div style="margin-top: 1.5rem; display: flex; gap: 1rem;">
        <button onclick="api('snapshot')">📸 Save Snapshot</button>
        <button onclick="api('restore')">↩ Restore</button>
      </div>
    </div>
    
    <div class="panel">
      <div class="section-title">Devices</div>
      <div class="card-grid" id="device-grid"></div>
    </div>
    
  </div>
  
  <div class="side-column">
    <div class="panel">
      <div class="section-title">Status</div>
      <div style="font-size: 0.8rem; color: var(--text-dim);" id="status-text">Connecting...</div>
      
      <div class="section-title" style="margin-top:1.5rem;">Events</div>
      <div class="events" id="events-list" style="font-size:0.75rem; color:var(--text-dim);"></div>
      
      <div style="margin-top:2rem;">
        <button class="danger" style="width:100%;" onclick="api('restart')">Restart Hub</button>
      </div>
    </div>
  </div>

</div>

<script>
  let state = {};
  
  async function api(path, data = null) {
    const opts = { method: 'POST' };
    if (data) {
      opts.headers = { 'Content-Type': 'application/json' };
      opts.body = JSON.stringify(data);
    }
    await fetch('/api/' + path, opts);
    poll();
  }
  
  async function poll() {
    try {
      const r = await fetch('/api/devices');
      state = await r.json();
      render();
      document.getElementById('status-text').innerHTML = `Live • ${state.hub.uptime_s}s uptime<br>Cycle: ${state.cycle_ms}ms`;
      document.getElementById('status-text').style.color = 'var(--success)';
    } catch(e) {
      document.getElementById('status-text').innerText = 'Offline';
      document.getElementById('status-text').style.color = 'var(--danger)';
    }
  }
  
  function updateSetting(key, val) {
    const payload = {};
    payload[key] = val;
    api('music/setting', payload);
  }
  
  function render() {
    const isMusic = state.music;
    document.getElementById('btn-theatre').className = isMusic ? 'mode-btn' : 'mode-btn active';
    document.getElementById('btn-music').className = isMusic ? 'mode-btn active-music' : 'mode-btn';
    
    document.getElementById('music-panel').className = isMusic ? 'panel' : 'panel hide';
    document.getElementById('theatre-panel').className = isMusic ? 'panel hide' : 'panel';
    
    if (isMusic) {
      let fxHtml = '';
      const currentFx = state.music_fx;
      for (const fx of state.music_effects.sort()) {
        const act = fx === currentFx ? 'active' : '';
        fxHtml += `<button class="fx-btn ${act}" onclick="api('music/effect', {effect:'${fx}'})">${fx}</button>`;
      }
      document.getElementById('fx-grid').innerHTML = fxHtml;
      
      let setHtml = '';
      const schema = state.music_settings.schema || {};
      const vals = state.music_settings.values || {};
      
      for (const [k, meta] of Object.entries(schema)) {
        let val = vals[k] !== undefined ? vals[k] : meta.default;
        
        setHtml += `<div class="setting-item">
          <div class="setting-header"><span>${meta.description}</span><span class="setting-val" id="val-${k}">${val}</span></div>`;
          
        if (typeof val === 'boolean') {
           const checked = val ? 'checked' : '';
           setHtml += `<label class="switch"><input type="checkbox" ${checked} onchange="updateSetting('${k}', this.checked)"><span class="slider"></span></label>`;
        } else if (typeof val === 'number') {
           const step = val > 10 ? 1 : (val > 1 ? 0.1 : 0.01);
           const max = val > 10 ? 255 : (val > 1 ? 10 : 1.0);
           setHtml += `<input type="range" min="0" max="${max}" step="${step}" value="${val}" oninput="document.getElementById('val-${k}').innerText=this.value" onchange="updateSetting('${k}', parseFloat(this.value))">`;
        } else if (typeof val === 'string' && val.startsWith('#')) {
           setHtml += `<input type="color" value="${val}" onchange="updateSetting('${k}', this.value)">`;
        } else if (typeof val === 'string') {
           setHtml += `<input type="text" value="${val}" onchange="updateSetting('${k}', this.value)" style="width:100%; background:rgba(0,0,0,0.2); border:1px solid var(--glass-border); color:#fff; padding:4px; border-radius:4px;">`;
        }
        setHtml += `</div>`;
      }
      if(Object.keys(schema).length === 0) setHtml = '<div style="color:var(--text-dim); font-size:0.8rem;">No settings for this effect</div>';
      document.getElementById('settings-list').innerHTML = setHtml;
    }
    
    let scHtml = '';
    for (const sc of state.scenes) {
      scHtml += `<button onclick="api('scene/${encodeURIComponent(sc)}')">${sc}</button>`;
    }
    document.getElementById('scene-chips').innerHTML = scHtml;
    
    let devHtml = '';
    for (const d of state.devices) {
      const cls = d.on ? 'card on' : 'card off';
      devHtml += `
      <div class="${cls}">
        <div class="card-header">
          <div class="card-title"><div class="status-dot"></div> ${d.name}</div>
          <button onclick="api('blink/${encodeURIComponent(d.key)}')">Blink</button>
        </div>
        <div class="card-detail">${d.kind} • ${d.host}</div>
        <label style="display:flex; align-items:center; gap:0.5rem; font-size:0.75rem; color:var(--text-dim); margin-top:0.5rem; cursor:pointer;">
          <input type="checkbox" ${d.enabled ? 'checked' : ''} onchange="api('light/${encodeURIComponent(d.key)}/' + (this.checked?'1':'0'))">
          Sync in Theatre
        </label>
      </div>`;
    }
    document.getElementById('device-grid').innerHTML = devHtml;
    
    document.getElementById('events-list').innerHTML = state.events.map(e => `<div>${e}</div>`).join('');
  }
  
  setInterval(poll, 1500);
  poll();
</script>
</body>
</html>"""

with open(r'd:\New folder (2)\home-sync\hub\webui.py', 'r', encoding='utf-8') as f:
    content = f.read()

idx = content.find('PAGE = r"""')
if idx != -1:
    new_content = content[:idx] + 'PAGE = r"""\n' + NEW_PAGE + '"""\n'
    with open(r'd:\New folder (2)\home-sync\hub\webui.py', 'w', encoding='utf-8') as f:
        f.write(new_content)
    print("UI updated successfully")
else:
    print("Could not find PAGE definition")
