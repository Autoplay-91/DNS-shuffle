const socket = io();

const PROVIDER_COLORS = {
    'Cloudflare':   { bg: '#f6821f', letter: 'CF' },
    'Google DNS':   { bg: '#4285f4', letter: 'G' },
    'Quad9':        { bg: '#1976d2', letter: 'Q9' },
    'OpenDNS':      { bg: '#0070c0', letter: 'OD' },
    'AdGuard DNS':  { bg: '#67b279', letter: 'AG' },
    'NextDNS':      { bg: '#e44b23', letter: 'NX' },
    'Comodo DNS':   { bg: '#d71920', letter: 'CD' },
    'Level3':       { bg: '#8a2be2', letter: 'L3' },
};

const LINE_COLORS = [
    { border: '#f6821f', fill: 'rgba(246, 130, 31, 0.06)' },
    { border: '#4285f4', fill: 'rgba(66, 133, 244, 0.06)' },
    { border: '#1976d2', fill: 'rgba(25, 118, 210, 0.06)' },
    { border: '#0070c0', fill: 'rgba(0, 112, 192, 0.06)' },
    { border: '#67b279', fill: 'rgba(103, 178, 121, 0.06)' },
    { border: '#e44b23', fill: 'rgba(228, 75, 35, 0.06)' },
    { border: '#d71920', fill: 'rgba(215, 25, 32, 0.06)' },
    { border: '#8a2be2', fill: 'rgba(138, 43, 226, 0.06)' },
];

let dnsChart = null;
let customChart = null;
let overlayChart = null;
let chartNames = [];
let chartData = {};
let selectedClient = null;
let clients = [];

function initChart() {
    const ctx = document.getElementById('dns-chart').getContext('2d');
    dnsChart = new Chart(ctx, {
        type: 'line',
        data: { labels: [], datasets: [] },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 400 },
            layout: { padding: { top: 4, right: 16, bottom: 0, left: 0 } },
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: {
                    display: true, position: 'top',
                    labels: { color: '#6b7094', font: { family: 'Inter', size: 11, weight: '500' }, boxWidth: 14, boxHeight: 2, padding: 16 }
                },
                tooltip: {
                    backgroundColor: 'rgba(15, 17, 30, 0.95)',
                    titleFont: { family: 'Inter', size: 12, weight: '600' },
                    bodyFont: { family: 'JetBrains Mono', size: 11 },
                    borderColor: 'rgba(255,255,255,0.08)', borderWidth: 1, padding: 12, cornerRadius: 8,
                    displayColors: true, boxPadding: 4,
                    callbacks: { label: (ctx) => { const v = ctx.parsed.y; return ` ${ctx.dataset.label}: ${v !== null ? v + ' ms' : 'N/A'}`; } }
                }
            },
            scales: {
                x: { ticks: { color: '#3d4063', font: { family: 'Inter', size: 10 }, maxRotation: 0, maxTicksLimit: 10, padding: 6 }, grid: { display: false }, border: { display: false } },
                y: { beginAtZero: true, ticks: { color: '#3d4063', font: { family: 'JetBrains Mono', size: 10 }, callback: (v) => v + 'ms', padding: 8 }, grid: { color: 'rgba(255,255,255,0.03)', lineWidth: 1 }, border: { display: false } }
            }
        }
    });
}

function initCustomChart() {
    const ctx = document.getElementById('custom-chart').getContext('2d');
    customChart = new Chart(ctx, {
        type: 'bar',
        data: { labels: [], datasets: [{ label: 'Response Time (ms)', data: [], backgroundColor: [], borderRadius: 6, borderSkipped: false, barThickness: 24 }] },
        options: {
            responsive: true, maintainAspectRatio: false, animation: { duration: 400 },
            layout: { padding: { top: 10, right: 12, bottom: 0, left: 0 } },
            plugins: { legend: { display: false }, tooltip: { backgroundColor: 'rgba(15, 17, 30, 0.95)', titleFont: { family: 'Inter', size: 12, weight: '600' }, bodyFont: { family: 'JetBrains Mono', size: 11 }, borderColor: 'rgba(255,255,255,0.08)', borderWidth: 1, padding: 12, cornerRadius: 8 } },
            scales: {
                x: { ticks: { color: '#6b7094', font: { family: 'Inter', size: 10, weight: '500' } }, grid: { display: false }, border: { display: false } },
                y: { beginAtZero: true, ticks: { color: '#3d4063', font: { family: 'JetBrains Mono', size: 10 }, callback: (v) => v + 'ms', padding: 8 }, grid: { color: 'rgba(255,255,255,0.03)', lineWidth: 1 }, border: { display: false } }
            }
        }
    });
}

function getTimeClass(ms) {
    if (ms === null) return 'time-unreachable';
    if (ms < 50) return 'time-fast';
    if (ms < 150) return 'time-medium';
    return 'time-slow';
}

function getStatusClass(status) {
    if (status === 'ok') return 'status-ok';
    if (status === 'timeout') return 'status-timeout';
    return 'status-error';
}

function getStatusLabel(status) {
    return { 'ok': 'OK', 'timeout': 'Timeout', 'no_answer': 'No Answer', 'nxdomain': 'NXDOMAIN', 'error': 'Error' }[status] || status;
}

function formatTime(iso) {
    if (!iso) return '--';
    return new Date(iso).toLocaleTimeString();
}

function barColor(ms) {
    if (ms === null) return 'rgba(61, 64, 99, 0.4)';
    if (ms < 50) return 'rgba(52, 211, 153, 0.7)';
    if (ms < 150) return 'rgba(251, 191, 36, 0.7)';
    return 'rgba(248, 113, 113, 0.7)';
}

function updateLineChart(history, latestResults) {
    if (!latestResults || latestResults.length === 0) return;
    const names = latestResults.map(r => r.name);
    const maxPoints = 120;

    if (JSON.stringify(names) !== JSON.stringify(chartNames)) {
        chartNames = names;
        chartData = {};
        names.forEach(name => { chartData[name] = []; });
        dnsChart.data.labels = [];
        dnsChart.data.datasets = names.map((name, i) => ({
            label: name, data: chartData[name],
            borderColor: LINE_COLORS[i].border, backgroundColor: LINE_COLORS[i].fill,
            borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0.35, fill: true, spanGaps: true,
        }));
        const points = (history || []).slice(-maxPoints);
        points.forEach(h => {
            const t = new Date(h.time);
            dnsChart.data.labels.push(t.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
            names.forEach(name => { chartData[name].push(h.results[name] ?? null); });
        });
        dnsChart.update('none');
        return;
    }

    const latestTime = history && history.length > 0 ? history[history.length - 1] : null;
    if (!latestTime) return;
    const label = new Date(latestTime.time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    dnsChart.data.labels.push(label);
    names.forEach(name => { chartData[name].push(latestTime.results[name] ?? null); });
    if (dnsChart.data.labels.length > maxPoints) {
        dnsChart.data.labels.shift();
        names.forEach(name => { chartData[name].shift(); });
    }
    dnsChart.update('none');
}

function updateTable(results) {
    const tbody = document.getElementById('dns-tbody');
    tbody.innerHTML = results.map(r => {
        const pc = PROVIDER_COLORS[r.name] || { bg: '#666', letter: '??' };
        const timeClass = getTimeClass(r.response_time);
        const statusClass = getStatusClass(r.status);
        const statusLabel = getStatusLabel(r.status);
        const timeDisplay = r.response_time !== null ? r.response_time.toFixed(1) : '--';
        return `
            <tr>
                <td><div class="provider-cell"><div class="provider-icon" style="background:${pc.bg}">${pc.letter}</div>${r.name}</div></td>
                <td><span class="ip-cell">${r.primary}</span></td>
                <td><span class="ip-cell">${r.secondary}</span></td>
                <td><span class="time-cell ${timeClass}">${timeDisplay} ms</span></td>
                <td><span class="status-badge ${statusClass}">${statusLabel}</span></td>
                <td><span class="region-text">${r.region}</span></td>
                <td><button class="btn-switch" onclick="switchDns('${r.name}', '${r.primary}', '${r.secondary}')">Switch</button></td>
            </tr>`;
    }).join('');
}

function updateClientsList(clientsList) {
    clients = clientsList || [];
    const container = document.getElementById('clients-list');

    if (clients.length === 0) {
        container.innerHTML = '<div class="client-empty">No agents connected yet<br>Click "Agent Guide" for setup instructions</div>';
        selectedClient = null;
        return;
    }

    if (!selectedClient || !clients.find(c => c.key === selectedClient)) {
        const firstOnline = clients.find(c => c.online);
        selectedClient = firstOnline ? firstOnline.key : clients[0].key;
    }

    container.innerHTML = clients.map(c => {
        const isOnline = c.online;
        const isSelected = c.key === selectedClient;
        const dotClass = isOnline ? 'online' : 'offline';
        const statusBadge = isOnline ? '<span class="client-status-badge online">Online</span>' : '<span class="client-status-badge offline">Offline</span>';

        let actions = '';
        if (isOnline) {
            actions = `
                <button class="client-btn ${isSelected ? 'client-btn selected' : 'client-btn-primary'}" onclick="selectClient('${c.key}')">
                    ${isSelected ? 'Selected' : 'Target'}
                </button>
                <button class="client-btn client-btn-danger" onclick="stopAgent('${c.ip}', ${c.port})">Stop</button>
            `;
        } else {
            actions = `
                <button class="client-btn client-btn-danger" onclick="removeClient('${c.key}')">Remove</button>
            `;
        }

        return `
            <div class="client-card">
                <div class="client-card-header">
                    <div class="client-card-left">
                        <div class="client-dot ${dotClass}"></div>
                        <span class="client-name">${c.hostname}</span>
                        <span class="client-ip">${c.ip}:${c.port}</span>
                    </div>
                    ${statusBadge}
                </div>
                <div class="client-card-actions">${actions}</div>
            </div>`;
    }).join('');
}

function selectClient(key) {
    selectedClient = key;
    const c = clients.find(cl => cl.key === key);
    if (c) showNotification(`Target: ${c.hostname} (${c.ip})`, 'info');
    updateClientsList(clients);
}

function updateActivityLog(log) {
    const container = document.getElementById('activity-log');
    if (!log || log.length === 0) {
        container.innerHTML = '<div class="empty-log">No activity yet<br>Changes will appear here</div>';
        return;
    }
    container.innerHTML = log.map(entry => {
        const cls = entry.error ? 'error' : 'success';
        const msg = entry.error
            ? `Failed: <span class="dns-name">${entry.dns}</span> (${entry.ip})`
            : `<span class="dns-name">${entry.dns}</span> (${entry.ip})`;
        const reason = entry.reason ? `<span class="reason"> &middot; ${entry.reason}</span>` : '';
        return `<div class="log-entry ${cls}"><div class="log-time">${formatTime(entry.time)}</div><div class="log-message">${msg}${reason}</div></div>`;
    }).join('');
}

function showNotification(message, type) {
    const el = document.getElementById('notification');
    el.textContent = message;
    el.className = `notification ${type}`;
    setTimeout(() => { el.className = 'notification hidden'; }, 4000);
}

async function switchDns(name, primary, secondary) {
    if (!selectedClient) {
        showNotification('No client selected. Add and select a client first.', 'error');
        return;
    }
    const c = clients.find(cl => cl.key === selectedClient);
    if (!c || !c.online) {
        showNotification('Selected client is offline', 'error');
        return;
    }
    try {
        const resp = await fetch('/api/switch-dns', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, primary, secondary, target_ip: c.ip, target_port: c.port })
        });
        const data = await resp.json();
        if (data.success) {
            showNotification(`Switched to ${name} on ${c.hostname}`, 'success');
        } else {
            showNotification(`Failed: ${data.error || data.detail?.error || 'Unknown'}`, 'error');
        }
    } catch (e) {
        showNotification('Request failed', 'error');
    }
}

async function toggleAuto(auto) {
    try {
        await fetch('/api/toggle-auto', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ auto }) });
    } catch (e) { console.error('Toggle failed', e); }
}

async function stopAgent(ip, port) {
    try {
        await fetch('/api/agent/stop', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ip, port }) });
        showNotification(`Stop signal sent to ${ip}`, 'info');
    } catch (e) { showNotification('Failed to stop agent', 'error'); }
}

async function removeClient(key) {
    try {
        await fetch('/api/agent/remove', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ key }) });
        showNotification('Client removed', 'info');
    } catch (e) { showNotification('Failed to remove client', 'error'); }
}

function showAgentGuide() {
    const serverHost = window.location.hostname;
    document.getElementById('guide-install-cmd').textContent = `curl -s http://${serverHost}:3300/api/agent/install-script | bash`;
    document.getElementById('guide-uninstall-cmd').textContent = `curl -s http://${serverHost}:3300/api/agent/uninstall-script | bash`;
    document.getElementById('guide-manual-start-cmd').textContent = 'python3 /opt/dns-shuffle-agent/agent.py &';
    document.getElementById('guide-stop-cmd').textContent = 'systemctl --user stop dns-shuffle-agent';
    document.getElementById('guide-enable-cmd').textContent = 'systemctl --user enable dns-shuffle-agent';
    document.getElementById('guide-disable-cmd').textContent = 'systemctl --user disable dns-shuffle-agent';
    document.getElementById('guide-logs-cmd').textContent = 'journalctl --user -u dns-shuffle-agent -f';
    document.getElementById('agent-guide-modal').classList.remove('hidden');
}

function closeAgentGuide(e) {
    if (!e || e.target === document.getElementById('agent-guide-modal')) {
        document.getElementById('agent-guide-modal').classList.add('hidden');
    }
}

function copyGuideCmd(id) {
    const text = document.getElementById(id).textContent;
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(() => {
            showNotification('Copied to clipboard', 'success');
        }).catch(() => {
            fallbackCopy(text);
        });
    } else {
        fallbackCopy(text);
    }
}

function fallbackCopy(text) {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.select();
    try {
        document.execCommand('copy');
        showNotification('Copied to clipboard', 'success');
    } catch (e) {
        showNotification('Copy failed — select and copy manually', 'error');
    }
    document.body.removeChild(ta);
}

async function runCustomTest() {
    const input = document.getElementById('custom-domain');
    const btn = document.getElementById('btn-run-test');
    let domain = input.value.trim();
    if (!domain) { showNotification('Enter a domain to test', 'error'); return; }
    const urlMatch = domain.match(/^https?:\/\/([^\/]+)/);
    if (urlMatch) domain = urlMatch[1];

    btn.disabled = true; btn.textContent = 'Testing...';
    document.getElementById('custom-results').innerHTML = '<div class="custom-empty">Testing all DNS servers against <strong>' + domain + '</strong>...</div>';

    try {
        const resp = await fetch('/api/test-domain', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ domain }) });
        const data = await resp.json();
        if (data.error) { showNotification(data.error, 'error'); return; }

        const results = data.results || [];
        customChart.data.labels = results.map(r => r.name);
        customChart.data.datasets[0].data = results.map(r => r.response_time);
        customChart.data.datasets[0].backgroundColor = results.map(r => barColor(r.response_time));
        customChart.update();

        const container = document.getElementById('custom-results');
        container.innerHTML = results.map(r => {
            const pc = PROVIDER_COLORS[r.name] || { bg: '#666', letter: '??' };
            const timeClass = getTimeClass(r.response_time);
            const timeDisplay = r.response_time !== null ? r.response_time.toFixed(1) : '--';
            return `<div class="custom-result-row"><div class="custom-result-name"><div class="provider-icon" style="background:${pc.bg};width:24px;height:24px;font-size:10px;border-radius:6px">${pc.letter}</div>${r.name}</div><span class="ip-cell custom-result-ip">${r.primary}</span><span class="status-badge ${getStatusClass(r.status)}">${getStatusLabel(r.status)}</span><span class="custom-result-time ${timeClass}">${timeDisplay} ms</span></div>`;
        }).join('');
    } catch (e) { showNotification('Test failed: ' + e.message, 'error'); }
    finally { btn.disabled = false; btn.textContent = 'Test DNS'; }
}

socket.on('dns_update', (data) => {
    const results = data.results || [];
    const history = data.history || [];
    if (results.length > 0) { updateLineChart(history, results); updateTable(results); }

    document.getElementById('last-check').textContent = formatTime(data.last_check);
    document.getElementById('switch-count').textContent = data.switch_count || 0;
    document.getElementById('auto-toggle').checked = data.auto_switch;

    if (data.clients) updateClientsList(data.clients);

    if (data.auto_client && (!selectedClient || !clients.find(c => c.key === selectedClient))) {
        selectedClient = data.auto_client;
        const c = clients.find(cl => cl.key === selectedClient);
        if (c) showNotification(`Auto-targeted: ${c.hostname} (${c.ip})`, 'info');
        updateClientsList(clients);
    }
});

socket.on('clients_update', (data) => { updateClientsList(data.clients); });

socket.on('switch_event', (data) => {
    document.getElementById('switch-count').textContent = data.switch_count || 0;
    if (data.success) { showNotification(`Switched to ${data.entry.dns}`, 'success'); }
    else { showNotification(`Switch failed: ${data.entry.error || 'Unknown'}`, 'error'); }
});

socket.on('config_update', (data) => { document.getElementById('auto-toggle').checked = data.auto_switch; });

document.getElementById('auto-toggle').addEventListener('change', (e) => { toggleAuto(e.target.checked); });
document.getElementById('custom-domain').addEventListener('keydown', (e) => { if (e.key === 'Enter') runCustomTest(); });

initChart();
initCustomChart();

fetch('/api/dns-results').then(r => r.json()).then(data => {
    if (data.results && data.results.length > 0) {
        updateLineChart(data.history || [], data.results);
        updateTable(data.results);
    }
    document.getElementById('last-check').textContent = formatTime(data.last_check);
    document.getElementById('switch-count').textContent = data.switch_count || 0;
    document.getElementById('auto-toggle').checked = data.auto_switch;
    if (data.clients) updateClientsList(data.clients);
}).catch(e => console.error('Initial fetch failed', e));

async function openOverlay() {
    document.getElementById('overlay').classList.remove('hidden');
    if (!overlayChart) {
        const ctx = document.getElementById('overlay-chart').getContext('2d');
        overlayChart = new Chart(ctx, {
            type: 'line', data: { labels: [], datasets: [] },
            options: {
                responsive: true, maintainAspectRatio: false, animation: { duration: 500 },
                layout: { padding: { top: 4, right: 16, bottom: 0, left: 0 } },
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { display: true, position: 'top', labels: { color: '#6b7094', font: { family: 'Inter', size: 11, weight: '500' }, boxWidth: 14, boxHeight: 2, padding: 16 } },
                    tooltip: { backgroundColor: 'rgba(15, 17, 30, 0.95)', titleFont: { family: 'Inter', size: 12, weight: '600' }, bodyFont: { family: 'JetBrains Mono', size: 11 }, borderColor: 'rgba(255,255,255,0.08)', borderWidth: 1, padding: 12, cornerRadius: 8, displayColors: true, boxPadding: 4, callbacks: { label: (ctx) => { const v = ctx.parsed.y; return ` ${ctx.dataset.label}: ${v !== null ? v + ' ms' : 'N/A'}`; } } }
                },
                scales: {
                    x: { ticks: { color: '#3d4063', font: { family: 'Inter', size: 10 }, maxRotation: 0, maxTicksLimit: 20, padding: 6 }, grid: { display: false }, border: { display: false } },
                    y: { beginAtZero: true, ticks: { color: '#3d4063', font: { family: 'JetBrains Mono', size: 10 }, callback: (v) => v + 'ms', padding: 8 }, grid: { color: 'rgba(255,255,255,0.03)', lineWidth: 1 }, border: { display: false } }
                }
            }
        });
    }
    try {
        const resp = await fetch('/api/history-24h');
        const data = await resp.json();
        const history = data.history || [];
        if (history.length === 0) { overlayChart.data.labels = []; overlayChart.data.datasets = []; overlayChart.update(); return; }
        const allNames = [...new Set(history.flatMap(h => Object.keys(h.results)))];
        const labels = [];
        const datasets = allNames.map((name, i) => ({ label: name, data: [], borderColor: LINE_COLORS[i % LINE_COLORS.length].border, backgroundColor: LINE_COLORS[i % LINE_COLORS.length].fill, borderWidth: 1.5, pointRadius: 0, pointHoverRadius: 3, tension: 0.35, fill: true, spanGaps: true }));
        history.forEach(h => { const t = new Date(h.time); labels.push(t.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })); allNames.forEach((name, i) => { datasets[i].data.push(h.results[name] ?? null); }); });
        overlayChart.data.labels = labels; overlayChart.data.datasets = datasets; overlayChart.update();
    } catch (e) { console.error('Failed to load 24h history', e); }
}

function closeOverlay(e) { if (!e || e.target === document.getElementById('overlay')) document.getElementById('overlay').classList.add('hidden'); }
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeOverlay(); closeAgentGuide(); } });
