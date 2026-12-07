import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime, date
from PIL import Image
import io
import json
import pandas as pd
import pytz
from github import Github, GithubException

# Librerías para Google Drive
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

# ==========================================
# CONFIGURACIÓN GENERAL
# ==========================================
# Si dejas esto vacío (""), el robot creará y compartirá la carpeta automáticamente.
# Si prefieres usar tu carpeta, pon el ID aquí. (Asegúrate de que el robot sea Editor).
CARPETA_RAIZ_DRIVE = "" 

# ⚠️ PON AQUÍ TU CORREO DE GOOGLE (para que el robot te comparta la carpeta si la crea él)
TU_CORREO_GOOGLE = "controldocumentalvigia@gmail.com" 

ZONA_HORARIA = pytz.timezone('America/Bogota')

def obtener_hora_colombia():
    return datetime.now(ZONA_HORARIA)

# --- CONEXIÓN A GITHUB (Para las listas) ---
def _repo():
    g = Github(st.secrets["GITHUB_TOKEN"])
    return g.get_repo(st.secrets["GITHUB_REPO"])

@st.cache_data(ttl=10)
def obtener_lista_config(ruta_archivo):
    try:
        repo = _repo()
        file = repo.get_contents(ruta_archivo)
        return json.loads(file.decoded_content.decode("utf-8"))
    except Exception:
        return []

def guardar_config(ruta_archivo, datos):
    repo = _repo()
    try:
        file = repo.get_contents(ruta_archivo)
        sha = file.sha
        repo.update_file(path=ruta_archivo, message="Actualizar", content=json.dumps(datos, ensure_ascii=False, indent=2), sha=sha, branch="main")
    except Exception:
        repo.create_file(path=ruta_archivo, message="Crear", content=json.dumps(datos, ensure_ascii=False, indent=2), branch="main")
    st.cache_data.clear()

# --- CONEXIÓN A DRIVE (Para los archivos) ---
def get_drive_service():
    creds_info = dict(st.secrets["gcp_service_account"])
    if "private_key" in creds_info:
        creds_info["private_key"] = creds_info["private_key"].replace("\\n", "\n")
    creds = service_account.Credentials.from_service_account_info(
        creds_info, scopes=['https://www.googleapis.com/auth/drive']
    )
    return build('drive', 'v3', credentials=creds)

def obtener_o_crear_carpeta(service, nombre, parent_id):
    if parent_id == "":
        # Si no hay padre, busca en la raíz del robot
        query = f"name = '{nombre}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    else:
        query = f"'{parent_id}' in parents and name = '{nombre}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        
    try:
        results = service.files().list(
            q=query, spaces='drive', corpora='allDrives', 
            includeItemsFromAllDrives=True, supportsAllDrives=True, 
            fields='files(id, name, webViewLink)'
        ).execute()
        items = results.get('files', [])
        if items:
            return items[0]['id'], items[0].get('webViewLink')
    except Exception:
        pass

    # Crear si no existe
    file_metadata = {'name': nombre, 'mimeType': 'application/vnd.google-apps.folder'}
    if parent_id != "":
        file_metadata['parents'] = [parent_id]
        
    folder = service.files().create(body=file_metadata, fields='id, webViewLink', supportsAllDrives=True).execute()
    
    # Si es la carpeta raíz (sin padre), la compartimos con tu correo personal
    if parent_id == "":
        try:
            permiso = {'type': 'user', 'role': 'writer', 'emailAddress': TU_CORREO_GOOGLE}
            service.permissions().create(fileId=folder.get('id'), body=permiso, sendNotificationEmail=False).execute()
        except Exception:
            pass
            
    return folder.get('id'), folder.get('webViewLink')

def subir_a_drive(service, file_info, parent_folder_id):
    file_metadata = {'name': file_info["name"], 'parents': [parent_folder_id]}
    media = MediaIoBaseUpload(io.BytesIO(file_info["data"]), mimetype='application/octet-stream', resumable=True)
    file = service.files().create(body=file_metadata, media_body=media, fields='id', supportsAllDrives=True).execute()
    return file.get('id')

def guardar_envio_drive(tipo_servicio, datos, archivos, subcarpeta):
    service = get_drive_service()
    
    # 1. Carpeta Raíz
    if CARPETA_RAIZ_DRIVE == "":
        folder_raiz_id, _ = obtener_o_crear_carpeta(service, "Bitacora_Flota", "")
    else:
        folder_raiz_id = CARPETA_RAIZ_DRIVE

    # 2. Carpetas Hijas (RCN o MULTICLIENTE)
    folder_principal_id, _ = obtener_o_crear_carpeta(service, tipo_servicio, folder_raiz_id)
    # 3. Subcarpeta (REMESA o SERVICIO)
    folder_remesa_id, _ = obtener_o_crear_carpeta(service, subcarpeta, folder_principal_id)
    
    # 4. Subir archivos
    for file_info in archivos:
        if not file_info: continue
        subir_a_drive(service, file_info, folder_remesa_id)
    
    # 5. JSON de respaldo
    datos_txt = json.dumps(datos, ensure_ascii=False, indent=2)
    subir_a_drive(service, {"name": f"datos_{datetime.now(ZONA_HORARIA).strftime('%H%M%S')}.json", "data": datos_txt.encode('utf-8')}, folder_remesa_id)

# ==========================================
# COMPONENTES EN TIEMPO REAL (GPS y RELOJ)
# ==========================================
def obtener_datos_tiempo_real():
    components.html("""
        <script>
        function actualizarReloj() {
            const opciones = { timeZone: 'America/Bogota', hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' };
            document.getElementById('reloj-militar').innerText = "Hora actual (Colombia): " + new Date().toLocaleTimeString('en-GB', opciones);
        }
        setInterval(actualizarReloj, 1000);
        actualizarReloj();
        if (navigator.geolocation) {
            navigator.geolocation.getCurrentPosition(
                (position) => {
                    const coords = position.coords.latitude + "," + position.coords.longitude;
                    window.parent.location.href = window.parent.location.href.split('?')[0] + "?gps=" + coords;
                }
            );
        }
        </script>
        <div id="reloj-militar" style="font-family: monospace; font-size: 18px; color: #1976D2; font-weight: bold;">Cargando reloj...</div>
    """, height=50, width=0)
    query_params = st.query_params
    return query_params.get("gps", "No capturado")

# ==========================================
# PERSISTENCIA DE SESIÓN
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
# INTERFAZ PRINCIPAL
# ==========================================
st.set_page_config(page_title="Bitácora Conductor", page_icon="🚗", layout="wide")
st.markdown("<style>.stButton button { width: 100%; font-size: 16px; padding: 10px; background-color: #1976D2; color: white; }</style>", unsafe_allow_html=True)

# Cargar listas desde GitHub
lista_conductores = obtener_lista_config("config/conductores.json")
lista_clientes = obtener_lista_config("config/clientes.json") or ["VIGIA", "RCN"]
lista_placas = obtener_lista_config("config/placas.json") or ["ABC123"]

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
# VISTA ADMINISTRADOR (DRIVE + FATIGA + LISTAS)
# ==========================================
if es_admin:
    st.title("📊 Panel de Control y Soportes")
    tab_drive, tab_analisis, tab_listas = st.tabs(["📂 Carpetas en Drive", "📈 Análisis y Fatiga", "⚙️ Administrar Listas"])
    
    with tab_drive:
        st.info("Descarga las carpetas y bórralas de Drive para liberar espacio.")
        if st.button("🔄 Actualizar Lista"):
            st.rerun()
        try:
            service = get_drive_service()
            # Validar conexión creando/leyendo la raíz
            if CARPETA_RAIZ_DRIVE == "":
                folder_raiz_id, link_raiz = obtener_o_crear_carpeta(service, "Bitacora_Flota", "")
                st.success("Carpeta raíz creada y compartida con tu correo.")
                if link_raiz: st.markdown(f"[Abrir carpeta en Drive]({link_raiz})")
            else:
                folder_raiz_id = CARPETA_RAIZ_DRIVE

            query = f"'{folder_raiz_id}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
            resultados = service.files().list(q=query, spaces='drive', corpora='allDrives', includeItemsFromAllDrives=True, supportsAllDrives=True, fields="files(id, name, webViewLink)").execute()
            carpetas = resultados.get('files', [])
            
            if not carpetas:
                st.warning("No hay carpetas creadas aún.")
            else:
                for carpeta in carpetas:
                    st.subheader(f"📁 {carpeta['name']}")
                    st.markdown(f"[Abrir carpeta en Drive]({carpeta['webViewLink']})")
                    q_sub = f"'{carpeta['id']}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
                    sub_res = service.files().list(q=q_sub, spaces='drive', corpora='allDrives', includeItemsFromAllDrives=True, supportsAllDrives=True, fields="files(id, name, webViewLink)").execute()
                    if sub_res.get('files'):
                        st.dataframe(pd.DataFrame(sub_res['files']), column_config={"webViewLink": st.column_config.LinkColumn("Link")})
                    st.markdown("---")
        except Exception as e:
            st.error(f"Error Drive: {e}")

    with tab_analisis:
        st.info("Métricas de ejemplo (Conecta los datos reales si es necesario).")
        df_demo = pd.DataFrame({
            "Conductor": ["JORGE CORTES", "BRAYAN ROMERO"],
            "KM_Totales": [150.0, 200.5],
            "Horas_Jornada": [10.5, 13.0],
            "Alerta_Fatiga": ["OK", "⚠️ EXCEDE 12 HORAS"]
        })
        def resaltar_fatiga(val):
            return 'background-color: #ffcccc; color: #cc0000; font-weight: bold;' if val == "⚠️ EXCEDE 12 HORAS" else ''
        st.dataframe(df_demo.style.map(resaltar_fatiga, subset=['Alerta_Fatiga']), use_container_width=True)

    with tab_listas:
        st.subheader("Agregar Nuevos Registros")
        t1, t2, t3 = st.tabs(["Conductores", "Placas", "Clientes"])
        with t1:
            with st.form("f_c"):
                n = st.text_input("Nombre").upper(); d = st.text_input("Documento")
                if st.form_submit_button("Guardar"):
                    lista_conductores.append({"nombre": n, "documento": d}); guardar_config("config/conductores.json", lista_conductores); st.success("Guardado")
            st.dataframe(pd.DataFrame(lista_conductores))
        with t2:
            with st.form("f_p"):
                p = st.text_input("Placa").upper()
                if st.form_submit_button("Guardar"):
                    lista_placas.append(p); guardar_config("config/placas.json", lista_placas); st.success("Guardado")
            st.dataframe(pd.DataFrame(lista_placas, columns=["Placa"]))
        with t3:
            with st.form("f_cli"):
                c = st.text_input("Cliente").upper()
                if st.form_submit_button("Guardar"):
                    lista_clientes.append(c); guardar_config("config/clientes.json", lista_clientes); st.success("Guardado")
            st.dataframe(pd.DataFrame(lista_clientes, columns=["Cliente"]))

# ==========================================
# VISTA CONDUCTOR
# ==========================================
else:
    if not (st.session_state.get("doc_actual") and st.session_state.get("rol")):
        st.title("🚗 Bitácora de Servicio")
        st.info("👈 Seleccione coordinador e ingrese su cédula.")
        
        if st.session_state.get("rol"):
            doc_input = st.text_input("Ingrese su Cédula *")
            if st.button("Ingresar"):
                if doc_input:
                    c_name = next((c["nombre"] for c in lista_conductores if c["documento"] == doc_input.strip()), None)
                    if c_name:
                        guardar_sesion(doc_input)
                        st.rerun()
                    else:
                        st.error("❌ Cédula no encontrada en la base de datos.")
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
                return {"name": f"foto_{datetime.now().strftime('%H%M%S')}.jpg", "data": buffer.getvalue()}
            return {"name": archivo_subido.name, "data": archivo_subido.getvalue()}

        def procesar_envio(tipo_servicio, datos, archivos, subcarpeta):
            try:
                datos["gps"] = coords_gps
                datos["hora_envio"] = obtener_hora_colombia().strftime("%H:%M:%S")
                datos["fecha_envio"] = obtener_hora_colombia().strftime("%Y-%m-%d")
                with st.spinner("Subiendo a Drive..."):
                    guardar_envio_drive(tipo_servicio, datos, archivos, subcarpeta)
                st.success(f"✅ Guardado en Drive. Hora: {datos['hora_envio']}")
            except Exception as e:
                st.error(f"❌ Error Drive: {e}")

        # FORMULARIO RCN
        if st.session_state.rol == "rcn":
            st.title("🚗 Bitácora RCN")
            st.success(f"Conductor: {conductor}")
            tabs_rcn = st.tabs(["1. Inicio RCN", "2. Fin RCN"])
            
            with tabs_rcn[0]:
                num_servicio = st.text_input("N° de Servicio *")
                placa = st.selectbox("Placa *", lista_placas)
                km_inicio = st.number_input("Kilometraje Inicial *", min_value=0.0)
                foto = st.camera_input("Fotografía Planilla *")
                if st.button("Enviar Inicio"):
                    if not foto: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "num_servicio": num_servicio, "kilometraje": km_inicio}
                        procesar_envio("RCN", datos, [preparar_archivo(foto)], f"SERVICIO_{num_servicio}")
                        
            with tabs_rcn[1]:
                km_fin = st.number_input("Kilometraje Final *", min_value=0.0)
                foto_fin = st.camera_input("Fotografía Odómetro Final *")
                if st.button("Cerrar Jornada"):
                    if not foto_fin: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "kilometraje": km_fin}
                        procesar_envio("RCN", datos, [preparar_archivo(foto_fin)], f"SERVICIO_{num_servicio}")

        # FORMULARIO MULTI-CLIENTE
        elif st.session_state.rol == "multi":
            st.title("🚗 Bitácora Multi-Cliente")
            st.success(f"Conductor: {conductor}")
            tabs = st.tabs(["1. Datos", "2. Inicio Operativo", "3. Inicio Servicio", "4. Fin Servicio", "5. Cierre"])
            
            if "remesa_actual" not in st.session_state: st.session_state.remesa_actual = ""

            with tabs[0]:
                remesa = st.text_input("N° Remesa *", key="m1_remesa")
                placa = st.selectbox("Placa *", lista_placas)
                cliente = st.selectbox("Cliente *", lista_clientes)
                if st.button("Guardar Datos"):
                    st.session_state.remesa_actual = remesa
                    st.success("Guardado.")
            
            with tabs[1]:
                km = st.number_input("Kilometraje Salida *", min_value=0.0)
                foto = st.camera_input("Foto Odómetro *")
                if st.button("Registrar Salida"):
                    if not foto: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "n_remesa": st.session_state.remesa_actual, "kilometraje": km, "cliente": cliente}
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto)], f"REMESA_{st.session_state.remesa_actual}")

            with tabs[2]:
                km3 = st.number_input("Kilometraje Servicio *", min_value=0.0)
                foto3 = st.camera_input("Foto Odómetro *")
                if st.button("Iniciar Servicio"):
                    if not foto3: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "n_remesa": st.session_state.remesa_actual, "kilometraje": km3, "cliente": cliente}
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto3)], f"REMESA_{st.session_state.remesa_actual}")

            with tabs[3]:
                km4 = st.number_input("Kilometraje Fin *", min_value=0.0)
                foto_odo = st.camera_input("Foto Odómetro *")
                pdf = st.file_uploader("Planilla PDF *", type=["pdf"])
                if st.button("Finalizar Servicio"):
                    if not foto_odo or not pdf: st.error("Faltan archivos.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "n_remesa": st.session_state.remesa_actual, "kilometraje": km4, "cliente": cliente}
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto_odo), preparar_archivo(pdf)], f"REMESA_{st.session_state.remesa_actual}")

            with tabs[4]:
                km5 = st.number_input("Kilometraje Cierre *", min_value=0.0)
                foto5 = st.camera_input("Foto Odómetro *")
                if st.button("Cerrar Jornada"):
                    if not foto5: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "n_remesa": st.session_state.remesa_actual, "kilometraje": km5, "cliente": cliente}
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto5)], f"REMESA_{st.session_state.remesa_actual}")
