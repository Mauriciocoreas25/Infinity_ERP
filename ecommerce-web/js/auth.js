const CLIENT_SESSION_KEY = "la_carmenza_client_session_v1";

window.FerreteriaAuth = {
    getSession() {
        try {
            const raw = localStorage.getItem(CLIENT_SESSION_KEY);
            return raw ? JSON.parse(raw) : null;
        } catch {
            return null;
        }
    },
    getToken() {
        return this.getSession()?.token || null;
    },
    getCliente() {
        return this.getSession()?.cliente || null;
    },
    isLoggedIn() {
        return Boolean(this.getToken() && this.getCliente());
    },
    setSession(token, cliente) {
        localStorage.setItem(CLIENT_SESSION_KEY, JSON.stringify({ token, cliente }));
    },
    updateCliente(cliente) {
        const s = this.getSession();
        if (s && s.token) {
            localStorage.setItem(CLIENT_SESSION_KEY, JSON.stringify({ token: s.token, cliente }));
        }
    },
    clear() {
        localStorage.removeItem(CLIENT_SESSION_KEY);
    }
};
