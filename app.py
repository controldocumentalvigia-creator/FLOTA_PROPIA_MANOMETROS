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
if "tab_activa" not in st.session_state:
    st.session_state.tab_activa = 0

def guardar_sesion(doc, rol):
    st.query_params["doc"] = doc
    st.session_state.doc_actual = doc
    st.session_state.rol = rol
    # Determinamos a qué pestaña ir: 0=Login, 1=RCN, 2=Multi, 3=Admin
    st.session_state.tab_activa = 1 if rol == "rcn" else 2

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

# Función JS para forzar el clic en la pestaña activa
def forzar_pestana(index):
    js = f"""
    <script>
    var tabs = window.parent.document.querySelectorAll('button[data-baseweb="tab"]');
    if (tabs.length > {index}) {{
        tabs[{index}].click();
    }}
    </script>
    """
    components.html(js, height=0, width=0)

# Creamos las pestañas principales
tab_acceso, tab_rcn, tab_multi, tab_admin = st.tabs(["👤 Acceso / Login", "🚏 RCN", "🚚 Multi-Cliente", "⚙️ Administrador"])

# Forzamos la pestaña si venimos de un login
if st.session_state.tab_activa > 0:
    forzar_pestana(st.session_state.tab_activa)
    st.session_state.tab_activa = 0 # Reseteamos para que no quede en bucle

# ==========================================
# PESTAÑA 1: ACCESO / LOGIN
# ==========================================
with tab_acceso:
    st.markdown("<h3 style='text-align: center;'>Bienvenido a la Bitácora</h3>", unsafe_allow_html=True)
    
    if st.session_state.get("doc_actual") and st.session_state.get("rol"):
        st.success(f"Sesión activa: **{st.session_state.doc_actual}** (Perfil: {st.session_state.rol.upper()})")
        if st.button("Cerrar Sesión y Nuevo Registro", type="primary"):
            cerrar_sesion()
    else:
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
                        st.rerun()
                    else:
                        st.error("❌ Cédula no encontrada. Contacte al administrador.")

# ==========================================
# PESTAÑA 2: RCN
# ==========================================
with tab_rcn:
    if not (st.session_state.get("doc_actual") and st.session_state.get("rol") == "rcn"):
        st.warning("⚠️ Acceso restringido. Por favor, inicia sesión en la pestaña 'Acceso / Login' con tu perfil RCN.")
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
            
            st.markdown("---")
            if st.button("🔒 Finalizar y Siguiente Registro", type="primary"):
                cerrar_sesion()

# ==========================================
# PESTAÑA 3: MULTI-CLIENTE
# ==========================================
with tab_multi:
    if not (st.session_state.get("doc_actual") and st.session_state.get("rol") == "multi"):
        st.warning("⚠️ Acceso restringido. Por favor, inicia sesión en la pestaña 'Acceso / Login' con tu perfil Multi-Cliente.")
    else:
        coords_gps = obtener_datos_tiempo_real()
        conductor = next((c["nombre"] for c in lista_conductores if c["documento"] == st.session_state.doc_actual.strip()), "Desconocido")
        
        st.markdown(f"<h2 style='text-align: center;'>Bitácora Multi-Cliente</h2>", unsafe_allow_html=True)
        st.markdown(f"<p style='text-align: center; color: #64748b;'>Conductor: <b>{conductor}</b></p>", unsafe_allow_html=True)
        
        tabs = st.tabs(["1. Datos", "2. Inicio Operativo", "3. Inicio Servicio", "4. Fin Servicio", "5. Cierre"])
        
        if "remesa_actual" not in st.session_state: st.session_state.remesa_actual = ""

        with tabs[0]:
            with st.form("form_multi_1"):
                st.markdown("#### Información del Viaje")
                num_remesa = st.text_input("N° Remesa *")
                num_orden = st.text_input("N° de Orden *")
                num_asignado = st.text_input("N° Asignado")
                num_viaje = st.text_input("N° de Viaje")
                ceco = st.text_input("Centro de Costos (CeCo) *")
                
                placa = st.selectbox("Placa *", lista_placas)
                cliente = st.selectbox("Cliente *", lista_clientes)
                
                if st.form_submit_button("Guardar Datos"):
                    st.session_state.remesa_actual = num_remesa
                    st.success("Datos guardados. Puede continuar con el Paso 2.")
        
        with tabs[1]:
            with st.form("form_multi_2"):
                km = st.number_input("Kilometraje Salida *", min_value=0.0)
                foto = st.camera_input("Foto Odómetro *", key="cam_m2")
                if st.form_submit_button("Registrar Salida"):
                    if not foto: st.error("La fotografía es obligatoria.")
                    else:
                        datos = {
                            "conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, 
                            "n_remesa": st.session_state.remesa_actual, "n_orden": num_orden, 
                            "n_asignado": num_asignado, "n_viaje": num_viaje, 
                            "ceco": ceco, "cliente": cliente, "kilometraje": km
                        }
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto)], f"REMESA_{st.session_state.remesa_actual}")

        with tabs[2]:
            with st.form("form_multi_3"):
                km3 = st.number_input("Kilometraje Servicio *", min_value=0.0)
                foto3 = st.camera_input("Foto Odómetro *", key="cam_m3")
                if st.form_submit_button("Iniciar Servicio"):
                    if not foto3: st.error("La fotografía es obligatoria.")
                    else:
                        datos = {
                            "conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, 
                            "n_remesa": st.session_state.remesa_actual, "n_orden": num_orden, 
                            "n_asignado": num_asignado, "n_viaje": num_viaje, 
                            "ceco": ceco, "cliente": cliente, "kilometraje": km3
                        }
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto3)], f"REMESA_{st.session_state.remesa_actual}")

        with tabs[3]:
            with st.form("form_multi_4"):
                km4 = st.number_input("Kilometraje Fin *", min_value=0.0)
                foto_odo = st.camera_input("Foto Odómetro *", key="cam_m4")
                
                st.markdown("**Adjuntar Planilla (PDF o Imagen)**")
                pdf = st.file_uploader("Sube la planilla (PDF o Imagen) *", type=["pdf", "jpg", "jpeg", "png"], key="m4_pdf")
                
                if st.form_submit_button("Finalizar Servicio"):
                    if not foto_odo or not pdf: st.error("Todos los archivos son obligatorios.")
                    else:
                        datos = {
                            "conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, 
                            "n_remesa": st.session_state.remesa_actual, "n_orden": num_orden, 
                            "n_asignado": num_asignado, "n_viaje": num_viaje, 
                            "ceco": ceco, "cliente": cliente, "kilometraje": km4
                        }
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto_odo), preparar_archivo(pdf)], f"REMESA_{st.session_state.remesa_actual}")

        with tabs[4]:
            with st.form("form_multi_5"):
                km5 = st.number_input("Kilometraje Cierre *", min_value=0.0)
                foto5 = st.camera_input("Foto Odómetro *", key="cam_m5")
                if st.form_submit_button("Cerrar Jornada"):
                    if not foto5: st.error("La fotografía es obligatoria.")
                    else:
                        datos = {
                            "conductor": conductor, "documento": st.session_state.doc_actual, "placa": placa, 
                            "n_remesa": st.session_state.remesa_actual, "n_orden": num_orden, 
                            "n_asignado": num_asignado, "n_viaje": num_viaje, 
                            "ceco": ceco, "cliente": cliente, "kilometraje": km5
                        }
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto5)], f"REMESA_{st.session_state.remesa_actual}")
            
            st.markdown("---")
            if st.button("🔒 Finalizar y Siguiente Registro", type="primary"):
                cerrar_sesion()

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
        
        with tab_analisis:
            st.info("Métricas calculadas a partir de los registros reales en GitHub.")
            df_raw = obtener_datos_github()
            
            if df_raw.empty:
                st.warning("Aún no hay registros para mostrar.")
            else:
                df_raw['datetime'] = pd.to_datetime(df_raw['fecha_envio'] + ' ' + df_raw['hora_envio'])
                df_raw['kilometraje'] = pd.to_numeric(df_raw['kilometraje'], errors='coerce')
                df_raw['id_ciclo'] = df_raw['documento'] + "_" + df_raw.get('n_remesa', df_raw.get('num_servicio', 'SIN_ID')).astype(str)
                
                ciclos = []
                for id_ciclo, group in df_raw.groupby('id_ciclo'):
                    group = group.sort_values('datetime')
                    p2 = group[group['_tipo'] == 'inicio_operativo']
                    p5 = group[group['_tipo'] == 'cierre_jornada']
                    
                    if p2.empty or p5.empty: continue
                        
                    km_ini = p2.iloc[0]['kilometraje']
                    km_fin = p5.iloc[0]['kilometraje']
                    t_ini = p2.iloc[0]['datetime']
                    t_fin = p5.iloc[0]['datetime']
                    
                    horas_jornada = (t_fin - t_ini).total_seconds() / 3600
                    gps = p2.iloc[0].get('gps', 'No capturado')

                    ciclos.append({
                        "Conductor": p2.iloc[0]['conductor'],
                        "Remesa/Servicio": id_ciclo.split('_', 1)[1] if '_' in id_ciclo else id_ciclo,
                        "KM_Totales": round(km_fin - km_ini, 2),
                        "Horas_Jornada": round(horas_jornada, 2),
                        "Alerta_Fatiga": "⚠️ EXCEDE 12 HORAS" if horas_jornada > 12 else "OK",
                        "GPS (Lat,Lon)": gps
                    })
                
                if not ciclos:
                    st.warning("No se encontraron ciclos completos.")
                else:
                    df_ciclos = pd.DataFrame(ciclos)
                    def resaltar_fatiga(val):
                        return 'background-color: #fee2e2; color: #991b1b; font-weight: bold;' if val == "⚠️ EXCEDE 12 HORAS" else ''
                    st.dataframe(df_ciclos.style.map(resaltar_fatiga, subset=['Alerta_Fatiga']), use_container_width=True)

        with tab_descargas:
            st.subheader("Descargar Soportes por Remesa")
            try:
                repo = _repo()
                try:
                    carpetas = repo.get_contents("archivos")
                except:
                    carpetas = []
                
                lista_opciones = []
                for c in carpetas:
                    if c.type == "dir":
                        try:
                            subcarpetas = repo.get_contents(c.path)
                            for sub in subcarpetas:
                                if sub.type == "dir":
                                    lista_opciones.append(f"{c.name}/{sub.name}")
                        except:
                            pass
                
                if not lista_opciones:
                    st.warning("No hay carpetas de soportes creadas aún.")
                else:
                    seleccion = st.selectbox("Seleccione la carpeta a descargar:", lista_opciones)
                    if st.button("Generar ZIP"):
                        with st.spinner("Comprimiendo archivos..."):
                            zip_buffer = io.BytesIO()
                            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                                ruta = f"archivos/{seleccion}"
                                archivos_github = repo.get_contents(ruta)
                                for arch in archivos_github:
                                    if arch.type == "file":
                                        zip_file.writestr(arch.name, arch.decoded_content)
                                        
                                ruta_datos = f"datos/{seleccion}"
                                try:
                                    datos_github = repo.get_contents(ruta_datos)
                                    for d in datos_github:
                                        if d.type == "file":
                                            zip_file.writestr(f"datos_{d.name}", d.decoded_content)
                                except:
                                    pass
                                    
                            zip_buffer.seek(0)
                            st.download_button(
                                label="📥 Descargar ZIP de Soportes",
                                data=zip_buffer,
                                file_name=f"{seleccion.replace('/', '_')}.zip",
                                mime="application/zip",
                                type="primary"
                            )
                            st.success("¡Listo! Haz clic en el botón de arriba para descargar.")
            except Exception as e:
                st.error(f"Error al listar carpetas: {e}")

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
