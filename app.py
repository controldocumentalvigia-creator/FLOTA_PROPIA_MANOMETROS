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
# INICIALIZACIÓN SEGURA DE VARIABLES DE SESIÓN
# ==========================================
if "es_admin" not in st.session_state: st.session_state.es_admin = False
if "rol" not in st.session_state: st.session_state.rol = None
if "doc_actual" not in st.session_state:
    query_params = st.query_params
    st.session_state.doc_actual = query_params.get("doc", None)

def guardar_sesion(doc, rol):
    st.query_params["doc"] = doc
    st.session_state.doc_actual = doc
    st.session_state.rol = rol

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

# ==========================================
# LÓGICA DE RENDERIZADO CONDICIONAL (AQUÍ ESTÁ LA MAGIA)
# ==========================================

# Si NO hay sesión, SOLO mostramos la pestaña de Acceso/Login y Admin
if not st.session_state.get("doc_actual"):
    tab_acceso, tab_admin = st.tabs(["👤 Acceso / Login", "⚙️ Administrador"])
    
    with tab_acceso:
        st.markdown("<h3 style='text-align: center;'>Bienvenido a la Bitácora</h3>", unsafe_allow_html=True)
        st.info("Ingresa tu número de cédula y selecciona tu perfil para comenzar.")
        
        with st.form("form_login"):
            doc_input = st.text_input("1. Número de Cédula")
            perfil = st.selectbox("2. Seleccione su Perfil", ["Seleccione...", "Coordinador RCN", "Coordinador Multi-Cliente"])
            
            submit = st.form_submit_button("▶️ Ingresar al Sistema")
            
            if submit:
                if not doc_input:
                    st.warning("Por favor, ingresa tu cédula.")
                elif perfil == "Seleccione...":
                    st.error("Por favor, selecciona un perfil.")
                else:
                    c_name = next((c["nombre"] for c in lista_conductores if c["documento"] == doc_input.strip()), None)
                    if c_name:
                        rol_asignado = "rcn" if perfil == "Coordinador RCN" else "multi"
                        guardar_sesion(doc_input, rol_asignado)
                        st.rerun() # Recarga la página. Ahora caerá en el bloque de abajo.
                    else:
                        st.error("❌ Cédula no encontrada. Contacte al administrador.")
    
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
            # (Aquí iría todo el panel de Admin, lo omito para enfocarnos en el login)
            st.info("Panel de Admin (Análisis, Descargas, Listas)")

# Si YA hay sesión, OCULTAMOS el Login y mostramos SOLO la pestaña del perfil elegido
else:
    if st.session_state.rol == "rcn":
        tab_rcn = st.tabs(["🚏 Bitácora RCN"])
        
        with tab_rcn[0]:
            # (Todo el código de RCN va aquí, idéntico al que ya tienes)
            st.success(f"Sesión activa: {st.session_state.doc_actual} (RCN)")
            if st.button("Cerrar Sesión"):
                cerrar_sesion()
            
    elif st.session_state.rol == "multi":
        tab_multi = st.tabs(["🚚 Bitácora Multi-Cliente"])
        
        with tab_multi[0]:
            # (Todo el código de Multi-Cliente va aquí, idéntico al que ya tienes)
            st.success(f"Sesión activa: {st.session_state.doc_actual} (Multi-Cliente)")
            if st.button("Cerrar Sesión"):
                cerrar_sesion()
