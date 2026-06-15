const API_URL = '';

// State
let currentPage = 'home';
let currentConversationId = null;
let selectedFiles = [];
let editingConfigId = null;

// Navigation
function navigateTo(page, data = null) {
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    
    const pageEl = document.getElementById(`page-${page}`);
    const navEl = document.querySelector(`[data-page="${page}"]`);
    
    if (pageEl) pageEl.classList.add('active');
    if (navEl) navEl.classList.add('active');
    
    currentPage = page;
    
    if (page === 'settings') {
        cancelEdit();
        loadConfigs();
    }
    if (page === 'history') loadHistory();
    if (page === 'new-chat') loadModelsForNewChat();
    if (page === 'chat' && data) openChat(data);
    if (page === 'chat' && currentConversationId) {
        loadChatModelSelector(currentConversationId);
    }
}

// Navigation clicks
document.querySelectorAll('.nav-item').forEach(item => {
    item.addEventListener('click', (e) => {
        e.preventDefault();
        navigateTo(item.dataset.page);
    });
});

// Toast
function showToast(message, type = 'success') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    
    toast.addEventListener('click', async () => {
        try {
            await navigator.clipboard.writeText(message);
            toast.classList.add('copied');
            const original = toast.textContent;
            toast.textContent = 'Copiado!';
            setTimeout(() => {
                toast.textContent = original;
                toast.classList.remove('copied');
            }, 1200);
        } catch (e) {
            const range = document.createRange();
            range.selectNodeContents(toast);
            const sel = window.getSelection();
            sel.removeAllRanges();
            sel.addRange(range);
        }
    });
    
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 5000);
}

// Password toggle
function togglePassword(inputId) {
    const input = document.getElementById(inputId);
    input.type = input.type === 'password' ? 'text' : 'password';
}

// ===== API CALLS =====
async function apiGet(endpoint) {
    const res = await fetch(`${API_URL}/api${endpoint}`);
    if (!res.ok) throw new Error(`GET ${endpoint} failed: ${res.status}`);
    return res.json();
}

async function apiPost(endpoint, data) {
    const res = await fetch(`${API_URL}/api${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Erro desconhecido' }));
        throw new Error(err.detail || `POST ${endpoint} failed`);
    }
    return res.json();
}

async function apiPut(endpoint, data) {
    const res = await fetch(`${API_URL}/api${endpoint}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(`PUT ${endpoint} failed: ${res.status}`);
    return res.json();
}

async function apiDelete(endpoint) {
    const res = await fetch(`${API_URL}/api${endpoint}`, { method: 'DELETE' });
    if (!res.ok && res.status !== 204) throw new Error(`DELETE ${endpoint} failed`);
}

async function apiPostRaw(endpoint, data) {
    const res = await fetch(`${API_URL}/api${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: 'Erro desconhecido' }));
        throw new Error(err.detail);
    }
    return res.json();
}

// ===== SETTINGS =====
let detectedModels = [];
let modelDetectionTimeout = null;

function getModelValue() {
    const select = document.getElementById('config-model-select');
    const input = document.getElementById('config-model');
    if (select && select.offsetParent !== null) return select.value;
    if (input && input.offsetParent !== null) return input.value;
    return '';
}

function setModelValue(val) {
    const select = document.getElementById('config-model-select');
    const input = document.getElementById('config-model');
    if (select && select.offsetParent !== null) {
        select.value = val || '';
    } else if (input) {
        input.value = val || '';
    }
}

function renderModelField(models, singleModel) {
    const container = document.getElementById('config-model-container');
    const label = document.getElementById('config-model-label');
    
    if (!models || models.length === 0) {
        label.innerHTML = 'Modelo Principal <span class="hint">(auto-detectado se deixar vazio)</span>';
        container.innerHTML = `<input type="text" id="config-model" placeholder="Ex: gpt-4, gemini-pro...">`;
        return;
    }
    
    if (singleModel) {
        label.innerHTML = 'Modelo Principal <span class="badge badge-success">auto-detectado</span>';
        container.innerHTML = `<input type="text" id="config-model" value="${models[0]}" readonly class="auto-detected">`;
        return;
    }
    
    label.innerHTML = 'Modelo Principal <span class="badge badge-info">' + models.length + ' disponíveis</span>';
    container.innerHTML = `
        <select id="config-model-select">
            <option value="">Selecione um modelo...</option>
            ${models.map(m => `<option value="${m}">${m}</option>`).join('')}
        </select>`;
}

async function detectModels() {
    const provider = document.getElementById('config-provider').value;
    const apiKey = document.getElementById('config-apikey').value;
    const baseUrl = document.getElementById('config-baseurl')?.value || '';
    
    if (!provider || !apiKey || apiKey.length < 5) return;
    
    const container = document.getElementById('config-model-container');
    const currentVal = getModelValue();
    
    container.innerHTML = `
        <div class="model-loading">
            <svg class="spinner" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/>
                <line x1="4.93" y1="4.93" x2="7.76" y2="7.76"/><line x1="16.24" y1="16.24" x2="19.07" y2="19.07"/>
                <line x1="2" y1="12" x2="6" y2="12"/><line x1="18" y1="12" x2="22" y2="12"/>
                <line x1="4.93" y1="19.07" x2="7.76" y2="16.24"/><line x1="16.24" y1="7.76" x2="19.07" y2="4.93"/>
            </svg>
            Detectando modelos disponíveis...
        </div>`;
    
    try {
        const params = new URLSearchParams({ api_key: apiKey });
        if (baseUrl) params.append('base_url', baseUrl);
        
        const result = await apiGet(`/providers/${provider}/models?${params.toString()}`);
        
        if (result.error && (!result.models || result.models.length === 0)) {
            renderModelField([], false);
            document.getElementById('config-model').value = currentVal;
            document.getElementById('config-model').placeholder = `Erro: ${result.error} — digite manualmente`;
            return;
        }
        
        detectedModels = result.models || [];
        renderModelField(detectedModels, result.single_model);
        
        if (currentVal && detectedModels.includes(currentVal)) {
            setModelValue(currentVal);
        }
    } catch (err) {
        renderModelField([], false);
        document.getElementById('config-model').placeholder = 'Erro ao detectar — digite manualmente';
    }
}

document.getElementById('config-provider').addEventListener('change', (e) => {
    const provider = e.target.value;
    document.getElementById('base-url-group').style.display = provider === 'openai_compatible' ? 'block' : 'none';
    
    const apiKey = document.getElementById('config-apikey').value;
    if (apiKey && apiKey.length >= 5) {
        detectModels();
    } else {
        renderModelField([], false);
    }
});

document.getElementById('config-apikey').addEventListener('blur', () => {
    clearTimeout(modelDetectionTimeout);
    modelDetectionTimeout = setTimeout(detectModels, 300);
});

document.getElementById('config-apikey').addEventListener('input', () => {
    clearTimeout(modelDetectionTimeout);
    const apiKey = document.getElementById('config-apikey').value;
    if (apiKey.length >= 15) {
        modelDetectionTimeout = setTimeout(detectModels, 800);
    }
});

document.getElementById('config-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const provider = document.getElementById('config-provider').value;
    const apiKey = document.getElementById('config-apikey').value;
    const modelName = getModelValue();
    
    if (!provider) {
        showToast('Selecione um Provedor', 'error');
        return;
    }
    
    if (!apiKey) {
        showToast('Preencha a API Key', 'error');
        return;
    }
    
    const data = {
        name: document.getElementById('config-name').value,
        provider: provider,
        model_name: modelName || '',
        embedding_model: document.getElementById('config-embedding').value || '',
        embedding_provider: document.getElementById('config-embedding-provider').value,
        response_delay: parseInt(document.getElementById('config-delay').value) || 1000,
        api_key: apiKey,
    };
    
    const baseUrl = document.getElementById('config-baseurl').value;
    if (baseUrl) data.base_url = baseUrl;
    
    try {
        if (editingConfigId) {
            await apiPut(`/model-configs/${editingConfigId}`, data);
            showToast('Provider atualizado!');
            cancelEdit();
        } else {
            data.api_key = apiKey;
            const result = await apiPost('/model-configs', data);
            showToast('Provider criado!');
        }
        document.getElementById('config-form').reset();
        renderModelField([], false);
        loadConfigs();
    } catch (err) {
        showToast(err.message, 'error');
    }
});

async function loadConfigs() {
    try {
        const configs = await apiGet('/model-configs');
        const list = document.getElementById('configs-list');
        
        if (configs.length === 0) {
            list.innerHTML = '<p class="empty-state">Nenhuma configuração encontrada</p>';
            return;
        }
        
        list.innerHTML = configs.map(c => `
            <div class="config-card ${c.is_default ? 'default' : ''}">
                <div class="config-card-header">
                    <span class="config-card-title">${c.name}</span>
                    <span class="config-card-provider">${c.provider}</span>
                </div>
                <div class="config-card-details">
                    Modelo: ${c.model_name} | Embedding: ${c.embedding_model || 'Padrão'}<br>
                    Status: <span class="badge ${c.is_active ? 'badge-success' : 'badge-error'}">${c.is_active ? 'Ativo' : 'Inativo'}</span>
                    ${c.is_default ? '<span class="badge badge-info">Padrão</span>' : ''}
                </div>
                <div class="config-card-actions">
                    <button class="btn btn-sm btn-secondary" onclick="testConfig(${c.id})">Testar</button>
                    <button class="btn btn-sm btn-ghost" onclick="editConfig(${c.id})">Editar</button>
                    <button class="btn btn-sm btn-ghost" onclick="setDefaultConfig(${c.id})">Padrão</button>
                    <button class="btn btn-sm btn-danger" onclick="deleteConfig(${c.id})">Excluir</button>
                </div>
            </div>
        `).join('');
    } catch (err) {
        showToast('Erro ao carregar configurações: ' + err.message, 'error');
    }
}

async function testConfig(id) {
    const btn = event.target.closest('button');
    const originalText = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<svg class="spinner" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/></svg> Testando...';
    
    try {
        const result = await apiPost(`/model-configs/${id}/test`, {});
        if (result.success) {
            showToast(`${result.message} (${result.latency?.toFixed(2)}s)`, 'success');
        } else {
            showToast(`Falha: ${result.message}`, 'error');
        }
    } catch (err) {
        showToast('Erro no teste: ' + err.message, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = originalText;
    }
}

async function testConfigForm() {
    const provider = document.getElementById('config-provider').value;
    const apiKey = document.getElementById('config-apikey').value;
    const model = getModelValue();
    const baseUrl = document.getElementById('config-baseurl').value;
    
    if (!provider || !apiKey) {
        showToast('Preencha Provedor e API Key para testar', 'error');
        return;
    }
    
    const btn = document.getElementById('test-api-btn');
    const originalText = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<svg class="spinner" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/></svg> Testando...';
    
    try {
        const result = await apiPost('/model-configs/test', {
            provider,
            api_key: apiKey,
            model_name: model || '',
            base_url: baseUrl || null,
        });
        if (result.success) {
            showToast(`${result.message} (${result.latency?.toFixed(2)}s)`, 'success');
        } else {
            showToast(`Falha: ${result.message}`, 'error');
        }
    } catch (err) {
        showToast('Erro no teste: ' + err.message, 'error');
    } finally {
        btn.disabled = false;
        btn.innerHTML = originalText;
    }
}

async function deleteConfig(id) {
    if (!confirm('Excluir esta configuração?')) return;
    try {
        await apiDelete(`/model-configs/${id}`);
        showToast('Configuração excluída');
        loadConfigs();
    } catch (err) {
        showToast('Erro ao excluir: ' + err.message, 'error');
    }
}

async function setDefaultConfig(id) {
    try {
        await apiPut(`/model-configs/${id}`, { is_default: true });
        showToast('Configuração padrão definida');
        loadConfigs();
    } catch (err) {
        showToast('Erro: ' + err.message, 'error');
    }
}

async function editConfig(id) {
    try {
        const config = await apiGet(`/model-configs/${id}`);
        document.getElementById('form-title').textContent = 'Editar Provider';
        document.getElementById('config-name').value = config.name;
        document.getElementById('config-provider').value = config.provider;
        document.getElementById('config-apikey').value = config.api_key || '';
        document.getElementById('config-apikey').placeholder = 'Chave salva — digite apenas para alterar';
        document.getElementById('config-embedding').value = config.embedding_model || '';
        document.getElementById('config-embedding-provider').value = config.embedding_provider;
        document.getElementById('config-delay').value = config.response_delay || 1000;
        if (config.base_url) {
            document.getElementById('config-baseurl').value = config.base_url;
            document.getElementById('base-url-group').style.display = 'block';
        }
        
        const label = document.getElementById('config-model-label');
        label.innerHTML = 'Modelo Principal';
        const container = document.getElementById('config-model-container');
        container.innerHTML = `<input type="text" id="config-model" value="${config.model_name || ''}" placeholder="Modelo atual: ${config.model_name || 'nenhum'}">`;
        
        editingConfigId = id;
        document.getElementById('save-btn').innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg> Atualizar Provider';
        document.getElementById('cancel-edit-btn').style.display = 'inline-flex';
    } catch (err) {
        showToast('Erro ao carregar configuração', 'error');
    }
}

function cancelEdit() {
    editingConfigId = null;
    document.getElementById('form-title').textContent = 'Novo Provider';
    document.getElementById('config-form').reset();
    document.getElementById('config-apikey').placeholder = 'sk-...';
    document.getElementById('config-delay').value = 1000;
    document.getElementById('save-btn').innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg> Salvar Provider';
    document.getElementById('cancel-edit-btn').style.display = 'none';
    document.getElementById('base-url-group').style.display = 'none';
    renderModelField([], false);
}

// ===== NEW CHAT =====
async function loadModelsForNewChat() {
    try {
        const configs = await apiGet('/model-configs?active_only=true');
        const select = document.getElementById('chat-model');
        select.innerHTML = '<option value="">Selecione um modelo...</option>' +
            configs.map(c => `<option value="${c.id}">${c.name} (${c.provider})</option>`).join('');
    } catch (err) {
        showToast('Erro ao carregar modelos', 'error');
    }
}

// Drop zone
const dropZone = document.getElementById('drop-zone');
const pdfInput = document.getElementById('pdf-input');

dropZone.addEventListener('click', () => pdfInput.click());
dropZone.addEventListener('dragover', (e) => { e.preventDefault(); dropZone.classList.add('dragover'); });
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
    addFiles(e.dataTransfer.files);
});
pdfInput.addEventListener('change', (e) => addFiles(e.target.files));

function addFiles(files) {
    for (const file of files) {
        if (file.type === 'application/pdf' && !selectedFiles.find(f => f.name === file.name)) {
            selectedFiles.push(file);
        }
    }
    renderFileList();
    updateCreateButton();
}

function renderFileList() {
    const list = document.getElementById('file-list');
    list.innerHTML = selectedFiles.map((f, i) => `
        <div class="file-item">
            <span class="file-item-name">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
                ${f.name}
            </span>
            <button class="file-item-remove" onclick="removeFile(${i})">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
            </button>
        </div>
    `).join('');
}

function removeFile(index) {
    selectedFiles.splice(index, 1);
    renderFileList();
    updateCreateButton();
}

function updateCreateButton() {
    const btn = document.getElementById('create-agent-btn');
    const name = document.getElementById('chat-name').value;
    const model = document.getElementById('chat-model').value;
    btn.disabled = !name || !model || selectedFiles.length === 0;
}

document.getElementById('chat-name').addEventListener('input', updateCreateButton);
document.getElementById('chat-model').addEventListener('change', updateCreateButton);

document.getElementById('new-chat-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const name = document.getElementById('chat-name').value;
    const modelConfigId = parseInt(document.getElementById('chat-model').value);
    
    if (!name || !modelConfigId || selectedFiles.length === 0) {
        showToast('Preencha todos os campos e selecione PDFs', 'error');
        return;
    }
    
    const btn = document.getElementById('create-agent-btn');
    btn.disabled = true;
    btn.innerHTML = '<svg class="spinner" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/><line x1="4.93" y1="4.93" x2="7.76" y2="7.76"/><line x1="16.24" y1="16.24" x2="19.07" y2="19.07"/><line x1="2" y1="12" x2="6" y2="12"/><line x1="18" y1="12" x2="22" y2="12"/><line x1="4.93" y1="19.07" x2="7.76" y2="16.24"/><line x1="16.24" y1="7.76" x2="19.07" y2="4.93"/></svg> Criando...';
    
    try {
        const conversation = await apiPost('/conversations', {
            name,
            model_config_id: modelConfigId,
            pdf_files: selectedFiles.map(f => f.name),
        });
        
        showToast('Agente criado! Enviando documentos...');
        
        const formData = new FormData();
        for (const file of selectedFiles) {
            formData.append('files', file);
        }
        
        const uploadRes = await fetch(`/api/conversations/${conversation.id}/upload`, {
            method: 'POST',
            body: formData,
        });
        
        if (!uploadRes.ok) {
            const errData = await uploadRes.json().catch(() => ({ detail: 'Erro no upload' }));
            throw new Error(errData.detail || 'Erro no upload');
        }
        
        showToast('Documentos enviados! Processando...');
        showProcessingModal(conversation.id);
        
    } catch (err) {
        showToast('Erro ao criar conversa: ' + err.message, 'error');
        btn.disabled = false;
        btn.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg> Criar Agente';
    }
});

// Processing Modal
function showProcessingModal(conversationId) {
    const modal = document.getElementById('processing-modal');
    modal.style.display = 'flex';
    
    const steps = ['upload', 'ocr', 'chunking', 'indexing', 'done'];
    let currentStep = -1;
    let fileCount = selectedFiles.length;
    
    document.getElementById('step-upload-count').textContent = `(${fileCount})`;
    
    function updateStep(stepIndex, statusText) {
        steps.forEach((step, i) => {
            const el = document.querySelector(`[data-step="${step}"]`);
            if (!el) return;
            el.classList.remove('active', 'completed');
            if (i < stepIndex) el.classList.add('completed');
            else if (i === stepIndex) el.classList.add('active');
        });
        
        const progress = stepIndex >= 0 ? ((stepIndex + 1) / steps.length) * 100 : 0;
        document.getElementById('progress-bar').style.width = progress + '%';
        document.getElementById('processing-status').textContent = statusText || '';
    }
    
    updateStep(0, 'Enviando arquivos...');
    
    const stepMap = {
        'upload': 0,
        'ocr': 1,
        'chunking': 2,
        'indexing': 3,
        'done': 4,
    };
    
    let pollCount = 0;
    const maxPolls = 120;
    
    const interval = setInterval(async () => {
        pollCount++;
        if (pollCount > maxPolls) {
            clearInterval(interval);
            document.getElementById('processing-status').textContent = 'Processamento timeout. Verifique os históricos.';
            setTimeout(() => {
                modal.style.display = 'none';
                currentConversationId = conversationId;
                selectedFiles = [];
                navigateTo('chat');
                loadMessages(conversationId);
                loadChatModelSelector(conversationId);
            }, 2000);
            return;
        }
        
        try {
            const job = await apiGet(`/conversations/${conversationId}/processing-job`);
            const stepIdx = stepMap[job.current_step] ?? 0;
            
            if (stepIdx !== currentStep) {
                currentStep = stepIdx;
                const labels = {
                    'upload': 'Enviando arquivos...',
                    'ocr': 'Extraindo texto do PDF...',
                    'chunking': 'Dividindo em chunks semânticos...',
                    'indexing': 'Indexando banco vetorial...',
                    'done': 'Processamento concluído!',
                };
                updateStep(currentStep, labels[job.current_step] || '');
            }
            
            if (job.status === 'completed' || job.status === 'failed') {
                clearInterval(interval);
                
                if (job.status === 'completed') {
                    updateStep(4, 'Processamento concluído!');
                    
                    try {
                        const stats = await apiGet(`/conversations/${conversationId}/stats`);
                        document.getElementById('step-ocr-count').textContent = `(${stats.total_pages} páginas, ${stats.total_chars.toLocaleString()} caracteres)`;
                        document.getElementById('step-chunking-count').textContent = `(${stats.total_chunks} chunks)`;
                        document.getElementById('step-indexing-count').textContent = `(${stats.total_chunks} vetores)`;
                    } catch (e) {}
                } else {
                    document.getElementById('processing-status').textContent = 'Erro: ' + (job.error || 'Falha no processamento');
                }
                
                setTimeout(() => {
                    modal.style.display = 'none';
                    currentConversationId = conversationId;
                    selectedFiles = [];
                    navigateTo('chat');
                    loadMessages(conversationId);
                    loadChatModelSelector(conversationId);
                }, job.status === 'completed' ? 2500 : 3000);
            }
        } catch (err) {
            // Job might not exist yet, keep polling
        }
    }, 1500);
}

// ===== CHAT =====
let currentChatModelConfigId = null;

async function loadChatModelSelector(conversationId) {
    try {
        const [configs, conversation] = await Promise.all([
            apiGet('/model-configs'),
            apiGet(`/conversations/${conversationId}`),
        ]);
        
        const select = document.getElementById('chat-model-select');
        if (!select) return;
        
        if (configs.length === 0) {
            select.innerHTML = '<option value="">Nenhum modelo configurado</option>';
            return;
        }
        
        select.innerHTML = configs.map(c => 
            `<option value="${c.id}" ${c.id === conversation.model_config_id ? 'selected' : ''}>${c.name} (${c.provider})</option>`
        ).join('');
        
        currentChatModelConfigId = conversation.model_config_id;
    } catch (err) {
        console.error('Erro ao carregar modelos:', err);
    }
}

async function switchChatModel(newConfigId) {
    const configId = parseInt(newConfigId);
    if (configId === currentChatModelConfigId) return;
    
    try {
        await apiPut(`/conversations/${currentConversationId}`, { model_config_id: configId });
        currentChatModelConfigId = configId;
        showToast('Modelo da conversa atualizado!');
    } catch (err) {
        showToast('Erro ao trocar modelo: ' + err.message, 'error');
        loadChatModelSelector(currentConversationId);
    }
}

async function loadMessages(conversationId) {
    try {
        const messages = await apiGet(`/conversations/${conversationId}/messages`);
        renderMessages(messages);
    } catch (err) {
        console.error('Error loading messages:', err);
    }
}

function renderMessages(messages) {
    const container = document.getElementById('chat-messages');
    
    if (messages.length === 0) {
        container.innerHTML = `
            <div class="message assistant welcome-message">
                <div class="message-avatar">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="10" rx="2"/><circle cx="12" cy="5" r="2"/><path d="M12 7v4"/></svg>
                </div>
                <div>
                    <div class="message-content">Olá! Como você gostaria de ser chamado(a)?</div>
                </div>
            </div>`;
        return;
    }
    
    container.innerHTML = messages.map(m => `
        <div class="message ${m.role}">
            <div class="message-avatar">
                ${m.role === 'user' ? 
                    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>' :
                    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="10" rx="2"/><circle cx="12" cy="5" r="2"/><path d="M12 7v4"/></svg>'}
            </div>
            <div>
                <div class="message-content">${escapeHtml(m.content)}</div>
                ${m.sources && m.sources.length > 0 ? `
                    <div class="message-sources">
                        Páginas: ${[...new Set(m.sources.map(s => s.page_number).filter(p => p))].join(', ')} utilizada(s)
                        ${m.confidence_score ? `<span class="message-score ${getScoreClass(m.confidence_score)}">${(m.confidence_score * 100).toFixed(0)}%</span>` : ''}
                    </div>
                ` : ''}
            </div>
        </div>
    `).join('');
    
    container.scrollTop = container.scrollHeight;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML.replace(/\n/g, '<br>');
}

function getScoreClass(score) {
    if (score >= 0.8) return 'score-high';
    if (score >= 0.6) return 'score-medium';
    return 'score-low';
}

// Send message
const chatInput = document.getElementById('chat-input');
const sendBtn = document.getElementById('send-btn');

chatInput.addEventListener('input', () => {
    sendBtn.disabled = !chatInput.value.trim() || !currentConversationId;
    chatInput.style.height = 'auto';
    chatInput.style.height = Math.min(chatInput.scrollHeight, 150) + 'px';
});

chatInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});

sendBtn.addEventListener('click', sendMessage);

async function sendMessage() {
    const message = chatInput.value.trim();
    if (!message || !currentConversationId) return;
    
    chatInput.value = '';
    chatInput.style.height = 'auto';
    sendBtn.disabled = true;
    
    const container = document.getElementById('chat-messages');
    const emptyChat = container.querySelector('.empty-chat');
    if (emptyChat) emptyChat.remove();
    
    container.innerHTML += `
        <div class="message user">
            <div class="message-avatar"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg></div>
            <div class="message-content">${escapeHtml(message)}</div>
        </div>
        <div class="message assistant" id="typing-msg">
            <div class="message-avatar"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="10" rx="2"/><circle cx="12" cy="5" r="2"/><path d="M12 7v4"/></svg></div>
            <div class="message-content">
                <div class="typing-indicator">
                    <div class="typing-dot"></div>
                    <div class="typing-dot"></div>
                    <div class="typing-dot"></div>
                </div>
            </div>
        </div>`;
    container.scrollTop = container.scrollHeight;
    
    try {
        const response = await apiPostRaw(`/conversations/${currentConversationId}/chat`, {
            conversation_id: currentConversationId,
            message,
            stream: false,
        });
        
        const responseDelay = response.response_delay || 0;
        
        if (responseDelay > 0) {
            await new Promise(resolve => setTimeout(resolve, responseDelay));
        }
        
        document.getElementById('typing-msg')?.remove();
        
        let scoreHtml = '';
        if (response.confidence_score) {
            const cls = getScoreClass(response.confidence_score);
            scoreHtml = `<span class="message-score ${cls}">${(response.confidence_score * 100).toFixed(0)}%</span>`;
        }
        
        let sourcesHtml = '';
        if (response.sources && response.sources.length > 0) {
            const pages = [...new Set(response.sources.map(s => s.page_number).filter(p => p))];
            sourcesHtml = `<div class="message-sources">Páginas: ${pages.join(', ')} utilizada(s) ${scoreHtml}</div>`;
        }
        
        container.innerHTML += `
            <div class="message assistant">
                <div class="message-avatar"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="10" rx="2"/><circle cx="12" cy="5" r="2"/><path d="M12 7v4"/></svg></div>
                <div>
                    <div class="message-content">${escapeHtml(response.message)}</div>
                    ${sourcesHtml}
                </div>
            </div>`;
        container.scrollTop = container.scrollHeight;
        
        if (response.follow_up) {
            const followUpDelay = 5000 + Math.random() * 2000;
            setTimeout(() => {
                container.innerHTML += `
                    <div class="message assistant follow-up">
                        <div class="message-avatar"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="10" rx="2"/><circle cx="12" cy="5" r="2"/><path d="M12 7v4"/></svg></div>
                        <div>
                            <div class="message-content follow-up-content">${escapeHtml(response.follow_up)}</div>
                        </div>
                    </div>`;
                container.scrollTop = container.scrollHeight;
            }, followUpDelay);
        }
        
    } catch (err) {
        document.getElementById('typing-msg')?.remove();
        showToast('Erro ao enviar mensagem: ' + err.message, 'error');
    }
}

async function openChat(conversationId) {
    currentConversationId = conversationId;
    await Promise.all([
        loadMessages(conversationId),
        loadChatModelSelector(conversationId),
    ]);
}

// ===== HISTORY =====
async function loadHistory() {
    try {
        const conversations = await apiGet('/history');
        const stats = await apiGet('/history/stats');
        
        document.getElementById('history-stats').innerHTML = `
            <span class="badge badge-info">${stats.total_conversations} conversas</span>
            <span class="badge badge-info">${stats.total_pdfs} PDFs</span>
            <span class="badge badge-info">${stats.total_messages} mensagens</span>`;
        
        const list = document.getElementById('history-list');
        
        if (conversations.length === 0) {
            list.innerHTML = '<p class="empty-state">Nenhuma conversa encontrada</p>';
            return;
        }
        
        list.innerHTML = conversations.map(c => `
            <div class="history-card" onclick="openChat(${c.id}); navigateTo('chat')">
                <div class="history-card-title">${c.name}</div>
                <div class="history-card-meta">
                    <span><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg> ${new Date(c.created_at).toLocaleDateString('pt-BR')}</span>
                    <span><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/></svg> ${c.pdf_count} PDFs</span>
                    <span><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="12 2 2 7 12 12 22 7 12 2"/></svg> ${c.chunk_count} chunks</span>
                    <span class="badge ${c.status === 'completed' ? 'badge-success' : c.status === 'failed' ? 'badge-error' : 'badge-warning'}">${c.status}</span>
                </div>
                <div class="history-card-actions">
                    <button class="btn btn-sm btn-secondary" onclick="event.stopPropagation(); openChat(${c.id}); navigateTo('chat')">Abrir</button>
                    <button class="btn btn-sm btn-ghost" onclick="event.stopPropagation(); reprocessChat(${c.id})">Reprocessar</button>
                    <button class="btn btn-sm btn-danger" onclick="event.stopPropagation(); deleteChat(${c.id})">Excluir</button>
                </div>
            </div>
        `).join('');
    } catch (err) {
        showToast('Erro ao carregar histórico: ' + err.message, 'error');
    }
}

async function deleteChat(id) {
    if (!confirm('Excluir esta conversa?')) return;
    try {
        await apiDelete(`/conversations/${id}`);
        showToast('Conversa excluída');
        loadHistory();
    } catch (err) {
        showToast('Erro ao excluir: ' + err.message, 'error');
    }
}

async function reprocessChat(id) {
    try {
        await apiPostRaw(`/history/${id}/reprocess`, {});
        showToast('Reprocessamento iniciado');
        loadHistory();
    } catch (err) {
        showToast('Erro ao reprocessar: ' + err.message, 'error');
    }
}

// Search
document.getElementById('history-search')?.addEventListener('input', (e) => {
    const query = e.target.value.toLowerCase();
    document.querySelectorAll('.history-card').forEach(card => {
        const title = card.querySelector('.history-card-title').textContent.toLowerCase();
        card.style.display = title.includes(query) ? '' : 'none';
    });
});

// Sidebar toggle
document.getElementById('sidebar-toggle')?.addEventListener('click', () => {
    document.getElementById('sidebar').classList.toggle('open');
});

// Init
document.addEventListener('DOMContentLoaded', () => {
    navigateTo('home');
});