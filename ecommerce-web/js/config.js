// Auto-detecta desarrollo local vs despliegue en Vercel.
// Al desplegar backend-api en Vercel, reemplaza PROD_API_URL por tu dominio real.
const isLocal = ["localhost", "127.0.0.1", ""].includes(window.location.hostname);
const PROD_API_URL = "https://ferreteria-la-carmenza-api.vercel.app/api/v1";

window.LA_CARMENZA_CONFIG = {
    API_BASE_URL: isLocal ? "http://127.0.0.1:8000/api/v1" : PROD_API_URL
};
