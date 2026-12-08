const API_BASE = window.LA_CARMENZA_CONFIG.API_BASE_URL;

function _authHeaders(extra = {}) {
    const token = window.FerreteriaAuth ? window.FerreteriaAuth.getToken() : null;
    const headers = { ...extra };
    if (token) headers["Authorization"] = `Bearer ${token}`;
    return headers;
}

async function _parseJsonOrThrow(r, fallbackMsg) {
    let data = {};
    try { data = await r.json(); } catch {}
    if (r.status === 401 && window.FerreteriaAuth) {
        window.FerreteriaAuth.clear();
    }
    if (!r.ok) {
        const msg = typeof data.detail === "string"
            ? data.detail
            : (Array.isArray(data.detail) && data.detail[0]?.msg ? data.detail[0].msg : fallbackMsg);
        throw new Error(msg || fallbackMsg);
    }
    return data;
}

window.FerreteriaApi = {
    async getConfigPublica() {
        const r = await fetch(`${API_BASE}/web/config-publica`);
        return _parseJsonOrThrow(r, "No se pudo cargar la configuración.");
    },
    async getCatalogosMH() {
        const r = await fetch(`${API_BASE}/web/catalogos-mh`);
        return _parseJsonOrThrow(r, "No se pudieron cargar los catálogos de El Salvador.");
    },
    async getCategorias() {
        const r = await fetch(`${API_BASE}/categorias`);
        return _parseJsonOrThrow(r, "No se pudieron cargar las categorías.");
    },
    async getMarcas() {
        const r = await fetch(`${API_BASE}/marcas`);
        return _parseJsonOrThrow(r, "No se pudieron cargar las marcas.");
    },
    async getCatalogo({ q = "", idCategoria = "", idMarca = "", destacados = false } = {}) {
        const params = new URLSearchParams();
        if (q) params.set("q", q);
        if (idCategoria) params.set("id_categoria", idCategoria);
        if (idMarca) params.set("id_marca", idMarca);
        if (destacados) params.set("destacados", "true");
        const r = await fetch(`${API_BASE}/web/catalogo?${params.toString()}`);
        return _parseJsonOrThrow(r, "Error al consultar el catálogo en tiempo real.");
    },
    async getProductoPorSlug(slug) {
        const r = await fetch(`${API_BASE}/web/productos/${encodeURIComponent(slug)}`);
        return _parseJsonOrThrow(r, "Producto no encontrado.");
    },
    // === CUENTA DE CLIENTE WEB ===
    async registroCliente(payload) {
        const r = await fetch(`${API_BASE}/web/auth/registro`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        return _parseJsonOrThrow(r, "No se pudo crear la cuenta.");
    },
    async loginCliente(correo, clave) {
        const r = await fetch(`${API_BASE}/web/auth/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ correo, clave })
        });
        return _parseJsonOrThrow(r, "Correo o contraseña incorrectos.");
    },
    async logoutCliente() {
        try {
            await fetch(`${API_BASE}/web/auth/logout`, {
                method: "POST",
                headers: _authHeaders()
            });
        } finally {
            if (window.FerreteriaAuth) window.FerreteriaAuth.clear();
        }
    },
    async getPerfilCliente() {
        const r = await fetch(`${API_BASE}/web/mi-cuenta/perfil`, {
            headers: _authHeaders()
        });
        return _parseJsonOrThrow(r, "Tu sesión expiró. Inicia sesión nuevamente.");
    },
    async actualizarPerfilCliente(payload) {
        const r = await fetch(`${API_BASE}/web/mi-cuenta/perfil`, {
            method: "PUT",
            headers: _authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(payload)
        });
        return _parseJsonOrThrow(r, "No se pudo actualizar tu perfil.");
    },
    async getMisPedidos() {
        const r = await fetch(`${API_BASE}/web/mi-cuenta/pedidos`, {
            headers: _authHeaders()
        });
        return _parseJsonOrThrow(r, "No se pudieron cargar tus pedidos.");
    },
    // === PEDIDOS WEB AUTENTICADOS ===
    async crearPedido(payload) {
        const r = await fetch(`${API_BASE}/web/pedidos`, {
            method: "POST",
            headers: _authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify(payload)
        });
        return _parseJsonOrThrow(r, "No se pudo registrar el pedido.");
    },
    async consultarSeguimiento(codigo, telefonoUlt4) {
        const params = new URLSearchParams({ telefono_ult4: String(telefonoUlt4 || "").trim() });
        const r = await fetch(`${API_BASE}/web/pedidos/seguimiento/${encodeURIComponent(codigo)}?${params.toString()}`);
        return _parseJsonOrThrow(r, "Pedido no encontrado.");
    }
};
