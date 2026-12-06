import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime, date
from PIL import Image
import io
import json
import pandas as pd
import pytz

# Librerías para Google Drive
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

# ==========================================
# CONFIGURACIÓN DE GOOGLE DRIVE Y ZONA HORARIA
# ==========================================
CARPETA_RAIZ_DRIVE = "PEGA_AQUI_EL_ID_DE_LA_CARPETA" # ⚠️ PON TU ID AQUÍ
ZONA_HORARIA = pytz.timezone('America/Bogota')

def obtener_hora_colombia():
    return datetime.now(ZONA_HORARIA)

def get_drive_service():
    # Leemos los Secrets
    json_parts = st.secrets["GOOGLE_SERVICE_ACCOUNT_JSON"]
    
    # Si es una lista (como la que acabamos de crear), la unimos
    if isinstance(json_parts, list):
        json_str = "".join(json_parts)
    else:
        json_str = json_parts
        
    # Convertimos a diccionario
    creds_info = json.loads(json_str)
    
    # Limpieza de la llave privada por si acaso
    if "private_key" in creds_info:
        creds_info["private_key"] = creds_info["private_key"].replace("\\n", "\n")
        
    creds = service_account.Credentials.from_service_account_info(
        creds_info,
        scopes=['https://www.googleapis.com/auth/drive']
    )
    return build('drive', 'v3', credentials=creds)

def obtener_o_crear_carpeta(service, nombre, parent_id):
    query = f"name='{nombre}' and mimeType='application/vnd.google-apps.folder' and '{parent_id}' in parents and trashed=false"
    results = service.files().list(q=query, spaces='drive', fields='files(id, name)').execute()
    items = results.get('files', [])
    if items:
        return items[0]['id']
    
    file_metadata = {'name': nombre, 'mimeType': 'application/vnd.google-apps.folder', 'parents': [parent_id]}
    folder = service.files().create(body=file_metadata, fields='id').execute()
    return folder.get('id')

def subir_a_drive(service, file_info, parent_folder_id):
    file_metadata = {'name': file_info["name"], 'parents': [parent_folder_id]}
    media = MediaIoBaseUpload(io.BytesIO(file_info["data"]), mimetype='application/octet-stream', resumable=True)
    file = service.files().create(body=file_metadata, media_body=media, fields='id, webViewLink').execute()
    return file.get('webViewLink')

def guardar_envio_drive(tipo_servicio: str, datos: dict, archivos: list, subcarpeta: str):
    service = get_drive_service()
    folder_principal_id = obtener_o_crear_carpeta(service, tipo_servicio, CARPETA_RAIZ_DRIVE)
    folder_remesa_id = obtener_o_crear_carpeta(service, subcarpeta, folder_principal_id)
    
    for file_info in archivos:
        if not file_info: continue
        subir_a_drive(service, file_info, folder_remesa_id)
    
    # Guardamos un archivo JSON de respaldo con los datos del formulario
    datos_txt = json.dumps(datos, ensure_ascii=False, indent=2)
    subir_a_drive(service, {"name": f"datos_{datetime.now(ZONA_HORARIA).strftime('%H%M%S')}.json", "data": datos_txt.encode('utf-8')}, folder_remesa_id)
    
    return folder_remesa_id

# ==========================================
# COMPONENTES EN TIEMPO REAL (GPS y RELOJ)
# ==========================================
def obtener_datos_tiempo_real():
    components.html(
        """
        <script>
        function actualizarReloj() {
            const opciones = { timeZone: 'America/Bogota', hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' };
            const ahora = new Date().toLocaleTimeString('en-GB', opciones);
            document.getElementById('reloj-militar').innerText = "Hora actual (Colombia): " + ahora;
        }
        setInterval(actualizarReloj, 1000);
        actualizarReloj();

        if (navigator.geolocation) {
            navigator.geolocation.getCurrentPosition(
                (position) => {
                    const coords = position.coords.latitude + "," + position.coords.longitude;
                    window.parent.location.href = window.parent.location.href.split('?')[0] + "?gps=" + coords;
                },
                (error) => { console.error("Error GPS: " + error.message); }
            );
        }
        </script>
        <div id="reloj-militar" style="font-family: monospace; font-size: 18px; color: #1976D2; font-weight: bold; padding: 10px 0;">Cargando reloj...</div>
        """, height=50, width=0
    )
    query_params = st.query_params
    if "gps" in query_params:
        return query_params["gps"]
    return "No capturado"

# ==========================================
# SISTEMA DE PERSISTENCIA POR URL
# ==========================================
query_params = st.query_params
if "doc" in query_params:
    st.session_state.doc_actual = query_params["doc"]

def guardar_sesion(doc):
    st.query_params["doc"] = doc
    st.session_state.doc_actual = doc

def cerrar_sesion():
    st.query_params.clear()
    st.session_state.clear()
    st.rerun()

# ==========================================
# CONFIGURACIÓN DE LA PÁGINA Y LISTAS
# ==========================================
st.set_page_config(page_title="Bitácora Conductor", page_icon="🚗", layout="wide")
st.markdown("<style>.stButton button { width: 100%; font-size: 16px; padding: 10px; background-color: #1976D2; color: white; }</style>", unsafe_allow_html=True)

lista_conductores = [
  {"nombre": "CORTES RODRIGUEZ JORGE EDUARDO", "documento": "86086186"},
  {"nombre": "ROMERO HERNANDEZ BRAYAN ALEXANDER", "documento": "1121943342"},
  {"nombre": "GARCIA APOLINAR ALEJANDRO", "documento": "86060877"},
  {"nombre": "NIÑO GOMEZ CAROLINA", "documento": "52357788"},
  {"nombre": "HERRERA RIASCOS YESSICA LORENA", "documento": "1006866550"},
  {"nombre": "DURAN SALDAÑA MARIANO ANTONIO", "documento": "1116873977"},
  {"nombre": "NIÑO ANGEL CESAR OSVALDO", "documento": "1116663421"},
  {"nombre": "CAMELON JIMENEZ FABIAN ANDRES", "documento": "74348234"},
  {"nombre": "DIAZ GAMBOA VLADIMIR", "documento": "93437328"}
]
lista_clientes = ["VIGIA SERVICIO ESPECIAL", "RCN", "CEMEX COLOMBIA S.A."]
lista_placas = ["ABC123", "XYZ789", "JKL456"]

with st.sidebar:
    st.header("⚙️ Menú")
    password = st.text_input("Contraseña de Administrador", type="password")
    es_admin = password == "admin123"
    
    if not es_admin:
        if st.session_state.get("doc_actual"):
            st.success("✅ Sesión Activa")
            st.button("Cerrar Sesión", on_click=cerrar_sesion)
        else:
            rol = st.selectbox("Seleccione su Coordinador", ["Seleccione...", "Coordinador RCN", "Coordinador Multi-Cliente"])
            if rol == "Coordinador RCN": st.session_state.rol = "rcn"
            elif rol == "Coordinador Multi-Cliente": st.session_state.rol = "multi"
            else: st.session_state.rol = None

# ==========================================
# VISTA ADMINISTRADOR (SOPORTES Y FATIGA)
# ==========================================
if es_admin:
    st.title("📊 Panel de Control y Soportes")
    tab_soportes, tab_analisis = st.tabs(["📂 Carpetas en Drive", "📈 Análisis de Fatiga"])
    
    with tab_soportes:
        st.info("Descarga las carpetas a tu PC/Escritorio y luego bórralas desde la App de Drive de tu celular para liberar espacio.")
        if st.button("🔄 Actualizar Lista"):
            st.rerun()
        try:
            service = get_drive_service()
            query = f"'{CARPETA_RAIZ_DRIVE}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
            resultados = service.files().list(q=query, fields="files(id, name, webViewLink)").execute()
            carpetas_principales = resultados.get('files', [])
            
            if not carpetas_principales:
                st.warning("No hay carpetas creadas aún.")
            else:
                for carpeta in carpetas_principales:
                    st.subheader(f"📁 {carpeta['name']}")
                    st.markdown(f"[Abrir carpeta en Drive para descargar]({carpeta['webViewLink']})")
                    
                    q_sub = f"'{carpeta['id']}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
                    sub_res = service.files().list(q=q_sub, fields="files(id, name, webViewLink)").execute()
                    subcarpetas = sub_res.get('files', [])
                    
                    if subcarpetas:
                        df_sub = pd.DataFrame(subcarpetas)
                        st.dataframe(df_sub[['name', 'webViewLink']], column_config={
                            "name": "Remesa / Servicio",
                            "webViewLink": st.column_config.LinkColumn("Link de Descarga")
                        }, use_container_width=True)
                    st.markdown("---")
        except Exception as e:
            st.error(f"Error al conectar con Drive: {e}")

    with tab_analisis:
        st.info("Métricas calculadas automáticamente al vuelo.")
        df_demo = pd.DataFrame({
            "Conductor": ["JORGE CORTES", "BRAYAN ROMERO"],
            "Horas_Servicio": [10.5, 13.0],
            "Alerta_Fatiga": ["OK", "⚠️ EXCEDE 12 HORAS"]
        })
        
        def resaltar_fatiga(val):
            color = 'background-color: #ffcccc; color: #cc0000; font-weight: bold;' if val == "⚠️ EXCEDE 12 HORAS" else ''
            return color

        st.dataframe(
            df_demo.style.map(resaltar_fatiga, subset=['Alerta_Fatiga']), 
            use_container_width=True
        )

# ==========================================
# VISTA CONDUCTOR
# ==========================================
else:
    if not (st.session_state.get("doc_actual") and st.session_state.get("rol")):
        st.title("🚗 Bitácora de Servicio")
        st.info("👈 Por favor, seleccione su coordinador en el menú de la izquierda y luego ingrese su cédula.")
        
        if st.session_state.get("rol"):
            doc_input = st.text_input("Ingrese su Cédula para iniciar *")
            if st.button("Ingresar"):
                if doc_input:
                    c_name = next((c["nombre"] for c in lista_conductores if c["documento"] == doc_input.strip()), None)
                    if c_name:
                        guardar_sesion(doc_input)
                        st.rerun()
                    else:
                        st.error("❌ Cédula no encontrada.")
    else:
        coords_gps = obtener_datos_tiempo_real()
        conductor = next((c["nombre"] for c in lista_conductores if c["documento"] == st.session_state.doc_actual.strip()), "Desconocido")
        
        def preparar_archivo(archivo_subido):
            if archivo_subido is None: return None
            if archivo_subido.type.startswith('image/'):
                img = Image.open(archivo_subido)
                if img.mode in ("RGBA", "P"): img = img.convert("RGB")
                img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                buffer = io.BytesIO()
                img.save(buffer, format="JPEG", quality=80)
                nombre_base = archivo_subido.name.rsplit('.', 1)[0]
                return {"name": f"{nombre_base}.jpg", "data": buffer.getvalue()}
            return {"name": archivo_subido.name, "data": archivo_subido.getvalue()}

        def procesar_envio(tipo_servicio, datos, archivos, subcarpeta):
            try:
                datos["gps"] = coords_gps
                datos["hora_envio"] = obtener_hora_colombia().strftime("%H:%M:%S")
                datos["fecha_envio"] = obtener_hora_colombia().strftime("%Y-%m-%d")
                with st.spinner("Subiendo a Google Drive..."):
                    guardar_envio_drive(tipo_servicio, datos, archivos, subcarpeta)
                st.success(f"✅ Guardado en Drive. Hora Militar (Colombia): {datos['hora_envio']}")
            except Exception as e:
                st.error(f"❌ Error al guardar en Drive: {e}")

        # --- FORMULARIO RCN ---
        if st.session_state.rol == "rcn":
            st.title("🚗 Bitácora RCN")
            st.success(f"Conductor: {conductor}")
            tabs_rcn = st.tabs(["1. Inicio RCN", "2. Fin RCN"])
            
            with tabs_rcn[0]:
                num_servicio = st.text_input("N° de Servicio *")
                placa = st.selectbox("Placa *", lista_placas)
                km_inicio = st.number_input("Kilometraje Inicial *", min_value=0.0, step=1.0)
                foto = st.camera_input("Fotografía de la Planilla *")
                if st.button("Enviar Registro de Inicio"):
                    if not foto: st.error("Falta la foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "num_servicio": num_servicio, "kilometraje": km_inicio}
                        procesar_envio("RCN", datos, [preparar_archivo(foto)], f"SERVICIO_{num_servicio}")
                        
            with tabs_rcn[1]:
                km_fin = st.number_input("Kilometraje Final *", min_value=0.0, step=1.0)
                foto_fin = st.camera_input("Fotografía Odómetro Final *")
                if st.button("Cerrar Jornada RCN"):
                    if not foto_fin: st.error("Falta la foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "kilometraje": km_fin}
                        procesar_envio("RCN", datos, [preparar_archivo(foto_fin)], f"SERVICIO_{num_servicio}")

        # --- FORMULARIO MULTI-CLIENTE ---
        elif st.session_state.rol == "multi":
            st.title("🚗 Bitácora Multi-Cliente")
            st.success(f"Conductor: {conductor}")
            tabs = st.tabs(["1. Datos", "2. Inicio Operativo", "3. Inicio Servicio", "4. Fin Servicio", "5. Cierre"])
            
            if "remesa_actual" not in st.session_state: st.session_state.remesa_actual = ""

            with tabs[0]:
                remesa = st.text_input("N° Remesa *", key="m1_remesa")
                placa = st.selectbox("Placa *", lista_placas)
                if st.button("Guardar Datos"):
                    st.session_state.remesa_actual = remesa
                    st.success("Guardado.")
            
            with tabs[1]:
                km = st.number_input("Kilometraje Salida *", min_value=0.0, step=1.0)
                foto = st.camera_input("Foto Odómetro *")
                if st.button("Registrar Salida"):
                    if not foto: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "n_remesa": st.session_state.remesa_actual, "kilometraje": km}
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto)], f"REMESA_{st.session_state.remesa_actual}")

            with tabs[2]:
                km3 = st.number_input("Kilometraje Servicio *", min_value=0.0, step=1.0)
                foto3 = st.camera_input("Foto Odómetro Servicio *")
                if st.button("Iniciar Servicio"):
                    if not foto3: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "n_remesa": st.session_state.remesa_actual, "kilometraje": km3}
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto3)], f"REMESA_{st.session_state.remesa_actual}")

            with tabs[3]:
                km4 = st.number_input("Kilometraje Fin *", min_value=0.0, step=1.0)
                foto_odo = st.camera_input("Foto Odómetro Fin *")
                pdf = st.file_uploader("Planilla PDF *", type=["pdf"])
                if st.button("Finalizar Servicio"):
                    if not foto_odo or not pdf: st.error("Faltan archivos.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "n_remesa": st.session_state.remesa_actual, "kilometraje": km4}
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto_odo), preparar_archivo(pdf)], f"REMESA_{st.session_state.remesa_actual}")

            with tabs[4]:
                km5 = st.number_input("Kilometraje Cierre *", min_value=0.0, step=1.0)
                foto5 = st.camera_input("Foto Odómetro Cierre *")
                if st.button("Cerrar Jornada"):
                    if not foto5: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "n_remesa": st.session_state.remesa_actual, "kilometraje": km5}
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto5)], f"REMESA_{st.session_state.remesa_actual}")
