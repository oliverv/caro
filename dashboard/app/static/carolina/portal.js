/* Carolina presentation helpers. Original user content is never translated. */
window.ct = key => window.CAROLINA_LOCALE[key] || key;
window.Carolina = {
    locale: window.CAROLINA_LANGUAGE === 'en' ? 'en-GB' : 'es-ES',
    async request(url, options = {}) {
        const response = await fetch(url, options);
        if (!response.ok || response.redirected) throw new Error(ct('No se pudo completar la solicitud.') + ' (' + response.status + ')');
        return response.json();
    },
    async memories(scope = 'project', extra = {}) {
        let page = 1, items = [], data;
        do {
            data = await this.request('/memory/carolina/api/memories', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({...extra, scope, page, page_size:200})});
            items.push(...data.items); page++;
        } while (data.items.length && items.length < data.total);
        return items;
    },
    async preferences(language, theme) {
        try {
            const body = {};
            if (language) { body.language = language; body.ui_language = language; }
            if (theme) body.theme = theme;
            if (window.CAROLINA_AUTHENTICATED) {
                await this.request('/api/preferences/', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
            }
            const suffix = '; Path=/; Max-Age=31536000; SameSite=Lax' + (location.protocol==='https:' ? '; Secure' : '');
            if (language) document.cookie='carolina_language='+language+suffix;
            if (theme) document.cookie='carolina_theme='+theme+suffix;
            if (language && language !== window.CAROLINA_LANGUAGE) location.reload();
        } catch (error) { this.notice(error.message); throw error; }
    },
    async toggleTheme() {
        const dark = document.documentElement.classList.contains('dark');
        await this.preferences(null, dark ? 'light' : 'dark');
        document.documentElement.classList.toggle('dark', !dark);
        window.dispatchEvent(new Event('carolina-theme'));
    },
    notice(message) {
        let node = document.getElementById('portal-notice');
        if (!node) { node = document.createElement('div'); node.id='portal-notice'; node.className='toast error'; node.setAttribute('role','alert'); document.body.append(node); }
        node.textContent = message;
        clearTimeout(this.noticeTimer); this.noticeTimer=setTimeout(()=>node.remove(), 8000);
    },
    upload(memoryId, file, progress) {
        return new Promise((resolve,reject) => {
            if (file.size > 50*1024*1024) { reject(new Error(ct('El archivo supera el límite de 50 MB.'))); return; }
            const xhr = new XMLHttpRequest(), form = new FormData();
            form.append('file',file); xhr.open('POST','/api/attachments/memories/'+memoryId+'/attachments');
            xhr.upload.onprogress = e => { if(e.lengthComputable) progress(Math.round(e.loaded/e.total*100)); };
            xhr.onload=()=>{ if(xhr.status>=200 && xhr.status<300 && (xhr.getResponseHeader('Content-Type')||'').includes('application/json')) resolve(); else reject(new Error(ct('No se pudo subir el archivo.')+' ('+xhr.status+')')); };
            xhr.onerror=()=>reject(new Error(ct('Error de conexión. Vuelve a intentarlo.')));
            xhr.send(form);
        });
    }
};

/* ── iOS virtual keyboard: keep AI panel input above keyboard ───── */
(function () {
    const MOBILE_BREAKPOINT = 1024;
    function isMobile() { return window.innerWidth < MOBILE_BREAKPOINT; }

    function applyViewport() {
        if (!isMobile()) return;
        const vv = window.visualViewport;
        if (!vv) return;
        const panel = document.querySelector('.ai-panel');
        if (!panel) return;
        // Position panel bottom so input stays above keyboard
        const offsetBottom = window.innerHeight - (vv.offsetTop + vv.height);
        panel.style.bottom = offsetBottom > 0 ? offsetBottom + 'px' : '0';
    }

    function resetViewport() {
        const panel = document.querySelector('.ai-panel');
        if (panel) panel.style.bottom = '';
    }

    if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', applyViewport);
        window.visualViewport.addEventListener('scroll', applyViewport);
    }
    window.addEventListener('resize', () => { if (!isMobile()) resetViewport(); });
})();

/* ═══════════════════════════════════════════════════════════════════
   Floating Carolina AI Assistant — available on every authenticated page
   ═══════════════════════════════════════════════════════════════════ */
function carolinaAI() {
    return {
        open: false,
        available: false,
        messages: [],
        draft: '',
        streaming: false,
        streamBuffer: '',
        conversationId: null,
        msgCounter: 0,

        async init() {
            try {
                const r = await fetch('/api/assistant/status');
                const d = await r.json();
                this.available = d.available;
            } catch { this.available = false; }
            // Restore conversation from sessionStorage
            try {
                const saved = sessionStorage.getItem('cai_messages');
                if (saved) this.messages = JSON.parse(saved);
                this.conversationId = sessionStorage.getItem('cai_conv') || null;
            } catch {}
        },

        toggle() {
            this.open = !this.open;
            if (this.open) {
                this.$nextTick(() => {
                    this.$refs.input && this.$refs.input.focus();
                    this.scrollToBottom();
                });
            }
        },

        clearChat() {
            this.messages = [];
            this.conversationId = null;
            sessionStorage.removeItem('cai_messages');
            sessionStorage.removeItem('cai_conv');
        },

        autoResize(el) {
            el.style.height = 'auto';
            el.style.height = Math.min(el.scrollHeight, 100) + 'px';
        },

        scrollToBottom() {
            const el = this.$refs.messages;
            if (el) el.scrollTop = el.scrollHeight;
        },

        renderMarkdown(text) {
            return text
                .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
                .replace(/\*\*(.*?)\*\*/g,'<strong>$1</strong>')
                .replace(/\*(.*?)\*/g,'<em>$1</em>')
                .replace(/`([^`]+)`/g,'<code>$1</code>')
                .replace(/\n/g,'<br>');
        },

        async send(text) {
            const msg = (text || this.draft).trim();
            if (!msg || this.streaming) return;
            this.draft = '';
            this.$nextTick(() => {
                if (this.$refs.input) {
                    this.$refs.input.style.height = 'auto';
                    this.$refs.input.focus();
                }
            });

            // Add user message
            this.messages.push({ id: ++this.msgCounter, role: 'user', content: msg });
            this.scrollToBottom();

            // Stream assistant response
            this.streaming = true;
            this.streamBuffer = '';
            const chunks = [];

            try {
                const resp = await fetch('/api/assistant/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        message: msg,
                        conversation_id: this.conversationId
                    })
                });

                if (!resp.ok) throw new Error('Error ' + resp.status);
                this.conversationId = resp.headers.get('X-Conversation-Id') || this.conversationId;

                const reader = resp.body.getReader();
                const decoder = new TextDecoder();

                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;
                    const lines = decoder.decode(value).split('\n');
                    for (const line of lines) {
                        if (!line.startsWith('data: ')) continue;
                        try {
                            const data = JSON.parse(line.slice(6));
                            if (data.chunk) {
                                chunks.push(data.chunk);
                                this.streamBuffer = chunks.join('');
                                this.scrollToBottom();
                            }
                            if (data.done) {
                                this.conversationId = data.conversation_id || this.conversationId;
                            }
                            if (data.error) throw new Error(data.error);
                        } catch {}
                    }
                }
            } catch (e) {
                chunks.push('\n\n⚠ ' + (e.message || 'Error'));
            }

            this.streaming = false;
            const full = chunks.join('');
            this.streamBuffer = '';
            this.messages.push({ id: ++this.msgCounter, role: 'assistant', content: full, html: this.renderMarkdown(full) });
            this.scrollToBottom();

            // Persist
            try {
                sessionStorage.setItem('cai_messages', JSON.stringify(this.messages.slice(-30)));
                if (this.conversationId) sessionStorage.setItem('cai_conv', this.conversationId);
            } catch {}
        }
    };
}
