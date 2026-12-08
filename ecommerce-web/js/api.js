const API_BASE = window.LA_CARMENZA_CONFIG.API_BASE_URL;

window.FerreteriaApi = {
    async getConfigPublica() {
        const r = await fetch(`${API_BASE}/web/config-publica`);
        if (!r.ok) throw new Error("No se pudo cargar la configuración.");
        return r.json();
    },
    async getCategorias() {
        const r = await fetch(`${API_BASE}/categorias`);
        if (!r.ok) throw new Error("No se pudieron cargar las categorías.");
        return r.json();
    },
    async getMarcas() {
        const r = await fetch(`${API_BASE}/marcas`);
        if (!r.ok) throw new Error("No se pudieron cargar las marcas.");
        return r.json();
    },
    async getCatalogo({ q = "", idCategoria = "", idMarca = "", destacados = false } = {}) {
        const params = new URLSearchParams();
        if (q) params.set("q", q);
        if (idCategoria) params.set("id_categoria", idCategoria);
        if (idMarca) params.set("id_marca", idMarca);
        if (destacados) params.set("destacados", "true");
        const r = await fetch(`${API_BASE}/web/catalogo?${params.toString()}`);
        if (!r.ok) throw new Error("Error al consultar el catálogo en tiempo real.");
        return r.json();
    },
    async getProductoPorSlug(slug) {
        const r = await fetch(`${API_BASE}/web/productos/${encodeURIComponent(slug)}`);
        if (!r.ok) throw new Error("Producto no encontrado.");
        return r.json();
    },
    async crearPedido(payload) {
        const r = await fetch(`${API_BASE}/web/pedidos`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const data = await r.json();
        if (!r.ok) throw new Error(data.detail || "No se pudo registrar el pedido.");
        return data;
    },
    async consultarSeguimiento(codigo, telefonoUlt4) {
        const params = new URLSearchParams({ telefono_ult4: String(telefonoUlt4 || "").trim() });
        const r = await fetch(`${API_BASE}/web/pedidos/seguimiento/${encodeURIComponent(codigo)}?${params.toString()}`);
        const data = await r.json();
        if (!r.ok) throw new Error(data.detail || "Pedido no encontrado.");
        return data;
    }
};
