const CART_KEY = "la_carmenza_cart_v1";

window.FerreteriaCart = {
    getItems() {
        try {
            return JSON.parse(localStorage.getItem(CART_KEY) || "[]");
        } catch {
            return [];
        }
    },
    saveItems(items) {
        localStorage.setItem(CART_KEY, JSON.stringify(items));
        this.updateBadge();
    },
    add(producto, presentacion = "Detalle", cantidad = 1) {
        const items = this.getItems();
        const precio = presentacion === "Caja" && producto.precio_caja
            ? Number(producto.precio_caja)
            : Number(producto.precio_detalle);
        const existing = items.find(i => i.id_producto === producto.id_producto && i.presentacion === presentacion);
        if (existing) {
            existing.cantidad = Number((existing.cantidad + Number(cantidad)).toFixed(3));
        } else {
            items.push({
                id_producto: producto.id_producto,
                sku: producto.sku_interno,
                nombre: producto.nombre,
                presentacion,
                unidad: presentacion === "Caja" ? (producto.unidad_empaque_nombre || "Caja") : producto.unidad_base_nombre,
                precio,
                cantidad: Number(cantidad)
            });
        }
        this.saveItems(items);
    },
    remove(index) {
        const items = this.getItems();
        items.splice(index, 1);
        this.saveItems(items);
    },
    clear() {
        localStorage.removeItem(CART_KEY);
        this.updateBadge();
    },
    getSubtotal() {
        return this.getItems().reduce((acc, i) => acc + (Number(i.precio) * Number(i.cantidad)), 0);
    },
    updateBadge() {
        const count = this.getItems().reduce((acc, i) => acc + Number(i.cantidad), 0);
        document.querySelectorAll("[data-cart-count]").forEach(el => {
            el.textContent = Number.isInteger(count) ? count : count.toFixed(1);
        });
    }
};

document.addEventListener("DOMContentLoaded", () => window.FerreteriaCart.updateBadge());
