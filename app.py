import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime, date
from PIL import Image
import io
import json
import pandas as pd
import pytz
import zipfile
from github import Github, GithubException

# ==========================================
# CONFIGURACIÓN GENERAL
# ==========================================
ZONA_HORARIA = pytz.timezone('America/Bogota')
def obtener_hora_colombia():
    return datetime.now(ZONA_HORARIA)

def _repo():
    g = Github(st.secrets["GITHUB_TOKEN"])
    return g.get_repo(st.secrets["GITHUB_REPO"])

# ==========================================
# FUNCIONES DE GITHUB (GUARDAR Y LEER)
# ==========================================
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

def obtener_datos_github():
    repo = _repo()
    registros = []
    try:
        carpetas = repo.get_contents("datos")
        for carpeta in carpetas:
            if carpeta.type == "dir":
                for archivo in repo.get_contents(carpeta.path):
                    if archivo.name.endswith(".json"):
                        registros.append(json.loads(archivo.decoded_content.decode("utf-8")))
    except Exception:
        pass
    return pd.DataFrame(registros)

def guardar_envio_github(tipo_servicio, datos, archivos, subcarpeta):
    repo = _repo()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    conductor = (datos.get("conductor") or "sin_nombre").replace(" ", "_")
    
    urls = []
    for i, file_info in enumerate(archivos):
        if not file_info: continue
        ext = file_info["name"].split(".")[-1].lower() if "." in file_info["name"] else "jpg"
        path = f"archivos/{tipo_servicio}/{subcarpeta}/{ts}_{conductor}_{i+1}.{ext}"
        
        try:
            repo.create_file(path=path, message=f"archivo {subcarpeta}", content=file_info["data"], branch="main")
            urls.append(f"https://raw.githubusercontent.com/{repo.full_name}/main/{path}")
        except Exception as e:
            st.error(f"Error subiendo archivo: {e}")

    datos["_tipo"] = tipo_servicio
    datos["_subcarpeta"] = subcarpeta
    datos["_enviado_en"] = datetime.now().isoformat(timespec="seconds")
    datos["_archivos"] = urls
    
    path_json = f"datos/{tipo_servicio}/{subcarpeta}/{ts}_{conductor}.json"
    try:
        repo.create_file(
            path=path_json, message=f"registro {subcarpeta}",
            content=json.dumps(datos, ensure_ascii=False, indent=2), branch="main",
        )
    except Exception as e:
        raise Exception(f"Error guardando JSON: {e}")

# ==========================================
# COMPONENTES EN TIEMPO REAL
# ==========================================
def obtener_datos_tiempo_real():
    components.html("""
        <script>
        function actualizarReloj() {
            const opciones = { timeZone: 'America/Bogota', hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' };
            document.getElementById('reloj-militar').innerText = "Hora Local: " + new Date().toLocaleTimeString('en-GB', opciones);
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
        <div id="reloj-militar" style="font-family: monospace; font-size: 14px; color: #64748b; font-weight: 600; padding: 10px 0;">Cargando reloj...</div>
    """, height=30, width=0)
    return st.query_params.get("gps", "No capturado")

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
# INTERFAZ PRINCIPAL Y ESTILOS
# ==========================================
st.set_page_config(page_title="Vigía - Bitácora", page_icon="🛡️", layout="wide")
st.markdown("""
    <style>
    .stApp { background-color: #f4f7f6; }
    html, body, [class*="css"] { font-family: 'Inter', 'Segoe UI', sans-serif; }
    h1, h2, h3 { color: #1a365d; font-weight: 700; }
    .stTabs [data-baseweb="tab-list"] { gap: 10px; background-color: #e2e8f0; padding: 10px; border-radius: 10px; }
    .stTabs [data-baseweb="tab"] { background-color: transparent; border-radius: 8px; padding: 10px 20px; font-weight: 600; color: #4a5568; }
    .stTabs [aria-selected="true"] { background-color: #ffffff !important; color: #1a365d !important; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
    .stTextInput input, .stNumberInput input, .stSelectbox div[data-baseweb="select"] { border-radius: 8px !important; border: 1px solid #cbd5e0 !important; padding: 10px !important; background-color: #ffffff !important; }
    .stButton button { width: 100%; background-color: #1e3a8a; color: white; border-radius: 8px; padding: 12px; font-weight: 600; font-size: 16px; transition: all 0.3s ease; border: none; }
    .stButton button:hover { background-color: #2563eb; box-shadow: 0 4px 12px rgba(37, 99, 235, 0.3); }
    div[data-testid="stForm"] { background-color: white; padding: 20px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.05); border: 1px solid #e2e8f0; }
    
    /* Ocultar la barra lateral por defecto, ya que usaremos pestañas */
    [data-testid="stSidebar"] { display: none; }
    </style>
""", unsafe_allow_html=True)

try:
    st.image("logo.png", width=250)
except:
    st.markdown("### 🛡️ VIGÍA SERVICIO ESPECIAL")

lista_conductores = obtener_lista_config("config/conductores.json")
lista_clientes = obtener_lista_config("config/clientes.json") or ["VIGIA", "RCN"]
lista_placas = obtener_lista_config("config/placas.json") or ["ABC123"]

# Inicializar variables de estado
if "es_admin" not in st.session_state: st.session_state.es_admin = False
if "rol" not in st.session_state: st.session_state.rol = None

# Creamos las pestañas principales
tab_acceso, tab_rcn, tab_multi, tab_admin = st.tabs(["👤 Acceso / Login", "🚏 RCN", "🚚 Multi-Cliente", "⚙️ Administrador"])

# ==========================================
# PESTAÑA 1: ACCESO / LOGIN
# ==========================================
with tab_acceso:
    st.markdown("<h3 style='text-align: center;'>Bienvenido a la Bitácora</h3>", unsafe_allow_html=True)
    
    if st.session_state.doc_actual and st.session_state.rol:
        st.success(f"Sesión activa: **{st.session_state.doc_actual}**")
        if st.button("Cerrar Sesión y Nuevo Registro", type="primary"):
            cerrar_sesion()
    else:
        st.info("Selecciona tu perfil e ingresa tu cédula para comenzar.")
        
        perfil = st.selectbox("Seleccione su Perfil", ["Seleccione...", "Coordinador RCN", "Coordinador Multi-Cliente"])
        
        with st.form("form_login"):
            doc_input = st.text_input("Número de Cédula")
            submit = st.form_submit_button("▶️ Ingresar")
            
            if submit:
                if perfil == "Seleccione...":
                    st.error("Por favor, selecciona un perfil primero.")
                elif doc_input:
                    c_name = next((c["nombre"] for c in lista_conductores if c["documento"] == doc_input.strip()), None)
                    if c_name:
                        st.session_state.doc_actual = doc_input
                        st.session_state.rol = "rcn" if perfil == "Coordinador RCN" else "multi"
                        st.query_params["doc"] = doc_input
                        st.rerun()
                    else:
                        st.error("❌ Cédula no encontrada. Contacte al administrador.")
                else:
                    st.warning("Por favor, ingresa tu cédula.")

# ==========================================
# PESTAÑA 2: RCN (Solo se muestra si hay sesión RCN)
# ==========================================
with tab_rcn:
    if not (st.session_state.doc_actual and st.session_state.rol == "rcn"):
        st.info("👈 Por favor, inicia sesión en la pestaña 'Acceso' con tu perfil RCN.")
    else:
        coords_gps = obtener_datos_tiempo_real()
        conductor = next((c["nombre"] for c in lista_conductores if c["documento"] == st.session_state.doc_actual.strip()), "Desconocido")
        
        st.markdown(f"<h2 style='text-align: center;'>Bitácora RCN</h2>", unsafe_allow_html=True)
        st.markdown(f"<p style='text-align: center; color: #64748b;'>Conductor: <b>{conductor}</b></p>", unsafe_allow_html=True)
        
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
                with st.spinner("Subiendo soportes..."):
                    guardar_envio_github(tipo_servicio, datos, archivos, subcarpeta)
                st.success(f"✅ Registro exitoso. Hora: {datos['hora_envio']}")
            except Exception as e:
                st.error(f"❌ Error de conexión: {e}")

        tabs_rcn = st.tabs(["1. Inicio RCN", "2. Fin RCN"])
        
        with tabs_rcn[0]:
            with st.form("form_rcn_inicio"):
                st.markdown("#### Datos Generales")
                c1, c2 = st.columns(2)
                num_remesa = c1.text_input("N° de Remesa *")
                num_servicio = c2.text_input("N° de Servicio *")
                placa = st.selectbox("Placa del Vehículo *", lista_placas)
                
                st.markdown("---")
                st.markdown("#### Ruta y Proyecto")
                ceco = st.text_input("CeCo *")
                proyecto = st.text_input("Nombre del Proyecto *")
                col_o, col_d = st.columns(2)
                origen = col_o.text_input("Origen *").upper()
                destino = col_d.text_input("Destino *").upper()
                tipo_servicio = st.selectbox("Tipo de Servicio", ["URBANO", "PERIFERIA", "AMBOS"])
                
                st.markdown("---")
                st.markdown("#### Servicios Adicionales")
                adicional = st.radio("¿Realizó Servicios Adicionales?", ["NO", "SI"], horizontal=True)
                if adicional == "SI":
                    col_ha, col_hb = st.columns(2)
                    hora_add_inicio = col_ha.time_input("Hora Inicio Adicional")
                    hora_add_fin = col_hb.time_input("Hora Fin Adicional")
                    km_adicionales = st.number_input("Kilometraje Adicional *", min_value=0.0, step=1.0)
                else:
                    hora_add_inicio, hora_add_fin, km_adicionales = None, None, 0.0
                
                st.markdown("---")
                st.markdown("#### Odómetro y Soportes")
                km_inicio = st.number_input("Kilometraje Inicial *", min_value=0.0, step=1.0)
                foto = st.camera_input("Fotografía Planilla (Cámara Trasera) *")
                
                if st.form_submit_button("Registrar Salida"):
                    if not foto: st.error("La fotografía es obligatoria.")
                    else:
                        datos = {
                            "conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, 
                            "num_remesa": num_remesa, "num_servicio": num_servicio, "ceco": ceco, "proyecto": proyecto, 
                            "origen": origen, "destino": destino, "tipo_servicio": tipo_servicio,
                            "servicio_adicional": adicional, "hora_add_inicio": str(hora_add_inicio), 
                            "hora_add_fin": str(hora_add_fin), "km_adicionales": km_adicionales,
                            "kilometraje": km_inicio
                        }
                        carpeta = f"REMESA_{num_remesa}" if num_remesa else f"SERVICIO_{num_servicio}"
                        procesar_envio("RCN", datos, [preparar_archivo(foto)], carpeta)
                        
        with tabs_rcn[1]:
            with st.form("form_rcn_fin"):
                obs = st.text_area("Observaciones Finales")
                km_fin = st.number_input("Kilometraje Final *", min_value=0.0, step=1.0)
                foto_fin = st.camera_input("Fotografía Odómetro Final *")
                
                st.markdown("**Adjuntar Planilla (PDF o Imagen)**")
                archivo_planilla = st.file_uploader("Sube la planilla (opcional)", type=["pdf", "jpg", "jpeg", "png"])
                
                if st.form_submit_button("Cerrar Jornada"):
                    if not foto_fin: st.error("La fotografía del odómetro es obligatoria.")
                    else:
                        datos = {"conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, "kilometraje": km_fin, "sugerencias": obs}
                        archivos = [preparar_archivo(foto_fin)]
                        if archivo_planilla:
                            archivos.append(preparar_archivo(archivo_planilla))
                        
                        carpeta = f"REMESA_{num_remesa}" if num_remesa else f"SERVICIO_{num_servicio}"
                        procesar_envio("RCN", datos, archivos, carpeta)

# ==========================================
# PESTAÑA 3: MULTI-CLIENTE (Solo si hay sesión multi)
# ==========================================
with tab_multi:
    if not (st.session_state.doc_actual and st.session_state.rol == "multi"):
        st.info("👈 Por favor, inicia sesión en la pestaña 'Acceso' con tu perfil Multi-Cliente.")
    else:
        coords_gps = obtener_datos_tiempo_real()
        conductor = next((c["nombre"] for c in lista_conductores if c["documento"] == st.session_state.doc_actual.strip()), "Desconocido")
        
        st.markdown(f"<h2 style='text-align: center;'>Bitácora Multi-Cliente</h2>", unsafe_allow_html=True)
        st.markdown(f"<p style='text-align: center; color: #64748b;'>Conductor: <b>{conductor}</b></p>", unsafe_allow_html=True)
        
        # ... (Aquí va el mismo código de Multi-Cliente que ya tenías) ...
        # Lo omito por brevedad, pero es el mismo bloque de 5 pestañas que ya tienes.

# ==========================================
# PESTAÑA 4: ADMINISTRADOR
# ==========================================
with tab_admin:
    if not st.session_state.es_admin:
        st.warning("Debes iniciar sesión como administrador para ver esta sección.")
        password = st.text_input("Contraseña de Administrador", type="password")
        if st.button("🔑 Entrar como Administrador"):
            if password == "admin123":
                st.session_state.es_admin = True
                st.rerun()
            else:
                st.error("Contraseña incorrecta")
    else:
        st.success("✅ Modo Administrador Activo")
        if st.button("Cerrar Sesión Admin"):
            st.session_state.es_admin = False
            st.rerun()
            
        tab_analisis, tab_descargas, tab_listas = st.tabs(["📈 Análisis y Fatiga", "📥 Descargar Soportes", "⚙️ Administrar Listas"])
        # ... (Aquí va el mismo código del panel de admin que ya tenías) ...
