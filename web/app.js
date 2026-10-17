const API_URL = 'http://127.0.0.1:8000';
const authScreen = document.querySelector('#authScreen');
const appContent = document.querySelector('#appContent');
const accountControls = document.querySelector('#accountControls');
const accountEmail = document.querySelector('#accountEmail');
const authForm = document.querySelector('#authForm');
const authEmail = document.querySelector('#authEmail');
const authPassword = document.querySelector('#authPassword');
const authPasswordHint = document.querySelector('#authPasswordHint');
const authTitle = document.querySelector('#authTitle');
const authDescription = document.querySelector('#authDescription');
const authFeedback = document.querySelector('#authFeedback');
const authSubmit = document.querySelector('#authSubmit');
const loginModeButton = document.querySelector('#loginModeButton');
const registerModeButton = document.querySelector('#registerModeButton');
const logoutButton = document.querySelector('#logoutButton');
const uploadForm = document.querySelector('#uploadForm');
const fileInput = document.querySelector('#fileInput');
const dropZone = document.querySelector('#dropZone');
const filePreview = document.querySelector('#filePreview');
const uploadButton = document.querySelector('#uploadButton');
const uploadStatus = document.querySelector('#uploadStatus');
const connectionBadge = document.querySelector('#connectionBadge');
const questionForm = document.querySelector('#questionForm');
const questionInput = document.querySelector('#questionInput');
const questionButton = document.querySelector('#questionButton');
const questionInputLabel = document.querySelector('#questionInputLabel');
const questionModeBadge = document.querySelector('#questionModeBadge');
const askModeButton = document.querySelector('#askModeButton');
const editModeButton = document.querySelector('#editModeButton');
const step2EditTarget = document.querySelector('#step2EditTarget');
const step2EditDocument = document.querySelector('#step2EditDocument');
const step2EditStatus = document.querySelector('#step2EditStatus');
const step2EditProposal = document.querySelector('#step2EditProposal');
const answerBox = document.querySelector('#answerBox');
const documentList = document.querySelector('#documentList');
const historyList = document.querySelector('#historyList');
const folderInput = document.querySelector('#folderInput');
const archiveInput = document.querySelector('#archiveInput');
const workspaceSelect = document.querySelector('#workspaceSelect');
const workspaceFiles = document.querySelector('#workspaceFiles');
const workspacePreview = document.querySelector('#workspacePreview');
const workspaceStatus = document.querySelector('#workspaceStatus');
const workspaceAskForm = document.querySelector('#workspaceAskForm');
const workspacePrompt = document.querySelector('#workspacePrompt');
const workspaceAskButton = document.querySelector('#workspaceAskButton');
const workspacePromptLabel = document.querySelector('#workspacePromptLabel');
const workspaceAssistantBadge = document.querySelector('#workspaceAssistantBadge');
const workspaceAnalysisModeButton = document.querySelector('#workspaceAnalysisModeButton');
const workspaceEditModeButton = document.querySelector('#workspaceEditModeButton');
const workspaceAnswer = document.querySelector('#workspaceAnswer');
const changeProposal = document.querySelector('#changeProposal');
const deleteWorkspaceButton = document.querySelector('#deleteWorkspaceButton');
const workspaceToggle = document.querySelector('#workspaceToggle');
const workspaceContent = document.querySelector('#workspaceContent');
const documentEditPanel = document.querySelector('#documentEditPanel');
const documentEditFilename = document.querySelector('#documentEditFilename');
const documentEditModeNote = document.querySelector('#documentEditModeNote');
const documentEditForm = document.querySelector('#documentEditForm');
const documentEditPrompt = document.querySelector('#documentEditPrompt');
const documentEditSubmit = document.querySelector('#documentEditSubmit');
const documentEditStatus = document.querySelector('#documentEditStatus');
const documentEditProposal = document.querySelector('#documentEditProposal');
const IN_PLACE_DOCUMENT_TYPES = new Set(['txt', 'md', 'markdown', 'rst', 'csv', 'tsv', 'json', 'jsonl', 'yaml', 'yml', 'toml', 'xml', 'html', 'htm']);
const LIST_PREVIEW_COUNT = 4;
let activeWorkspaceId = '';
let pendingChangeId = '';
let workspaceMode = 'analysis';
let activeDocumentId = '';
let pendingDocumentChangeId = '';
let questionMode = 'ask';
let documentsExpanded = false;
let historyExpanded = false;
let authMode = 'login';

async function apiFetch(url, options = {}) {
  const response = await fetch(url, { ...options, credentials: 'include' });
  if (response.status === 401 && !String(url).includes('/api/auth/')) {
    setAccountState(null);
    setAuthMode('login');
    authFeedback.textContent = '로그인 세션이 만료되었습니다. 다시 로그인하세요.';
  }
  return response;
}

function setAccountState(user) {
  const isAuthenticated = Boolean(user);
  authScreen.hidden = isAuthenticated;
  appContent.hidden = !isAuthenticated;
  accountControls.hidden = !isAuthenticated;
  accountEmail.textContent = user?.email ?? '';
  if (!isAuthenticated) {
    activeWorkspaceId = '';
    pendingChangeId = '';
    activeDocumentId = '';
    pendingDocumentChangeId = '';
    workspaceContent.hidden = true;
    workspaceToggle.setAttribute('aria-expanded', 'false');
    workspaceToggle.textContent = '작업공간 열기';
    documentEditPanel.hidden = true;
    documentEditProposal.hidden = true;
    step2EditProposal.hidden = true;
    changeProposal.hidden = true;
    uploadForm.reset();
    fileInput.value = '';
    showFile(null);
    questionInput.value = '';
    workspacePrompt.value = '';
    documentList.innerHTML = '<p class="empty-copy">아직 등록된 문서가 없습니다.</p>';
    historyList.innerHTML = '<p class="empty-copy">아직 질문 기록이 없습니다.</p>';
    workspaceFiles.innerHTML = '<p class="empty-copy">작업할 폴더가 아직 없습니다.</p>';
    workspacePreview.textContent = '파일을 선택하면 읽기 전용 미리보기를 표시합니다.';
  }
}

function setAuthMode(mode) {
  authMode = mode;
  const registering = mode === 'register';
  loginModeButton.setAttribute('aria-pressed', String(!registering));
  registerModeButton.setAttribute('aria-pressed', String(registering));
  authTitle.textContent = registering ? '계정 만들기' : '로그인';
  authDescription.textContent = registering
    ? '이메일과 12자 이상의 비밀번호로 계정을 만드세요.'
    : '계정에 로그인해 내 문서와 작업공간을 이어서 사용하세요.';
  authSubmit.textContent = registering ? '계정 만들기' : '로그인';
  authPassword.autocomplete = registering ? 'new-password' : 'current-password';
  authPassword.minLength = registering ? 12 : 1;
  authPasswordHint.hidden = !registering;
  authFeedback.textContent = '';
  authFeedback.classList.remove('error');
}

function showStatus(message, isError = false) {
  uploadStatus.textContent = message;
  uploadStatus.classList.toggle('error', isError);
}

function showFile(file) {
  if (!file) {
    filePreview.textContent = '선택된 파일이 없습니다.';
    filePreview.className = 'file-preview empty';
    return;
  }
  filePreview.className = 'file-preview selected';
  filePreview.innerHTML = `<span>${escapeHtml(file.name)}</span><small>${(file.size / 1024 / 1024).toFixed(2)} MB</small>`;
}

function showWorkspaceStatus(message, isError = false) {
  workspaceStatus.textContent = message;
  workspaceStatus.classList.toggle('error', isError);
}

function useFile(file) {
  if (!file) return;
  const allowedExtensions = [
    '.pdf', '.md', '.markdown', '.txt', '.rst', '.csv', '.tsv', '.json', '.jsonl', '.yaml', '.yml',
    '.toml', '.xml', '.html', '.htm', '.rtf', '.docx', '.pptx', '.xlsx', '.xls',
    '.odt', '.ods', '.odp', '.epub',
  ];
  const lowerName = file.name.toLowerCase();
  if (!allowedExtensions.some((extension) => lowerName.endsWith(extension))) {
    showStatus('지원되는 문서 형식이 아닙니다. PDF, Office, 텍스트 형식을 확인하세요.', true);
    return;
  }
  if (file.size > 50 * 1024 * 1024) {
    showStatus('파일 크기는 50MB 이하여야 합니다.', true);
    return;
  }
  showStatus('');
  showFile(file);
  const transfer = new DataTransfer();
  transfer.items.add(file);
  fileInput.files = transfer.files;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>'"]/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#039;', '"': '&quot;' }[character]));
}

function formatBytes(bytes) {
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function formatDate(value) {
  return new Intl.DateTimeFormat('ko-KR', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value));
}

function formatDocumentStatus(status) {
  return ({ ready: '준비됨', uploaded: '등록됨', processing: '처리 중', failed: '실패' })[status] ?? status;
}

function renderDocuments(items) {
  const selectedId = step2EditDocument.value;
  const readyItems = items.filter((item) => item.status === 'ready');
  step2EditDocument.innerHTML = readyItems.length
    ? '<option value="">문서를 선택하세요</option>' + readyItems.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.filename)}</option>`).join('')
    : '<option value="">수정할 문서가 없습니다</option>';
  step2EditDocument.disabled = readyItems.length === 0;
  if (readyItems.some((item) => item.id === selectedId)) step2EditDocument.value = selectedId;
  if (!items.length) {
    documentsExpanded = false;
    documentList.innerHTML = '<p class="empty-copy">아직 등록된 문서가 없습니다.</p>';
    return;
  }
  const visibleItems = documentsExpanded ? items : items.slice(0, LIST_PREVIEW_COUNT);
  documentList.innerHTML = visibleItems.map((document) => `
    <article class="document-item">
      <div class="document-icon">${escapeHtml(document.file_type.toUpperCase())}</div>
      <div class="document-meta"><strong>${escapeHtml(document.filename)}</strong><span>${formatBytes(document.file_size)} · ${document.chunk_count}개 청크 · ${formatDate(document.created_at)}</span></div>
      <span class="document-status status-${document.status}">${escapeHtml(formatDocumentStatus(document.status))}</span>
      <button class="text-button edit-document" type="button" data-id="${document.id}" data-filename="${escapeHtml(document.filename)}" data-type="${escapeHtml(document.file_type)}">AI 수정</button>
      <button class="icon-button delete-document" type="button" data-id="${document.id}" aria-label="문서 삭제">×</button>
    </article>`).join('');
  if (items.length > LIST_PREVIEW_COUNT) {
    documentList.insertAdjacentHTML('beforeend', `<button class="list-more-button" type="button" aria-expanded="${documentsExpanded}">${documentsExpanded ? '접기' : `더보기 (${items.length - LIST_PREVIEW_COUNT})`}</button>`);
  }
  documentList.querySelectorAll('.delete-document').forEach((button) => button.addEventListener('click', () => deleteDocument(button.dataset.id)));
  documentList.querySelector('.list-more-button')?.addEventListener('click', () => {
    documentsExpanded = !documentsExpanded;
    renderDocuments(items);
    documentList.querySelector('.list-more-button')?.focus();
  });
}

function renderHistory(items) {
  documentList.querySelectorAll('.edit-document').forEach((button) => button.addEventListener('click', () => {
    activeDocumentId = button.dataset.id;
    documentEditFilename.textContent = button.dataset.filename;
    documentEditModeNote.textContent = IN_PLACE_DOCUMENT_TYPES.has(button.dataset.type)
      ? '검토 후 승인하면 이 업로드 파일 자체를 수정합니다.'
      : '원본은 유지하고 추출한 내용으로 Markdown 수정본을 새 파일로 만듭니다.';
    documentEditPrompt.value = '';
    documentEditStatus.textContent = '';
    documentEditProposal.hidden = true;
    pendingDocumentChangeId = '';
    documentEditPanel.hidden = false;
    documentEditPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    documentEditPrompt.focus({ preventScroll: true });
  }));
  if (!items.length) {
    historyExpanded = false;
    historyList.innerHTML = '<p class="empty-copy">아직 질문 기록이 없습니다.</p>';
    return;
  }
  const visibleItems = historyExpanded ? items : items.slice(0, LIST_PREVIEW_COUNT);
  historyList.innerHTML = visibleItems.map((conversation) => `
    <article class="history-item"><span>${formatDate(conversation.created_at)}</span><strong>${escapeHtml(conversation.question)}</strong><p>${escapeHtml(conversation.answer.slice(0, 150))}</p></article>`).join('');
  if (items.length > LIST_PREVIEW_COUNT) {
    historyList.insertAdjacentHTML('beforeend', `<button class="list-more-button" type="button" aria-expanded="${historyExpanded}">${historyExpanded ? '접기' : `더보기 (${items.length - LIST_PREVIEW_COUNT})`}</button>`);
  }
  historyList.querySelector('.list-more-button')?.addEventListener('click', () => {
    historyExpanded = !historyExpanded;
    renderHistory(items);
    historyList.querySelector('.list-more-button')?.focus();
  });
}

async function loadWorkspaces(selectId = activeWorkspaceId) {
  const response = await apiFetch(`${API_URL}/api/workspaces`);
  const payload = await response.json();
  workspaceSelect.innerHTML = '<option value="">작업공간 선택</option>' + payload.items.map((workspace) =>
    `<option value="${escapeHtml(workspace.id)}">${escapeHtml(workspace.name)} (${workspace.file_count})</option>`).join('');
  if (selectId && payload.items.some((workspace) => workspace.id === selectId)) {
    workspaceSelect.value = selectId;
    activeWorkspaceId = selectId;
  } else if (payload.items.length) {
    activeWorkspaceId = payload.items[0].id;
    workspaceSelect.value = activeWorkspaceId;
  } else {
    activeWorkspaceId = '';
  }
  deleteWorkspaceButton.disabled = !activeWorkspaceId;
  if (activeWorkspaceId) await loadWorkspaceFiles();
  else workspaceFiles.innerHTML = '<p class="empty-copy">작업할 폴더가 아직 없습니다.</p>';
}

async function loadWorkspaceFiles() {
  if (!activeWorkspaceId) return;
  const response = await apiFetch(`${API_URL}/api/workspaces/${activeWorkspaceId}/files`);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail?.message ?? '작업공간을 불러오지 못했습니다.');
  const items = payload.items;
  workspaceFiles.innerHTML = items.length ? items.map((item) => `
    <button class="workspace-file-entry" type="button" data-path="${escapeHtml(item.path)}">
      <span class="workspace-file-type">${escapeHtml(item.extension || 'FILE')}</span>
      <span class="workspace-file-path">${escapeHtml(item.path)}</span>
      <small>${formatBytes(item.size)}</small>
    </button>`).join('') : '<p class="empty-copy">작업공간에 파일이 없습니다.</p>';
  workspaceFiles.querySelectorAll('.workspace-file-entry').forEach((button) => button.addEventListener('click', () => previewWorkspaceFile(button.dataset.path)));
}

async function previewWorkspaceFile(path) {
  workspacePreview.textContent = '파일 읽는 중...';
  try {
    const response = await apiFetch(`${API_URL}/api/workspaces/${activeWorkspaceId}/file?path=${encodeURIComponent(path)}`);
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '파일을 읽지 못했습니다.');
    if (payload.image_data_url) {
      workspacePreview.replaceChildren();
      const image = document.createElement('img');
      image.className = 'workspace-image-preview';
      image.src = payload.image_data_url;
      image.alt = path;
      const caption = document.createElement('span');
      caption.textContent = payload.path;
      workspacePreview.append(image, caption);
      return;
    }
    workspacePreview.textContent = `// ${payload.path} · ${payload.size} bytes\n\n${payload.content}`;
  } catch (error) {
    workspacePreview.textContent = error.message;
  }
}

async function activateWorkspace(payload) {
  activeWorkspaceId = payload.id;
  showWorkspaceStatus(`작업공간 준비 완료: ${payload.file_count}개 파일 · ${formatBytes(payload.total_bytes)}`);
  await loadWorkspaces(payload.id);
  workspacePreview.textContent = '파일을 선택하면 읽기 전용 미리보기를 표시합니다.';
  workspaceAnswer.textContent = workspaceMode === 'analysis'
    ? '폴더 파일을 읽고 답변합니다. 질문 모드에서는 파일을 변경하지 않습니다.'
    : '수정 요청을 입력하면 변경 전/후를 확인하고 승인할 수 있습니다.';
  workspaceAnswer.className = 'answer-box workspace-answer empty';
  changeProposal.hidden = true;
  pendingChangeId = '';
}

async function uploadFolder(files) {
  if (!files.length) return;
  const ignoredDirectories = new Set(['.git', '.next', 'node_modules', '.venv', 'venv', '__pycache__', 'dist', 'build', 'coverage', 'vendor']);
  const selectedFiles = files.filter((file) => {
    const relativePath = file.webkitRelativePath || file.name;
    const parts = relativePath.split('/');
    const filename = parts.at(-1).toLowerCase();
    return !parts.some((part) => ignoredDirectories.has(part.toLowerCase()))
      && !filename.startsWith('.env')
      && !filename.startsWith('credentials');
  });
  if (!selectedFiles.length) throw new Error('업로드할 수 있는 코드/문서 파일을 찾지 못했습니다.');
  const totalBytes = selectedFiles.reduce((sum, file) => sum + file.size, 0);
  if (selectedFiles.length > 500) throw new Error('폴더는 최대 500개 파일까지 업로드할 수 있습니다.');
  if (totalBytes > 100 * 1024 * 1024) throw new Error('폴더 업로드는 총 100MB 이하여야 합니다.');
  const formData = new FormData();
  const firstRelativePath = selectedFiles[0].webkitRelativePath || selectedFiles[0].name;
  const folderName = firstRelativePath.split('/')[0];
  formData.append('name', folderName);
  for (const file of selectedFiles) {
    const relativePath = file.webkitRelativePath || file.name;
    formData.append('files', file, file.name);
    formData.append('paths', relativePath);
  }
  const response = await apiFetch(`${API_URL}/api/workspaces`, { method: 'POST', body: formData });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail?.message ?? '폴더 업로드에 실패했습니다.');
  await activateWorkspace(payload);
}

async function uploadArchive(file) {
  if (file.size > 100 * 1024 * 1024) throw new Error('ZIP 파일은 압축 상태 기준 100MB 이하여야 합니다.');
  const formData = new FormData();
  formData.append('file', file);
  const response = await apiFetch(`${API_URL}/api/workspaces/archive`, { method: 'POST', body: formData });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail?.message ?? 'ZIP 처리에 실패했습니다.');
  await activateWorkspace(payload);
}

function renderProposal(payload) {
  pendingChangeId = payload.id;
  const operations = payload.operations ?? [];
  const operationMarkup = operations.length ? operations.map((operation) => `
    <article class="proposal-operation ${operation.operation === 'delete' ? 'is-delete' : ''}">
      <div><strong>${operation.operation === 'delete' ? '삭제 제안' : '수정 제안'}</strong><code>${escapeHtml(operation.path)}</code></div>
      <p>${escapeHtml(operation.reason || '설명 없음')}</p>
      ${operation.operation === 'write' ? `<details class="proposal-diff"><summary>변경 전/후 비교</summary><div class="diff-columns"><section><strong>변경 전</strong><pre>${escapeHtml((operation.before_content ?? '(새 파일)').slice(0, 1200))}</pre></section><section><strong>변경 후</strong><pre>${escapeHtml((operation.content || '').slice(0, 1200))}${(operation.content || '').length > 1200 ? '\n…' : ''}</pre></section></div></details>` : ''}
    </article>`).join('') : '<p class="empty-copy">파일 변경 제안은 없습니다.</p>';
  changeProposal.innerHTML = `<div class="proposal-heading"><strong>변경 제안 ${operations.length}건</strong><span>검토 후 직접 승인해야 반영됩니다.</span></div><div class="proposal-list">${operationMarkup}</div><div class="proposal-actions"><button id="applyChangesButton" class="primary-button" type="button" ${operations.length ? '' : 'disabled'}>변경안 적용</button><button id="dismissChangesButton" class="text-button" type="button">닫기</button></div>`;
  changeProposal.hidden = false;
  document.querySelector('#applyChangesButton').addEventListener('click', applyChanges);
  document.querySelector('#dismissChangesButton').addEventListener('click', () => { changeProposal.hidden = true; pendingChangeId = ''; });
}

async function applyChanges() {
  const changes = changeProposal.querySelectorAll('.proposal-operation').length;
  if (!pendingChangeId || !window.confirm(`${changes}개 파일 변경안을 작업공간에 적용할까요? 삭제 제안도 포함됩니다.`)) return;
  const button = document.querySelector('#applyChangesButton');
  button.disabled = true;
  try {
    const response = await apiFetch(`${API_URL}/api/workspaces/${activeWorkspaceId}/changes/${pendingChangeId}/apply`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm: true }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '변경 적용에 실패했습니다.');
    showWorkspaceStatus(`${payload.operation_count}개 변경을 적용했습니다.`);
    changeProposal.hidden = true;
    pendingChangeId = '';
    await loadWorkspaceFiles();
  } catch (error) {
    showWorkspaceStatus(error.message, true);
  } finally {
    if (button.isConnected) button.disabled = false;
  }
}

function renderDocumentProposal(payload, proposalTarget = documentEditProposal, statusTarget = documentEditStatus) {
  pendingDocumentChangeId = payload.id;
  proposalTarget.dataset.documentId = activeDocumentId;
  proposalTarget.dataset.changeId = payload.id;
  const operation = payload.operations?.[0];
  if (!operation) {
    proposalTarget.innerHTML = `<p>${escapeHtml(payload.answer || '적용할 수정안이 없습니다.')}</p><button class="dismiss-document-proposal text-button" type="button">닫기</button>`;
    proposalTarget.hidden = false;
    proposalTarget.querySelector('.dismiss-document-proposal').addEventListener('click', () => { proposalTarget.hidden = true; proposalTarget.dataset.changeId = ''; pendingDocumentChangeId = ''; });
    return;
  }
  const modeLabel = payload.mode === 'replace' ? '승인 시 원본 파일 수정' : '원본 보존 · Markdown 수정본 생성';
  proposalTarget.innerHTML = `<div class="proposal-heading"><strong>${escapeHtml(modeLabel)}</strong><span>${escapeHtml(operation.path)}</span></div><p>${escapeHtml(payload.answer || operation.reason || '수정안을 확인하세요.')}</p><p>${escapeHtml(operation.reason || '')}</p><details class="proposal-diff"><summary>변경 전/후 비교</summary><div class="diff-columns"><section><strong>변경 전</strong><pre>${escapeHtml((operation.before_content ?? '').slice(0, 1200))}</pre></section><section><strong>변경 후</strong><pre>${escapeHtml((operation.content || '').slice(0, 1200))}${(operation.content || '').length > 1200 ? '\n…' : ''}</pre></section></div></details><div class="proposal-actions"><button class="apply-document-edit-button primary-button" type="button">수정 승인 및 적용</button><button class="dismiss-document-proposal text-button" type="button">닫기</button></div>`;
  proposalTarget.dataset.mode = payload.mode;
  proposalTarget.hidden = false;
  proposalTarget.querySelector('.apply-document-edit-button').addEventListener('click', () => applyDocumentEdit(proposalTarget, statusTarget));
  proposalTarget.querySelector('.dismiss-document-proposal').addEventListener('click', () => { proposalTarget.hidden = true; proposalTarget.dataset.changeId = ''; pendingDocumentChangeId = ''; });
}

async function applyDocumentEdit(proposalTarget = documentEditProposal, statusTarget = documentEditStatus) {
  const documentId = proposalTarget.dataset.documentId;
  const changeId = proposalTarget.dataset.changeId;
  if (!documentId || !changeId) return;
  const willReplace = proposalTarget.dataset.mode === 'replace';
  const confirmation = willReplace
    ? '승인한 내용으로 업로드 원본을 수정할까요?'
    : '원본은 보존됩니다. Markdown 수정본을 새 문서로 만들까요?';
  if (!window.confirm(confirmation)) return;
  const button = proposalTarget.querySelector('.apply-document-edit-button');
  button.disabled = true;
  try {
    const response = await apiFetch(`${API_URL}/api/documents/${documentId}/changes/${changeId}/apply`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm: true }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '문서 수정 적용에 실패했습니다.');
    statusTarget.textContent = willReplace
      ? `원본 파일을 수정했습니다: ${payload.document.filename}`
      : `원본을 보존하고 수정본을 만들었습니다: ${payload.document.filename}`;
    proposalTarget.hidden = true;
    proposalTarget.dataset.changeId = '';
    pendingDocumentChangeId = '';
    await loadDocuments();
  } catch (error) {
    statusTarget.textContent = error.message;
    statusTarget.classList.add('error');
  } finally {
    if (button.isConnected) button.disabled = false;
  }
}

async function requestDocumentEdit(documentId, prompt, proposalTarget, statusTarget) {
  const response = await apiFetch(`${API_URL}/api/documents/${documentId}/assistant`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt }),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.detail?.message ?? '문서 수정안을 만들지 못했습니다.');
  renderDocumentProposal(payload, proposalTarget, statusTarget);
  return payload;
}

async function loadDocuments() {
  const response = await apiFetch(`${API_URL}/api/documents`);
  const payload = await response.json();
  renderDocuments(payload.items);
}

async function loadHistory() {
  const response = await apiFetch(`${API_URL}/api/conversations`);
  const payload = await response.json();
  renderHistory(payload.items);
}

async function deleteDocument(documentId) {
  if (!window.confirm('이 문서를 삭제할까요?')) return;
  const response = await apiFetch(`${API_URL}/api/documents/${documentId}`, { method: 'DELETE' });
  if (!response.ok) return;
  if (activeDocumentId === documentId) documentEditPanel.hidden = true;
  await loadDocuments();
}

fileInput.addEventListener('change', () => useFile(fileInput.files[0]));
['dragenter', 'dragover'].forEach((eventName) => dropZone.addEventListener(eventName, (event) => { event.preventDefault(); dropZone.classList.add('is-dragging'); }));
['dragleave', 'drop'].forEach((eventName) => dropZone.addEventListener(eventName, (event) => { event.preventDefault(); dropZone.classList.remove('is-dragging'); }));
dropZone.addEventListener('drop', (event) => useFile(event.dataTransfer.files[0]));

document.querySelector('#refreshDocuments').addEventListener('click', loadDocuments);
document.querySelector('#refreshHistory').addEventListener('click', loadHistory);
document.querySelector('#closeDocumentEditor').addEventListener('click', () => {
  documentEditPanel.hidden = true;
  activeDocumentId = '';
  pendingDocumentChangeId = '';
});
function setQuestionMode(mode) {
  questionMode = mode;
  const editing = mode === 'edit';
  askModeButton.setAttribute('aria-pressed', String(!editing));
  editModeButton.setAttribute('aria-pressed', String(editing));
  step2EditTarget.hidden = !editing;
  step2EditProposal.hidden = !editing || !step2EditProposal.dataset.changeId;
  questionInputLabel.textContent = editing ? '수정 요청' : '질문';
  questionModeBadge.textContent = editing ? '승인' : '근거';
  questionInput.placeholder = editing
    ? '예: 이 문서의 요약을 추가하고 중복 문장을 정리해줘.'
    : '예: 이 문서의 핵심 요구사항은 무엇인가요?';
  questionButton.textContent = editing ? '수정안 만들기' : '문서에 질문하기';
  if (editing) {
    answerBox.className = 'answer-box empty';
    answerBox.textContent = '수정 요청을 제출하면 변경 전/후를 확인하고 승인할 수 있습니다.';
  } else {
    answerBox.className = 'answer-box empty';
    answerBox.textContent = '문서를 업로드한 뒤 질문하면 근거가 여기에 표시됩니다.';
  }
}
askModeButton.addEventListener('click', () => setQuestionMode('ask'));
editModeButton.addEventListener('click', () => setQuestionMode('edit'));
step2EditDocument.addEventListener('change', () => {
  if (step2EditProposal.dataset.documentId !== step2EditDocument.value) {
    step2EditProposal.hidden = true;
    step2EditProposal.dataset.changeId = '';
  }
});
documentEditForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!activeDocumentId) return;
  const prompt = documentEditPrompt.value.trim();
  if (!prompt) { documentEditStatus.textContent = '수정할 내용을 입력하세요.'; return; }
  documentEditSubmit.disabled = true;
  documentEditSubmit.textContent = '수정안 생성 중...';
  documentEditStatus.classList.remove('error');
  documentEditStatus.textContent = '';
  try {
    await requestDocumentEdit(activeDocumentId, prompt, documentEditProposal, documentEditStatus);
  } catch (error) {
    documentEditStatus.textContent = error.message;
    documentEditStatus.classList.add('error');
  } finally {
    documentEditSubmit.disabled = false;
    documentEditSubmit.textContent = '수정안 만들기';
  }
});
workspaceToggle.addEventListener('click', () => {
  const isOpening = workspaceContent.hidden;
  workspaceContent.hidden = !isOpening;
  workspaceToggle.setAttribute('aria-expanded', String(isOpening));
  workspaceToggle.textContent = isOpening ? '접기' : '작업공간 열기';
});

folderInput.addEventListener('change', async () => {
  showWorkspaceStatus('폴더를 안전하게 업로드하고 있습니다...');
  try { await uploadFolder(Array.from(folderInput.files)); }
  catch (error) { showWorkspaceStatus(error.message, true); }
  finally { folderInput.value = ''; }
});

archiveInput.addEventListener('change', async () => {
  const file = archiveInput.files[0];
  if (!file) return;
  showWorkspaceStatus('ZIP 구조와 압축 해제 제한을 검사하고 있습니다...');
  try { await uploadArchive(file); }
  catch (error) { showWorkspaceStatus(error.message, true); }
  finally { archiveInput.value = ''; }
});

workspaceSelect.addEventListener('change', async () => {
  activeWorkspaceId = workspaceSelect.value;
  deleteWorkspaceButton.disabled = !activeWorkspaceId;
  pendingChangeId = '';
  changeProposal.hidden = true;
  workspacePreview.textContent = '파일을 선택하면 읽기 전용 미리보기를 표시합니다.';
  await loadWorkspaceFiles();
});

function setWorkspaceMode(mode) {
  workspaceMode = mode;
  const editing = mode === 'edit';
  workspaceAnalysisModeButton.setAttribute('aria-pressed', String(!editing));
  workspaceEditModeButton.setAttribute('aria-pressed', String(editing));
  workspacePromptLabel.textContent = editing ? '수정 요청' : '폴더 질문';
  workspacePrompt.placeholder = editing
    ? '예: README의 실행 방법을 현재 코드에 맞게 수정해줘.'
    : '예: 프로젝트의 구조와 실행 방법을 알려줘.';
  workspaceAskButton.textContent = editing ? '수정안 만들기' : '폴더에 질문하기';
  workspaceAssistantBadge.textContent = editing ? '승인 후 적용' : '답변만';
  pendingChangeId = '';
  changeProposal.hidden = true;
  showWorkspaceStatus('');
  workspaceAnswer.textContent = editing
    ? '수정 요청을 입력하면 변경 전/후를 확인하고 승인할 수 있습니다.'
    : '폴더 파일을 읽고 답변합니다. 질문 모드에서는 파일을 변경하지 않습니다.';
  workspaceAnswer.className = 'answer-box workspace-answer empty';
}

workspaceAnalysisModeButton.addEventListener('click', () => setWorkspaceMode('analysis'));
workspaceEditModeButton.addEventListener('click', () => setWorkspaceMode('edit'));

workspaceAskForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!activeWorkspaceId) { showWorkspaceStatus('먼저 폴더 또는 ZIP을 작업공간으로 열어주세요.', true); return; }
  const prompt = workspacePrompt.value.trim();
  if (!prompt) { showWorkspaceStatus('요청 내용을 입력하세요.', true); return; }
  const requestMode = workspaceMode;
  workspaceAskButton.disabled = true;
  workspaceAskButton.textContent = requestMode === 'edit' ? '수정안 생성 중...' : '폴더 분석 중...';
  workspaceAnswer.textContent = requestMode === 'edit'
    ? '작업공간 파일을 읽고 수정안을 만들고 있습니다.'
    : '작업공간 파일을 읽고 질문에 답하고 있습니다.';
  workspaceAnswer.className = 'answer-box workspace-answer loading';
  changeProposal.hidden = true;
  try {
    const response = await apiFetch(`${API_URL}/api/workspaces/${activeWorkspaceId}/assistant`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prompt, mode: requestMode }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '작업공간 분석에 실패했습니다.');
    workspaceAnswer.textContent = payload.answer;
    workspaceAnswer.className = 'answer-box workspace-answer';
    if (requestMode === 'edit') {
      renderProposal(payload);
      showWorkspaceStatus(`수정안 생성 완료 · 제안 ${payload.operations.length}건`);
    } else {
      pendingChangeId = '';
      showWorkspaceStatus('질문에 답했습니다 · 폴더 파일은 변경되지 않았습니다.');
    }
  } catch (error) {
    workspaceAnswer.textContent = error.message;
    workspaceAnswer.className = 'answer-box workspace-answer error';
  } finally {
    workspaceAskButton.disabled = false;
    workspaceAskButton.textContent = workspaceMode === 'edit' ? '수정안 만들기' : '폴더에 질문하기';
  }
});

deleteWorkspaceButton.addEventListener('click', async () => {
  if (!activeWorkspaceId || !window.confirm('이 작업공간과 내부 파일을 모두 영구 삭제할까요?')) return;
  const response = await apiFetch(`${API_URL}/api/workspaces/${activeWorkspaceId}`, {
    method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm: true }),
  });
  const payload = await response.json();
  if (!response.ok) { showWorkspaceStatus(payload.detail?.message ?? '작업공간 삭제에 실패했습니다.', true); return; }
  activeWorkspaceId = '';
  changeProposal.hidden = true;
  pendingChangeId = '';
  workspacePreview.textContent = '파일을 선택하면 읽기 전용 미리보기를 표시합니다.';
  showWorkspaceStatus('작업공간을 삭제했습니다.');
  await loadWorkspaces('');
});

uploadForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const file = fileInput.files[0];
  if (!file) { showStatus('지원되는 문서 파일을 선택하세요.', true); return; }
  uploadButton.disabled = true;
  uploadButton.textContent = '업로드 중...';
  showStatus('');
  const formData = new FormData();
  formData.append('file', file);
  try {
    const response = await apiFetch(`${API_URL}/api/documents`, { method: 'POST', body: formData });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '업로드에 실패했습니다.');
    showStatus(`처리 완료: ${payload.filename} (${payload.status}, ${payload.chunk_count} chunks)`);
    uploadForm.reset();
    showFile(null);
    await loadDocuments();
  } catch (error) {
    showStatus(error.message ?? '백엔드 서버에 연결할 수 없습니다.', true);
  } finally {
    uploadButton.disabled = false;
    uploadButton.textContent = '문서 업로드';
  }
});

questionForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const question = questionInput.value.trim();
  if (!question) { answerBox.textContent = '질문을 입력하세요.'; answerBox.className = 'answer-box empty'; return; }
  if (questionMode === 'edit') {
    if (!step2EditDocument.value) { step2EditStatus.textContent = '수정할 문서를 선택하세요.'; return; }
    questionButton.disabled = true;
    questionButton.textContent = '수정안 생성 중...';
    answerBox.textContent = '파일을 분석하고 수정안을 만들고 있습니다.';
    answerBox.className = 'answer-box loading';
    step2EditStatus.classList.remove('error');
    step2EditStatus.textContent = '';
    step2EditProposal.hidden = true;
    try {
      activeDocumentId = step2EditDocument.value;
      const payload = await requestDocumentEdit(activeDocumentId, question, step2EditProposal, step2EditStatus);
      answerBox.textContent = payload.answer || '수정안을 확인하고 승인해 주세요.';
      answerBox.className = 'answer-box';
    } catch (error) {
      answerBox.textContent = error.message ?? '수정안을 만들지 못했습니다.';
      answerBox.className = 'answer-box error';
    } finally {
      questionButton.disabled = false;
      questionButton.textContent = questionMode === 'edit' ? '수정안 만들기' : '문서에 질문하기';
    }
    return;
  }
  questionButton.disabled = true;
  questionButton.textContent = '근거 검색 중...';
  answerBox.textContent = '문서에서 관련 근거를 찾고 있습니다.';
  answerBox.className = 'answer-box loading';
  try {
    const response = await apiFetch(`${API_URL}/api/questions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }) });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '질문에 답할 수 없습니다.');
    const sourceHtml = payload.sources.length ? payload.sources.map((source) => `<li><strong>${escapeHtml(source.filename)}</strong> · ${escapeHtml(source.location || (source.page_number ? `page ${source.page_number}` : source.chunk_id))}<details class="source-excerpt"><summary>근거 내용 보기</summary><small>${escapeHtml(source.excerpt)}</small></details></li>`).join('') : '<li>근거를 찾지 못했습니다.</li>';
    answerBox.className = `answer-box ${payload.grounded ? '' : 'empty'}`;
    answerBox.innerHTML = `<p>${escapeHtml(payload.answer).replace(/\n/g, '<br>')}</p><div class="source-heading">Sources (${payload.sources.length})</div><ul class="source-list">${sourceHtml}</ul>`;
    await loadHistory();
  } catch (error) {
    answerBox.textContent = error.message ?? '질문 처리에 실패했습니다.';
    answerBox.className = 'answer-box error';
  } finally {
    questionButton.disabled = false;
    questionButton.textContent = questionMode === 'edit' ? '수정안 만들기' : '문서에 질문하기';
  }
});

loginModeButton.addEventListener('click', () => setAuthMode('login'));
registerModeButton.addEventListener('click', () => setAuthMode('register'));
authForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  authSubmit.disabled = true;
  authSubmit.textContent = authMode === 'register' ? '계정 만드는 중...' : '로그인 중...';
  authFeedback.textContent = '';
  authFeedback.classList.remove('error');
  try {
    const response = await apiFetch(`${API_URL}/api/auth/${authMode}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: authEmail.value.trim(), password: authPassword.value }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '계정 요청에 실패했습니다.');
    authPassword.value = '';
    setAccountState(payload.user);
    await Promise.all([loadDocuments(), loadHistory(), loadWorkspaces()]);
  } catch (error) {
    authFeedback.textContent = error.message ?? '계정 요청에 실패했습니다.';
    authFeedback.classList.add('error');
  } finally {
    authSubmit.disabled = false;
    authSubmit.textContent = authMode === 'register' ? '계정 만들기' : '로그인';
  }
});

logoutButton.addEventListener('click', async () => {
  await apiFetch(`${API_URL}/api/auth/logout`, { method: 'POST' });
  setAccountState(null);
  setAuthMode('login');
});

async function initializeApplication() {
  try {
    const health = await fetch(`${API_URL}/api/health`);
    if (!health.ok) throw new Error('API unavailable');
    connectionBadge.textContent = 'API 연결됨';
    const response = await apiFetch(`${API_URL}/api/auth/me`);
    if (!response.ok) {
      setAccountState(null);
      return;
    }
    const payload = await response.json();
    setAccountState(payload.user);
    await Promise.all([loadDocuments(), loadHistory(), loadWorkspaces()]);
  } catch (error) {
    connectionBadge.textContent = 'API 연결 안 됨';
    connectionBadge.classList.add('offline');
    setAccountState(null);
  }
}

initializeApplication();
