/**
 * BASIM'S AI - Client-side Application Logic
 * Modern, responsive AI Chatbot interface with SSE streaming,
 * conversation management, and NVIDIA NIM integration.
 */

(function () {
    'use strict';

    // Application State
    const state = {
        currentConversationId: null,
        conversations: [],
        isGenerating: false,
        abortController: null,
        providers: null,
        config: {
            system_prompt: '',
            is_configured: false,
            supported_models: []
        },
        deleteTargetId: null,
        renameTargetId: null,
        deleteTargetMessageId: null,
        deleteTargetMessageRow: null,
        autoScrollEnabled: true
    };

    // DOM Elements Cache
    const elements = {
        app: document.getElementById('app'),
        sidebar: document.getElementById('sidebar'),
        sidebarBackdrop: document.getElementById('sidebarBackdrop'),
        sidebarCollapseBtn: document.getElementById('sidebarCollapseBtn'),
        sidebarExpandBtn: document.getElementById('sidebarExpandBtn'),
        mobileMenuBtn: document.getElementById('mobileMenuBtn'),
        conversationList: document.getElementById('conversationList'),
        historyEmpty: document.getElementById('historyEmpty'),
        conversationSearchInput: document.getElementById('conversationSearchInput'),
        newChatBtn: document.getElementById('newChatBtn'),
        topbarNewChatBtn: document.getElementById('topbarNewChatBtn'),
        currentConversationTitle: document.getElementById('currentConversationTitle'),
        statusBadge: document.getElementById('statusBadge'),
        currentModelLabel: document.getElementById('currentModelLabel'),
        configuredModelLabel: document.getElementById('configuredModelLabel'),

        // Chat Viewport
        chatViewport: document.getElementById('chatViewport'),
        welcomeScreen: document.getElementById('welcomeScreen'),
        messagesContainer: document.getElementById('messagesContainer'),
        setupCallout: document.getElementById('setupCallout'),
        calloutConfigureBtn: document.getElementById('calloutConfigureBtn'),
        scrollBottomBtn: document.getElementById('scrollBottomBtn'),
        
        // Input Controls
        messageTextarea: document.getElementById('messageTextarea'),
        sendBtn: document.getElementById('sendBtn'),
        stopBtn: document.getElementById('stopBtn'),
        
        // Settings Modal
        settingsModal: document.getElementById('settingsModal'),
        settingsBtn: document.getElementById('settingsBtn'),
        topbarSettingsBtn: document.getElementById('topbarSettingsBtn'),
        aboutBtn: document.getElementById('aboutBtn'),
        aboutModal: document.getElementById('aboutModal'),
        closeAboutBtn: document.getElementById('closeAboutBtn'),
        closeSettingsBtn: document.getElementById('closeSettingsBtn'),
        cancelSettingsBtn: document.getElementById('cancelSettingsBtn'),
        apiKeyStatusHint: document.getElementById('apiKeyStatusHint'),
        testConnectionBtn: document.getElementById('testConnectionBtn'),
        testFeedbackBox: document.getElementById('testFeedbackBox'),
        
        // Rename Modal
        renameModal: document.getElementById('renameModal'),
        renameTitleInput: document.getElementById('renameTitleInput'),
        closeRenameBtn: document.getElementById('closeRenameBtn'),
        cancelRenameBtn: document.getElementById('cancelRenameBtn'),
        confirmRenameBtn: document.getElementById('confirmRenameBtn'),
        
        // Delete Conversation Modal
        deleteModal: document.getElementById('deleteModal'),
        deleteConvTitle: document.getElementById('deleteConvTitle'),
        closeDeleteBtn: document.getElementById('closeDeleteBtn'),
        cancelDeleteBtn: document.getElementById('cancelDeleteBtn'),
        confirmDeleteBtn: document.getElementById('confirmDeleteBtn'),

        // Delete Message Modal
        deleteMessageModal: document.getElementById('deleteMessageModal'),
        closeDeleteMsgBtn: document.getElementById('closeDeleteMsgBtn'),
        cancelDeleteMsgBtn: document.getElementById('cancelDeleteMsgBtn'),
        confirmDeleteMsgBtn: document.getElementById('confirmDeleteMsgBtn'),
        
        // Toasts
        toastContainer: document.getElementById('toastContainer')
    };

    function secureFetch(input, options = {}) {
        const headers = new Headers(options.headers || {});
        const method = (options.method || 'GET').toUpperCase();
        const csrfToken = elements.app?.dataset.csrfToken;
        if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && csrfToken) {
            headers.set('X-CSRF-Token', csrfToken);
        }
        return window.fetch(input, { ...options, headers, credentials: 'same-origin' });
    }

    let activeDialog = null;
    let activeDialogClose = null;
    let dialogReturnFocus = null;
    let mobileSidebarReturnFocus = null;

    // =========================================================================
    // Initialization
    // =========================================================================

    function init() {
        configureMarkdown();
        bindEvents();
        refreshLucideIcons();
        loadConfig();
        loadConversations();
    }

    // Configure Marked.js with custom code-block highlighting & table rendering
    function configureMarkdown() {
        if (typeof marked === 'undefined') return;

        const renderer = new marked.Renderer();
        
        // Custom code block renderer with language title and copy button
        renderer.code = function (codeOrToken, infostring) {
            let code = '';
            let lang = '';
            if (typeof codeOrToken === 'object' && codeOrToken !== null) {
                code = codeOrToken.text || '';
                lang = codeOrToken.lang || '';
            } else {
                code = codeOrToken || '';
                lang = infostring || '';
            }

            const language = (lang || 'plaintext').toLowerCase().trim().split(/\s+/)[0];
            let highlightedCode = code;
            
            if (typeof hljs !== 'undefined' && hljs.getLanguage(language)) {
                try {
                    highlightedCode = hljs.highlight(code, { language }).value;
                } catch (e) {
                    highlightedCode = escapeHtml(code);
                }
            } else {
                highlightedCode = escapeHtml(code);
            }

            return `
                <div class="code-block-wrapper">
                    <div class="code-block-header">
                        <span class="code-lang-tag">${escapeHtml(language)}</span>
                        <button class="code-copy-btn" type="button" data-raw-code="${encodeURIComponent(code)}" title="Copy code">
                            <i data-lucide="copy"></i>
                            <span>Copy</span>
                        </button>
                    </div>
                    <pre><code class="hljs language-${escapeHtml(language)}">${highlightedCode}</code></pre>
                </div>
            `;
        };

        // Table renderer ensuring responsive container wrapper and valid HTML
        renderer.table = function (headerOrToken, body) {
            // Check if Marked provided a token object (Marked v12+)
            if (typeof headerOrToken === 'object' && headerOrToken !== null) {
                const token = headerOrToken;
                let headerHtml = '';
                if (token.header && Array.isArray(token.header)) {
                    headerHtml = '<tr>' + token.header.map(cell => {
                        const cellContent = cell.html || cell.text || '';
                        const align = cell.align ? ` align="${cell.align}"` : '';
                        return `<th${align}>${cellContent}</th>`;
                    }).join('') + '</tr>';
                }
                let bodyHtml = '';
                if (token.rows && Array.isArray(token.rows)) {
                    bodyHtml = token.rows.map(row => {
                        const rowCells = row.map(cell => {
                            const cellContent = cell.html || cell.text || '';
                            const align = cell.align ? ` align="${cell.align}"` : '';
                            return `<td${align}>${cellContent}</td>`;
                        }).join('');
                        return `<tr>${rowCells}</tr>`;
                    }).join('\n');
                }
                return `
                    <div class="table-container">
                        <table>
                            <thead>${headerHtml}</thead>
                            <tbody>${bodyHtml}</tbody>
                        </table>
                    </div>
                `;
            }

            // Standard marked arguments: header (string), body (string)
            return `
                <div class="table-container">
                    <table>
                        <thead>${headerOrToken || ''}</thead>
                        <tbody>${body || ''}</tbody>
                    </table>
                </div>
            `;
        };

        marked.setOptions({
            renderer: renderer,
            gfm: true,
            breaks: true
        });
    }

    function renderMarkdownSafe(markdownText) {
        if (!markdownText) return '';
        if (typeof marked === 'undefined') {
            return escapeHtml(markdownText).replace(/\n/g, '<br>');
        }
        const rawHtml = marked.parse(markdownText);
        if (typeof DOMPurify !== 'undefined') {
            return DOMPurify.sanitize(rawHtml, {
                ADD_TAGS: [
                    'button', 'i', 'code', 'pre', 'span',
                    'table', 'thead', 'tbody', 'tr', 'th', 'td',
                    'blockquote', 'div', 'hr', 'mark', 'kbd'
                ],
                ADD_ATTR: [
                    'data-raw-code', 'data-lucide', 'class',
                    'data-id', 'title', 'target', 'rel'
                ]
            });
        }
        // Fail closed when the sanitizer CDN is unavailable. Plain text remains usable,
        // while untrusted model output is never inserted as raw HTML.
        return escapeHtml(markdownText).replace(/\n/g, '<br>');
    }

    function refreshLucideIcons(parent = document) {
        if (typeof lucide !== 'undefined') {
            lucide.createIcons({ root: parent });
        }
    }

    // =========================================================================
    // Event Listeners & Binding
    // =========================================================================

    function bindEvents() {
        // Textarea auto-resize & Enter to send
        elements.messageTextarea.addEventListener('input', handleTextareaInput);
        elements.messageTextarea.addEventListener('keydown', handleTextareaKeyDown);

        // Send & Stop buttons
        elements.sendBtn.addEventListener('click', () => submitMessage());
        elements.stopBtn.addEventListener('click', stopGeneration);
        window.addEventListener('basim:chat-submit', event => {
            submitMessage(event.detail?.text);
        });
        window.addEventListener('basim:chat-stop', stopGeneration);

        // Sidebar toggles
        elements.sidebarCollapseBtn.addEventListener('click', toggleSidebarCollapse);
        elements.sidebarExpandBtn.addEventListener('click', toggleSidebarCollapse);
        elements.mobileMenuBtn.addEventListener('click', openMobileSidebar);
        elements.sidebarBackdrop.addEventListener('click', () => closeMobileSidebar(true));
        elements.aboutBtn.addEventListener('click', openAboutModal);
        elements.closeAboutBtn.addEventListener('click', closeAboutModal);
        elements.aboutModal.addEventListener('click', (event) => {
            if (event.target === elements.aboutModal) closeAboutModal();
        });

        // New Chat
        elements.newChatBtn.addEventListener('click', () => startNewChat());
        elements.topbarNewChatBtn.addEventListener('click', () => startNewChat());

        // Search Conversations
        elements.conversationSearchInput.addEventListener('input', handleConversationSearch);

        // Suggested Prompts
        document.querySelectorAll('.suggestion-card').forEach(card => {
            card.addEventListener('click', () => {
                const prompt = card.getAttribute('data-prompt');
                if (prompt) {
                    submitMessage(prompt);
                }
            });
        });

        // Settings Modal
        elements.settingsBtn.addEventListener('click', openSettingsModal);
        elements.topbarSettingsBtn.addEventListener('click', openSettingsModal);
        elements.calloutConfigureBtn.addEventListener('click', openSettingsModal);
        elements.closeSettingsBtn.addEventListener('click', closeSettingsModal);
        elements.cancelSettingsBtn.addEventListener('click', closeSettingsModal);
        elements.testConnectionBtn.addEventListener('click', handleTestConnection);

        // Rename Modal (conversation row actions remain the rename entry point)
        elements.closeRenameBtn.addEventListener('click', closeRenameModal);
        elements.cancelRenameBtn.addEventListener('click', closeRenameModal);
        elements.confirmRenameBtn.addEventListener('click', submitRename);

        // Delete Conversation Modal
        elements.closeDeleteBtn.addEventListener('click', closeDeleteModal);
        elements.cancelDeleteBtn.addEventListener('click', closeDeleteModal);
        elements.confirmDeleteBtn.addEventListener('click', submitDelete);

        // Delete Message Modal
        if (elements.closeDeleteMsgBtn) elements.closeDeleteMsgBtn.addEventListener('click', closeDeleteMessageModal);
        if (elements.cancelDeleteMsgBtn) elements.cancelDeleteMsgBtn.addEventListener('click', closeDeleteMessageModal);
        if (elements.confirmDeleteMsgBtn) elements.confirmDeleteMsgBtn.addEventListener('click', submitDeleteMessage);

        // Global Shortcuts
        document.addEventListener('keydown', (e) => {
            if (activeDialog) {
                if (e.key === 'Escape') {
                    e.preventDefault();
                    activeDialogClose?.();
                } else if (e.key === 'Tab') {
                    trapFocus(activeDialog, e);
                }
                return;
            }

            if (elements.sidebar.classList.contains('open')) {
                if (e.key === 'Escape') {
                    e.preventDefault();
                    closeMobileSidebar(true);
                    return;
                }
                if (e.key === 'Tab') {
                    trapFocus(elements.sidebar, e);
                    return;
                }
            }

            // Cmd+K or Ctrl+K for New Chat
            if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
                e.preventDefault();
                startNewChat();
            }
        });

        // Chat Viewport Scroll
        elements.chatViewport.addEventListener('scroll', handleChatScroll);
        elements.scrollBottomBtn.addEventListener('click', scrollToBottom);

        // Delegated Code Block Copy & Message Copy
        elements.messagesContainer.addEventListener('click', handleContainerClick);
    }

    // =========================================================================
    // Textarea & Input Handling
    // =========================================================================

    function handleTextareaInput() {
        const textarea = elements.messageTextarea;
        textarea.style.height = 'auto';
        const newHeight = Math.min(Math.max(textarea.scrollHeight, 24), 200);
        textarea.style.height = newHeight + 'px';

        const hasText = textarea.value.trim().length > 0;
        elements.sendBtn.disabled = !hasText || state.isGenerating;
    }

    function handleTextareaKeyDown(e) {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            if (!elements.sendBtn.disabled && !state.isGenerating) {
                submitMessage();
            }
        }
    }

    // =========================================================================
    // API Gateway & Config
    // =========================================================================

    async function loadConfig() {
        try {
            const res = await secureFetch('/api/config');
            const data = await res.json();
            if (data.success && data.config) {
                state.config = data.config;
                state.providers = data.providers || null;
                updateConfigUI();
            }
        } catch (err) {
            console.error('Failed to load configuration:', err);
        }
    }

    function updateConfigUI() {
        const nvidiaStatus = state.providers?.providers?.nvidia;
        const isConfigured = nvidiaStatus ? nvidiaStatus.configured : state.config.is_configured;
        const model = nvidiaStatus?.model || state.config.model || 'NVIDIA NIM';

        elements.currentModelLabel.textContent = 'Private workspace';
        elements.currentModelLabel.title = 'Workspace';
        elements.configuredModelLabel.textContent = model;
        window.dispatchEvent(new CustomEvent('basim:model-config', { detail: { model } }));
        elements.statusBadge.textContent = 'Private workspace';
        elements.statusBadge.className = 'brand-badge';
        if (isConfigured) {
            elements.setupCallout.style.display = 'none';
        } else if (!state.currentConversationId && elements.welcomeScreen.style.display !== 'none') {
            elements.setupCallout.style.display = 'flex';
        }
        elements.apiKeyStatusHint.textContent = `NVIDIA NIM: ${isConfigured ? 'configured' : 'not configured'}.`;
    }

    function getFocusableElements(container) {
        return [...container.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])')]
            .filter(element => element.getClientRects().length > 0 && element.getAttribute('aria-hidden') !== 'true');
    }

    function trapFocus(container, event) {
        const focusable = getFocusableElements(container);
        if (!focusable.length) {
            event.preventDefault();
            container.focus();
            return;
        }
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        const outside = !container.contains(document.activeElement);
        if (event.shiftKey && (document.activeElement === first || outside)) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && (document.activeElement === last || outside)) {
            event.preventDefault();
            first.focus();
        }
    }

    function showDialog(dialog, initialFocus, closeHandler) {
        dialogReturnFocus = document.activeElement;
        activeDialog = dialog;
        activeDialogClose = closeHandler;
        dialog.style.display = 'flex';
        (initialFocus || getFocusableElements(dialog)[0] || dialog).focus({ preventScroll: true });
    }

    function hideDialog(dialog) {
        dialog.style.display = 'none';
        if (activeDialog !== dialog) return;
        activeDialog = null;
        activeDialogClose = null;
        const target = dialogReturnFocus;
        dialogReturnFocus = null;
        const targetIsHiddenSidebarControl = target?.closest('#sidebar') && !elements.sidebar.classList.contains('open') && window.matchMedia('(max-width: 700px)').matches;
        if (target?.isConnected && !target.disabled && target.getClientRects().length > 0 && !targetIsHiddenSidebarControl) {
            target.focus({ preventScroll: true });
        } else if (window.matchMedia('(max-width: 700px)').matches) {
            elements.mobileMenuBtn.focus({ preventScroll: true });
        } else {
            const fallback = [elements.conversationSearchInput, elements.messageTextarea, elements.topbarSettingsBtn]
                .find(element => element?.isConnected && element.getClientRects().length > 0);
            fallback?.focus({ preventScroll: true });
        }
    }

    function openSettingsModal() {
        elements.testFeedbackBox.style.display = 'none';
        closeMobileSidebar();
        showDialog(elements.settingsModal, elements.closeSettingsBtn, closeSettingsModal);
        refreshLucideIcons(elements.settingsModal);
    }

    function closeSettingsModal() {
        hideDialog(elements.settingsModal);
    }

    function openAboutModal() {
        closeMobileSidebar();
        showDialog(elements.aboutModal, elements.closeAboutBtn, closeAboutModal);
        refreshLucideIcons(elements.aboutModal);
    }

    function closeAboutModal() {
        hideDialog(elements.aboutModal);
    }

    async function handleTestConnection() {
        const box = elements.testFeedbackBox;
        box.style.display = 'block';
        box.className = 'test-feedback-box';
        box.innerHTML = 'Testing connection to NVIDIA NIM...';

        try {
            const res = await secureFetch('/api/test-connection', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            });
            const data = await res.json();
            if (data.success) {
                box.className = 'test-feedback-box success';
                box.innerHTML = `✓ ${escapeHtml(data.message)}`;
            } else {
                box.className = 'test-feedback-box error';
                box.innerHTML = `✕ ${escapeHtml(data.error)}`;
            }
        } catch (err) {
            box.className = 'test-feedback-box error';
            box.innerHTML = `✕ Connection test failed: ${escapeHtml(err.message)}`;
        }
    }

    // =========================================================================
    // Conversation Management
    // =========================================================================

    async function loadConversations() {
        try {
            const res = await secureFetch('/api/conversations');
            if (!res.ok) {
                showToast(res.status === 401
                    ? 'Your session expired. Sign in again to load chat history.'
                    : 'Chat history is unavailable. Please try again later.', 'error');
                return;
            }
            const data = await res.json();
            if (!data.success || !Array.isArray(data.conversations)) {
                showToast('Chat history could not be loaded. Please try again.', 'error');
                return;
            }
            state.conversations = data.conversations;
            renderConversationList();
        } catch {
            showToast('Unable to load chat history. Check your connection and try again.', 'error');
        }
    }

    function renderConversationList(filteredConversations = null) {
        const list = elements.conversationList;
        list.innerHTML = '';
        
        const convs = filteredConversations || state.conversations;

        if (convs.length === 0) {
            elements.historyEmpty.style.display = 'flex';
            refreshLucideIcons(elements.historyEmpty);
            return;
        }

        elements.historyEmpty.style.display = 'none';

        convs.forEach(conv => {
            const li = document.createElement('li');
            li.className = 'conversation-item' + (conv.id === state.currentConversationId ? ' active' : '');
            li.setAttribute('data-id', conv.id);
            const safeConversationId = escapeHtml(String(conv.id || ''));

            li.innerHTML = `
                <div class="conversation-item-title" title="${escapeHtml(conv.title)}">
                    <i data-lucide="message-square"></i>
                    <span>${escapeHtml(conv.title)}</span>
                </div>
                <div class="conversation-actions">
                    <button type="button" class="action-icon-btn rename-action" title="Rename" aria-label="Rename conversation" data-id="${safeConversationId}">
                        <i data-lucide="pencil"></i>
                    </button>
                    <button type="button" class="action-icon-btn delete-action" title="Delete" aria-label="Delete conversation" data-id="${safeConversationId}">
                        <i data-lucide="trash-2"></i>
                    </button>
                </div>
            `;

            // Click conversation to load
            li.addEventListener('click', (e) => {
                if (e.target.closest('.conversation-actions')) return;
                selectConversation(conv.id);
            });

            // Rename button click
            const renameBtn = li.querySelector('.rename-action');
            renameBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                openRenameModal(conv.id, conv.title);
            });

            // Delete button click
            const deleteBtn = li.querySelector('.delete-action');
            deleteBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                openDeleteModal(conv.id, conv.title);
            });

            list.appendChild(li);
        });

        refreshLucideIcons(list);
    }

    function handleConversationSearch() {
        const query = elements.conversationSearchInput.value.trim().toLowerCase();
        if (!query) {
            renderConversationList();
            return;
        }
        const filtered = state.conversations.filter(c => c.title.toLowerCase().includes(query));
        renderConversationList(filtered);
    }

    async function selectConversation(convId) {
        if (state.isGenerating) {
            showToast('Please wait for current response to finish or click stop.', 'info');
            return;
        }

        try {
            const res = await secureFetch(`/api/conversations/${encodeURIComponent(convId)}`);
            const data = await res.json();
            if (data.success && data.conversation) {
                const conv = data.conversation;
                state.currentConversationId = conv.id;
                elements.currentConversationTitle.textContent = conv.title;
                
                // Hide welcome screen, show messages
                elements.welcomeScreen.style.display = 'none';
                elements.messagesContainer.style.display = 'flex';
                elements.messagesContainer.innerHTML = '';

                // Render all messages
                (conv.messages || []).forEach(msg => {
                    appendMessageToDOM(msg.role, msg.content, msg.id);
                });

                updateRegenerateButtons();
                renderConversationList();
                scrollToBottom();
                closeMobileSidebar();
            } else {
                showToast('Failed to load conversation', 'error');
            }
        } catch (err) {
            showToast('Network error loading conversation', 'error');
        }
    }

    function startNewChat() {
        if (state.isGenerating) {
            stopGeneration();
        }
        state.currentConversationId = null;
        elements.currentConversationTitle.textContent = 'New Chat';
        elements.messagesContainer.innerHTML = '';
        elements.messagesContainer.style.display = 'none';
        elements.welcomeScreen.style.display = 'flex';
        
        // Show setup callout if not configured
        if (!state.config.is_configured) {
            elements.setupCallout.style.display = 'flex';
        }

        renderConversationList();
        elements.messageTextarea.value = '';
        handleTextareaInput();
        elements.messageTextarea.focus();
        closeMobileSidebar();
        refreshLucideIcons(elements.welcomeScreen);
    }

    // Rename Modal Logic
    function openRenameModal(convId, currentTitle) {
        state.renameTargetId = convId;
        elements.renameTitleInput.value = currentTitle;
        showDialog(elements.renameModal, elements.renameTitleInput, closeRenameModal);
        refreshLucideIcons(elements.renameModal);
    }

    function closeRenameModal() {
        hideDialog(elements.renameModal);
        state.renameTargetId = null;
    }

    async function submitRename() {
        const newTitle = elements.renameTitleInput.value.trim();
        if (!newTitle || !state.renameTargetId) return;

        try {
            const res = await secureFetch(`/api/conversations/${encodeURIComponent(state.renameTargetId)}`, {
                method: 'PATCH',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title: newTitle })
            });
            const data = await res.json();
            if (data.success) {
                // Update local state
                const target = state.conversations.find(c => c.id === state.renameTargetId);
                if (target) target.title = newTitle;
                if (state.currentConversationId === state.renameTargetId) {
                    elements.currentConversationTitle.textContent = newTitle;
                }
                renderConversationList();
                closeRenameModal();
                showToast('Conversation renamed', 'success');
            } else {
                showToast(data.error || 'Failed to rename', 'error');
            }
        } catch (err) {
            showToast('Error renaming conversation', 'error');
        }
    }

    // Delete Modal Logic
    function openDeleteModal(convId, title) {
        state.deleteTargetId = convId;
        elements.deleteConvTitle.textContent = `"${title}"`;
        showDialog(elements.deleteModal, elements.cancelDeleteBtn, closeDeleteModal);
        refreshLucideIcons(elements.deleteModal);
    }

    function closeDeleteModal() {
        hideDialog(elements.deleteModal);
        state.deleteTargetId = null;
    }

    async function submitDelete() {
        if (!state.deleteTargetId) return;
        const targetId = state.deleteTargetId;

        try {
            const res = await secureFetch(`/api/conversations/${encodeURIComponent(targetId)}`, {
                method: 'DELETE'
            });
            const data = await res.json();
            if (data.success) {
                state.conversations = state.conversations.filter(c => c.id !== targetId);
                if (state.currentConversationId === targetId) {
                    startNewChat();
                } else {
                    renderConversationList();
                }
                closeDeleteModal();
                showToast('Conversation deleted', 'success');
            } else {
                showToast(data.error || 'Failed to delete', 'error');
            }
        } catch (err) {
            showToast('Error deleting conversation', 'error');
        }
    }

    // =========================================================================
    // Chat Message Submission & Real-time Streaming
    // =========================================================================

    async function submitMessage(explicitText = null) {
        const text = (explicitText ?? elements.messageTextarea.value).trim();
        if (!text || state.isGenerating) return;

        // Reset textarea
        elements.messageTextarea.value = '';
        handleTextareaInput();

        // Ensure messages container is visible
        elements.welcomeScreen.style.display = 'none';
        elements.messagesContainer.style.display = 'flex';

        // 1. Append user message to DOM
        appendMessageToDOM('user', text);
        scrollToBottom();

        // 2. Prepare assistant message placeholder
        const assistantRow = createAssistantMessagePlaceholder();
        elements.messagesContainer.appendChild(assistantRow);
        refreshLucideIcons(assistantRow);
        scrollToBottom();

        const contentElem = assistantRow.querySelector('.message-content');
        const actionsElem = assistantRow.querySelector('.message-actions-bar');
        
        // Setup generation state & abort controller
        state.isGenerating = true;
        setGeneratingUI(true);
        window.dispatchEvent(new CustomEvent('basim:generation-state', { detail: { busy: true } }));
        window.dispatchEvent(new CustomEvent('basim:generation-status', {
            detail: { busy: true, label: 'Preparing response' }
        }));
        state.abortController = new AbortController();

        let accumulatedReply = '';

        try {
            const response = await secureFetch('/api/chat', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'text/event-stream'
                },
                body: JSON.stringify({
                    message: text,
                    conversation_id: state.currentConversationId,
                    stream: true
                }),
                signal: state.abortController.signal
            });

            if (!response.ok) {
                let errorMsg = `Server error (${response.status})`;
                try {
                    const errJson = await response.json();
                    errorMsg = errJson.error || errorMsg;
                } catch (e) {}
                throw new Error(errorMsg);
            }

            // Stream reading
            let hasReceivedChunk = false;
            let completed = false;
            for await (const event of readSseEvents(response)) {
                if (event.type === 'start') {
                    if (!state.currentConversationId && event.conversation_id) {
                        state.currentConversationId = event.conversation_id;
                        // Reload conversations in sidebar
                        loadConversations();
                    }
                } else if (event.type === 'chunk') {
                    if (!hasReceivedChunk) {
                        hasReceivedChunk = true;
                        contentElem.innerHTML = ''; // clear loading dots
                        window.dispatchEvent(new CustomEvent('basim:generation-status', {
                            detail: { busy: true, label: 'Receiving response' }
                        }));
                    }
                    accumulatedReply += event.delta;
                    renderStreamingMarkdown(contentElem, accumulatedReply);
                    if (state.autoScrollEnabled) scrollToBottom();
                } else if (event.type === 'done') {
                    completed = true;
                    window.dispatchEvent(new CustomEvent('basim:generation-status', {
                        detail: { busy: false, label: 'Response complete' }
                    }));
                    accumulatedReply = event.full_text || accumulatedReply;
                    finalizeAssistantMessage(contentElem, actionsElem, accumulatedReply, event.message_id);
                    if (event.title) {
                        elements.currentConversationTitle.textContent = event.title;
                    }
                    loadConversations();
                } else if (event.type === 'error') {
                    const error = new Error(event.error || 'Response unavailable.');
                    error.isConfigError = Boolean(event.is_config_error);
                    throw error;
                }
                if (completed) break;
            }
            if (!completed) throw new Error('The response stream ended before completion. Please try again.');


        } catch (err) {
            if (err.name === 'AbortError') {
                window.dispatchEvent(new CustomEvent('basim:generation-status', {
                    detail: { busy: false, label: 'Generation stopped' }
                }));
                if (accumulatedReply) {
                    finalizeAssistantMessage(contentElem, actionsElem, accumulatedReply + '\n\n*(Generation stopped)*');
                } else {
                    assistantRow.remove();
                }
                showToast('Generation stopped', 'info');
            } else {
                window.dispatchEvent(new CustomEvent('basim:generation-status', {
                    detail: { busy: false, label: 'Response unavailable' }
                }));
                renderInlineError(contentElem, err.message, err.isConfigError || err.message.includes('API') || err.message.includes('configured'));
            }
        } finally {
            state.isGenerating = false;
            state.abortController = null;
            setGeneratingUI(false);
            window.dispatchEvent(new CustomEvent('basim:generation-state', { detail: { busy: false } }));
            window.dispatchEvent(new CustomEvent('basim:focus-composer'));
            elements.messageTextarea.focus();
            updateRegenerateButtons();
        }
    }

    function stopGeneration() {
        if (state.abortController) {
            state.abortController.abort();
        }
    }

    function setGeneratingUI(isGenerating) {
        if (isGenerating) {
            elements.sendBtn.style.display = 'none';
            elements.stopBtn.style.display = 'flex';
            elements.messageTextarea.placeholder = "BASIM'S AI is thinking...";
        } else {
            elements.stopBtn.style.display = 'none';
            elements.sendBtn.style.display = 'flex';
            elements.messageTextarea.placeholder = "Message BASIM'S AI...";
            handleTextareaInput();
        }
    }

    // =========================================================================
    // DOM Message Rendering Helpers
    // =========================================================================

    function updateRegenerateButtons() {
        const aiRows = elements.messagesContainer.querySelectorAll('.message-row.ai-row');
        aiRows.forEach((row, index) => {
            const isLastAiRow = (index === aiRows.length - 1);
            const regenBtn = row.querySelector('.regenerate-msg-btn');
            if (regenBtn) {
                regenBtn.style.display = isLastAiRow ? 'inline-flex' : 'none';
            }
        });
    }

    function checkEmptyConversation() {
        const remaining = elements.messagesContainer.querySelectorAll('.message-row');
        if (remaining.length === 0) {
            elements.messagesContainer.style.display = 'none';
            elements.welcomeScreen.style.display = 'flex';
            refreshLucideIcons(elements.welcomeScreen);
        }
    }

    function openDeleteMessageModal(messageId, rowElem) {
        state.deleteTargetMessageId = messageId;
        state.deleteTargetMessageRow = rowElem;
        if (elements.deleteMessageModal) {
            showDialog(elements.deleteMessageModal, elements.cancelDeleteMsgBtn, closeDeleteMessageModal);
            refreshLucideIcons(elements.deleteMessageModal);
        }
    }

    function closeDeleteMessageModal() {
        if (elements.deleteMessageModal) {
            hideDialog(elements.deleteMessageModal);
        }
        state.deleteTargetMessageId = null;
        state.deleteTargetMessageRow = null;
    }

    async function submitDeleteMessage() {
        const msgId = state.deleteTargetMessageId;
        const row = state.deleteTargetMessageRow;

        if (!row) {
            closeDeleteMessageModal();
            return;
        }

        if (!msgId) {
            row.remove();
            closeDeleteMessageModal();
            updateRegenerateButtons();
            checkEmptyConversation();
            return;
        }

        try {
            const res = await secureFetch(`/api/messages/${encodeURIComponent(msgId)}`, { method: 'DELETE' });
            const data = await res.json();
            if (data.success) {
                row.remove();
                closeDeleteMessageModal();
                updateRegenerateButtons();
                checkEmptyConversation();
                loadConversations();
                showToast('Message deleted', 'success');
            } else {
                showToast(data.error || 'Failed to delete message', 'error');
            }
        } catch (err) {
            showToast('Error deleting message: ' + err.message, 'error');
        }
    }

    function appendMessageToDOM(role, content, messageId = null) {
        const isUser = role === 'user';
        const row = document.createElement('div');
        row.className = `message-row ${isUser ? 'user-row' : 'ai-row'}`;
        if (messageId) row.setAttribute('data-message-id', messageId);

        if (isUser) {
            row.innerHTML = `
                <div class="user-message-stack">
                    <div class="message-bubble">
                        <div class="message-content">${escapeHtml(content)}</div>
                    </div>
                    <div class="message-actions-bar">
                        <button class="msg-action-btn delete-msg-btn" type="button" title="Delete message" aria-label="Delete message">
                            <i data-lucide="trash-2"></i>
                            <span>Delete</span>
                        </button>
                    </div>
                </div>
            `;
        } else {
            row.innerHTML = `
                <div class="message-avatar">
                    <img class="assistant-logo" src="${escapeHtml(elements.app.dataset.logoUrl)}" alt="" aria-hidden="true">
                </div>
                <div class="message-bubble">
                    <div class="message-content">${renderMarkdownSafe(content)}</div>
                    <div class="message-actions-bar">
                        <button class="msg-action-btn copy-msg-btn" type="button" title="Copy response" aria-label="Copy response">
                            <i data-lucide="copy"></i>
                            <span>Copy</span>
                        </button>
                        <button class="msg-action-btn regenerate-msg-btn" type="button" title="Regenerate response" aria-label="Regenerate response">
                            <i data-lucide="refresh-cw"></i>
                            <span>Regenerate</span>
                        </button>
                        <button class="msg-action-btn delete-msg-btn" type="button" title="Delete message" aria-label="Delete message">
                            <i data-lucide="trash-2"></i>
                            <span>Delete</span>
                        </button>
                    </div>
                </div>
            `;
        }

        elements.messagesContainer.appendChild(row);
        refreshLucideIcons(row);
        updateRegenerateButtons();
        return row;
    }

    function createAssistantMessagePlaceholder() {
        const row = document.createElement('div');
        row.className = 'message-row ai-row';
        row.innerHTML = `
            <div class="message-avatar">
                <img class="assistant-logo" src="${escapeHtml(elements.app.dataset.logoUrl)}" alt="" aria-hidden="true">
            </div>
            <div class="message-bubble">
                <div class="message-content">
                    <div class="ai-loading-indicator">
                        <span></span>
                        <span></span>
                        <span></span>
                    </div>
                </div>
                <div class="message-actions-bar"></div>
            </div>
        `;
        return row;
    }

    function renderStreamingMarkdown(contentElem, markdownText) {
        const rendered = renderMarkdownSafe(markdownText);
        contentElem.innerHTML = rendered + '<span class="streaming-cursor"></span>';
        refreshLucideIcons(contentElem);
    }

    function finalizeAssistantMessage(contentElem, actionsElem, fullMarkdown, messageId = null) {
        contentElem.innerHTML = renderMarkdownSafe(fullMarkdown);
        refreshLucideIcons(contentElem);

        actionsElem.innerHTML = `
            <button class="msg-action-btn copy-msg-btn" type="button" title="Copy response" aria-label="Copy response">
                <i data-lucide="copy"></i>
                <span>Copy</span>
            </button>
            <button class="msg-action-btn regenerate-msg-btn" type="button" title="Regenerate response" aria-label="Regenerate response">
                <i data-lucide="refresh-cw"></i>
                <span>Regenerate</span>
            </button>
            <button class="msg-action-btn delete-msg-btn" type="button" title="Delete message" aria-label="Delete message">
                <i data-lucide="trash-2"></i>
                <span>Delete</span>
            </button>
        `;
        refreshLucideIcons(actionsElem);

        if (messageId) {
            const row = contentElem.closest('.message-row');
            if (row) row.setAttribute('data-message-id', messageId);
        }

        updateRegenerateButtons();
    }

    async function* readSseEvents(response) {
        const reader = response.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buffer = '';
        try {
            while (true) {
                const { done, value } = await reader.read();
                buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
                if (done && buffer) buffer += '\n';
                const lines = buffer.split('\n');
                buffer = lines.pop();
                for (const line of lines) {
                    const trimmed = line.trim();
                    if (!trimmed.startsWith('data:')) continue;
                    let event;
                    try {
                        event = JSON.parse(trimmed.slice(5).trim());
                        if (!event || typeof event !== 'object' || Array.isArray(event)) throw new Error();
                    } catch {
                        // Never log response content or a parser exception containing it.
                        throw new Error('The response stream was incomplete or invalid. Please try again.');
                    }
                    yield event;
                }
                if (done) break;
            }
        } finally {
            try { await reader.cancel(); } catch { /* Already aborted/disconnected. */ }
            reader.releaseLock();
        }
    }

    async function regenerateLastResponse(targetAssistantRow = null) {
        if (!state.currentConversationId || state.isGenerating) return;

        // Ensure we strictly target the latest assistant response
        const aiRows = elements.messagesContainer.querySelectorAll('.message-row.ai-row');
        const lastAiRow = (aiRows.length > 0) ? aiRows[aiRows.length - 1] : null;
        const targetRow = targetAssistantRow || lastAiRow;
        if (!targetRow) return;

        const contentElem = targetRow.querySelector('.message-content');
        const actionsElem = targetRow.querySelector('.message-actions-bar');

        // Preserve prior state in case of network/quota error
        const priorHtml = contentElem ? contentElem.innerHTML : '';
        const priorActionsHtml = actionsElem ? actionsElem.innerHTML : '';

        if (contentElem) {
            contentElem.innerHTML = `
                <div class="ai-loading-indicator">
                    <span></span><span></span><span></span>
                </div>
            `;
        }
        if (actionsElem) actionsElem.innerHTML = '';

        scrollToBottom();

        state.isGenerating = true;
        setGeneratingUI(true);
        window.dispatchEvent(new CustomEvent('basim:generation-state', { detail: { busy: true } }));
        window.dispatchEvent(new CustomEvent('basim:generation-status', { detail: { busy: true, label: 'Preparing response' } }));
        state.abortController = new AbortController();

        let accumulatedReply = '';

        try {
            const response = await secureFetch('/api/chat/regenerate', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'text/event-stream'
                },
                body: JSON.stringify({
                    conversation_id: state.currentConversationId,
                    stream: true
                }),
                signal: state.abortController.signal
            });

            if (!response.ok) {
                let errorMsg = `Server error (${response.status})`;
                try {
                    const errJson = await response.json();
                    errorMsg = errJson.error || errorMsg;
                } catch (e) {}
                throw new Error(errorMsg);
            }

            let hasReceivedChunk = false;
            let completed = false;
            for await (const event of readSseEvents(response)) {
                if (event.type === 'chunk') {
                    if (!hasReceivedChunk) {
                        hasReceivedChunk = true;
                        window.dispatchEvent(new CustomEvent('basim:generation-status', { detail: { busy: true, label: 'Receiving response' } }));
                        contentElem.innerHTML = '';
                    }
                    accumulatedReply += event.delta;
                    renderStreamingMarkdown(contentElem, accumulatedReply);
                    if (state.autoScrollEnabled) scrollToBottom();
                } else if (event.type === 'done') {
                    completed = true;
                    window.dispatchEvent(new CustomEvent('basim:generation-status', { detail: { busy: false, label: 'Response complete' } }));
                    accumulatedReply = event.full_text || accumulatedReply;
                    finalizeAssistantMessage(contentElem, actionsElem, accumulatedReply, event.message_id);
                    loadConversations();
                } else if (event.type === 'error') {
                    const error = new Error(event.error || 'Response unavailable.');
                    error.isConfigError = Boolean(event.is_config_error);
                    throw error;
                }
                if (completed) break;
            }
            if (!completed) throw new Error('The response stream ended before completion. Please try again.');


        } catch (err) {
            window.dispatchEvent(new CustomEvent('basim:generation-status', {
                detail: { busy: false, label: err.name === 'AbortError' ? 'Generation stopped' : 'Response unavailable' }
            }));
            if (err.name === 'AbortError') {
                // The backend preserves the last completed response on cancellation.
                contentElem.innerHTML = priorHtml;
                if (actionsElem) actionsElem.innerHTML = priorActionsHtml;
                refreshLucideIcons(targetRow);
                updateRegenerateButtons();
                showToast('Generation stopped', 'info');
            } else {
                // Restore prior message on regeneration error
                contentElem.innerHTML = priorHtml;
                if (actionsElem) actionsElem.innerHTML = priorActionsHtml;
                refreshLucideIcons(targetRow);
                updateRegenerateButtons();
                showToast(err.message, 'error');
            }
        } finally {
            state.isGenerating = false;
            state.abortController = null;
            setGeneratingUI(false);
            window.dispatchEvent(new CustomEvent('basim:generation-state', { detail: { busy: false } }));
            window.dispatchEvent(new CustomEvent('basim:focus-composer'));
            elements.messageTextarea.focus();
            updateRegenerateButtons();
        }
    }

    function renderInlineError(contentElem, errorMessage, isConfigError = false) {
        contentElem.innerHTML = `
            <div class="chat-error-card">
                <i data-lucide="alert-circle"></i>
                <div class="chat-error-body">
                    <strong>Connection Issue</strong>
                    <p>${escapeHtml(errorMessage)}</p>
                    ${isConfigError ? `
                        <div class="chat-error-actions">
                            <button class="btn btn-sm btn-accent open-settings-inline-btn" type="button">
                                Open Settings & Connect Gateway
                            </button>
                        </div>
                    ` : ''}
                </div>
            </div>
        `;
        refreshLucideIcons(contentElem);

        const openBtn = contentElem.querySelector('.open-settings-inline-btn');
        if (openBtn) {
            openBtn.addEventListener('click', openSettingsModal);
        }
    }

    // =========================================================================
    // Copy & Clipboard Actions
    // =========================================================================

    function handleContainerClick(e) {
        // Copy Code Block button
        const copyCodeBtn = e.target.closest('.code-copy-btn');
        if (copyCodeBtn) {
            e.preventDefault();
            const rawCode = decodeURIComponent(copyCodeBtn.getAttribute('data-raw-code') || '');
            copyToClipboard(rawCode, copyCodeBtn, 'Copy');
            return;
        }

        // Copy Full AI Message button
        const copyMsgBtn = e.target.closest('.copy-msg-btn');
        if (copyMsgBtn) {
            e.preventDefault();
            const bubble = copyMsgBtn.closest('.message-bubble');
            if (bubble) {
                const content = bubble.querySelector('.message-content');
                if (content) {
                    copyToClipboard(content.innerText, copyMsgBtn, 'Copy');
                }
            }
            return;
        }

        // Regenerate AI Response button
        const regenBtn = e.target.closest('.regenerate-msg-btn');
        if (regenBtn) {
            e.preventDefault();
            if (state.isGenerating) {
                showToast('Please wait for current response to finish or click stop.', 'info');
                return;
            }
            const bubble = regenBtn.closest('.message-bubble');
            const row = bubble ? bubble.closest('.message-row') : null;
            regenerateLastResponse(row);
            return;
        }

        // Delete Single Message button
        const deleteMsgBtn = e.target.closest('.delete-msg-btn');
        if (deleteMsgBtn) {
            e.preventDefault();
            if (state.isGenerating) {
                showToast('Please wait for generation to complete or stop it first.', 'info');
                return;
            }
            const row = deleteMsgBtn.closest('.message-row');
            if (row) {
                const messageId = row.getAttribute('data-message-id');
                openDeleteMessageModal(messageId, row);
            }
            return;
        }
    }

    function copyToClipboard(text, buttonElem, originalLabel = 'Copy') {
        navigator.clipboard.writeText(text).then(() => {
            const span = buttonElem.querySelector('span');
            if (span) span.textContent = 'Copied!';

            const currentIcon = buttonElem.querySelector('i, svg');
            if (currentIcon) {
                const checkIcon = document.createElement('i');
                checkIcon.setAttribute('data-lucide', 'check');
                currentIcon.replaceWith(checkIcon);
                refreshLucideIcons(buttonElem);
            }

            setTimeout(() => {
                if (span) span.textContent = originalLabel;
                const activeIcon = buttonElem.querySelector('i, svg');
                if (activeIcon) {
                    const copyIcon = document.createElement('i');
                    copyIcon.setAttribute('data-lucide', 'copy');
                    activeIcon.replaceWith(copyIcon);
                    refreshLucideIcons(buttonElem);
                }
            }, 2000);
        }).catch(err => {
            console.error('Failed to copy to clipboard:', err);
            showToast('Failed to copy', 'error');
        });
    }

    // =========================================================================
    // Sidebar & Viewport Controls
    // =========================================================================

    function toggleSidebarCollapse() {
        const isCollapsed = elements.sidebar.classList.toggle('collapsed');
        elements.sidebarExpandBtn.style.display = isCollapsed ? 'flex' : 'none';
        elements.sidebarCollapseBtn.setAttribute('aria-expanded', String(!isCollapsed));
        elements.sidebarExpandBtn.setAttribute('aria-expanded', String(isCollapsed));
        refreshLucideIcons(elements.sidebarExpandBtn);
    }

    function openMobileSidebar() {
        mobileSidebarReturnFocus = elements.mobileMenuBtn;
        elements.sidebar.classList.add('open');
        elements.sidebarBackdrop.classList.add('open');
        elements.mobileMenuBtn.setAttribute('aria-expanded', 'true');
        (getFocusableElements(elements.sidebar)[0] || elements.sidebar).focus({ preventScroll: true });
    }

    function closeMobileSidebar(restoreFocus = false) {
        elements.sidebar.classList.remove('open');
        elements.sidebarBackdrop.classList.remove('open');
        elements.mobileMenuBtn.setAttribute('aria-expanded', 'false');
        if (restoreFocus && mobileSidebarReturnFocus?.isConnected) {
            mobileSidebarReturnFocus.focus({ preventScroll: true });
        }
        mobileSidebarReturnFocus = null;
    }

    function handleChatScroll() {
        const viewport = elements.chatViewport;
        const distanceFromBottom = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight;
        
        // Show/hide floating scroll button
        if (distanceFromBottom > 150) {
            elements.scrollBottomBtn.style.display = 'flex';
            state.autoScrollEnabled = false;
        } else {
            elements.scrollBottomBtn.style.display = 'none';
            state.autoScrollEnabled = true;
        }
        refreshLucideIcons(elements.scrollBottomBtn);
    }

    function scrollToBottom() {
        const viewport = elements.chatViewport;
        viewport.scrollTop = viewport.scrollHeight;
        elements.scrollBottomBtn.style.display = 'none';
        state.autoScrollEnabled = true;
    }

    // =========================================================================
    // Toasts & Utility Helpers
    // =========================================================================

    function showToast(message, type = 'info') {
        const toast = document.createElement('div');
        toast.className = `toast toast-${type}`;
        
        let iconName = 'info';
        if (type === 'success') iconName = 'check-circle';
        if (type === 'error') iconName = 'alert-triangle';

        toast.innerHTML = `
            <i data-lucide="${iconName}"></i>
            <span>${escapeHtml(message)}</span>
        `;

        elements.toastContainer.appendChild(toast);
        refreshLucideIcons(toast);

        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transform = 'translateY(10px)';
            setTimeout(() => toast.remove(), 250);
        }, 3200);
    }

    function escapeHtml(str) {
        if (!str) return '';
        return str
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    // Run on DOM ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
