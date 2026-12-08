# Radar · Noticias

App personal para iPhone (PWA) con noticias de **Ciberseguridad, IA, Telecomunicaciones y Economía**.

## Cómo funciona
- `.github/workflows/update.yml` se ejecuta cada 30 min en GitHub Actions.
- `scripts/fetch_news.py` descarga las fuentes de `feeds.json` y genera `news.json`.
- La web (`index.html`, `app.js`, `style.css`) se publica en GitHub Pages y lee `news.json`.
- En el iPhone: Safari → Compartir → **Añadir a pantalla de inicio**.

## Personalizar fuentes
Edita `feeds.json` (nombre, url, category: `ciber|ia|telecom|economia`, lang: `es|en`) y haz commit.
En la app, ⚙️ → *Estado de las fuentes* muestra cuáles fallan.

## Funciones
Pestañas por tema con contador de no leídas · búsqueda · guardar para luego · marcar leídas ·
filtro de idioma · modo claro/oscuro automático · funciona sin conexión con la última copia ·
deslizar hacia abajo para recargar.

## Probar en local
```
pip install feedparser requests python-dateutil
python scripts/fetch_news.py feeds.json news.json
python -m http.server 8000   # abre http://localhost:8000
```
