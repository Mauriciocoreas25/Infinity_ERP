// Puente Keyboard-First dedicado para el Punto de Venta (F1-F12, Espacio, Ctrl+Tecla, Escape)
window.posShortcuts = {
    register: function (dotNetRef) {
        this.unregister();
        window._posKeyHandler = function (e) {
            const active = document.activeElement;
            const activeId = active ? active.id : '';
            const isEditable = active && (
                active.tagName === 'INPUT' ||
                active.tagName === 'TEXTAREA' ||
                active.tagName === 'SELECT'
            );

            // F1 a F12 siempre capturados en el POS
            if (/^F([1-9]|1[0-2])$/.test(e.key)) {
                e.preventDefault();
                dotNetRef.invokeMethodAsync('OnShortcutKey', e.key);
                return;
            }

            // Escape siempre cierra modales o devuelve foco al UPC
            if (e.key === 'Escape') {
                e.preventDefault();
                dotNetRef.invokeMethodAsync('OnShortcutKey', 'Escape');
                return;
            }

            // Combinaciones Ctrl+R, D, P, G, M, Q para menú lateral derecho
            if (e.ctrlKey && !e.altKey) {
                const k = e.key.toLowerCase();
                if (['r', 'd', 'p', 'g', 'm', 'q'].includes(k)) {
                    e.preventDefault();
                    dotNetRef.invokeMethodAsync('OnShortcutKey', 'Ctrl+' + k.toUpperCase());
                    return;
                }
            }

            // Barra Espaciadora: abre el modal buscador si el campo UPC está vacío o si no estamos escribiendo texto
            if (e.key === ' ' || e.code === 'Space') {
                const isUpcEmpty = activeId === 'pos-upc-input' && (!active.value || active.value.trim() === '');
                if (isUpcEmpty || !isEditable) {
                    e.preventDefault();
                    dotNetRef.invokeMethodAsync('OnShortcutKey', 'Space');
                    return;
                }
            }
        };
        window.addEventListener('keydown', window._posKeyHandler);
    },
    unregister: function () {
        if (window._posKeyHandler) {
            window.removeEventListener('keydown', window._posKeyHandler);
            window._posKeyHandler = null;
        }
    },
    focusById: function (id) {
        setTimeout(() => {
            const el = document.getElementById(id);
            if (el) {
                el.focus();
                if (el.select) el.select();
            }
        }, 30);
    }
};
