/* Native Google Studio has independent state and error handling from Composio. */
function googleStudio() {
    return {
        status: null, busy: false, error: '', notice: '', result: null,
        capability: 'channel', startDate: '', endDate: '', videoId: '', jobId: '', reportId: '',
        async api(path, body) {
            const response = await fetch('/api/carolina/google/' + path, {
                method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin',
                headers: body === undefined ? {} : {'Content-Type': 'application/json'},
                ...(body === undefined ? {} : {body: JSON.stringify(body)})
            });
            let data;
            try { data = await response.json(); }
            catch { throw new Error(ct('El servidor no devolvió una respuesta válida. Inténtalo de nuevo.')); }
            if (!response.ok || !data.ok) {
                const detail = data.error || data.detail;
                const message = typeof detail === 'string' ? detail : detail?.message;
                throw new Error(message || (response.status === 422 ? ct('Revisa los filtros y las fechas.') : ct('No se pudo completar la consulta') + ` (${response.status}).`));
            }
            return data;
        },
        readReturn() {
            const q = new URLSearchParams(location.search);
            const messages = {
                session_expired: ct('La autorización caducó o se abrió en otro navegador. Vuelve a conectar.'),
                invalid_state: ct('La respuesta de Google no coincide con esta sesión. Vuelve a conectar.'),
                callback_failed: ct('Google rechazó el intercambio del código. Vuelve a conectar.'),
                not_configured: ct('Google Studio no está configurado en el servidor.'),
                access_denied: ct('Se canceló la autorización en Google.'),
            };
            if (q.has('google_connected')) this.notice = ct('Google conectado correctamente.');
            if (q.has('google_error')) this.error = messages[q.get('google_error')] || ct('No se pudo conectar Google') + ` (${q.get('google_error')}).`;
            if (q.has('google_connected') || q.has('google_error')) {
                q.delete('google_connected'); q.delete('google_error');
                history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q : '') + location.hash);
            }
        },
        async loadStatus() {
            this.busy = true; this.error = '';
            if (!this._returned) { this._returned = true; this.readReturn(); }
            try { this.status = await this.api('status'); }
            catch (e) { this.error = e.message; }
            finally { this.busy = false; }
        },
        healthLabel() {
            if (!this.status) return ct('Comprobando…');
            if (!this.status.enabled) return ct('Desactivado');
            if (!this.status.configured) return ct('Configuración pendiente');
            if (!this.status.connected) return ct('Sin conexión directa');
            if (this.status.health?.status === 'verified') return ct('Canal verificado');
            return this.status.health?.message || ct('Revisar autorización');
        },
        formatTime(value) { return value ? new Date(value).toLocaleString(Carolina.locale) : ct('Todavía no hay datos'); },
        isAnalytics() { return ['overview','traffic','geography','demographics','video_performance','retention','shorts'].includes(this.capability); },
        async connect() {
            this.busy = true; this.error = '';
            try {
                const data = await this.api('connect', {});
                const url = new URL(data.authorization_url);
                if (data.via !== 'composio' && url.origin !== 'https://accounts.google.com') throw new Error(ct('Destino de autorización no válido.'));
                window.location.assign(url.href);
            } catch (e) { this.error = e.message; this.busy = false; }
        },
        async disconnect() {
            if (!window.confirm(ct('¿Desconectar Google Studio? Se conservará la analítica histórica.'))) return;
            this.busy = true; this.error = '';
            try { const data = await this.api('disconnect', {}); this.notice = data.message; this.result = null; await this.loadStatus(); }
            catch (e) { this.error = e.message; }
            finally { this.busy = false; }
        },
        async read(pageToken) {
            this.busy = true; this.error = ''; this.notice = '';
            const body = {capability: this.capability};
            if (typeof pageToken === 'string') body.page_token = pageToken;
            if (this.isAnalytics() && (this.startDate || this.endDate)) { body.start_date = this.startDate || null; body.end_date = this.endDate || null; }
            if (['video','retention'].includes(this.capability)) body.video_id = this.videoId;
            if (['reports','bulk_report'].includes(this.capability)) body.job_id = this.jobId;
            if (this.capability === 'bulk_report') body.report_id = this.reportId;
            try { this.result = await this.api('read', body); this.status = await this.api('status'); }
            catch (e) { this.error = e.message; }
            finally { this.busy = false; }
        }
    };
}
