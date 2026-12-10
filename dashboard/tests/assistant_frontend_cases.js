async function assistantConsumerRegressions() {
    // SSE framing and UTF-8 bytes may be split anywhere, including inside JSON.
    const received = [], consume = carolinaSSE(event => received.push(event));
    const events = 'data: {"chunk":"memoria ñ 🌿"}\r\n\r\ndata: {"done":true,"conversation_id":"saved"}\n\n';
    const bytes = new TextEncoder().encode(events), decoder = new TextDecoder();
    for (const byte of bytes) consume(decoder.decode(new Uint8Array([byte]), {stream: true}));
    consume(decoder.decode(), true);
    equal(received, [{chunk: 'memoria ñ 🌿'}, {done: true, conversation_id: 'saved'}], 'SSE framing must preserve fragmented Unicode');

    // User markup and javascript links are text, while harmless formatting survives.
    const message = new TestNode('div');
    carolinaRenderMessage(message, '<img src=x onerror=alert(1)> **bold** [bad](javascript:alert) [good](https://example.com)');
    const nodes = message.children[0].children;
    expect(nodes[0].tag === '#text' && nodes[0].textContent.includes('<img'), 'User HTML must remain a text node');
    expect(nodes.some(node => node.tag === 'strong' && node.textContent === 'bold'), 'Bold formatting must survive');
    expect(!nodes.some(node => node.tag === 'a' && node.href.startsWith('javascript:')), 'Unsafe link schemes must not become links');
    expect(nodes.some(node => node.tag === 'a' && node.rel === 'noopener noreferrer'), 'Safe links need isolated new tabs');

    // Sensitive, unsupported, disabled and read-only fields never get dictation.
    for (const options of [
        {tag: 'input', type: 'password'}, {tag: 'input', type: 'email'}, {tag: 'input', type: 'number'},
        {tag: 'input', type: 'text', name: 'api_key'}, {autocomplete: 'one-time-code'},
        {readOnly: true}, {disabled: true}, {fieldsetDisabled: true}, {closest: () => ({})},
    ]) expect(!carolinaDictationEligible(testField(options)), 'Unsafe field must be ineligible: ' + JSON.stringify(options));
    expect(carolinaDictationEligible(testField({tag: 'input', type: 'search', name: 'query'})), 'Search fields should support dictation');
    const field = testField({value: 'Hello old world', selectionStart: 6, selectionEnd: 9});
    const caret = carolinaInsertDictation(field, 'new', {start: 6, end: 9});
    equal(field.value, 'Hello new world', 'Dictation must replace the selected range');
    equal(caret, {start: 9, end: 9}, 'Caret must follow the inserted words');
    expect(field.events[0].type === 'input' && field.events[0].bubbles, 'Native bubbling input event must reach Alpine');
    const limited = testField({value: 'Hello', maxLength: 7});
    carolinaInsertDictation(limited, 'world', {start: 5, end: 5});
    equal(limited.value.length, 7, 'Dictation must respect field maxlength');

    // Real PCM conversion is little endian, clipped, mono, and cleaned up.
    const frames = [], capture = await carolinaCapture(frame => frames.push(frame));
    testContexts[testContexts.length - 1].processor.onaudioprocess({inputBuffer: {getChannelData: () => new Float32Array([-1, -.5, 0, .5, 1, 2, -2])}});
    const pcm = new DataView(frames[0]);
    equal(Array.from({length: 7}, (_, index) => pcm.getInt16(index * 2, true)), [-32768, -16384, 0, 16383, 32767, 32767, -32768], 'Raw PCM bytes must match the advertised encoding');
    capture.stop(); expect(capture.stream.track.stopped, 'Stopping must release microphone tracks');
    equal(capture.context.state, 'closed', 'Stopping must close the capture context');

    // Dictation interim stays out of the field; final chunks insert once at caret.
    const assistant = testAssistant(); assistant.voiceAvailable = true;
    const composer = testField({value: 'Before after', selectionStart: 7, selectionEnd: 7});
    composer.oninput = () => { assistant.draft = composer.value; };
    assistant.draft = composer.value; assistant.$refs.input = composer;
    await assistant.startDictation(composer);
    const socket = testSockets[testSockets.length - 1];
    expect(socket.url.endsWith('/api/voice/dictation/ws'), 'Dictation must use the separate authenticated STT relay');
    socket.readyState = WebSocket.OPEN; socket.onopen();
    equal(JSON.parse(socket.sent[0]), {type: 'Start', language: 'es'}, 'Dictation must use the current language, never a browser key');
    socket.onmessage({data: JSON.stringify({type: 'RelayStatus', status: 'ready'})});
    const result = (text, final, start = 0) => ({type: 'Results', is_final: final, start, duration: 1, channel_index: [0, 1], channel: {alternatives: [{transcript: text}]}});
    socket.onmessage({data: JSON.stringify(result('spoken', false))});
    equal(composer.value, 'Before after', 'Interim transcripts must not enter the composer');
    socket.onmessage({data: JSON.stringify(result('spoken', true))});
    socket.onmessage({data: JSON.stringify(result('spoken', true))});
    equal(composer.value, 'Before spoken after', 'Repeated final STT events must not duplicate text');
    equal(assistant.draft, composer.value, 'Dictation must retain composer model handlers');
    const stopped = assistant.stopDictation();
    expect(!assistant.dictationActive && assistant.dictationFinishing, 'Stop must stop capture while draining final results');
    equal(JSON.parse(socket.sent[socket.sent.length - 1]), {type: 'CloseStream'}, 'Stop must flush STT instead of dropping the final segment');
    socket.onmessage({data: JSON.stringify(result('last', true, 1))});
    socket.onmessage({data: JSON.stringify({type: 'RelayStatus', status: 'closed'})});
    await stopped;
    equal(composer.value, 'Before spoken last after', 'Final drain must insert the trailing dictated segment');
    expect(!assistant.dictationFinishing && socket.readyState === 3, 'Dictation cleanup must finish and close the socket');

    // Permission prompts can resolve after Stop; late microphone streams must close.
    let releaseMicrophone;
    microphoneFactory = () => new Promise(resolve => { releaseMicrophone = resolve; });
    const pending = assistant.startDictation(composer);
    while (!releaseMicrophone) await Promise.resolve();
    await assistant.stopDictation(false);
    const lateTrack = {stopped: false, stop() { this.stopped = true; }};
    releaseMicrophone({getTracks: () => [lateTrack], getAudioTracks: () => [lateTrack]});
    await pending;
    expect(lateTrack.stopped, 'A cancelled permission request must release its late-arriving stream');
    expect(!assistant.dictationActive && !assistant.dictationConnecting, 'Cancelled dictation must not restart');

    // Voice UI follows upstream events, not a local animation or socket-open guess.
    assistant.voiceConnecting = true;
    assistant.voiceEvent({type: 'SettingsApplied'});
    expect(assistant.voiceActive && !assistant.voiceConnecting && assistant.voiceStatus === 'listening', 'Only SettingsApplied makes voice ready');
    assistant.voiceEvent({type: 'UserStartedSpeaking'}); equal(assistant.voiceStatus, 'user-speaking', 'User speech event');
    assistant.voiceEvent({type: 'AgentThinking'}); equal(assistant.voiceStatus, 'thinking', 'Agent thinking event');
    assistant.voiceEvent({type: 'AgentStartedSpeaking'}); equal(assistant.voiceStatus, 'agent-speaking', 'Agent speech event');
    assistant.voiceEvent({type: 'ConversationText', role: 'user', content: '<script>literal</script>'});
    equal(assistant.messages[0].content, '<script>literal</script>', 'Voice transcript must retain user content as data');
    await assistant.stopVoice(); equal(assistant.voiceStatus, 'idle', 'Stop must reset voice state');

    // The existing chat endpoint, conversation ID and sessionStorage remain intact.
    const chat = testAssistant(); chat.draft = 'Question';
    let requestBody;
    globalThis.fetch = async (url, options) => {
        expect(url === '/api/assistant/chat', 'Chat must retain its original endpoint');
        requestBody = JSON.parse(options.body);
        const payload = new TextEncoder().encode('data: {"chunk":"Answer ñ"}\n\ndata: {"done":true,"conversation_id":"conversation-7"}\n\n');
        let position = 0;
        return {ok: true, headers: {get: () => 'conversation-7'}, body: {getReader: () => ({
            async read() { return position < payload.length ? {done: false, value: payload.slice(position, ++position)} : {done: true}; },
            releaseLock() {}, async cancel() {},
        })}};
    };
    await chat.send();
    equal(requestBody, {message: 'Question', conversation_id: null}, 'Chat request shape must remain compatible');
    equal(chat.messages.map(item => item.content), ['Question', 'Answer ñ'], 'SSE must retain every response byte');
    equal(sessionStorage.getItem('cai_conv'), 'conversation-7', 'Conversation ID must remain in sessionStorage');
    equal(JSON.parse(sessionStorage.getItem('cai_messages')).length, 2, 'Chat history must remain in sessionStorage');
    chat.clearChat();
    expect(!sessionStorage.getItem('cai_conv') && !sessionStorage.getItem('cai_messages'), 'Clear must remove both session keys');

    // A clear during an in-flight request must never resurrect the conversation.
    let resolveRequest;
    globalThis.fetch = () => new Promise(resolve => { resolveRequest = resolve; });
    chat.draft = 'cancel this'; const sending = chat.send();
    while (!resolveRequest) await Promise.resolve();
    chat.clearChat(); resolveRequest({ok: true, headers: {get: () => 'stale'}});
    await sending;
    equal(chat.messages, [], 'Late chat response must not repopulate cleared history');
    equal(chat.conversationId, null, 'Late chat response must not restore a cleared conversation ID');

    // The dedicated page's legacy ID moves once to the shared session keys.
    sessionStorage.clear(); localStorage.clear();
    localStorage.setItem('carolina_conversation_id', 'legacy-dedicated-id');
    sessionStorage.setItem('cai_messages', JSON.stringify([{role: 'assistant', content: 'Safe text', html: '<img onerror=alert(1)>'}]));
    globalThis.fetch = async () => ({ok: true, json: async () => ({ok: false, available: true})});
    const restored = testAssistant(true);
    await restored.init();
    equal(restored.conversationId, 'legacy-dedicated-id', 'Dedicated conversation ID must survive consolidation');
    equal(sessionStorage.getItem('cai_conv'), 'legacy-dedicated-id', 'Migration must persist before navigation');
    equal(localStorage.getItem('carolina_conversation_id'), null, 'Legacy duplicate storage must be removed after migration');
    expect(!('html' in restored.messages[0]), 'Saved HTML must never be trusted when restoring a conversation');
    equal(restored.messages[0].content, 'Safe text', 'Existing session history must survive consolidation');
    restored.destroy();
}
assistantConsumerRegressions().catch(error => { console.error(error); process.exitCode = 1; });
