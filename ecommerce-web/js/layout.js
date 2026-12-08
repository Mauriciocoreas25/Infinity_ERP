// Componentes compartidos de layout (Top Bar + Sticky 2-Tier Header + Mega-Menú + Tarjetas + Footer)
window.FerreteriaUI = {
    productCache: {},

    escapeHtml(value) {
        return String(value ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    },

    safeUrl(url) {
        if (!url) return "";
        try {
            const parsed = new URL(String(url), window.location.origin);
            return (parsed.protocol === "https:" || parsed.protocol === "http:") ? parsed.href : "";
        } catch {
            return "";
        }
    },

    safeIconClass(icon, fallback = "bi-box-seam") {
        const s = String(icon ?? "").trim();
        return /^bi-[a-z0-9-]+$/i.test(s) ? s : fallback;
    },

    _accountLabel() {
        const cli = window.FerreteriaAuth ? window.FerreteriaAuth.getCliente() : null;
        if (!cli || !cli.nombre) return "Ingresar";
        const first = String(cli.nombre).trim().split(/\s+/)[0] || "Mi Cuenta";
        return this.escapeHtml(first.slice(0, 14));
    },

    renderHeader(activePage = "inicio") {
        const mount = document.getElementById("site-header");
        if (!mount) return;

        mount.innerHTML = `
        <div class="flc-topbar">
            <div class="container d-flex flex-wrap justify-content-between align-items-center gap-2">
                <div><i class="bi bi-geo-alt-fill text-warning me-1"></i> Carretera Ruta Militar, Lote 1, Sección B, Entrada Colonia La Carmenza</div>
                <div><i class="bi bi-clock-fill text-warning me-1"></i> Lun a Vie: 7:00 AM – 5:00 PM &nbsp;|&nbsp; Sáb: 7:00 AM – 12:00 MD</div>
            </div>
        </div>
        <header class="flc-header-sticky">
            <div class="flc-header-main">
                <div class="container">
                    <div class="row align-items-center g-2">
                        <div class="col-lg-4 col-md-5 d-flex align-items-center">
                            <a class="flc-brand-logo" href="index.html">
                                <span class="flc-brand-mark"><i class="bi bi-tools"></i></span>
                                <span style="line-height:1.1;">
                                    <span class="d-block fw-bold fs-5">La Carmenza</span>
                                    <span class="d-block small text-muted" style="font-size:11px;">Ferretería y Materiales</span>
                                </span>
                            </a>
                            <div class="flc-branch-pill d-none d-xl-block">
                                <div class="small fw-bold text-dark"><i class="bi bi-shop text-primary me-1"></i>Sucursal Ruta Militar</div>
                                <div class="text-muted" style="font-size:11px;">Retiro en tienda y envío</div>
                            </div>
                        </div>

                        <div class="col-lg-5 col-md-7">
                            <form id="global-search-form" class="flc-search-group">
                                <input id="global-search-input" type="search" placeholder="Busca cemento, clavos, PVC, herramientas, SKU..." autocomplete="off" />
                                <button type="submit" aria-label="Buscar"><i class="bi bi-search"></i></button>
                            </form>
                        </div>

                        <div class="col-lg-3 d-flex justify-content-lg-end justify-content-between align-items-center gap-1">
                            <a class="flc-util-link" href="cuenta.html" title="Mi Cuenta">
                                <i class="bi bi-person-circle"></i>
                                <span class="d-none d-xl-inline">${this._accountLabel()}</span>
                            </a>
                            <a class="flc-util-link" href="seguimiento.html" title="Rastrear pedido">
                                <i class="bi bi-truck"></i>
                                <span class="d-none d-xxl-inline">Seguir</span>
                            </a>
                            <a class="flc-cart-btn" href="checkout.html">
                                <i class="bi bi-cart3 fs-6"></i>
                                <span>Carrito</span>
                                <span class="badge bg-danger rounded-pill" data-cart-count>0</span>
                            </a>
                        </div>
                    </div>
                </div>
            </div>

            <nav class="flc-nav-tier2">
                <div class="container d-flex align-items-center justify-content-between flex-wrap">
                    <div class="d-flex align-items-center flex-wrap">
                        <div class="flc-megamenu-wrap">
                            <button id="btn-megamenu" type="button" class="flc-dept-btn">
                                <i class="bi bi-list fs-5"></i>
                                <span>Departamentos</span>
                                <i class="bi bi-chevron-down small"></i>
                            </button>
                            <div id="megamenu-panel" class="flc-megamenu-panel">
                                <div class="p-3 small text-muted">Cargando departamentos...</div>
                            </div>
                        </div>
                        <a class="flc-nav-link ${activePage === 'inicio' ? 'text-warning' : ''}" href="index.html">Inicio</a>
                        <a class="flc-nav-link ${activePage === 'catalogo' ? 'text-warning' : ''}" href="catalogo.html">Catálogo Completo</a>
                        <a class="flc-nav-link" href="catalogo.html?destacados=1">Destacados</a>
                        <a class="flc-nav-link flc-promo-pill ms-2 my-1" href="catalogo.html?solo_caja=1">
                            <i class="bi bi-box-seam-fill"></i> Precios por Caja
                        </a>
                    </div>
                    <a class="flc-nav-link d-none d-md-inline-flex" href="seguimiento.html">
                        <i class="bi bi-receipt"></i> Consultar Pedido
                    </a>
                </div>
            </nav>
        </header>`;

        const form = document.getElementById("global-search-form");
        if (form) {
            form.addEventListener("submit", e => {
                e.preventDefault();
                const q = document.getElementById("global-search-input").value.trim();
                window.location.href = `catalogo.html?q=${encodeURIComponent(q)}`;
            });
        }

        const btn = document.getElementById("btn-megamenu");
        const panel = document.getElementById("megamenu-panel");
        if (btn && panel) {
            btn.addEventListener("click", e => {
                e.stopPropagation();
                panel.classList.toggle("open");
            });
            document.addEventListener("click", () => panel.classList.remove("open"));
        }

        this.loadMegaMenuCategories();
        if (window.FerreteriaCart) window.FerreteriaCart.updateBadge();
    },

    async loadMegaMenuCategories() {
        const panel = document.getElementById("megamenu-panel");
        if (!panel) return;
        try {
            const cats = await FerreteriaApi.getCategorias();
            panel.innerHTML = cats.map(c => {
                const cid = Number(c.id_categoria) || 0;
                const icon = this.safeIconClass(c.icono, "bi-box");
                const nombre = this.escapeHtml(c.nombre);
                return `
                <a class="flc-megamenu-item" href="catalogo.html?categoria=${encodeURIComponent(cid)}">
                    <span><i class="bi ${icon} text-primary me-2"></i>${nombre}</span>
                    <i class="bi bi-chevron-right small text-muted"></i>
                </a>`;
            }).join("");
        } catch {
            panel.innerHTML = `<div class="p-3 small text-muted">No se pudieron cargar los departamentos.</div>`;
        }
    },

    renderFooter() {
        const mount = document.getElementById("site-footer");
        if (!mount) return;

        mount.innerHTML = `
        <footer class="flc-footer pt-5 pb-4">
            <div class="container">
                <div class="row g-4 pb-4 border-bottom border-secondary border-opacity-25">
                    <div class="col-lg-4 col-md-6">
                        <div class="d-flex align-items-center gap-2 mb-3">
                            <span class="flc-brand-mark"><i class="bi bi-tools"></i></span>
                            <div>
                                <div class="fw-bold text-white fs-5">Ferretería La Carmenza</div>
                                <div class="small text-warning">Todo en construcción, hogar y taller</div>
                            </div>
                        </div>
                        <p class="small mb-2"><i class="bi bi-geo-alt-fill text-warning me-2"></i>Carretera Ruta Militar, Lote 1, Sección B, Entrada Colonia La Carmenza.</p>
                        <p class="small mb-0"><i class="bi bi-clock-fill text-warning me-2"></i>Lun–Vie: 7:00 AM – 5:00 PM · Sáb: 7:00 AM – 12:00 MD</p>
                    </div>

                    <div class="col-lg-3 col-md-6">
                        <h5>Atención al Cliente</h5>
                        <a href="cuenta.html">Mi Cuenta y Mis Pedidos</a>
                        <a href="catalogo.html">Catálogo en Línea</a>
                        <a href="seguimiento.html">Seguimiento de Pedido</a>
                        <a href="checkout.html">Mi Carrito de Compras</a>
                    </div>

                    <div class="col-lg-3 col-md-6">
                        <h5>Departamentos Clave</h5>
                        <a href="catalogo.html?q=Herramienta">Herramientas Manuales y Eléctricas</a>
                        <a href="catalogo.html?q=Cemento">Cementos y Adhesivos</a>
                        <a href="catalogo.html?q=PVC">PVC y Grifería</a>
                        <a href="catalogo.html?q=Clavo">Clavos, Tornillería y Alambres</a>
                    </div>

                    <div class="col-lg-2 col-md-6">
                        <h5>Compra Segura</h5>
                        <div class="small mb-2"><i class="bi bi-cash-coin text-warning me-1"></i> Pago contra entrega</div>
                        <div class="small mb-2"><i class="bi bi-bank text-warning me-1"></i> Transferencia bancaria</div>
                        <div class="small mb-2"><i class="bi bi-credit-card-2-front text-warning me-1"></i> Tarjeta (Wompi SV)</div>
                        <div class="small"><i class="bi bi-shield-check text-success me-1"></i> Stock en tiempo real</div>
                    </div>
                </div>
                <div class="text-center small pt-3 text-secondary">
                    &copy; ${new Date().getFullYear()} Ferretería La Carmenza · Todos los derechos reservados.
                </div>
            </div>
        </footer>
        <button id="btn-back-top" class="flc-btn-top" aria-label="Subir"><i class="bi bi-arrow-up"></i></button>`;

        const topBtn = document.getElementById("btn-back-top");
        if (topBtn) {
            window.addEventListener("scroll", () => {
                topBtn.classList.toggle("visible", window.scrollY > 360);
            });
            topBtn.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
        }
    },

    formatPriceParts(num) {
        const fixed = Number(num || 0).toFixed(2);
        const [ent, dec] = fixed.split(".");
        return { ent, dec };
    },

    renderProductCard(p, wrapperClass = "") {
        const pid = Number(p.id_producto) || 0;
        this.productCache[pid] = p;
        const disp = Number(p.stock_disponible || 0);
        const hasCaja = p.precio_caja && Number(p.precio_caja) > 0 && Number(p.cantidad_por_empaque || 0) > 1;
        const parts = this.formatPriceParts(p.precio_detalle);
        const safeName = this.escapeHtml(p.nombre);
        const safeBrand = this.escapeHtml(p.marca_nombre || "Genérica");
        const safeSku = this.escapeHtml(p.sku_interno);
        const safeUnitName = this.escapeHtml(p.unidad_base_nombre || "Unidad");
        const safeUnitAbrev = this.escapeHtml(p.unidad_base_abrev || "UND");
        const imgUrl = this.safeUrl(p.imagen_principal_url);
        const imgHtml = imgUrl
            ? `<img src="${this.escapeHtml(imgUrl)}" alt="${safeName}" loading="lazy" />`
            : `<i class="bi bi-box-seam text-secondary opacity-50" style="font-size:48px;"></i>`;

        return `
        <div class="${this.escapeHtml(wrapperClass)}">
            <article class="flc-prod-card" data-prod-card="${pid}" data-pres="Detalle">
                <a class="flc-prod-imgbox" href="producto.html?slug=${encodeURIComponent(p.slug || "")}">
                    ${imgHtml}
                    ${p.es_destacado ? `<span class="badge bg-danger position-absolute top-0 start-0 m-2" style="font-size:10px;">DESTACADO</span>` : ""}
                    ${hasCaja ? `<span class="badge bg-warning text-dark position-absolute top-0 end-0 m-2" style="font-size:10px;">CAJA DISP.</span>` : ""}
                </a>

                <a class="flc-prod-title" href="producto.html?slug=${encodeURIComponent(p.slug || "")}">${safeName}</a>

                <div class="flc-prod-meta">
                    <span class="text-uppercase fw-semibold">${safeBrand}</span>
                    &nbsp;·&nbsp;
                    <span class="mono">SKU ${safeSku}</span>
                </div>

                <div class="mt-auto">
                    <div class="d-flex align-items-baseline flex-wrap">
                        <span class="flc-price-main price-num" data-price-el="${pid}">$${parts.ent}<sup>${parts.dec}</sup></span>
                        <span class="flc-price-unit" data-unit-el="${pid}">${safeUnitAbrev}</span>
                    </div>

                    ${hasCaja ? `
                    <div class="flc-pres-switch">
                        <button type="button" class="active" onclick="FerreteriaUI.setCardPres(${pid}, 'Detalle', this)">
                            ${safeUnitName}
                        </button>
                        <button type="button" onclick="FerreteriaUI.setCardPres(${pid}, 'Caja', this)">
                            Caja x ${Number(p.cantidad_por_empaque)} ($${Number(p.precio_caja).toFixed(2)})
                        </button>
                    </div>` : `<div style="height:6px;"></div>`}

                    ${disp > 0 ? `
                    <div class="flc-qty-add-row">
                        <div class="flc-qty-stepper">
                            <button type="button" onclick="FerreteriaUI.stepQty(${pid}, -1)">-</button>
                            <input id="qty-${pid}" type="number" min="${p.es_granel ? '0.5' : '1'}" step="${p.es_granel ? '0.5' : '1'}" value="1" />
                            <button type="button" onclick="FerreteriaUI.stepQty(${pid}, 1)">+</button>
                        </div>
                        <button type="button" class="flc-btn-add" onclick="FerreteriaUI.addFromCard(${pid})">
                            <i class="bi bi-cart-plus-fill"></i> Agregar
                        </button>
                    </div>` : `
                    <div class="alert alert-danger py-1 px-2 small mb-0 mt-2 fw-semibold text-center">
                        <i class="bi bi-exclamation-circle me-1"></i> Agotado temporalmente
                    </div>`}

                    <div class="flc-fulfill-list">
                        <div class="flc-fulfill-row">
                            <i class="bi bi-shop ${disp > 0 ? 'text-success' : 'text-danger'}"></i>
                            <span>Retiro en tienda: <strong class="${disp > 0 ? 'text-success' : 'text-danger'}">${disp > 0 ? `Disponible (${disp} ${safeUnitAbrev})` : 'No disponible'}</strong></span>
                        </div>
                        <div class="flc-fulfill-row">
                            <i class="bi bi-truck text-primary"></i>
                            <span>Envío a domicilio: <strong>Disponible</strong></span>
                        </div>
                    </div>
                </div>
            </article>
        </div>`;
    },

    setCardPres(pid, pres, btn) {
        const p = this.productCache[pid];
        if (!p) return;
        const card = document.querySelector(`[data-prod-card="${pid}"]`);
        if (!card) return;
        card.dataset.pres = pres;

        card.querySelectorAll(".flc-pres-switch button").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");

        const price = pres === "Caja" ? Number(p.precio_caja) : Number(p.precio_detalle);
        const parts = this.formatPriceParts(price);
        const priceEl = card.querySelector(`[data-price-el="${pid}"]`);
        const unitEl = card.querySelector(`[data-unit-el="${pid}"]`);
        if (priceEl) priceEl.innerHTML = `$${parts.ent}<sup>${parts.dec}</sup>`;
        if (unitEl) unitEl.textContent = pres === "Caja" ? "CAJA" : (p.unidad_base_abrev || "UND");
    },

    stepQty(pid, delta) {
        const p = this.productCache[pid];
        const inp = document.getElementById(`qty-${pid}`);
        if (!inp) return;
        const step = p && p.es_granel ? 0.5 : 1;
        const next = Math.max(step, Number(inp.value || 1) + (delta * step));
        inp.value = Number.isInteger(next) ? next : next.toFixed(1);
    },

    addFromCard(pid) {
        const p = this.productCache[pid];
        const card = document.querySelector(`[data-prod-card="${pid}"]`);
        const inp = document.getElementById(`qty-${pid}`);
        if (!p || !card) return;
        const pres = card.dataset.pres || "Detalle";
        const qty = Math.max(0.1, Number(inp ? inp.value : 1));
        FerreteriaCart.add(p, pres, qty);
        this.showToast(`Agregado: ${qty} × ${p.nombre} (${pres})`);
    },

    scrollTrack(trackId, dir) {
        const el = document.getElementById(trackId);
        if (el) el.scrollBy({ left: dir * 320, behavior: "smooth" });
    },

    showToast(msg) {
        let box = document.getElementById("flc-toast-box");
        if (!box) {
            box = document.createElement("div");
            box.id = "flc-toast-box";
            box.style.cssText = "position:fixed;bottom:24px;left:50%;transform:translateX(-50%);z-index:2000;";
            document.body.appendChild(box);
        }
        const el = document.createElement("div");
        el.className = "bg-dark text-white px-4 py-2 rounded-pill shadow-lg small fw-semibold mb-2";
        const icon = document.createElement("i");
        icon.className = "bi bi-check-circle-fill text-warning me-2";
        el.appendChild(icon);
        el.appendChild(document.createTextNode(String(msg ?? "")));
        box.appendChild(el);
        setTimeout(() => el.remove(), 2600);
    }
};
