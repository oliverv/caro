// Nuance Live video persona for the Carolina assistant panel.
// Flow: server mints session token -> POST /conversation -> long-poll events
// -> join LiveKit room on `admitted` -> answer clock pings -> session.close.
(function () {
    const TOPIC = 'nuance_live';
    const CLOCK_TOPIC = 'clock-sync';

    window.nuanceLive = function () {
        let room = null, token = '', api = '', convId = null, polling = false, epoch = 0;
        const enc = new TextEncoder(), dec = new TextDecoder();

        async function call(path, body) {
            const res = await fetch(api + path, {
                method: body === undefined ? 'GET' : 'POST',
                headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
                body: body === undefined ? undefined : JSON.stringify(body),
            });
            if (!res.ok) throw Object.assign(new Error(`${res.status}`), { status: res.status, text: await res.text() });
            const text = await res.text();
            return text ? JSON.parse(text) : {};
        }

        return {
            available: false, active: false, connecting: false, status: '', error: '', transcript: '', notes: [], micOn: true, camOn: false,

            async init() {
                try {
                    const r = await fetch('/api/nuance/status', { credentials: 'same-origin' });
                    this.available = r.ok && !!(await r.json()).available;
                } catch { this.available = false; }
            },

            async start() {
                if (this.active || this.connecting || !this.available) return;
                const my = ++epoch;
                if (!window.LivekitClient) { this.error = 'No se pudo cargar LiveKit'; return; }
                this.connecting = true; this.error = ''; this.transcript = ''; this.notes = [];
                this.status = 'Preparando…';
                try {
                    const r = await fetch('/api/nuance/session', { method: 'POST', credentials: 'same-origin' });
                    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'No se pudo iniciar');
                    ({ token, api_url: api } = await r.json());
                    ({ id: convId } = await call('/conversation', {
                        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                        max_session_seconds: 900,
                    }));
                    const admitted = await this.poll(my);
                    if (my !== epoch) return;
                    await this.join(admitted);
                    this.active = true; this.status = 'En llamada';
                } catch (e) {
                    if (my !== epoch) return;
                    const busy = e.status === 409 || e.status === 429 || e.status === 503;
                    this.error = busy ? 'Carolina está ocupada, inténtalo en un momento.' : (e.message || 'Error');
                    await this.teardown(true);
                } finally {
                    if (my === epoch) this.connecting = false;
                }
            },

            // Long-polls until `admitted`, then keeps polling in the background
            // (required as keep-alive) until `ended`.
            poll(my) {
                return new Promise((resolve, reject) => {
                    let after = 0, failures = 0, admitted = false;
                    polling = true;
                    const loop = async () => {
                        while (polling && my === epoch) {
                            try {
                                const { events } = await call(`/conversation/${convId}/events?after=${after}`);
                                failures = 0;
                                for (const ev of events) {
                                    after = Math.max(after, ev.id);
                                    if (ev.type === 'preparing') this.status = 'Carolina se está preparando…';
                                    if (ev.type === 'admitted' && !admitted) { admitted = true; resolve(ev); }
                                    if (ev.type === 'ended') {
                                        polling = false;
                                        if (!admitted) reject(new Error('La conversación terminó antes de empezar'));
                                        else this.teardown(false);
                                        return;
                                    }
                                }
                            } catch (e) {
                                if (!admitted && ++failures >= 6) { polling = false; reject(e); return; }
                                await new Promise((r) => setTimeout(r, 3000));
                            }
                        }
                    };
                    loop();
                });
            },

            async join({ livekit_url, token: roomToken }) {
                const { Room, RoomEvent } = window.LivekitClient;
                room = new Room();
                room.on(RoomEvent.DataReceived, (payload, _p, _k, topic) => {
                    if (topic === CLOCK_TOPIC) {
                        const t1 = Date.now() / 1000;
                        const ping = JSON.parse(dec.decode(payload));
                        if (ping.type !== 'clock_sync_ping') return;
                        const pong = { type: 'clock_sync_pong', seq: ping.seq, t0: ping.t0, t1, t2: Date.now() / 1000 };
                        room.localParticipant.publishData(enc.encode(JSON.stringify(pong)), { reliable: true, topic: CLOCK_TOPIC });
                        return;
                    }
                    if (topic !== TOPIC) return;
                    let ev; try { ev = JSON.parse(dec.decode(payload)); } catch { return; }
                    if (ev.type === 'session.output_transcript.delta') this.transcript = (this.transcript + ev.delta).slice(-400);
                    if (ev.type === 'session.started') this.status = 'En llamada';
                    if (ev.type === 'session.closed') this.teardown(false);
                    if (ev.type === 'response.event') this.onToolEvent(ev.event || {});
                });
                room.on(RoomEvent.TrackSubscribed, (track) => {
                    const el = track.attach();
                    if (track.kind === 'video') { el.className = 'nl-video'; this.$refs.stage.replaceChildren(el); }
                    else { el.hidden = true; document.body.append(el); }
                });
                room.on(RoomEvent.TrackUnsubscribed, (track) => track.detach().forEach((el) => el.remove()));
                await room.connect(String(livekit_url), String(roomToken));
                await room.localParticipant.setMicrophoneEnabled(true);
                this.micOn = true;
                if (this.camOn) await this.setCam(true);
            },

            async toggleMic() {
                if (!room) return;
                const on = !this.micOn;
                await room.localParticipant.setMicrophoneEnabled(on);
                this.micOn = on;
            },

            async setCam(on) {
                if (!room) { this.camOn = on; return; }
                try {
                    const pub = await room.localParticipant.setCameraEnabled(on);
                    this.camOn = on;
                    const self = this.$refs.self;
                    if (self) {
                        self.replaceChildren();
                        if (on && pub?.track) { const v = pub.track.attach(); v.muted = true; self.append(v); }
                    }
                } catch (e) {
                    this.camOn = false;
                    this.error = 'No se pudo activar la cámara';
                }
            },

            toggleCam() { return this.setCam(!this.camOn); },

            send(event) {
                if (!room) return;
                const text = JSON.stringify(event), bytes = enc.encode(text);
                return bytes.length <= 64000
                    ? room.localParticipant.publishData(bytes, { reliable: true, topic: TOPIC })
                    : room.localParticipant.sendText(text, { topic: TOPIC });
            },

            // Tool requests: collect a round's function calls, answer them
            // once the round completes, then ask the persona to continue.
            onToolEvent(ev) {
                this._calls = this._calls || [];
                if (ev.type === 'response.output_item.done' && ev.item?.type === 'function_call') {
                    this._calls.push(ev.item);
                } else if (ev.type === 'response.completed') {
                    const calls = this._calls; this._calls = [];
                    if (!calls.length) return;
                    Promise.all(calls.map(async (c) => {
                        const output = await this.runTool(c).catch(() => ({ error: 'tool failed' }));
                        return this.send({ type: 'response.item.create', item: { type: 'function_call_output', call_id: c.call_id, output: JSON.stringify(output) } });
                    })).then(() => this.send({ type: 'response.create' }));
                    return;
                } else if (ev.type === 'response.failed') {
                    this._calls = [];
                }
            },

            async runTool(call) {
                let args = {};
                try { args = JSON.parse(call.arguments || '{}'); } catch { return { error: 'invalid arguments' }; }
                if (call.name === 'open_page') {
                    const page = String(args.page || '');
                    if (!/^[a-z-]+$/.test(page)) return { error: 'unknown page' };
                    window.open(`/memory/carolina/${page}`, '_blank', 'noopener');
                    return { opened: page };
                }
                if (call.name !== 'show_note') {
                    const r = await fetch(`/api/nuance/tools/${encodeURIComponent(call.name)}`, {
                        method: 'POST', credentials: 'same-origin',
                        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(args),
                    });
                    return r.ok ? r.json() : { error: `tool failed (${r.status})` };
                }
                const text = String(args.text || '').trim().slice(0, 280);
                if (!text) return { error: 'text is required' };
                const title = String(args.title || '').trim().slice(0, 80);
                this.notes = [{ id: Date.now(), title, text }, ...this.notes].slice(0, 5);
                return { shown: true };
            },

            async stop() {
                if (room && this.active) {
                    try {
                        await room.localParticipant.publishData(enc.encode(JSON.stringify({ type: 'session.close' })), { reliable: true, topic: TOPIC });
                        await new Promise((r) => setTimeout(r, 1500));
                    } catch { /* leaving anyway */ }
                }
                epoch++;
                await this.teardown(!this.active);
            },

            async teardown(abandon) {
                polling = false;
                if (abandon && convId && token) {
                    fetch(`${api}/conversation/${convId}/abandon`, { method: 'POST', headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
                }
                if (room) { const r = room; room = null; await r.disconnect().catch(() => {}); }
                if (this.$refs.stage) this.$refs.stage.replaceChildren();
                if (this.$refs.self) this.$refs.self.replaceChildren();
                convId = null; token = '';
                this.active = false; this.connecting = false; this.status = '';
            },
        };
    };
})();
