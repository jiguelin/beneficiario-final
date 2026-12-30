# Beneficiario final (FV 3800)

App de Contadeus para preparar la declaración de beneficiario final de SUNAT. Lee los documentos de la empresa, dice qué periodo le toca y por qué, y entrega lo que corresponda: los datos para copiar en el formulario simplificado o el Excel oficial lleno, además de los formatos para firmar y la hoja de sustento. También arma el mensaje para pedirle al cliente lo que falta.

No pide ni guarda la Clave SOL. La subida a SUNAT la hace una persona.

## Publicarla en Streamlit

1. Sube esta carpeta a un repositorio de GitHub.
2. En [share.streamlit.io](https://share.streamlit.io) elige **Create app**, el repositorio, la rama `main` y el archivo `app.py`.
3. En **Advanced settings** deja Python 3.12 y pega en **Secrets** las líneas de `.streamlit/secrets.toml.example` con sus valores.
4. Guarda y publica con **Deploy**.

| Secret | Para qué | Si falta |
|---|---|---|
| `APP_PASSWORD` | Clave del equipo para entrar | La app no abre |
| `DATABASE_URL` | Guardar las empresas en Neon | Se pierde todo al cerrar la pestaña; queda el respaldo en archivo |
| `ANTHROPIC_API_KEY` | Leer DNI, copias literales y otros escaneos con Claude | Esos datos se escriben a mano |

Las tablas de la base se crean solas la primera vez. Si cambias `requirements.txt` o los Secrets, usa **Reboot app**.

## Qué hace cada carpeta

| Carpeta o archivo | Contenido |
|---|---|
| `app.py` | Entrada, clave del equipo y navegación |
| `bf/pantallas/` | Las pantallas: empresas, documentos, qué me toca, revisión y archivos |
| `bf/reglas.py` | Periodo, vencimiento, plazos, multa y porcentajes. Sin IA |
| `bf/lectores.py` | Lectura de los PDF de SUNAT y del Excel FV 3800. Sin IA |
| `bf/ia.py` | Lectura de escaneos y fotos con Claude |
| `bf/validaciones.py` | Lo que falta, las alertas y las notas |
| `bf/solicitud.py` | Mensaje para pedir datos al cliente, por WhatsApp o correo |
| `bf/excel_sunat.py` | Llena el Excel oficial sin tocar sus macros |
| `bf/impresos.py`, `bf/paquete.py` | PDF para firmar, hoja de sustento y ZIP final |
| `bf/almacen.py` | Neon, memoria de la sesión y respaldo |
| `datos/parametros.json` | UIT, feriados, cronogramas y tramos |
| `datos/catalogos.json` | Códigos de la hoja PARÁMETROS del Excel oficial |
| `plantilla/` | Utilitario oficial de SUNAT, sin cambios |

## Qué hay que actualizar

Todo está en `datos/parametros.json`:

- **Cada enero:** la UIT del año en `uit`. Mientras no esté, la app muestra la multa en UIT y no en soles.
- **Cuando SUNAT publique el cronograma:** las siete fechas de cada periodo en `vencimientos_oficiales`. Sin ellas la app usa la regla de los días hábiles 11 a 17.
- **Feriados nuevos:** en `feriados_fijos` o, si son de un solo año, en `feriados_extra`.
- **Si SUNAT cambia el utilitario:** guarda el ZIP nuevo en `plantilla/` y agrega su versión y sus huellas al final de `utilitarios`. Corre las pruebas antes de publicarlo.

## Alcance

Cubre personas jurídicas cuyos socios son personas naturales: primera declaración, actualización, sustitutoria y rectificatoria, con propiedad directa e indirecta por parentesco.

No arma todavía el Excel cuando un socio con 10% o más es una empresa (cadena de titularidad); sí el mensaje para pedir los datos de quienes están detrás. Tampoco cubre a beneficiarios por control o por puesto administrativo superior, ni entes jurídicos. En esos casos la app avisa y no genera el Excel.

SUNAT cifra los archivos CT y GE con su propio programa. La app no lo imita: esos archivos los genera el botón del Excel oficial, en una PC con Windows.

## Datos personales

- El repositorio no lleva datos de clientes. Las pruebas usan personas y empresas inventadas.
- Los documentos se leen y no se guardan. Quedan los datos, el nombre del archivo y quién hizo cada cambio.
- Los escaneos se envían a la API de Claude para leerlos.

## Probar en tu computadora

```bash
pip install -r requirements-dev.txt
BF_SIN_CLAVE=1 streamlit run app.py
pytest
```

`BF_SIN_CLAVE=1` abre la app sin clave del equipo. Úsalo solo en tu computadora.
