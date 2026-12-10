/* Dependency-free browser doubles for the assistant consumer regression tests. */
globalThis.window = globalThis;
globalThis.CAROLINA_LOCALE = {};
globalThis.CAROLINA_LANGUAGE = 'es';
globalThis.innerWidth = 1280;
globalThis.innerHeight = 900;
globalThis.location = {protocol: 'https:', host: 'dashboard.example'};
globalThis.addEventListener = () => {};
globalThis.removeEventListener = () => {};
globalThis.dispatchEvent = () => {};
globalThis.requestAnimationFrame = () => 1;
globalThis.cancelAnimationFrame = () => {};
globalThis.CustomEvent = class { constructor(type, options) { this.type = type; this.detail = options.detail; } };
globalThis.InputEvent = class { constructor(type, options) { this.type = type; Object.assign(this, options); } };
function testStorage() {
    const values = new Map();
    return {getItem: key => values.get(key) || null, setItem: (key, value) => values.set(key, value), removeItem: key => values.delete(key), clear: () => values.clear()};
}
globalThis.sessionStorage = testStorage();
globalThis.localStorage = testStorage();
class TestNode {
    constructor(tag, text = '') { this.tag = tag; this.textContent = text; this.children = []; this.attributes = {}; }
    append(...nodes) { this.children.push(...nodes); }
    replaceChildren(...nodes) { this.children = nodes; }
    setAttribute(key, value) { this.attributes[key] = value; }
}
globalThis.document = {
    documentElement: {style: {setProperty() {}}}, body: {},
    addEventListener() {}, removeEventListener() {}, querySelectorAll: () => [],
    createElement: tag => new TestNode(tag), createTextNode: text => new TestNode('#text', text),
    createDocumentFragment: () => new TestNode('#fragment'),
};
function testField(options = {}) {
    const field = {
        tag: 'textarea', type: 'textarea', value: '', name: 'body', id: 'body', autocomplete: '',
        maxLength: -1, selectionStart: 0, selectionEnd: 0, isConnected: true, events: [],
        matches(selector) {
            if (selector === 'textarea, input') return ['textarea', 'input'].includes(this.tag);
            if (selector === ':disabled') return !!this.fieldsetDisabled;
            return selector === this.tag;
        },
        closest: () => null, getAttribute: () => '', focus() {},
        setRangeText(text, start, end) { this.value = this.value.slice(0, start) + text + this.value.slice(end); this.selectionStart = this.selectionEnd = start + text.length; },
        dispatchEvent(event) { this.events.push(event); if (this.oninput) this.oninput(event); },
        ...options,
    };
    return field;
}
const testContexts = [], testSockets = [];
class TestAudioNode {
    constructor() { this.gain = {value: 1}; }
    connect() {} disconnect() {} stop() {} start() {}
    getByteTimeDomainData(samples) { samples.fill(128); }
}
class TestAudioContext {
    constructor(options) { this.sampleRate = options.sampleRate; this.state = 'running'; this.currentTime = 0; testContexts.push(this); }
    async resume() {} async close() { this.state = 'closed'; }
    createGain() { return new TestAudioNode(); }
    createAnalyser() { return new TestAudioNode(); }
    createMediaStreamSource() { return new TestAudioNode(); }
    createScriptProcessor() { this.processor = new TestAudioNode(); return this.processor; }
}
globalThis.AudioContext = TestAudioContext;
let microphoneFactory = async () => {
    const track = {enabled: true, stopped: false, stop() { this.stopped = true; }};
    return {track, getTracks: () => [track], getAudioTracks: () => [track]};
};
Object.defineProperty(globalThis, 'navigator', {configurable: true, value: {mediaDevices: {getUserMedia: () => microphoneFactory()}}});
globalThis.WebSocket = class {
    static OPEN = 1;
    constructor(url) { this.url = url; this.readyState = 0; this.sent = []; testSockets.push(this); }
    send(data) { this.sent.push(data); }
    close() { this.readyState = 3; if (this.onclose) this.onclose(); }
};
function testAssistant(inline = false) {
    const assistant = carolinaAI(inline);
    assistant.$refs = {input: {style: {}, scrollHeight: 40, focus() {}}, messages: {scrollTop: 0, scrollHeight: 0}};
    assistant.$nextTick = callback => callback(); assistant.$watch = () => {};
    return assistant;
}
function expect(condition, message) { if (!condition) throw new Error(message); }
function equal(actual, expected, message) { expect(JSON.stringify(actual) === JSON.stringify(expected), message + ': ' + JSON.stringify(actual)); }
