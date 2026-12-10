/**
 * Frontend Verification Test for BASIM'S AI.
 * Tests table rendering and NVIDIA-only frontend contract.
 */

const assert = require('assert');

// 1. Test table rendering logic
function renderTableLikeApp(headerOrToken, body) {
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
        `.trim();
    }

    return `
        <div class="table-container">
            <table>
                <thead>${headerOrToken || ''}</thead>
                <tbody>${body || ''}</tbody>
            </table>
        </div>
    `.trim();
}

// Test with modern Marked token object
const token = {
    type: 'table',
    header: [{ text: 'Item' }, { text: 'Price' }],
    rows: [
        [{ text: 'Apple' }, { text: '$1.00' }],
        [{ text: 'Orange' }, { text: '$1.50' }]
    ]
};

const renderedToken = renderTableLikeApp(token);
assert(renderedToken.includes('<table>'), 'Table must contain <table> tag');
assert(renderedToken.includes('<th>Item</th>'), 'Table must contain <th>Item</th>');
assert(renderedToken.includes('<td>Apple</td>'), 'Table must contain <td>Apple</td>');
assert(renderedToken.includes('<td>$1.50</td>'), 'Table must contain <td>$1.50</td>');
assert(renderedToken.includes('<div class="table-container">'), 'Table must be wrapped in .table-container');

// Test with classic (header, body) string arguments
const renderedClassic = renderTableLikeApp('<tr><th>A</th></tr>', '<tr><td>1</td></tr>');
assert(renderedClassic.includes('<th>A</th>'));
assert(renderedClassic.includes('<td>1</td>'));

// 2. NVIDIA-only chat configuration and duplicate-submit guard
const appSource = require('fs').readFileSync(require('path').join(__dirname, 'static/js/app.js'), 'utf8');
assert(appSource.includes('if (!text || state.isGenerating) return;'), 'Duplicate in-flight chat submission guard must remain');
assert(!appSource.includes('selectedProvider'), 'Provider selection state must be removed');
assert(!appSource.toLowerCase().includes('gemini'), 'Gemini-specific frontend code must be removed');
assert(appSource.includes("const safeConversationId = escapeHtml(String(conv.id || ''))"), 'Conversation ids must be escaped before insertion into sidebar HTML');
const htmlSource = require('fs').readFileSync(require('path').join(__dirname, 'templates/index.html'), 'utf8');
assert(htmlSource.includes('NVIDIA NIM'), 'NVIDIA NIM must be shown in the interface');
assert(!htmlSource.includes('providerSelect'), 'Provider selector must be removed');
assert(htmlSource.includes('id="aboutBtn"') && htmlSource.includes('id="aboutModal"'), 'The About panel must be reachable from the sidebar');
assert(htmlSource.includes('aria-modal="true"'), 'Dialogs must identify themselves to assistive technology');
assert((htmlSource.match(/role="dialog"/g) || []).length === 5, 'All five existing dialogs must retain semantic dialog roles');
assert((htmlSource.match(/role="dialog"[^>]*tabindex="-1"/g) || []).length === 5, 'All dialogs must be focusable for initial focus management');
assert(htmlSource.includes('id="conversationSearchInput" name="conversationSearch"'), 'Conversation search must have a stable id and name');
assert(htmlSource.includes('id="prompt-bar-island"'), 'Existing composer island must remain mounted');
assert(htmlSource.includes('id="prompt-bar-island"'), 'PromptBar React island must mount in the existing composer');
assert(htmlSource.includes('id="thought-line-island"'), 'ThoughtLine React island must mount as a response status');
assert(htmlSource.includes('id="line-sidebar-island"'), 'LineSidebar React island must mount in the existing sidebar');
const reactSource = require('fs').readFileSync(require('path').join(__dirname, 'static/react-src/main.jsx'), 'utf8');
assert(reactSource.includes("sources={[]}") && reactSource.includes("commands={[]}"), 'Unsupported source and slash-command controls must be disabled');
assert(reactSource.includes("models={configuredModel ? [{ key: configuredModel, name: 'NVIDIA Nemotron 3.5 Lightning' }] : []}") && reactSource.includes("efforts={[]}"), 'Only the configured NVIDIA model and no unsupported effort controls may be shown');
assert(reactSource.includes("window.addEventListener('basim:model-config', onModelConfig)") && reactSource.includes("window.removeEventListener('basim:model-config', onModelConfig)"), 'Configured model updates must use a cleaned up event bridge');
assert(reactSource.includes("send('basim:chat-submit', { text })"), 'PromptBar must send through the existing chat event bridge');
assert(reactSource.includes("send('basim:chat-stop')"), 'PromptBar stop must use the existing cancellation path');
assert(reactSource.includes("window.addEventListener('basim:generation-status', onStatus)"), 'ThoughtLine must observe generation status');
assert(reactSource.includes("window.removeEventListener('basim:generation-status', onStatus)"), 'ThoughtLine must remove its listener on unmount');
assert(reactSource.includes("window.addEventListener('basim:generation-state', onBusy)"), 'PromptBar must observe busy state');
assert(reactSource.includes("window.removeEventListener('basim:generation-state', onBusy)"), 'PromptBar must remove its busy listener on unmount');
const promptSource = require('fs').readFileSync(require('path').join(__dirname, 'static/react-src/PromptBar.jsx'), 'utf8');
assert(promptSource.includes('id="prompt-bar-input"') && promptSource.includes('name="prompt"'), 'PromptBar textarea must expose a stable id and name');
assert(promptSource.includes("'Stop response generation' : 'Send message'"), 'PromptBar send and stop controls must have accessible names');
assert(!promptSource.includes("setModelOpen(v => !v);\n                focusInput();"), 'Opening the model selector must not immediately refocus and close the menu');
const sidebarSource = require('fs').readFileSync(require('path').join(__dirname, 'static/react-src/LineSidebar.jsx'), 'utf8');
assert(sidebarSource.includes('aria-label="Workspace navigation"'), 'Sidebar actions must be grouped in a named navigation landmark');
assert(sidebarSource.includes('<button type="button" className="line-sidebar__button"'), 'Sidebar navigation actions must use native buttons');
assert(appSource.includes('function trapFocus(container, event)'), 'Dialogs and mobile navigation must trap keyboard focus');
assert(appSource.includes("if (e.key === 'Escape')") && appSource.includes('target.focus({ preventScroll: true })'), 'Escape and focus restoration must be implemented');
const thoughtSource = require('fs').readFileSync(require('path').join(__dirname, 'static/react-src/ThoughtLine.jsx'), 'utf8');
assert(thoughtSource.includes('aria-atomic="true"'), 'ThoughtLine status updates must be announced as complete phrases');
assert(reactSource.includes("doneLabel={status.label}"), 'ThoughtLine must announce the actual final state');
assert(reactSource.includes("getElementById('newChatBtn')?.click()"), 'LineSidebar New chat must use the existing action');
assert(reactSource.includes("getElementById('settingsBtn')?.click()") && reactSource.includes("getElementById('aboutBtn')?.click()"), 'LineSidebar settings and About items must use existing actions');
assert((appSource.match(/addEventListener\('basim:chat-submit'/g) || []).length === 1, 'Exactly one chat-submit listener must be registered');
assert((appSource.match(/addEventListener\('basim:chat-stop'/g) || []).length === 1, 'Exactly one chat-stop listener must be registered');
const stylesheet = require('fs').readFileSync(require('path').join(__dirname, 'static/css/style.css'), 'utf8');
assert(stylesheet.includes('@media (prefers-reduced-motion: reduce)'), 'Reduced-motion preferences must be respected');
assert(stylesheet.includes(':focus-visible'), 'Keyboard focus must remain visible');
assert(stylesheet.includes('@media (max-width: 700px)'), 'The redesigned layout must include a mobile layout');
assert(stylesheet.includes('color-scheme: dark'), 'The app must declare its dark interface theme');
console.log('Frontend JavaScript logic verification passed successfully!');

// Exercise the actual history loader with controlled HTTP/network responses.
async function verifyHistoryFailures() {
    const vm = require('vm');
    const start = appSource.indexOf('    async function loadConversations()');
    const end = appSource.indexOf('    function renderConversationList', start);
    const source = appSource.slice(start, end);
    const cases = [
        { response: { ok: false, status: 401 }, message: 'Sign in again' },
        { response: { ok: false, status: 503 }, message: 'unavailable' },
        { response: { ok: true, json: async () => ({ success: false }) }, message: 'could not be loaded' },
        { response: { ok: true, json: async () => { throw Error('bad JSON'); } }, message: 'Unable to load' },
        { network: true, message: 'Check your connection' },
        { response: { ok: true, json: async () => ({ success: true, conversations: [] }) } }
    ];
    for (const item of cases) {
        const previous = [{ id: 'synthetic-existing-row' }];
        const notices = [];
        let renders = 0;
        const context = {
            state: { conversations: previous },
            secureFetch: async () => { if (item.network) throw Error('offline'); return item.response; },
            showToast: (message, type) => notices.push({ message, type }),
            renderConversationList: () => renders++
        };
        vm.createContext(context);
        vm.runInContext(source, context);
        await context.loadConversations();
        if (item.message) {
            assert.strictEqual(context.state.conversations, previous, 'Failures must preserve displayed history');
            assert.strictEqual(renders, 0);
            assert.strictEqual(notices.length, 1);
            assert(notices[0].message.includes(item.message));
            assert.strictEqual(notices[0].type, 'error');
        } else {
            assert.strictEqual(context.state.conversations.length, 0);
            assert.strictEqual(renders, 1);
            assert.strictEqual(notices.length, 0);
        }
    }
    console.log('History loader: six response/network cases passed.');
}
verifyHistoryFailures().catch(error => { console.error(error); process.exitCode = 1; });

// Execute the real SSE reader and regeneration/Stop functions, not sample logic.
async function verifyStreamAndRegeneration() {
    const vm = require('vm');
    const parserStart = appSource.indexOf('    async function* readSseEvents(');
    const regenStart = appSource.indexOf('    async function regenerateLastResponse(');
    const regenEnd = appSource.indexOf('    function renderInlineError(', regenStart);
    const parser = appSource.slice(parserStart, regenStart);
    const stopStart = appSource.indexOf('    function stopGeneration()');
    const stopEnd = appSource.indexOf('    function setGeneratingUI(', stopStart);
    const context = { TextDecoder, AbortController };
    vm.createContext(context);
    vm.runInContext(parser, context);
    function responseFor(text) {
        const bytes = new TextEncoder().encode(text);
        let index = 0;
        const calls = { cancelled: 0, released: 0 };
        const reader = {
            read: async () => index < bytes.length ? { done: false, value: bytes.slice(index, ++index) } : { done: true },
            cancel: async () => { calls.cancelled++; },
            releaseLock: () => { calls.released++; }
        };
        return { response: { ok: true, body: { getReader: () => reader } }, calls };
    }
    const sample = responseFor('data: {"type":"chunk","delta":"hé😊"}\r\n\r\ndata:{"type":"done"}');
    const events = [];
    for await (const event of context.readSseEvents(sample.response)) events.push(event);
    assert.strictEqual(events[0].delta, 'hé😊');
    assert.strictEqual(events[1].type, 'done');
    assert.deepStrictEqual(sample.calls, { cancelled: 1, released: 1 });
    const broken = responseFor('data: {"type":"chunk","delta":"PRIVATE_TEST_FRAGMENT');
    await assert.rejects(async () => { for await (const event of context.readSseEvents(broken.response)) void event; }, error => {
        assert(!error.message.includes('PRIVATE_TEST_FRAGMENT'));
        return error.message.includes('incomplete or invalid');
    });
    assert.deepStrictEqual(broken.calls, { cancelled: 1, released: 1 });

    for (const scenario of ['stop', 'complete', 'error', 'truncated', 'missing-done']) {
        const content = { innerHTML: 'saved response' };
        const actions = { innerHTML: 'saved actions', querySelector: () => ({}) };
        const row = { querySelector: selector => selector === '.message-content' ? content : actions };
        const dispatched = [];
        let signal;
        let notifyReading;
        const reading = new Promise(resolve => { notifyReading = resolve; });
        let cleanup = { cancelled: 0, released: 0 };
        const harness = {
            TextDecoder, AbortController,
            CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options?.detail; } },
            window: { dispatchEvent: event => { dispatched.push(event); } },
            state: { currentConversationId: 'synthetic', isGenerating: false },
            elements: { messagesContainer: { querySelectorAll: () => [row] }, messageTextarea: { focus() {} } },
            setGeneratingUI() {}, scrollToBottom() {}, refreshLucideIcons() {}, updateRegenerateButtons() {}, showToast() {}, loadConversations() {},
            renderStreamingMarkdown: (element, text) => { element.innerHTML = text; },
            finalizeAssistantMessage: (element, controls, text) => { element.innerHTML = text; },
            secureFetch: async (url, options) => {
                signal = options.signal;
                if (scenario === 'stop') return { ok: true, body: { getReader: () => ({
                    read: () => new Promise((resolve, reject) => {
                        signal.addEventListener('abort', () => reject(Object.assign(new Error('stopped'), { name: 'AbortError' })), { once: true });
                        notifyReading();
                    }),
                    cancel: async () => { cleanup.cancelled++; }, releaseLock: () => { cleanup.released++; }
                }) } };
                const text = {
                    complete: 'data: {"type":"chunk","delta":"new"}\n\ndata: {"type":"done","full_text":"new reply","message_id":"new-id"}',
                    error: 'data: {"type":"error","error":"Unavailable"}',
                    truncated: 'data: {"type":"done"',
                    'missing-done': 'data: {"type":"chunk","delta":"partial"}'
                }[scenario];
                const item = responseFor(text); cleanup = item.calls; return item.response;
            }
        };
        vm.createContext(harness);
        vm.runInContext(parser + appSource.slice(regenStart, regenEnd) + appSource.slice(stopStart, stopEnd), harness);
        const running = harness.regenerateLastResponse();
        if (scenario === 'stop') {
            await reading;
            assert(harness.state.isGenerating);
            assert(dispatched.some(event => event.type === 'basim:generation-state' && event.detail.busy));
            harness.stopGeneration();
            assert(signal.aborted, 'Stop must abort the active regeneration request');
        }
        await running;
        assert.deepStrictEqual(dispatched.filter(event => event.type === 'basim:generation-state').map(event => event.detail.busy), [true, false]);
        assert.strictEqual(harness.state.isGenerating, false);
        assert.strictEqual(harness.state.abortController, null);
        assert.strictEqual(content.innerHTML, scenario === 'complete' ? 'new reply' : 'saved response');
        assert.deepStrictEqual(cleanup, { cancelled: 1, released: 1 });
        if (scenario !== 'complete') assert.strictEqual(actions.innerHTML, 'saved actions');
    }
    console.log('SSE UTF-8/EOF/invalid-fragment and five regeneration/Stop scenarios passed.');
}
verifyStreamAndRegeneration().catch(error => { console.error(error); process.exitCode = 1; });
