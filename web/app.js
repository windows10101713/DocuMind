const API_URL = ['5500', '5501'].includes(window.location.port) || window.location.protocol === 'file:'
  ? 'http://127.0.0.1:8000'
  : '';
const authScreen = document.querySelector('#authScreen');
const appContent = document.querySelector('#appContent');
const accountControls = document.querySelector('#accountControls');
const accountIdentity = document.querySelector('#accountIdentity');
const authForm = document.querySelector('#authForm');
const authIdentityLabel = document.querySelector('#authIdentityLabel');
const authIdentity = document.querySelector('#authIdentity');
const authPassword = document.querySelector('#authPassword');
const authPasswordHint = document.querySelector('#authPasswordHint');
const authTitle = document.querySelector('#authTitle');
const authDescription = document.querySelector('#authDescription');
const authFeedback = document.querySelector('#authFeedback');
const authSubmit = document.querySelector('#authSubmit');
const loginModeButton = document.querySelector('#loginModeButton');
const registerModeButton = document.querySelector('#registerModeButton');
const logoutButton = document.querySelector('#logoutButton');
const authAlternativeActions = document.querySelector('#authAlternativeActions');
const guestModeButton = document.querySelector('#guestModeButton');
const helpButton = document.querySelector('#helpButton');
const settingsButton = document.querySelector('#settingsButton');
const helpDialog = document.querySelector('#helpDialog');
const settingsDialog = document.querySelector('#settingsDialog');
const accountSettingsTab = document.querySelector('#accountSettingsTab');
const uiSettingsTab = document.querySelector('#uiSettingsTab');
const accountSettingsPanel = document.querySelector('#accountSettingsPanel');
const uiSettingsPanel = document.querySelector('#uiSettingsPanel');
const settingsSignedOut = document.querySelector('#settingsSignedOut');
const settingsSignedIn = document.querySelector('#settingsSignedIn');
const settingsAccountIdentity = document.querySelector('#settingsAccountIdentity');
const guestAccountNote = document.querySelector('#guestAccountNote');
const upgradeGuestForm = document.querySelector('#upgradeGuestForm');
const upgradeUsername = document.querySelector('#upgradeUsername');
const upgradePassword = document.querySelector('#upgradePassword');
const changePasswordForm = document.querySelector('#changePasswordForm');
const currentPassword = document.querySelector('#currentPassword');
const newPassword = document.querySelector('#newPassword');
const accountSettingsFeedback = document.querySelector('#accountSettingsFeedback');
const helpSupportedFormats = document.querySelector('#helpSupportedFormats');
const helpFormatFilter = document.querySelector('#helpFormatFilter');
const helpFormatCount = document.querySelector('#helpFormatCount');
const helpUploadLimits = document.querySelector('#helpUploadLimits');
const helpIssueFilter = document.querySelector('#helpIssueFilter');
const helpIssueCount = document.querySelector('#helpIssueCount');
const helpSafetyLimits = document.querySelector('#helpSafetyLimits');
const helpErrorGuide = document.querySelector('#helpErrorGuide');
const uploadFormatSummary = document.querySelector('#uploadFormatSummary');
const listPreviewSetting = document.querySelector('#listPreviewSetting');
const autoOpenWorkspaceSetting = document.querySelector('#autoOpenWorkspaceSetting');
const autoOpenHelpSetting = document.querySelector('#autoOpenHelpSetting');
const settingsFeedback = document.querySelector('#settingsFeedback');
const DEFAULT_PREFERENCES = { listPreviewCount: 4, autoOpenWorkspace: true, autoOpenHelp: false };

function readPreferences() {
  try {
    const saved = JSON.parse(localStorage.getItem('documind-preferences') || '{}');
    return {
      listPreviewCount: [4, 8, 12].includes(saved.listPreviewCount) ? saved.listPreviewCount : DEFAULT_PREFERENCES.listPreviewCount,
      autoOpenWorkspace: typeof saved.autoOpenWorkspace === 'boolean'
        ? saved.autoOpenWorkspace
        : DEFAULT_PREFERENCES.autoOpenWorkspace,
      autoOpenHelp: saved.autoOpenHelp === true,
    };
  } catch {
    return { ...DEFAULT_PREFERENCES };
  }
}

let preferences = readPreferences();
let capabilities = null;
const uploadForm = document.querySelector('#uploadForm');
const fileInput = document.querySelector('#fileInput');
const dropZone = document.querySelector('#dropZone');
const filePreview = document.querySelector('#filePreview');
const uploadButton = document.querySelector('#uploadButton');
const uploadStatus = document.querySelector('#uploadStatus');
const deleteUploadedDocumentButton = document.querySelector('#deleteUploadedDocumentButton');
const connectionBadge = document.querySelector('#connectionBadge');
const questionForm = document.querySelector('#questionForm');
const questionInput = document.querySelector('#questionInput');
const questionButton = document.querySelector('#questionButton');
const questionInputLabel = document.querySelector('#questionInputLabel');
const questionModeBadge = document.querySelector('#questionModeBadge');
const askModeButton = document.querySelector('#askModeButton');
const editModeButton = document.querySelector('#editModeButton');
const step2AskTarget = document.querySelector('#step2AskTarget');
const step2AskDocument = document.querySelector('#step2AskDocument');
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
const downloadWorkspaceButton = document.querySelector('#downloadWorkspaceButton');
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
let activeWorkspaceId = '';
let pendingChangeId = '';
let pendingWorkspaceOperations = [];
let workspaceMode = 'analysis';
let activeDocumentId = '';
let pendingDocumentChangeId = '';
let questionMode = 'ask';
let documentsExpanded = false;
let historyExpanded = false;
let authMode = 'login';
let currentUser = null;
let lastUploadedDocument = null;
let listPreviewCount = preferences.listPreviewCount;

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
  currentUser = user;
  const isAuthenticated = Boolean(user);
  authScreen.hidden = isAuthenticated;
  appContent.hidden = !isAuthenticated;
  accountControls.hidden = !isAuthenticated;
  accountIdentity.textContent = user?.is_guest ? '게스트 모드' : user?.username ?? user?.email ?? '';
  settingsSignedOut.hidden = isAuthenticated;
  settingsSignedIn.hidden = !isAuthenticated;
  settingsAccountIdentity.textContent = user?.is_guest ? '게스트 계정' : user?.username ?? user?.email ?? '';
  guestAccountNote.hidden = !user?.is_guest;
  upgradeGuestForm.hidden = !user?.is_guest;
  changePasswordForm.hidden = !isAuthenticated || Boolean(user?.is_guest);
  if (!isAuthenticated) {
    activeWorkspaceId = '';
    pendingChangeId = '';
    pendingWorkspaceOperations = [];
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
    deleteUploadedDocumentButton.hidden = true;
    lastUploadedDocument = null;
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
  authForm.hidden = false;
  authAlternativeActions.hidden = registering;
  loginModeButton.setAttribute('aria-pressed', String(mode === 'login'));
  registerModeButton.setAttribute('aria-pressed', String(registering));
  authTitle.textContent = registering ? '계정 만들기' : '로그인';
  authDescription.textContent = registering
    ? '닉네임과 12자 이상의 비밀번호로 계정을 만드세요.'
    : '흩어진 자료에서 근거를 찾고 출처와 함께 답변을 확인하세요. 수정안은 직접 검토하고 승인한 뒤 적용됩니다.';
  authSubmit.textContent = registering ? '계정 만들기' : '로그인';
  authPassword.autocomplete = registering ? 'new-password' : 'current-password';
  authPassword.minLength = registering ? 12 : 1;
  authPasswordHint.hidden = !registering;
  authIdentityLabel.textContent = registering ? '닉네임' : '닉네임 또는 기존 이메일';
  authIdentity.maxLength = registering ? 32 : 254;
  authIdentity.placeholder = registering ? '예: aurora.student' : '닉네임 또는 기존 이메일';
  authIdentity.autocomplete = 'username';
  authFeedback.textContent = '';
  authFeedback.classList.remove('error');
}
function showSettingsTab(tab) {
  const accountSelected = tab === 'account';
  accountSettingsTab.setAttribute('aria-selected', String(accountSelected));
  uiSettingsTab.setAttribute('aria-selected', String(!accountSelected));
  accountSettingsPanel.hidden = !accountSelected;
  uiSettingsPanel.hidden = accountSelected;
}

function setWorkspaceExpanded(expanded) {
  workspaceContent.hidden = !expanded;
  workspaceToggle.setAttribute('aria-expanded', String(expanded));
  workspaceToggle.textContent = expanded ? '접기' : '작업공간 열기';
}

function applyPostLoginPreferences() {
  if (preferences.autoOpenWorkspace) setWorkspaceExpanded(true);
  if (preferences.autoOpenHelp) helpDialog.showModal();
}

function savePreferences() {
  preferences = {
    listPreviewCount: Number(listPreviewSetting.value),
    autoOpenWorkspace: autoOpenWorkspaceSetting.checked,
    autoOpenHelp: autoOpenHelpSetting.checked,
  };
  listPreviewCount = preferences.listPreviewCount;
  documentsExpanded = false;
  historyExpanded = false;
  try {
    localStorage.setItem('documind-preferences', JSON.stringify(preferences));
    settingsFeedback.textContent = '설정을 저장했습니다.';
    settingsFeedback.classList.remove('error');
  } catch {
    settingsFeedback.textContent = '브라우저 저장소를 사용할 수 없습니다. 설정은 이 화면에서만 적용됩니다.';
    settingsFeedback.classList.add('error');
  }
  if (!appContent.hidden) {
    Promise.all([loadDocuments(), loadHistory()]).catch(() => {
      settingsFeedback.textContent = '설정은 적용했지만 목록을 새로 불러오지 못했습니다.';
      settingsFeedback.classList.add('error');
    });
  }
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
  const allowedExtensions = capabilities?.document_extensions ?? [];
  const lowerName = file.name.toLowerCase();
  if (!allowedExtensions.length) {
    showStatus('지원 형식 목록을 불러오지 못했습니다. 페이지를 새로고침하세요.', true);
    return;
  }
  if (!allowedExtensions.some((extension) => lowerName.endsWith(extension))) {
    showStatus('지원되는 파일 형식이 아닙니다. 도움말에서 전체 목록을 확인하세요.', true);
    return;
  }
  if (file.size > capabilities.max_document_size_bytes) {
    const maximumMegabytes = Math.floor(capabilities.max_document_size_bytes / (1024 * 1024));
    showStatus(`파일 크기는 ${maximumMegabytes}MB 이하여야 합니다.`, true);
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
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function formatDate(value) {
  return new Intl.DateTimeFormat('ko-KR', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value));
}

function formatDocumentStatus(status) {
  return ({ ready: '준비됨', uploaded: '등록됨', processing: '처리 중', failed: '실패' })[status] ?? status;
}

function renderCapabilities(value) {
  if (!Array.isArray(value.document_extensions) || !value.document_extensions.length) {
    throw new Error('지원 파일 형식 정보를 불러오지 못했습니다.');
  }
  capabilities = value;
  fileInput.accept = value.document_extensions.join(',');
  const maximumMegabytes = Math.floor(value.max_document_size_bytes / (1024 * 1024));
  uploadFormatSummary.textContent = `PDF, Office, 코드·설정·로그 등 ${value.document_extensions.length}개 형식 · 최대 ${maximumMegabytes}MB`;
  renderSupportedFormats();
  helpUploadLimits.textContent = `파일당 최대 ${maximumMegabytes}MB · 계정당 문서 ${value.max_documents_per_user}개 · 수정 제안 ${Math.floor(value.max_document_edit_bytes / 1024)}KB`;
  renderHelpIssues();
}

function renderSupportedFormats() {
  const formats = capabilities?.document_extensions ?? [];
  const query = helpFormatFilter.value.trim().toLowerCase();
  const matches = formats.filter((extension) => extension.toLowerCase().includes(query));
  helpSupportedFormats.textContent = matches.length ? matches.join(' · ') : '일치하는 형식이 없습니다.';
  helpFormatCount.textContent = query ? `${matches.length} / ${formats.length}개 형식` : `총 ${formats.length}개 형식`;
}

function renderHelpIssues() {
  const query = helpIssueFilter.value.trim().toLowerCase();
  const limits = capabilities?.safety_limits ?? [];
  const errors = capabilities?.help_errors ?? [];
  const matches = errors.filter((item) => `${item.code} ${item.category} ${item.meaning} ${item.action}`.toLowerCase().includes(query));
  const matchingLimits = limits.filter((item) => `${item.category} ${item.rule} ${item.reason}`.toLowerCase().includes(query));
  helpIssueCount.textContent = query
    ? `${matches.length}개 오류 안내 · ${matchingLimits.length}개 안전 제한`
    : `${errors.length}개 오류 코드 · ${limits.length}개 안전 제한`;
  helpSafetyLimits.innerHTML = matchingLimits.length
    ? `<ul class="help-list">${matchingLimits.map((item) => `<li><strong>${escapeHtml(item.category)}:</strong> ${escapeHtml(item.rule)} <span class="help-reason">${escapeHtml(item.reason)}</span></li>`).join('')}</ul>`
    : '<p class="dialog-note">일치하는 안전 제한이 없습니다.</p>';
  const categories = [...new Set(matches.map((item) => item.category))];
  helpErrorGuide.innerHTML = categories.length
    ? categories.map((category) => {
      const entries = matches.filter((item) => item.category === category);
      return `<details class="help-error-category" ${query ? 'open' : ''}><summary>${escapeHtml(category)} (${entries.length})</summary><ul class="help-list">${entries.map((item) => `<li><code>${escapeHtml(item.code)}</code> · ${escapeHtml(item.meaning)} <span class="help-reason">해결: ${escapeHtml(item.action)}</span></li>`).join('')}</ul></details>`;
    }).join('')
    : '<p class="dialog-note">일치하는 오류 코드가 없습니다.</p>';
}

function renderDocuments(items) {
  const selectedAskId = step2AskDocument.value;
  const selectedId = step2EditDocument.value;
  const readyItems = items.filter((item) => item.status === 'ready');
  step2AskDocument.innerHTML = readyItems.length
    ? '<option value="">문서를 선택하세요</option>' + readyItems.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.filename)}</option>`).join('')
    : '<option value="">질문할 문서가 없습니다</option>';
  step2AskDocument.disabled = readyItems.length === 0;
  if (readyItems.some((item) => item.id === selectedAskId)) step2AskDocument.value = selectedAskId;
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
  const visibleItems = documentsExpanded ? items : items.slice(0, listPreviewCount);
  documentList.innerHTML = visibleItems.map((document) => `
    <article class="document-item">
      <div class="document-icon">${escapeHtml(document.file_type.toUpperCase())}</div>
      <div class="document-meta"><strong>${escapeHtml(document.filename)}</strong><span>${formatBytes(document.file_size)} · ${document.chunk_count}개 청크 · ${formatDate(document.created_at)}</span></div>
      <span class="document-status status-${document.status}">${escapeHtml(formatDocumentStatus(document.status))}</span>
      <button class="text-button edit-document" type="button" data-id="${document.id}" data-filename="${escapeHtml(document.filename)}" data-type="${escapeHtml(document.file_type)}">AI 수정</button>
      <button class="delete-document" type="button" data-id="${document.id}" data-filename="${escapeHtml(document.filename)}" aria-label="${escapeHtml(document.filename)} 삭제">삭제</button>
    </article>`).join('');
  if (items.length > listPreviewCount) {
    documentList.insertAdjacentHTML('beforeend', `<button class="list-more-button" type="button" aria-expanded="${documentsExpanded}">${documentsExpanded ? '접기' : `더보기 (${items.length - listPreviewCount})`}</button>`);
  }
  documentList.querySelectorAll('.delete-document').forEach((button) => button.addEventListener('click', () => deleteDocument(button.dataset.id, button.dataset.filename)));
  documentList.querySelector('.list-more-button')?.addEventListener('click', () => {
    documentsExpanded = !documentsExpanded;
    renderDocuments(items);
    documentList.querySelector('.list-more-button')?.focus();
  });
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
}

function renderHistory(items) {
  if (!items.length) {
    historyExpanded = false;
    historyList.innerHTML = '<p class="empty-copy">아직 질문 기록이 없습니다.</p>';
    return;
  }
  const visibleItems = historyExpanded ? items : items.slice(0, listPreviewCount);
  historyList.innerHTML = visibleItems.map((conversation) => `
    <article class="history-item"><span>${formatDate(conversation.created_at)}</span><strong>${escapeHtml(conversation.question)}</strong><p>${escapeHtml(conversation.answer.slice(0, 150))}</p></article>`).join('');
  if (items.length > listPreviewCount) {
    historyList.insertAdjacentHTML('beforeend', `<button class="list-more-button" type="button" aria-expanded="${historyExpanded}">${historyExpanded ? '접기' : `더보기 (${items.length - listPreviewCount})`}</button>`);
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
  downloadWorkspaceButton.disabled = !activeWorkspaceId;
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
  pendingWorkspaceOperations = [];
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
  pendingWorkspaceOperations = operations;
  const operationMarkup = operations.length ? operations.map((operation) => `
    <article class="proposal-operation ${operation.operation === 'delete' ? 'is-delete' : ''}">
      <div><strong>${operation.operation === 'delete' ? '삭제 제안' : '수정 제안'}</strong></div>
      <dl class="proposal-file-meta"><div><dt>작업공간 상대 경로</dt><dd><code>${escapeHtml(operation.path)}</code></dd></div><div><dt>기존 용량</dt><dd>${formatBytes(operation.expected_size ?? 0)}</dd></div><div><dt>변경 후 용량</dt><dd>${operation.operation === 'delete' ? '삭제됨' : formatBytes(operation.proposed_size ?? new Blob([operation.content || '']).size)}</dd></div></dl>
      <p>${escapeHtml(operation.reason || '설명 없음')}</p>
      ${operation.operation === 'write' ? `<details class="proposal-diff"><summary>변경 전/후 비교</summary><div class="diff-columns"><section><strong>변경 전</strong><pre>${escapeHtml((operation.before_content ?? '(새 파일)').slice(0, 1200))}</pre></section><section><strong>변경 후</strong><pre>${escapeHtml((operation.content || '').slice(0, 1200))}${(operation.content || '').length > 1200 ? '\n…' : ''}</pre></section></div></details>` : ''}
    </article>`).join('') : '<p class="empty-copy">파일 변경 제안은 없습니다.</p>';
  changeProposal.innerHTML = `<div class="proposal-heading"><strong>변경 제안 ${operations.length}건</strong><span>경로와 용량을 확인하세요. 승인하면 서버 작업공간과 선택한 PC 폴더에 반영됩니다.</span></div><div class="proposal-list">${operationMarkup}</div><div class="proposal-actions"><button id="applyChangesButton" class="primary-button" type="button" ${operations.length ? '' : 'disabled'}>승인 및 PC 폴더에 저장</button><button id="dismissChangesButton" class="text-button" type="button">닫기</button></div>`;
  changeProposal.hidden = false;
  document.querySelector('#applyChangesButton').addEventListener('click', applyChanges);
  document.querySelector('#dismissChangesButton').addEventListener('click', () => { changeProposal.hidden = true; pendingChangeId = ''; pendingWorkspaceOperations = []; });
}

async function getLocalWorkspaceTarget(rootHandle, relativePath, createDirectories = false) {
  const parts = relativePath.split('/');
  let directory = rootHandle;
  for (const part of parts.slice(0, -1)) {
    try {
      directory = await directory.getDirectoryHandle(part, { create: createDirectories });
    } catch (error) {
      if (error.name === 'NotFoundError' && !createDirectories) return null;
      throw error;
    }
  }
  return { directory, filename: parts.at(-1) };
}

async function sha256File(file) {
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

async function verifyLocalWorkspaceTargets(rootHandle, operations) {
  const conflicts = [];
  for (const operation of operations) {
    const target = await getLocalWorkspaceTarget(rootHandle, operation.path);
    let fileHandle = null;
    if (target) {
      try { fileHandle = await target.directory.getFileHandle(target.filename); }
      catch (error) { if (error.name !== 'NotFoundError') throw error; }
    }
    if (!operation.expected_sha256) {
      if (fileHandle) throw new Error(`PC 폴더에 업로드 이후 새로 생긴 파일이 있습니다. 덮어쓰지 않았습니다: ${operation.path}`);
      if (operation.operation === 'delete') throw new Error(`PC 폴더에서 삭제할 파일을 찾지 못했습니다: ${operation.path}`);
      continue;
    }
    if (!fileHandle) throw new Error(`PC 폴더에 원본 파일이 없습니다. 파일을 덮어쓰지 않았습니다: ${operation.path}`);
    const localFile = await fileHandle.getFile();
    const localHash = await sha256File(localFile);
    if (localHash !== operation.expected_sha256) {
      conflicts.push({
        path: operation.path,
        operation: operation.operation,
        localSize: localFile.size,
        proposedSize: operation.proposed_size,
      });
    }
  }
  return conflicts;
}

async function syncWorkspaceOperations(rootHandle, operations) {
  for (const operation of operations) {
    const target = await getLocalWorkspaceTarget(rootHandle, operation.path, operation.operation === 'write');
    if (!target) throw new Error(`PC 폴더에서 파일 경로를 찾지 못했습니다: ${operation.path}`);
    if (operation.operation === 'delete') {
      await target.directory.removeEntry(target.filename);
      continue;
    }
    const fileHandle = await target.directory.getFileHandle(target.filename, { create: true });
    const writable = await fileHandle.createWritable();
    try {
      await writable.write(operation.content || '');
    } finally {
      await writable.close();
    }
  }
}

async function applyChanges() {
  const changes = changeProposal.querySelectorAll('.proposal-operation').length;
  if (!pendingChangeId || !window.confirm(`${changes}개 변경을 서버에 적용하고, 선택한 PC 폴더의 해당 파일도 수정/삭제할까요? PC 파일이 업로드 후 바뀌었으면 동기화를 중단합니다.`)) return;
  const button = document.querySelector('#applyChangesButton');
  const operations = pendingWorkspaceOperations;
  let localDirectory = null;
  let serverApplied = false;
  button.disabled = true;
  try {
    if (window.showDirectoryPicker) {
      showWorkspaceStatus('제안에 표시된 상대 경로가 들어있는 PC 폴더를 선택하세요. 변경 경로와 기존 파일 해시를 확인한 뒤 동기화합니다.');
      localDirectory = await window.showDirectoryPicker({ mode: 'readwrite' });
      const conflicts = await verifyLocalWorkspaceTargets(localDirectory, operations);
      if (conflicts.length) {
        const conflictDetails = conflicts.map((item) => `${item.path} (${formatBytes(item.localSize)} → ${item.operation === 'delete' ? '삭제' : formatBytes(item.proposedSize)})`).join('\n');
        if (!window.confirm(`다음 PC 파일은 업로드 후 변경되어 있습니다. 서버 제안으로 덮어쓰거나 삭제할까요?\n\n${conflictDetails}\n\n취소하면 서버와 PC 파일 모두 변경하지 않습니다.`)) {
          showWorkspaceStatus('충돌이 확인된 파일은 변경하지 않았습니다.');
          return;
        }
      }
    } else if (!window.confirm('이 브라우저는 폴더 직접 저장을 지원하지 않습니다. 서버 작업공간에만 적용한 뒤 ZIP으로 저장할까요?')) {
      return;
    }
    const response = await apiFetch(`${API_URL}/api/workspaces/${activeWorkspaceId}/changes/${pendingChangeId}/apply`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm: true }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '변경 적용에 실패했습니다.');
    serverApplied = true;
    changeProposal.hidden = true;
    pendingChangeId = '';
    pendingWorkspaceOperations = [];
    await loadWorkspaceFiles();
    if (localDirectory) {
      try {
        await syncWorkspaceOperations(localDirectory, operations);
        showWorkspaceStatus(`${payload.operation_count}개 변경을 서버와 선택한 PC 폴더에 저장했습니다.`);
      } catch (error) {
        showWorkspaceStatus(`서버에는 적용됐지만 PC 폴더 저장에 실패했습니다. 작업공간 ZIP을 다운로드하세요. ${error.message}`, true);
        downloadWorkspaceButton.focus();
      }
    } else {
      showWorkspaceStatus(`${payload.operation_count}개 변경을 적용했습니다. PC에 저장하려면 작업공간 ZIP을 다운로드하세요.`);
      downloadWorkspaceButton.focus();
    }
  } catch (error) {
    if (error.name === 'AbortError' && !serverApplied) {
      showWorkspaceStatus('PC 폴더 선택을 취소했습니다. 변경은 적용되지 않았습니다.');
      return;
    }
    showWorkspaceStatus(serverApplied
      ? `서버에는 적용됐지만 PC 저장에 실패했습니다. 작업공간 ZIP을 다운로드하세요. ${error.message}`
      : error.message, true);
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
  const sourceFilename = operation.source_filename || operation.path;
  const sourceSize = operation.source_size ?? new Blob([operation.before_content || '']).size;
  const targetSize = operation.target_size ?? new Blob([operation.content || '']).size;
  proposalTarget.innerHTML = `<div class="proposal-heading"><strong>${escapeHtml(modeLabel)}</strong><span>${escapeHtml(operation.path)}</span></div><dl class="proposal-file-meta"><div><dt>업로드 파일</dt><dd>${escapeHtml(sourceFilename)}</dd></div><div><dt>PC 원본 경로</dt><dd>브라우저 보안상 확인 불가 · 저장 위치를 직접 선택</dd></div><div><dt>기존 용량</dt><dd>${formatBytes(sourceSize)}</dd></div><div><dt>수정본 파일명</dt><dd>${escapeHtml(operation.path)}</dd></div><div><dt>수정본 용량</dt><dd>${formatBytes(targetSize)}</dd></div></dl><p>${escapeHtml(payload.answer || operation.reason || '수정안을 확인하세요.')}</p><p>${escapeHtml(operation.reason || '')}</p><details class="proposal-diff"><summary>변경 전/후 비교</summary><div class="diff-columns"><section><strong>변경 전</strong><pre>${escapeHtml((operation.before_content ?? '').slice(0, 1200))}</pre></section><section><strong>변경 후</strong><pre>${escapeHtml((operation.content || '').slice(0, 1200))}${(operation.content || '').length > 1200 ? '\n…' : ''}</pre></section></div></details><div class="proposal-actions"><button class="apply-document-edit-button primary-button" type="button">승인 및 PC에 저장</button><button class="dismiss-document-proposal text-button" type="button">닫기</button></div>`;
  proposalTarget.dataset.mode = payload.mode;
  proposalTarget.dataset.targetName = operation.path;
  proposalTarget.dataset.targetSize = String(operation.target_size || 0);
  proposalTarget.dataset.sourceSha256 = operation.source_sha256 || '';
  proposalTarget.hidden = false;
  proposalTarget.querySelector('.apply-document-edit-button').addEventListener('click', () => applyDocumentEdit(proposalTarget, statusTarget));
  proposalTarget.querySelector('.dismiss-document-proposal').addEventListener('click', () => { proposalTarget.hidden = true; proposalTarget.dataset.changeId = ''; pendingDocumentChangeId = ''; });
}

function appendDocumentDownloadButton(statusTarget, documentInfo, message) {
  statusTarget.textContent = `${message} 서버 수정본 다운로드: `;
  const downloadButton = document.createElement('button');
  downloadButton.type = 'button';
  downloadButton.className = 'text-button download-action';
  downloadButton.textContent = documentInfo.filename;
  downloadButton.addEventListener('click', () => downloadFromApi(
    `${API_URL}/api/documents/${encodeURIComponent(documentInfo.id)}/download`,
    documentInfo.filename,
    statusTarget,
  ));
  statusTarget.append(downloadButton);
}

async function applyDocumentEdit(proposalTarget = documentEditProposal, statusTarget = documentEditStatus) {
  const documentId = proposalTarget.dataset.documentId;
  const changeId = proposalTarget.dataset.changeId;
  if (!documentId || !changeId) return;
  const willReplace = proposalTarget.dataset.mode === 'replace';
  const confirmation = willReplace
    ? '서버 업로드 사본을 수정하고, 선택한 PC 파일에도 변경 내용을 저장할까요?'
    : '원본은 보존합니다. 수정본을 서버에 만들고 PC 저장 위치를 선택할까요?';
  if (!window.confirm(confirmation)) return;
  const button = proposalTarget.querySelector('.apply-document-edit-button');
  button.disabled = true;
  let localFileHandle = null;
  let appliedDocument = null;
  try {
    if (window.showSaveFilePicker) {
      try {
        localFileHandle = await window.showSaveFilePicker({ suggestedName: proposalTarget.dataset.targetName });
      } catch (error) {
        if (error.name === 'AbortError') return;
        throw error;
      }
      if (willReplace) {
        try {
          const existingLocalFile = await localFileHandle.getFile();
          const expectedHash = proposalTarget.dataset.sourceSha256;
          if (expectedHash && await sha256File(existingLocalFile) !== expectedHash) {
            const shouldOverwrite = window.confirm(
              `선택한 PC 파일이 업로드 후 변경되어 있습니다.\n파일: ${existingLocalFile.name}\nPC 파일: ${formatBytes(existingLocalFile.size)}\n서버 수정본: ${formatBytes(Number(proposalTarget.dataset.targetSize))}\n\n서버 수정본으로 PC 파일을 덮어쓸까요? 취소하면 저장하지 않습니다.`,
            );
            if (!shouldOverwrite) {
              statusTarget.textContent = 'PC 파일이 업로드 후 변경되어 있어 저장하지 않았습니다.';
              return;
            }
          }
        } catch (error) {
          if (error.name !== 'NotFoundError') throw error;
        }
      } else {
        try {
          const existingLocalFile = await localFileHandle.getFile();
          if (existingLocalFile.size > 0) throw new Error('수정본 파일이 이미 있어 덮어쓰지 않았습니다. 다른 파일명을 선택하세요.');
        } catch (error) {
          if (error.name !== 'NotFoundError') throw error;
        }
      }
    }
    const response = await apiFetch(`${API_URL}/api/documents/${documentId}/changes/${changeId}/apply`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm: true }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '문서 수정 적용에 실패했습니다.');
    appliedDocument = payload.document;
    proposalTarget.hidden = true;
    proposalTarget.dataset.changeId = '';
    pendingDocumentChangeId = '';
    await loadDocuments();
    if (localFileHandle) {
      const fileResponse = await apiFetch(`${API_URL}/api/documents/${encodeURIComponent(appliedDocument.id)}/download`);
      if (!fileResponse.ok) throw new Error('서버 수정은 완료됐지만 수정 파일을 가져오지 못했습니다.');
      const writable = await localFileHandle.createWritable();
      try {
        await writable.write(await fileResponse.blob());
      } finally {
        await writable.close();
      }
      statusTarget.classList.remove('error');
      statusTarget.textContent = `서버와 PC에 저장했습니다: ${localFileHandle.name} · ${formatBytes(appliedDocument.file_size)}`;
    } else {
      appendDocumentDownloadButton(
        statusTarget,
        appliedDocument,
        '서버 수정은 완료됐습니다. 이 브라우저는 저장 위치 직접 선택을 지원하지 않아',
      );
    }
  } catch (error) {
    if (appliedDocument) {
      appendDocumentDownloadButton(statusTarget, appliedDocument, `서버 수정은 완료됐지만 PC 저장 중 문제가 생겼습니다: ${error.message}`);
    } else {
      statusTarget.textContent = error.message;
    }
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

async function downloadFromApi(url, filename, statusTarget) {
  try {
    const response = await apiFetch(url);
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail?.message ?? '파일을 다운로드하지 못했습니다.');
    }
    const objectUrl = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = filename;
    link.hidden = true;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  } catch (error) {
    statusTarget.textContent = error.message ?? '파일을 다운로드하지 못했습니다.';
    statusTarget.classList.add('error');
  }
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

async function deleteDocument(documentId, filename) {
  if (!window.confirm(`"${filename}" 문서와 검색 데이터를 삭제할까요?`)) return;
  try {
    const response = await apiFetch(`${API_URL}/api/documents/${documentId}`, { method: 'DELETE' });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '문서를 삭제하지 못했습니다.');
    if (activeDocumentId === documentId) documentEditPanel.hidden = true;
    if (lastUploadedDocument?.id === documentId) {
      lastUploadedDocument = null;
      deleteUploadedDocumentButton.hidden = true;
    }
    await loadDocuments();
    showStatus(`삭제했습니다: ${filename}`);
  } catch (error) {
    showStatus(error.message ?? '문서를 삭제하지 못했습니다.', true);
  }
}

fileInput.addEventListener('change', () => useFile(fileInput.files[0]));
['dragenter', 'dragover'].forEach((eventName) => dropZone.addEventListener(eventName, (event) => { event.preventDefault(); dropZone.classList.add('is-dragging'); }));
['dragleave', 'drop'].forEach((eventName) => dropZone.addEventListener(eventName, (event) => { event.preventDefault(); dropZone.classList.remove('is-dragging'); }));
dropZone.addEventListener('drop', (event) => useFile(event.dataTransfer.files[0]));

document.querySelector('#refreshDocuments').addEventListener('click', loadDocuments);
document.querySelector('#refreshHistory').addEventListener('click', loadHistory);
helpButton.addEventListener('click', () => helpDialog.showModal());
settingsButton.addEventListener('click', () => {
  listPreviewSetting.value = String(preferences.listPreviewCount);
  autoOpenWorkspaceSetting.checked = preferences.autoOpenWorkspace;
  autoOpenHelpSetting.checked = preferences.autoOpenHelp;
  settingsFeedback.textContent = '';
  settingsFeedback.classList.remove('error');
  accountSettingsFeedback.textContent = '';
  showSettingsTab('account');
  settingsDialog.showModal();
});
accountSettingsTab.addEventListener('click', () => showSettingsTab('account'));
uiSettingsTab.addEventListener('click', () => showSettingsTab('ui'));
document.querySelector('#saveSettingsButton').addEventListener('click', savePreferences);
document.querySelector('#resetSettingsButton').addEventListener('click', () => {
  listPreviewSetting.value = String(DEFAULT_PREFERENCES.listPreviewCount);
  autoOpenWorkspaceSetting.checked = DEFAULT_PREFERENCES.autoOpenWorkspace;
  autoOpenHelpSetting.checked = DEFAULT_PREFERENCES.autoOpenHelp;
  savePreferences();
});
helpFormatFilter.addEventListener('input', renderSupportedFormats);
helpIssueFilter.addEventListener('input', renderHelpIssues);
[helpDialog, settingsDialog].forEach((dialog) => {
  dialog.querySelector('[data-close-dialog]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });
});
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
  step2AskTarget.hidden = editing;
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
step2AskDocument.addEventListener('change', () => {
  answerBox.className = 'answer-box empty';
  answerBox.textContent = step2AskDocument.value ? '선택한 문서만 대상으로 질문합니다.' : '질문할 문서를 선택하세요.';
});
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
  setWorkspaceExpanded(isOpening);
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
  downloadWorkspaceButton.disabled = !activeWorkspaceId;
  pendingChangeId = '';
  pendingWorkspaceOperations = [];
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

downloadWorkspaceButton.addEventListener('click', async () => {
  if (!activeWorkspaceId) return;
  await downloadFromApi(
    `${API_URL}/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/download`,
    `documind-workspace-${activeWorkspaceId}.zip`,
    workspaceStatus,
  );
});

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
  lastUploadedDocument = null;
  deleteUploadedDocumentButton.hidden = true;
  uploadButton.disabled = true;
  uploadButton.textContent = '업로드 중...';
  showStatus('');
  const formData = new FormData();
  formData.append('file', file);
  try {
    const response = await apiFetch(`${API_URL}/api/documents`, { method: 'POST', body: formData });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '업로드에 실패했습니다.');
    if (payload.already_uploaded) {
      showStatus(`이미 업로드된 항목을 목록에서 불러왔습니다: ${payload.filename} (${payload.status}, ${payload.chunk_count} chunks)`);
    } else {
      showStatus(`처리 완료: ${payload.filename} (${payload.status}, ${payload.chunk_count} chunks)`);
      lastUploadedDocument = { id: payload.id, filename: payload.filename };
      deleteUploadedDocumentButton.hidden = false;
    }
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
deleteUploadedDocumentButton.addEventListener('click', async () => {
  if (!lastUploadedDocument) return;
  deleteUploadedDocumentButton.disabled = true;
  await deleteDocument(lastUploadedDocument.id, lastUploadedDocument.filename);
  deleteUploadedDocumentButton.disabled = false;
});

questionForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const question = questionInput.value.trim();
  if (!question) { answerBox.textContent = '질문을 입력하세요.'; answerBox.className = 'answer-box empty'; return; }
  if (questionMode === 'ask' && !step2AskDocument.value) {
    answerBox.textContent = '질문할 문서를 선택하세요.';
    answerBox.className = 'answer-box empty';
    step2AskDocument.focus();
    return;
  }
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
    const response = await apiFetch(`${API_URL}/api/questions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question, document_id: step2AskDocument.value }) });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '질문에 답할 수 없습니다.');
    const sourceHtml = payload.sources.length ? payload.sources.map((source) => `<li><strong>${escapeHtml(source.filename)}</strong> · ${escapeHtml(source.location || (source.page_number ? `page ${source.page_number}` : source.chunk_id))}<details class="source-excerpt"><summary>근거 내용 보기</summary><small>${escapeHtml(source.excerpt)}</small></details></li>`).join('') : '<li>근거를 찾지 못했습니다.</li>';
    const contextLabel = payload.context_chunks
      ? ` · 전체 검색 ${payload.context_chunks.total}개 / AI 전달 ${payload.context_chunks.sent}개 청크`
      : '';
    answerBox.className = `answer-box ${payload.grounded ? '' : 'empty'}`;
    answerBox.innerHTML = `<p>${escapeHtml(payload.answer).replace(/\n/g, '<br>')}</p><div class="source-heading">Sources (${payload.sources.length})${contextLabel}</div><ul class="source-list">${sourceHtml}</ul>`;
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
guestModeButton.addEventListener('click', async () => {
  guestModeButton.disabled = true;
  authFeedback.textContent = '';
  try {
    const response = await apiFetch(`${API_URL}/api/auth/guest`, { method: 'POST' });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '게스트 세션을 시작하지 못했습니다.');
    setAccountState(payload.user);
    await Promise.all([loadDocuments(), loadHistory(), loadWorkspaces()]);
    applyPostLoginPreferences();
  } catch (error) {
    authFeedback.textContent = error.message ?? '게스트 세션을 시작하지 못했습니다.';
    authFeedback.classList.add('error');
  } finally {
    guestModeButton.disabled = false;
  }
});
upgradeGuestForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  accountSettingsFeedback.textContent = '';
  try {
    const response = await apiFetch(`${API_URL}/api/auth/upgrade`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: upgradeUsername.value.trim(), password: upgradePassword.value }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '계정으로 전환하지 못했습니다.');
    setAccountState(payload.user);
    upgradeGuestForm.reset();
    accountSettingsFeedback.textContent = '계정으로 전환했습니다. 문서와 기록은 유지됩니다.';
    accountSettingsFeedback.classList.remove('error');
  } catch (error) {
    accountSettingsFeedback.textContent = error.message ?? '계정으로 전환하지 못했습니다.';
    accountSettingsFeedback.classList.add('error');
  }
});
changePasswordForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  accountSettingsFeedback.textContent = '';
  try {
    const response = await apiFetch(`${API_URL}/api/auth/change-password`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ current_password: currentPassword.value, new_password: newPassword.value }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '비밀번호를 변경하지 못했습니다.');
    changePasswordForm.reset();
    accountSettingsFeedback.textContent = '비밀번호를 변경했습니다. 다른 기기의 로그인은 종료되었습니다.';
    accountSettingsFeedback.classList.remove('error');
  } catch (error) {
    accountSettingsFeedback.textContent = error.message ?? '비밀번호를 변경하지 못했습니다.';
    accountSettingsFeedback.classList.add('error');
  }
});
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
      body: JSON.stringify({ username: authIdentity.value.trim(), password: authPassword.value }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail?.message ?? '계정 요청에 실패했습니다.');
    authPassword.value = '';
    setAccountState(payload.user);
    await Promise.all([loadDocuments(), loadHistory(), loadWorkspaces()]);
    applyPostLoginPreferences();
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
    const capabilitiesResponse = await apiFetch(`${API_URL}/api/capabilities`);
    const capabilityPayload = await capabilitiesResponse.json();
    if (!capabilitiesResponse.ok) throw new Error('지원 파일 형식 정보를 불러오지 못했습니다.');
    renderCapabilities(capabilityPayload);
    connectionBadge.textContent = 'API 연결됨';
    const response = await apiFetch(`${API_URL}/api/auth/me`);
    if (!response.ok) {
      setAccountState(null);
      return;
    }
    const payload = await response.json();
    setAccountState(payload.user);
    await Promise.all([loadDocuments(), loadHistory(), loadWorkspaces()]);
    applyPostLoginPreferences();
  } catch (error) {
    connectionBadge.textContent = 'API 연결 안 됨';
    connectionBadge.classList.add('offline');
    setAccountState(null);
  }
}

initializeApplication();
