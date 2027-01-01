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
| `bf/control.py` | Control de anteriores: constancia, periodo y plazo de lo que ya se declaró |
| `bf/solicitud.py` | Mensaje para pedir datos al cliente, por WhatsApp o correo |
| `bf/excel_sunat.py` | Llena el Excel oficial sin tocar sus macros |
| `bf/excel_cadena.py` | Llena el segundo Excel de SUNAT, el de la cadena de titularidad |
| `bf/impresos.py`, `bf/paquete.py` | PDF para firmar, hoja de sustento y ZIP final |
| `bf/almacen.py` | Neon, memoria de la sesión y respaldo |
| `bf/version.py` | Versión y fecha que salen en la barra lateral. Se cambian en cada actualización |
| `datos/parametros.json` | UIT, feriados, cronogramas y tramos |
| `datos/catalogos.json` | Códigos de la hoja PARÁMETROS del Excel oficial |
| `plantilla/` | Utilitario oficial de SUNAT, sin cambios, y su Excel de la cadena de titularidad, sin los datos de ejemplo |

## Qué hay que actualizar

Todo está en `datos/parametros.json`:

- **Cada enero:** la UIT del año en `uit`. Mientras no esté, la app muestra la multa en UIT y no en soles.
- **Cuando SUNAT publique el cronograma:** las siete fechas de cada periodo en `vencimientos_oficiales`. Sin ellas la app usa la regla de los días hábiles 11 a 17.
- **Feriados nuevos:** en `feriados_fijos` o, si son de un solo año, en `feriados_extra`.
- **Si SUNAT cambia el utilitario:** guarda el ZIP nuevo en `plantilla/` y agrega su versión y sus huellas al final de `utilitarios`. Corre las pruebas antes de publicarlo.

## Alcance

Cubre personas jurídicas: primera declaración, actualización, sustitutoria y rectificatoria, con propiedad directa, indirecta por parentesco e indirecta por cadena de titularidad.

**Cuando un socio es una empresa**, peruana o de otro país, se agregan sus dueños en su ficha, con cuantos niveles haga falta. El porcentaje se multiplica en cada nivel y se suman los caminos. Con 10% o más, la persona se declara con tipo de propiedad 03, y la app llena además el Excel «Datos de la cadena de titularidad», que se adjunta al formulario. SUNAT no explica qué poner en número de valores, valor nominal, fecha cierta y custodia en ese caso: la app usa la parte proporcional de las acciones de la empresa socia y los datos de esas acciones, y lo deja escrito en la hoja de sustento.

Si la empresa socia ya declaró, sus dueños se traen de su Excel FV 3800 o, si también es cliente, de su propio expediente en la app. Los archivos CT y GE no sirven para esto porque están cifrados. El cargo y la fecha del formato no se copian: son propios de cada empresa que declara.

No cubre a beneficiarios por control o por puesto administrativo superior, mandatarios ni entes jurídicos. En esos casos la app avisa y no genera el Excel.

**Si ya declaró,** basta con subir la constancia de SUNAT: la empresa queda como presentada, con su número de orden. Con el Excel que se envió, la app sabe además qué se declaró, y desde ahí se empieza un cambio o una corrección.

**Control de anteriores** es una vista aparte, para revisar lo que se declaró antes o fuera de la app sin mezclarlo con lo que hay que declarar. Se pega la lista de clientes, se suben las constancias y las anuales de 2021 y 2022, y cada empresa queda como correcta, fuera de plazo, con periodo que no coincide o sin constancia. SUNAT entiende como no presentada la declaración hecha en un periodo que no correspondía. Si la empresa nunca declaró, se elige «Es la primera vez que declara» y pasa a «Por declarar».

**El porcentaje sale de las acciones,** no de la Ficha RUC, que suele traerlo redondeado o sin actualizar. Las acciones se leen de la escritura, la copia literal o una hoja de cálculo del equipo (.xlsx, .ods o .csv) con una columna de socios y otra de acciones. Basta una parte del nombre si solo le corresponde a un socio, y la columna del porcentaje «según Ficha RUC» no se toma.

**Lo que el cliente responde por mensaje** se puede subir como .txt o pegar en «Documentos». La fecha de matrimonio se lee sin IA y va solo en el formato que se firma ante notario, en «Desde»; si el mensaje trae más datos, lo lee Claude. Si no queda claro de quién es un dato, la app lo pregunta.

**Las fechas van en el Excel como texto dd/mm/aaaa,** en celdas con formato de texto. Si van como fecha, la macro de SUNAT las lee con el formato corto de Windows (5/03/1990) y las rechaza, o cambia el día por el mes. Por eso conviene corregir los datos en la app y no en el Excel.

**Si un beneficiario aún no firma,** se puede declarar con la fecha en que la empresa le comunicó por escrito que debe entregar su formato (D.S. 003-2019-EF, artículo 7, párrafo 7.1, literales b y c). La app prepara esa carta con cargo de recepción y, después de presentar, recuerda qué formatos firmados faltan, sin quitarle a la empresa el estado de presentada. Al subir el escaneo legalizado, el pendiente se cierra solo si se ve la certificación y su fecha.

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
