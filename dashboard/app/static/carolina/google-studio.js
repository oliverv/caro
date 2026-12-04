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
            catch { throw new Error('El servidor no devolvió una respuesta válida. Inténtalo de nuevo.'); }
            if (!response.ok || !data.ok) {
                const detail = data.error || data.detail;
                const message = typeof detail === 'string' ? detail : detail?.message;
                throw new Error(message || (response.status === 422 ? 'Revisa los filtros y las fechas.' : `No se pudo completar la consulta (${response.status}).`));
            }
            return data;
        },
        async loadStatus() {
            this.busy = true; this.error = '';
            try { this.status = await this.api('status'); }
            catch (e) { this.error = e.message; }
            finally { this.busy = false; }
        },
        healthLabel() {
            if (!this.status) return 'Comprobando…';
            if (!this.status.enabled) return 'Desactivado';
            if (!this.status.configured) return 'Configuración pendiente';
            if (!this.status.connected) return 'Sin conexión directa';
            if (this.status.health?.status === 'verified') return 'Canal verificado';
            return this.status.health?.message || 'Revisar autorización';
        },
        formatTime(value) { return value ? new Date(value).toLocaleString('es-ES') : 'Todavía no hay datos'; },
        isAnalytics() { return ['overview','traffic','geography','demographics','video_performance','retention','shorts'].includes(this.capability); },
        async connect() {
            this.busy = true; this.error = '';
            try {
                const data = await this.api('connect', {});
                const url = new URL(data.authorization_url);
                if (url.origin !== 'https://accounts.google.com') throw new Error('Destino de autorización no válido.');
                window.location.assign(url.href);
            } catch (e) { this.error = e.message; this.busy = false; }
        },
        async disconnect() {
            if (!window.confirm('¿Desconectar Google Studio? Se conservará la analítica histórica.')) return;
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
