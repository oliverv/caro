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
    /* Accent / language of the day — cookie-driven, once per calendar day. */
    async dailyPreference(color, language) {
        try {
            if (language && window.CAROLINA_AUTHENTICATED) {
                await this.request('/api/preferences/', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({language, ui_language: language})});
            }
            const today = new Date().toISOString().slice(0, 10);
            const suffix = '; Path=/; Max-Age=31536000; SameSite=Lax' + (location.protocol==='https:' ? '; Secure' : '');
            if (color) document.cookie = 'carolina_color=' + color + suffix;
            if (language) document.cookie = 'carolina_language=' + language + suffix;
            document.cookie = 'carolina_daily_pref=' + today + suffix;
            location.reload();
        } catch (error) { this.notice(error.message); throw error; }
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

/* Buffered SSE framing survives UTF-8 and event boundaries split by the network. */
function carolinaSSE(consume) {
    let pending = '';
    const event = block => {
        const data = block.split(/\r?\n/).filter(line => line.startsWith('data:'))
            .map(line => line.slice(5).replace(/^ /, '')).join('\n');
        if (data) consume(JSON.parse(data));
    };
    return (text, final = false) => {
        pending += text;
        const blocks = pending.split(/\r?\n\r?\n/);
        pending = blocks.pop();
        blocks.forEach(event);
        if (final && pending.trim()) { event(pending); pending = ''; }
    };
}

/* Preserve lightweight message formatting without interpreting message HTML. */
function carolinaRenderMessage(element, text) {
    const fragment = document.createDocumentFragment();
    const pattern = /```(?:[a-z0-9_-]+)?\n?([\s\S]*?)```|`([^`\n]+)`|\*\*([^*]+)\*\*|\*([^*\n]+)\*|\[([^\]\n]+)\]\(([^)\s]+)\)/gi;
    let offset = 0, match;
    while ((match = pattern.exec(text))) {
        fragment.append(document.createTextNode(text.slice(offset, match.index)));
        let node;
        if (match[1] !== undefined) {
            node = document.createElement('pre');
            const code = document.createElement('code'); code.textContent = match[1]; node.append(code);
        } else if (match[2] !== undefined) { node = document.createElement('code'); node.textContent = match[2]; }
        else if (match[3] !== undefined) { node = document.createElement('strong'); node.textContent = match[3]; }
        else if (match[4] !== undefined) { node = document.createElement('em'); node.textContent = match[4]; }
        else {
            try {
                const url = new URL(match[6]);
                if (!['https:', 'http:'].includes(url.protocol)) throw new Error();
                node = document.createElement('a'); node.href = url.href; node.target = '_blank';
                node.rel = 'noopener noreferrer'; node.textContent = match[5];
            } catch { node = document.createTextNode(match[0]); }
        }
        fragment.append(node); offset = pattern.lastIndex;
    }
    fragment.append(document.createTextNode(text.slice(offset)));
    element.replaceChildren(fragment);
}

function carolinaDictationEligible(field) {
    if (!field || !field.matches('textarea, input')) return false;
    if (field.disabled || field.matches(':disabled') || field.readOnly || field.closest('[hidden], [inert], [data-dictation="off"]')) return false;
    if (field.matches('input') && !['text', 'search'].includes(field.type)) return false;
    const identity = [field.name, field.id, field.autocomplete].filter(Boolean).join(' ');
    return !/(password|secret|token|api.?key|email|e-mail|username|one-time|credit|card|cc-|cvv|phone|tel|url)/i.test(identity);
}

function carolinaInsertDictation(field, text, range) {
    if (!carolinaDictationEligible(field) || !field.isConnected) return range;
    const start = Math.min(range.start, field.value.length);
    const end = Math.min(range.end, field.value.length);
    const before = field.value.slice(0, start), after = field.value.slice(end);
    let insertion = (before && !/\s$/.test(before) ? ' ' : '') + text;
    if (after && !/^\s|^[.,!?;:]/.test(after)) insertion += ' ';
    if (field.maxLength >= 0) insertion = insertion.slice(0, Math.max(0, field.maxLength - field.value.length + end - start));
    field.setRangeText(insertion, start, end, 'end');
    field.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText', data: insertion}));
    return {start: field.selectionStart, end: field.selectionEnd};
}

/* Raw microphone audio, not MediaRecorder containers: mono linear16 at 48 kHz. */
async function carolinaCapture(send) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.AudioContext) {
        throw new Error(ct('El navegador no permite audio. Usa HTTPS y un navegador compatible.'));
    }
    const context = new AudioContext({sampleRate: 48000});
    let stream, source, analyser, processor, sink;
    const stop = () => {
        if (processor) { processor.onaudioprocess = null; processor.disconnect(); }
        if (source) source.disconnect();
        if (analyser) analyser.disconnect();
        if (sink) sink.disconnect();
        if (stream) stream.getTracks().forEach(track => track.stop());
        if (context.state !== 'closed') context.close().catch(() => {});
    };
    try {
        await context.resume();
        stream = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, channelCount: 1}});
        if (context.sampleRate !== 48000) throw new Error(ct('El navegador no admite audio PCM a 48 kHz.'));
        source = context.createMediaStreamSource(stream);
        analyser = context.createAnalyser();
        analyser.fftSize = 512;
        processor = context.createScriptProcessor(4096, 1, 1);
        sink = context.createGain();
        sink.gain.value = 0;
        processor.onaudioprocess = event => {
            const samples = event.inputBuffer.getChannelData(0);
            const bytes = new ArrayBuffer(samples.length * 2), pcm = new DataView(bytes);
            for (let i = 0; i < samples.length; i++) {
                const sample = Math.max(-1, Math.min(1, samples[i]));
                pcm.setInt16(i * 2, sample * (sample < 0 ? 32768 : 32767), true);
            }
            send(bytes);
        };
        source.connect(analyser);
        analyser.connect(processor);
        processor.connect(sink);
        sink.connect(context.destination);
        return {context, stream, analyser, stop};
    } catch (error) { stop(); throw error; }
}

/* One implementation and one mounted instance: global panel OR dedicated page. */
function carolinaAI(inline = false) {
    const runtime = {
        capture: null, voice: null, dictation: null, output: null, gain: null,
        outputAnalyser: null, sources: new Set(), nextPlay: 0, epoch: 0,
        chatEpoch: 0, chatAbort: null, frame: 0, playbackTimer: 0, connectTimer: 0,
        dictationTimer: 0, dictationResolve: null, target: null, range: null,
        results: new Set(), fields: new Map(), observer: null, refreshFrame: 0,
        viewport: null, pagehide: null, fieldInput: null, theme: null,
    };
    return {
        inline, open: inline, mobile: window.innerWidth < 1024, mode: 'chat', available: false, statusChecked: false,
        messages: [], draft: '', streaming: false, streamBuffer: '', error: '',
        conversationId: null, msgCounter: 0,
        voiceAvailable: false, voiceActive: false, voiceConnecting: false,
        voiceStatus: 'idle', micMuted: false, speakerMuted: false, volume: 0.8,
        dictationActive: false, dictationConnecting: false, dictationFinishing: false,
        dictationInterim: '', dictationTranscript: '', dictationField: '',

        async init() {
            try {
                const saved = JSON.parse(sessionStorage.getItem('cai_messages') || '[]');
                if (Array.isArray(saved)) this.messages = saved.filter(item => item && ['user', 'assistant'].includes(item.role) && typeof item.content === 'string')
                    .slice(-30).map(item => ({id: ++this.msgCounter, role: item.role, content: item.content}));
                this.conversationId = sessionStorage.getItem('cai_conv') || localStorage.getItem('carolina_conversation_id') || null;
                localStorage.removeItem('carolina_conversation_id');
                this.persist();
            } catch {}
            runtime.viewport = () => {
                const viewport = window.visualViewport;
                const mobile = window.innerWidth < 1024;
                this.mobile = mobile;
                document.documentElement.style.setProperty('--ai-viewport-height', mobile && viewport ? viewport.height + 'px' : '100dvh');
                document.documentElement.style.setProperty('--ai-viewport-top', mobile && viewport ? viewport.offsetTop + 'px' : '0px');
                document.documentElement.style.setProperty('--ai-keyboard-inset', mobile && viewport ? Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop) + 'px' : '0px');
            };
            runtime.viewport();
            window.addEventListener('resize', runtime.viewport);
            if (window.visualViewport) {
                window.visualViewport.addEventListener('resize', runtime.viewport);
                window.visualViewport.addEventListener('scroll', runtime.viewport);
            }
            runtime.pagehide = () => { this.stopVoice(); this.stopDictation(false); };
            window.addEventListener('pagehide', runtime.pagehide);
            runtime.fieldInput = event => {
                if (event.target === runtime.target && event.isTrusted) {
                    runtime.range = {start: event.target.selectionStart, end: event.target.selectionEnd};
                }
            };
            document.addEventListener('input', runtime.fieldInput);
            document.addEventListener('keyup', runtime.fieldInput);
            document.addEventListener('pointerup', runtime.fieldInput);
            runtime.theme = () => { runtime.waveColor = getComputedStyle(this.$refs.waveform).color; };
            window.addEventListener('carolina-theme', runtime.theme);
            this.$watch('volume', () => this.updateSpeaker());
            this.$nextTick(() => this.scrollToBottom());
            const status = fetch('/api/assistant/status', {credentials: 'same-origin'})
                .then(response => { if (!response.ok || response.redirected) throw new Error(); return response.json(); })
                .then(data => { this.available = !!data.available; }).catch(() => { this.available = false; })
                .finally(() => { this.statusChecked = true; });
            const health = fetch('/api/voice/health', {credentials: 'same-origin'})
                .then(response => { if (!response.ok || response.redirected) throw new Error(); return response.json(); })
                .then(data => { this.voiceAvailable = !!data.ok; }).catch(() => { this.voiceAvailable = false; });
            await Promise.all([status, health]);
            if (this.voiceAvailable && !runtime.destroyed) {
                this.refreshFields();
                runtime.observer = new MutationObserver(mutations => {
                    if (mutations.every(mutation => mutation.target.closest && mutation.target.closest('.ai-root'))) return;
                    if (!runtime.refreshFrame) runtime.refreshFrame = requestAnimationFrame(() => { runtime.refreshFrame = 0; this.refreshFields(); });
                });
                runtime.observer.observe(document.body, {subtree: true, childList: true, attributes: true,
                    attributeFilter: ['disabled', 'readonly', 'type', 'hidden', 'inert', 'data-dictation', 'style', 'class']});
            }
        },

        destroy() {
            runtime.destroyed = true;
            runtime.chatEpoch++;
            if (runtime.chatAbort) runtime.chatAbort.abort();
            this.stopVoice();
            this.stopDictation(false);
            if (runtime.observer) runtime.observer.disconnect();
            cancelAnimationFrame(runtime.refreshFrame);
            for (const {button, interim} of runtime.fields.values()) { button.remove(); interim.remove(); }
            runtime.fields.clear();
            window.removeEventListener('resize', runtime.viewport);
            window.removeEventListener('pagehide', runtime.pagehide);
            window.removeEventListener('carolina-theme', runtime.theme);
            document.removeEventListener('input', runtime.fieldInput);
            document.removeEventListener('keyup', runtime.fieldInput);
            document.removeEventListener('pointerup', runtime.fieldInput);
            if (window.visualViewport) {
                window.visualViewport.removeEventListener('resize', runtime.viewport);
                window.visualViewport.removeEventListener('scroll', runtime.viewport);
            }
            if (!inline) window.dispatchEvent(new CustomEvent('carolina-ai-toggle', {detail: {open: false}}));
        },

        setOpen(value) {
            if (inline) return;
            this.open = !!value;
            window.dispatchEvent(new CustomEvent('carolina-ai-toggle', {detail: {open: this.open}}));
            if (!this.open) {
                this.stopVoice();
                this.stopDictation();
                this.$nextTick(() => this.$refs.launcher && this.$refs.launcher.focus());
            } else this.$nextTick(() => { this.scrollToBottom(); this.$refs.input.focus({preventScroll: true}); });
        },
        toggle() { this.setOpen(!this.open); },
        trapFocus(event) {
            if (event.key !== 'Tab' || inline || !this.mobile || !this.open) return;
            const elements = [...this.$el.querySelectorAll('button:not(:disabled), textarea:not(:disabled), input:not(:disabled), a[href], [tabindex="0"]')]
                .filter(element => element.getClientRects().length);
            const first = elements[0], last = elements[elements.length - 1];
            if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
            else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
        },
        async selectMode(mode) {
            if (mode === this.mode) return;
            await this.stopVoice();
            await this.stopDictation();
            this.mode = mode;
            this.error = '';
            this.$nextTick(() => this.scrollToBottom());
        },
        focusTab(event) {
            const tabs = [...event.currentTarget.querySelectorAll('[role="tab"]')];
            const index = tabs.indexOf(document.activeElement);
            let next;
            if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
            if (event.key === 'ArrowLeft') next = (index + tabs.length - 1) % tabs.length;
            if (event.key === 'Home') next = 0;
            if (event.key === 'End') next = tabs.length - 1;
            if (next !== undefined) { event.preventDefault(); tabs[next].focus(); tabs[next].click(); }
        },
        persist() {
            try {
                sessionStorage.setItem('cai_messages', JSON.stringify(this.messages.slice(-30)));
                if (this.conversationId) sessionStorage.setItem('cai_conv', this.conversationId);
            } catch {}
        },
        clearChat() {
            runtime.chatEpoch++;
            if (runtime.chatAbort) runtime.chatAbort.abort();
            this.messages = []; this.conversationId = null; this.streaming = false;
            runtime.sending = false;
            this.streamBuffer = ''; this.error = '';
            try { sessionStorage.removeItem('cai_messages'); sessionStorage.removeItem('cai_conv'); } catch {}
        },
        autoResize(element) {
            element.style.height = 'auto';
            element.style.height = Math.min(element.scrollHeight, 120) + 'px';
        },
        scrollToBottom() {
            this.$nextTick(() => {
                const element = this.$refs.messages;
                if (element) element.scrollTop = element.scrollHeight;
            });
        },
        renderMessage(element, text) { carolinaRenderMessage(element, text); },
        async send(text) {
            if (this.streaming || runtime.sending || !(typeof text === 'string' ? text : this.draft).trim()) return;
            runtime.sending = true;
            const epoch = ++runtime.chatEpoch;
            await this.stopDictation();
            if (epoch !== runtime.chatEpoch) return;
            runtime.sending = false;
            const message = (typeof text === 'string' ? text : this.draft).trim();
            if (!message) return;
            this.streaming = true; this.draft = ''; this.error = ''; this.streamBuffer = '';
            this.messages.push({id: ++this.msgCounter, role: 'user', content: message});
            this.persist(); this.scrollToBottom();
            this.$nextTick(() => { this.autoResize(this.$refs.input); this.$refs.input.focus({preventScroll: true}); });
            runtime.chatAbort = new AbortController();
            let complete = false;
            try {
                const response = await fetch('/api/assistant/chat', {
                    method: 'POST', credentials: 'same-origin',
                    headers: {'Content-Type': 'application/json'}, signal: runtime.chatAbort.signal,
                    body: JSON.stringify({message, conversation_id: this.conversationId}),
                });
                if (!response.ok || response.redirected) throw new Error(ct('No se pudo completar la solicitud.') + ' (' + response.status + ')');
                if (epoch !== runtime.chatEpoch) return;
                this.conversationId = response.headers.get('X-Conversation-Id') || this.conversationId;
                const reader = response.body.getReader(), decoder = new TextDecoder();
                const accept = carolinaSSE(data => {
                    if (data.error) throw new Error(data.error);
                    if (typeof data.chunk === 'string') { this.streamBuffer += data.chunk; this.scrollToBottom(); }
                    if (data.done) { complete = true; this.conversationId = data.conversation_id || this.conversationId; }
                });
                try {
                    while (true) {
                        const {done, value} = await reader.read();
                        if (epoch !== runtime.chatEpoch) { await reader.cancel(); return; }
                        accept(done ? decoder.decode() : decoder.decode(value, {stream: true}), done);
                        if (done) break;
                    }
                } finally { reader.releaseLock(); }
                if (!complete) throw new Error(ct('La respuesta se interrumpió. Inténtalo de nuevo.'));
            } catch (error) {
                if (epoch === runtime.chatEpoch && error.name !== 'AbortError') this.error = error.message || ct('Error de conexión. Vuelve a intentarlo.');
            } finally {
                if (epoch === runtime.chatEpoch) {
                    if (this.streamBuffer) this.messages.push({id: ++this.msgCounter, role: 'assistant', content: this.streamBuffer});
                    this.streaming = false; this.streamBuffer = ''; runtime.chatAbort = null;
                    this.persist(); this.scrollToBottom();
                }
            }
        },

        socketURL(path) { return `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}${path}`; },
        async launchLiveVoice() {
            if (this.mode !== 'voice') await this.selectMode('voice');
            if (!this.voiceActive && !this.voiceConnecting) await this.startVoice();
        },
        async startVoice() {
            if (this.voiceActive || this.voiceConnecting || !this.voiceAvailable) return;
            await this.stopDictation(false);
            await this.stopVoice();
            const epoch = ++runtime.epoch;
            this.voiceConnecting = true; this.voiceStatus = 'connecting'; this.error = '';
            this.micMuted = false;
            try {
                runtime.output = new AudioContext({sampleRate: 24000});
                runtime.gain = runtime.output.createGain();
                runtime.outputAnalyser = runtime.output.createAnalyser();
                runtime.outputAnalyser.fftSize = 512;
                runtime.gain.connect(runtime.outputAnalyser);
                runtime.outputAnalyser.connect(runtime.output.destination);
                this.updateSpeaker();
                await runtime.output.resume();
                if (epoch !== runtime.epoch || runtime.destroyed) return;
                const capture = await carolinaCapture(bytes => {
                    if (this.voiceActive && runtime.voice && runtime.voice.readyState === WebSocket.OPEN) runtime.voice.send(bytes);
                });
                if (epoch !== runtime.epoch || runtime.destroyed) { capture.stop(); return; }
                runtime.capture = capture;
                const socket = new WebSocket(this.socketURL('/api/voice/ws'));
                runtime.voice = socket; socket.binaryType = 'arraybuffer';
                runtime.connectTimer = setTimeout(() => {
                    if (runtime.voice === socket && this.voiceConnecting) this.voiceFailure(ct('La conexión de voz tardó demasiado.'));
                }, 20000);
                socket.onopen = () => socket.send(JSON.stringify({type: 'Start', language: window.CAROLINA_LANGUAGE === 'en' ? 'en' : 'es'}));
                socket.onmessage = event => {
                    if (runtime.voice !== socket) return;
                    if (event.data instanceof ArrayBuffer) { this.playVoiceAudio(event.data); return; }
                    let data;
                    try { data = JSON.parse(event.data); } catch { return; }
                    this.voiceEvent(data);
                };
                socket.onerror = () => { if (runtime.voice === socket) this.voiceFailure(ct('Error de conexión de voz')); };
                socket.onclose = () => {
                    if (runtime.voice !== socket) return;
                    if (this.voiceConnecting) this.voiceFailure(ct('Error de conexión de voz'));
                    else this.stopVoice();
                };
                this.startWaveform();
            } catch (error) {
                if (epoch === runtime.epoch) this.voiceFailure(error.message || ct('No se pudo acceder al micrófono.'));
            }
        },
        voiceFailure(message) {
            this.stopVoice();
            this.error = message; this.voiceStatus = 'error';
        },
        voiceEvent(data) {
            if (data.type === 'SettingsApplied') {
                clearTimeout(runtime.connectTimer);
                this.voiceConnecting = false; this.voiceActive = true; this.voiceStatus = 'listening';
            } else if (data.type === 'UserStartedSpeaking') {
                this.clearPlayback(); this.voiceStatus = 'user-speaking';
            } else if (data.type === 'UserStoppedSpeaking' || data.type === 'AgentThinking') {
                this.voiceStatus = 'thinking';
            } else if (data.type === 'AgentStartedSpeaking') {
                clearTimeout(runtime.playbackTimer); this.voiceStatus = 'agent-speaking';
            } else if (data.type === 'AgentAudioDone') {
                clearTimeout(runtime.playbackTimer);
                const delay = runtime.output ? Math.max(0, runtime.nextPlay - runtime.output.currentTime) * 1000 : 0;
                runtime.playbackTimer = setTimeout(() => { if (this.voiceActive) this.voiceStatus = 'listening'; }, delay);
            } else if (data.type === 'ConversationText' && typeof data.content === 'string' && data.content) {
                this.messages.push({id: ++this.msgCounter, role: data.role === 'user' ? 'user' : 'assistant', content: data.content});
                this.persist(); this.scrollToBottom();
            } else if (data.type === 'RelayError' || data.type === 'Error') {
                this.voiceFailure(ct('Error de conexión de voz'));
            } else if (data.type === 'RelayStatus' && data.status === 'closed') this.stopVoice();
        },
        clearPlayback() {
            clearTimeout(runtime.playbackTimer);
            for (const source of runtime.sources) { try { source.stop(); } catch {} source.disconnect(); }
            runtime.sources.clear(); runtime.nextPlay = 0;
        },
        async stopVoice() {
            runtime.epoch++;
            this.voiceActive = false; this.voiceConnecting = false; this.voiceStatus = 'idle';
            clearTimeout(runtime.connectTimer);
            const socket = runtime.voice; runtime.voice = null;
            if (socket) { socket.onopen = socket.onmessage = socket.onerror = socket.onclose = null; socket.close(); }
            this.clearPlayback();
            if (runtime.capture && !runtime.dictation) { runtime.capture.stop(); runtime.capture = null; }
            if (runtime.output) { runtime.output.close().catch(() => {}); runtime.output = null; }
            runtime.gain = null; runtime.outputAnalyser = null;
            this.stopWaveform();
        },
        playVoiceAudio(bytes) {
            if (!this.voiceActive || !runtime.output || bytes.byteLength % 2) return;
            const output = runtime.output, pcm = new DataView(bytes);
            const buffer = output.createBuffer(1, bytes.byteLength / 2, 24000);
            const samples = buffer.getChannelData(0);
            for (let i = 0; i < samples.length; i++) {
                const value = pcm.getInt16(i * 2, true);
                samples[i] = value / (value < 0 ? 32768 : 32767);
            }
            const source = output.createBufferSource();
            source.buffer = buffer; source.connect(runtime.gain);
            runtime.sources.add(source);
            source.onended = () => { runtime.sources.delete(source); source.disconnect(); };
            const start = Math.max(output.currentTime, runtime.nextPlay);
            source.start(start); runtime.nextPlay = start + buffer.duration;
            this.voiceStatus = 'agent-speaking';
        },
        toggleMic() {
            this.micMuted = !this.micMuted;
            if (runtime.capture) runtime.capture.stream.getAudioTracks().forEach(track => { track.enabled = !this.micMuted; });
        },
        updateSpeaker() { if (runtime.gain) runtime.gain.gain.value = this.speakerMuted ? 0 : Number(this.volume); },
        toggleSpeaker() { this.speakerMuted = !this.speakerMuted; this.updateSpeaker(); },
        voiceLabel() {
            return ct({
                idle: 'Lista para conversar', connecting: 'Conectando voz…', listening: 'Escuchando',
                'user-speaking': 'Te escucho', thinking: 'Carolina está pensando…',
                'agent-speaking': 'Carolina está hablando', error: 'Error de conexión de voz',
            }[this.voiceStatus] || 'Lista para conversar');
        },
        startWaveform() {
            this.stopWaveform();
            const canvas = this.$refs.waveform, orb = this.$refs.orb;
            if (!canvas) return;
            const pen = canvas.getContext('2d');
            if (!pen) return;
            runtime.waveColor = getComputedStyle(canvas).color;
            const samples = new Uint8Array(512);
            const draw = () => {
                const analyser = this.voiceStatus === 'agent-speaking' ? runtime.outputAnalyser : runtime.capture && runtime.capture.analyser;
                pen.clearRect(0, 0, canvas.width, canvas.height);
                if (!analyser) return;
                analyser.getByteTimeDomainData(samples);
                pen.strokeStyle = runtime.waveColor; pen.lineWidth = 2; pen.beginPath();
                let energy = 0;
                for (let i = 0; i < samples.length; i++) {
                    const sample = (samples[i] - 128) / 128;
                    energy += sample * sample;
                    const x = i * canvas.width / (samples.length - 1), y = (0.5 + sample * 0.45) * canvas.height;
                    if (i) pen.lineTo(x, y); else pen.moveTo(x, y);
                }
                pen.stroke();
                if (orb) orb.style.setProperty('--ai-level', Math.min(1, Math.sqrt(energy / samples.length) * 4).toFixed(3));
                runtime.frame = requestAnimationFrame(draw);
            };
            draw();
        },
        stopWaveform() {
            cancelAnimationFrame(runtime.frame); runtime.frame = 0;
            const canvas = this.$refs.waveform;
            if (canvas) { const pen = canvas.getContext('2d'); if (pen) pen.clearRect(0, 0, canvas.width, canvas.height); }
            if (this.$refs.orb) this.$refs.orb.style.setProperty('--ai-level', '0');
        },

        refreshFields() {
            if (runtime.destroyed) return;
            for (const [field, controls] of runtime.fields) {
                if (!field.isConnected || !carolinaDictationEligible(field) || !field.getClientRects().length) {
                    controls.button.remove(); controls.interim.remove(); runtime.fields.delete(field);
                    if (runtime.target === field) this.stopDictation();
                }
            }
            document.querySelectorAll('textarea, input').forEach(field => {
                if (!carolinaDictationEligible(field) || !field.getClientRects().length || field.closest('.ai-root') || runtime.fields.has(field)) return;
                const button = document.createElement('button'), interim = document.createElement('span');
                button.type = 'button'; button.className = 'ai-field-dictation';
                button.textContent = ct('Dictar'); button.title = ct('Dictar en este campo');
                const label = field.labels && field.labels[0] ? field.labels[0].textContent.trim() : field.getAttribute('aria-label') || field.placeholder || '';
                button.setAttribute('aria-label', ct('Dictar en este campo') + (label ? ': ' + label : ''));
                button.setAttribute('aria-pressed', 'false');
                button.addEventListener('pointerdown', event => event.preventDefault());
                button.addEventListener('click', () => this.toggleDictation(field));
                interim.className = 'ai-field-interim'; interim.setAttribute('role', 'status');
                field.insertAdjacentElement('afterend', button); button.insertAdjacentElement('afterend', interim);
                runtime.fields.set(field, {button, interim});
            });
        },
        updateFieldControls() {
            for (const [field, {button, interim}] of runtime.fields) {
                const active = runtime.target === field && (this.dictationActive || this.dictationConnecting);
                const label = active ? ct('Detener dictado') : ct('Dictar');
                if (button.textContent !== label) button.textContent = label;
                button.setAttribute('aria-pressed', String(active));
                button.disabled = this.dictationFinishing;
                const text = runtime.target === field ? this.dictationInterim : '';
                if (interim.textContent !== text) interim.textContent = text;
            }
        },
        async toggleDictation(field) {
            if (runtime.target === field && (this.dictationActive || this.dictationConnecting)) await this.stopDictation();
            else await this.startDictation(field);
        },
        async startDictation(field) {
            if (!this.voiceAvailable || !carolinaDictationEligible(field) || !field.isConnected) return;
            await this.stopDictation(false);
            await this.stopVoice();
            const epoch = ++runtime.epoch;
            runtime.target = field;
            field.focus({preventScroll: true});
            runtime.range = {start: field.selectionStart, end: field.selectionEnd};
            runtime.results.clear();
            this.dictationConnecting = true; this.dictationInterim = ''; this.dictationTranscript = ''; this.error = '';
            this.dictationField = field.getAttribute('aria-label') || field.placeholder || ct('Campo de texto');
            this.updateFieldControls();
            try {
                const capture = await carolinaCapture(bytes => {
                    if (this.dictationActive && runtime.dictation && runtime.dictation.readyState === WebSocket.OPEN) runtime.dictation.send(bytes);
                });
                if (epoch !== runtime.epoch || runtime.destroyed) { capture.stop(); return; }
                runtime.capture = capture;
                const socket = new WebSocket(this.socketURL('/api/voice/dictation/ws'));
                runtime.dictation = socket;
                runtime.connectTimer = setTimeout(() => {
                    if (runtime.dictation === socket && this.dictationConnecting) this.dictationFailure(ct('La conexión de voz tardó demasiado.'));
                }, 15000);
                socket.onopen = () => socket.send(JSON.stringify({type: 'Start', language: window.CAROLINA_LANGUAGE === 'en' ? 'en' : 'es'}));
                socket.onmessage = event => {
                    if (runtime.dictation !== socket) return;
                    let data;
                    try { data = JSON.parse(event.data); } catch { return; }
                    if (data.type === 'RelayStatus' && data.status === 'ready') {
                        clearTimeout(runtime.connectTimer);
                        this.dictationConnecting = false; this.dictationActive = true; this.updateFieldControls();
                    } else if (data.type === 'Results') this.dictationResult(data);
                    else if (data.type === 'RelayError' || data.type === 'Error') this.dictationFailure(ct('Error de conexión de dictado'));
                    else if (data.type === 'RelayStatus' && data.status === 'closed') this.finishDictation();
                };
                socket.onerror = () => { if (runtime.dictation === socket) this.dictationFailure(ct('Error de conexión de dictado')); };
                socket.onclose = () => {
                    if (runtime.dictation !== socket) return;
                    if (this.dictationConnecting) this.dictationFailure(ct('Error de conexión de dictado'));
                    else this.finishDictation();
                };
                this.startWaveform();
            } catch (error) {
                if (epoch === runtime.epoch) this.dictationFailure(error.message || ct('No se pudo acceder al micrófono.'));
            }
        },
        dictationResult(data) {
            const text = data.channel && data.channel.alternatives && data.channel.alternatives[0] && data.channel.alternatives[0].transcript;
            if (typeof text !== 'string') return;
            if (data.is_final) {
                const key = JSON.stringify([data.start, data.duration, data.channel_index, data.start === undefined ? text : null]);
                if (text && !runtime.results.has(key) && runtime.target) {
                    runtime.results.add(key);
                    runtime.range = carolinaInsertDictation(runtime.target, text, runtime.range);
                    this.dictationTranscript += (this.dictationTranscript ? ' ' : '') + text;
                }
                this.dictationInterim = '';
            } else this.dictationInterim = text;
            this.updateFieldControls();
        },
        dictationFailure(message) {
            this.finishDictation(); this.error = message;
            if (!this.open) Carolina.notice(message);
        },
        async stopDictation(flush = true) {
            if (!runtime.dictation && !this.dictationConnecting) return;
            runtime.epoch++;
            clearTimeout(runtime.connectTimer);
            this.dictationActive = false; this.dictationConnecting = false;
            if (runtime.capture) { runtime.capture.stop(); runtime.capture = null; }
            this.stopWaveform();
            const socket = runtime.dictation;
            if (flush && socket && socket.readyState === WebSocket.OPEN) {
                if (runtime.dictationResolve) return runtime.dictationPromise;
                this.dictationFinishing = true; this.updateFieldControls();
                runtime.dictationPromise = new Promise(resolve => {
                    runtime.dictationResolve = resolve;
                    runtime.dictationTimer = setTimeout(() => this.finishDictation(), 5500);
                    socket.send(JSON.stringify({type: 'CloseStream'}));
                });
                await runtime.dictationPromise;
            } else this.finishDictation();
        },
        finishDictation() {
            runtime.epoch++;
            clearTimeout(runtime.connectTimer); clearTimeout(runtime.dictationTimer);
            const socket = runtime.dictation; runtime.dictation = null;
            if (socket) { socket.onopen = socket.onmessage = socket.onerror = socket.onclose = null; socket.close(); }
            if (runtime.capture) { runtime.capture.stop(); runtime.capture = null; }
            this.dictationActive = false; this.dictationConnecting = false; this.dictationFinishing = false; this.dictationInterim = '';
            this.stopWaveform(); this.updateFieldControls(); runtime.target = null; runtime.range = null;
            if (runtime.dictationResolve) { const resolve = runtime.dictationResolve; runtime.dictationResolve = null; resolve(); }
        },
    };
}

/* Alpine component for the once-a-day preference banner (shell.html). */
function dailyPref() {
    return {
        color: document.documentElement.dataset.accent || 'raspberry',
        lang: window.CAROLINA_LANGUAGE || 'es',
        saving: false,
        pick(c) { this.color = c; document.documentElement.dataset.accent = c; },
        async save() { this.saving = true; await Carolina.dailyPreference(this.color, this.lang); },
        async skip() { this.saving = true; await Carolina.dailyPreference(null, null); }
    };
}
