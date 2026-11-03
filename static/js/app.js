/**
 * BASIM'S AI - Client-side Application Logic
 * Modern, responsive AI Chatbot interface with SSE streaming,
 * conversation management, and OpenAI-compatible gateway integration.
 */

(function () {
    'use strict';

    // Application State
    const state = {
        currentConversationId: null,
        conversations: [],
        isGenerating: false,
        abortController: null,
        config: {
            base_url: '',
            has_api_key: false,
            model: '',
            system_prompt: '',
            is_configured: false
        },
        deleteTargetId: null,
        renameTargetId: null,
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
        editTitleBtn: document.getElementById('editTitleBtn'),
        statusBadge: document.getElementById('statusBadge'),
        gatewayIndicator: document.getElementById('gatewayIndicator'),
        gatewayStatusText: document.getElementById('gatewayStatusText'),
        currentModelLabel: document.getElementById('currentModelLabel'),
        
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
        closeSettingsBtn: document.getElementById('closeSettingsBtn'),
        cancelSettingsBtn: document.getElementById('cancelSettingsBtn'),
        settingsForm: document.getElementById('settingsForm'),
        settingBaseUrl: document.getElementById('settingBaseUrl'),
        settingApiKey: document.getElementById('settingApiKey'),
        toggleApiKeyVisibility: document.getElementById('toggleApiKeyVisibility'),
        apiKeyEyeIcon: document.getElementById('apiKeyEyeIcon'),
        apiKeyStatusHint: document.getElementById('apiKeyStatusHint'),
        settingModel: document.getElementById('settingModel'),
        settingSystemPrompt: document.getElementById('settingSystemPrompt'),
        testConnectionBtn: document.getElementById('testConnectionBtn'),
        testFeedbackBox: document.getElementById('testFeedbackBox'),
        
        // Rename Modal
        renameModal: document.getElementById('renameModal'),
        renameTitleInput: document.getElementById('renameTitleInput'),
        closeRenameBtn: document.getElementById('closeRenameBtn'),
        cancelRenameBtn: document.getElementById('cancelRenameBtn'),
        confirmRenameBtn: document.getElementById('confirmRenameBtn'),
        
        // Delete Modal
        deleteModal: document.getElementById('deleteModal'),
        deleteConvTitle: document.getElementById('deleteConvTitle'),
        closeDeleteBtn: document.getElementById('closeDeleteBtn'),
        cancelDeleteBtn: document.getElementById('cancelDeleteBtn'),
        confirmDeleteBtn: document.getElementById('confirmDeleteBtn'),
        
        // Toasts
        toastContainer: document.getElementById('toastContainer')
    };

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

    // Configure Marked.js with custom code-block highlighting & rendering
    function configureMarkdown() {
        if (typeof marked === 'undefined') return;

        const renderer = new marked.Renderer();
        
        // Custom code block renderer with language title and copy button
        renderer.code = function (code, lang) {
            const language = (lang || 'plaintext').toLowerCase();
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
                        <span>${escapeHtml(language)}</span>
                        <button class="code-copy-btn" type="button" data-raw-code="${encodeURIComponent(code)}">
                            <i data-lucide="copy"></i>
                            <span>Copy code</span>
                        </button>
                    </div>
                    <pre><code class="hljs language-${escapeHtml(language)}">${highlightedCode}</code></pre>
                </div>
            `;
        };

        marked.setOptions({
            renderer: renderer,
            gfm: true,
            breaks: true,
            headerIds: false
        });
    }

    function renderMarkdownSafe(markdownText) {
        if (typeof marked === 'undefined') {
            return escapeHtml(markdownText).replace(/\n/g, '<br>');
        }
        const rawHtml = marked.parse(markdownText);
        if (typeof DOMPurify !== 'undefined') {
            return DOMPurify.sanitize(rawHtml, {
                ADD_TAGS: ['button', 'i', 'code', 'pre', 'span'],
                ADD_ATTR: ['data-raw-code', 'data-lucide', 'class']
            });
        }
        return rawHtml;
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

        // Sidebar toggles
        elements.sidebarCollapseBtn.addEventListener('click', toggleSidebarCollapse);
        elements.sidebarExpandBtn.addEventListener('click', toggleSidebarCollapse);
        elements.mobileMenuBtn.addEventListener('click', openMobileSidebar);
        elements.sidebarBackdrop.addEventListener('click', closeMobileSidebar);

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
                    elements.messageTextarea.value = prompt;
                    handleTextareaInput();
                    submitMessage();
                }
            });
        });

        // Settings Modal
        elements.settingsBtn.addEventListener('click', openSettingsModal);
        elements.topbarSettingsBtn.addEventListener('click', openSettingsModal);
        elements.gatewayIndicator.addEventListener('click', openSettingsModal);
        elements.calloutConfigureBtn.addEventListener('click', openSettingsModal);
        elements.closeSettingsBtn.addEventListener('click', closeSettingsModal);
        elements.cancelSettingsBtn.addEventListener('click', closeSettingsModal);
        elements.settingsForm.addEventListener('submit', handleSettingsSubmit);
        elements.testConnectionBtn.addEventListener('click', handleTestConnection);
        elements.toggleApiKeyVisibility.addEventListener('click', toggleApiKeyVisibility);

        // Rename Modal
        elements.editTitleBtn.addEventListener('click', () => {
            if (state.currentConversationId) {
                openRenameModal(state.currentConversationId, elements.currentConversationTitle.textContent);
            }
        });
        elements.closeRenameBtn.addEventListener('click', closeRenameModal);
        elements.cancelRenameBtn.addEventListener('click', closeRenameModal);
        elements.confirmRenameBtn.addEventListener('click', submitRename);

        // Delete Modal
        elements.closeDeleteBtn.addEventListener('click', closeDeleteModal);
        elements.cancelDeleteBtn.addEventListener('click', closeDeleteModal);
        elements.confirmDeleteBtn.addEventListener('click', submitDelete);

        // Global Shortcuts
        document.addEventListener('keydown', (e) => {
            // Cmd+K or Ctrl+K for New Chat
            if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
                e.preventDefault();
                startNewChat();
            }
            // Escape to close modals
            if (e.key === 'Escape') {
                closeSettingsModal();
                closeRenameModal();
                closeDeleteModal();
                closeMobileSidebar();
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
            const res = await fetch('/api/config');
            const data = await res.json();
            if (data.success && data.config) {
                state.config = data.config;
                updateConfigUI();
            }
        } catch (err) {
            console.error('Failed to load configuration:', err);
        }
    }

    function updateConfigUI() {
        const isConfigured = state.config.is_configured;
        
        // Status Badge
        if (isConfigured) {
            elements.statusBadge.textContent = 'Ready';
            elements.statusBadge.className = 'brand-badge ready';
            elements.setupCallout.style.display = 'none';
            elements.gatewayIndicator.querySelector('.indicator-dot').className = 'indicator-dot online';
            elements.gatewayStatusText.textContent = state.config.model || 'Connected';
        } else {
            elements.statusBadge.textContent = 'Setup Needed';
            elements.statusBadge.className = 'brand-badge needs-setup';
            if (!state.currentConversationId && elements.welcomeScreen.style.display !== 'none') {
                elements.setupCallout.style.display = 'flex';
            }
            elements.gatewayIndicator.querySelector('.indicator-dot').className = 'indicator-dot';
            elements.gatewayStatusText.textContent = 'Configure Gateway';
        }

        // Current model label in sidebar footer
        if (state.config.model) {
            elements.currentModelLabel.textContent = `Model: ${state.config.model}`;
            elements.currentModelLabel.title = state.config.model;
        } else {
            elements.currentModelLabel.textContent = 'Model: Not set';
        }

        // Populate Settings inputs
        elements.settingBaseUrl.value = state.config.base_url || '';
        elements.settingModel.value = state.config.model || '';
        elements.settingSystemPrompt.value = state.config.system_prompt || '';

        if (state.config.has_api_key) {
            elements.apiKeyStatusHint.textContent = `API Key is stored (${state.config.api_key_masked}). Enter a new one to replace it.`;
        } else {
            elements.apiKeyStatusHint.textContent = 'No API Key configured.';
        }
    }

    function openSettingsModal() {
        elements.testFeedbackBox.style.display = 'none';
        elements.settingsModal.style.display = 'flex';
        refreshLucideIcons(elements.settingsModal);
    }

    function closeSettingsModal() {
        elements.settingsModal.style.display = 'none';
    }

    function toggleApiKeyVisibility() {
        const input = elements.settingApiKey;
        const icon = elements.apiKeyEyeIcon;
        if (input.type === 'password') {
            input.type = 'text';
            icon.setAttribute('data-lucide', 'eye-off');
        } else {
            input.type = 'password';
            icon.setAttribute('data-lucide', 'eye');
        }
        refreshLucideIcons(elements.toggleApiKeyVisibility);
    }

    async function handleTestConnection() {
        const baseUrl = elements.settingBaseUrl.value.trim();
        const apiKey = elements.settingApiKey.value.trim();
        const model = elements.settingModel.value.trim();

        const box = elements.testFeedbackBox;
        box.style.display = 'block';
        box.className = 'test-feedback-box';
        box.innerHTML = 'Testing connection to AI gateway...';

        try {
            const res = await fetch('/api/test-connection', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ base_url: baseUrl, api_key: apiKey, model: model })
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

    async function handleSettingsSubmit(e) {
        e.preventDefault();
        const baseUrl = elements.settingBaseUrl.value.trim();
        const apiKey = elements.settingApiKey.value.trim();
        const model = elements.settingModel.value.trim();
        const systemPrompt = elements.settingSystemPrompt.value.trim();

        try {
            const res = await fetch('/api/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    base_url: baseUrl,
                    api_key: apiKey,
                    model: model,
                    system_prompt: systemPrompt
                })
            });
            const data = await res.json();
            if (data.success) {
                state.config = data.config;
                updateConfigUI();
                closeSettingsModal();
                showToast('Settings saved successfully', 'success');
            } else {
                showToast(data.error || 'Failed to save settings', 'error');
            }
        } catch (err) {
            showToast('Error saving settings: ' + err.message, 'error');
        }
    }

    // =========================================================================
    // Conversation Management
    // =========================================================================

    async function loadConversations() {
        try {
            const res = await fetch('/api/conversations');
            const data = await res.json();
            if (data.success) {
                state.conversations = data.conversations || [];
                renderConversationList();
            }
        } catch (err) {
            console.error('Failed to load conversations:', err);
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

            li.innerHTML = `
                <div class="conversation-item-title" title="${escapeHtml(conv.title)}">
                    <i data-lucide="message-square"></i>
                    <span>${escapeHtml(conv.title)}</span>
                </div>
                <div class="conversation-actions">
                    <button class="action-icon-btn rename-action" title="Rename" data-id="${conv.id}">
                        <i data-lucide="pencil"></i>
                    </button>
                    <button class="action-icon-btn delete-action" title="Delete" data-id="${conv.id}">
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
            const res = await fetch(`/api/conversations/${convId}`);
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
        elements.renameModal.style.display = 'flex';
        elements.renameTitleInput.focus();
        refreshLucideIcons(elements.renameModal);
    }

    function closeRenameModal() {
        elements.renameModal.style.display = 'none';
        state.renameTargetId = null;
    }

    async function submitRename() {
        const newTitle = elements.renameTitleInput.value.trim();
        if (!newTitle || !state.renameTargetId) return;

        try {
            const res = await fetch(`/api/conversations/${state.renameTargetId}`, {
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
        elements.deleteModal.style.display = 'flex';
        refreshLucideIcons(elements.deleteModal);
    }

    function closeDeleteModal() {
        elements.deleteModal.style.display = 'none';
        state.deleteTargetId = null;
    }

    async function submitDelete() {
        if (!state.deleteTargetId) return;
        const targetId = state.deleteTargetId;

        try {
            const res = await fetch(`/api/conversations/${targetId}`, {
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

    async function submitMessage() {
        const text = elements.messageTextarea.value.trim();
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
        state.abortController = new AbortController();

        let accumulatedReply = '';

        try {
            const response = await fetch('/api/chat', {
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
            const reader = response.body.getReader();
            const decoder = new TextDecoder('utf-8');
            let buffer = '';

            // Remove loading bounce dots once stream starts
            let hasReceivedChunk = false;

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop(); // Keep incomplete line in buffer

                for (const line of lines) {
                    const trimmed = line.trim();
                    if (!trimmed.startsWith('data: ')) continue;

                    const jsonStr = trimmed.substring(6).trim();
                    try {
                        const event = JSON.parse(jsonStr);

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
                            }
                            accumulatedReply += event.delta;
                            renderStreamingMarkdown(contentElem, accumulatedReply);
                            if (state.autoScrollEnabled) scrollToBottom();
                        } else if (event.type === 'done') {
                            accumulatedReply = event.full_text || accumulatedReply;
                            finalizeAssistantMessage(contentElem, actionsElem, accumulatedReply, event.message_id);
                            if (event.title) {
                                elements.currentConversationTitle.textContent = event.title;
                            }
                            loadConversations();
                        } else if (event.type === 'error') {
                            renderInlineError(contentElem, event.error, event.is_config_error);
                        }
                    } catch (e) {
                        console.warn('Error parsing SSE event:', e, jsonStr);
                    }
                }
            }

            // If done without explicit 'done' event
            if (hasReceivedChunk && !actionsElem.querySelector('.msg-action-btn')) {
                finalizeAssistantMessage(contentElem, actionsElem, accumulatedReply);
            }

        } catch (err) {
            if (err.name === 'AbortError') {
                if (accumulatedReply) {
                    finalizeAssistantMessage(contentElem, actionsElem, accumulatedReply + '\n\n*(Generation stopped)*');
                } else {
                    assistantRow.remove();
                }
                showToast('Generation stopped', 'info');
            } else {
                renderInlineError(contentElem, err.message, err.message.includes('API') || err.message.includes('configured'));
            }
        } finally {
            state.isGenerating = false;
            state.abortController = null;
            setGeneratingUI(false);
            elements.messageTextarea.focus();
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

    function appendMessageToDOM(role, content, messageId = null) {
        const isUser = role === 'user';
        const row = document.createElement('div');
        row.className = `message-row ${isUser ? 'user-row' : 'ai-row'}`;
        if (messageId) row.setAttribute('data-message-id', messageId);

        if (isUser) {
            row.innerHTML = `
                <div class="message-bubble">
                    <div class="message-content">${escapeHtml(content)}</div>
                </div>
                <div class="message-avatar">
                    <span>You</span>
                </div>
            `;
        } else {
            row.innerHTML = `
                <div class="message-avatar">
                    <i data-lucide="sparkles"></i>
                </div>
                <div class="message-bubble">
                    <div class="message-content">${renderMarkdownSafe(content)}</div>
                    <div class="message-actions-bar">
                        <button class="msg-action-btn copy-msg-btn" title="Copy response">
                            <i data-lucide="copy"></i>
                            <span>Copy</span>
                        </button>
                    </div>
                </div>
            `;
        }

        elements.messagesContainer.appendChild(row);
        refreshLucideIcons(row);
        return row;
    }

    function createAssistantMessagePlaceholder() {
        const row = document.createElement('div');
        row.className = 'message-row ai-row';
        row.innerHTML = `
            <div class="message-avatar">
                <i data-lucide="sparkles"></i>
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
            <button class="msg-action-btn copy-msg-btn" title="Copy response">
                <i data-lucide="copy"></i>
                <span>Copy</span>
            </button>
        `;
        refreshLucideIcons(actionsElem);

        if (messageId) {
            const row = contentElem.closest('.message-row');
            if (row) row.setAttribute('data-message-id', messageId);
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
            copyToClipboard(rawCode, copyCodeBtn, 'Copy code');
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
    }

    function copyToClipboard(text, buttonElem, originalLabel) {
        navigator.clipboard.writeText(text).then(() => {
            const span = buttonElem.querySelector('span');
            const icon = buttonElem.querySelector('i');
            if (span) span.textContent = 'Copied!';
            if (icon) icon.setAttribute('data-lucide', 'check');
            refreshLucideIcons(buttonElem);

            setTimeout(() => {
                if (span) span.textContent = originalLabel;
                if (icon) icon.setAttribute('data-lucide', 'copy');
                refreshLucideIcons(buttonElem);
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
        refreshLucideIcons(elements.sidebarExpandBtn);
    }

    function openMobileSidebar() {
        elements.sidebar.classList.add('open');
        elements.sidebarBackdrop.classList.add('open');
    }

    function closeMobileSidebar() {
        elements.sidebar.classList.remove('open');
        elements.sidebarBackdrop.classList.remove('open');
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
