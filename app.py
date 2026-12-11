import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime, date
from PIL import Image
import io
import json
import pandas as pd
import pytz
import zipfile
import base64
from github import Github, GithubException
from streamlit_js_eval import streamlit_js_eval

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
# PERSISTENCIA DE SESIÓN (LOCAL STORAGE)
# ==========================================
def guardar_sesion_local(doc, paso, remesa):
    val = f"{doc}|{paso}|{remesa}"
    streamlit_js_eval(js_expressions=f"localStorage.setItem('vse_session', '{val}')", key="save_session")

def leer_sesion_local():
    val = streamlit_js_eval(js_expressions="localStorage.getItem('vse_session')", key="read_session")
    if val and val != "None":
        partes = val.split("|")
        if len(partes) == 3:
            return partes[0], int(partes[1]), partes[2]
    return None, 0, ""

def limpiar_sesion_local():
    streamlit_js_eval(js_expressions="localStorage.removeItem('vse_session')", key="clear_session")

# ==========================================
# FUNCIONES DE GITHUB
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

def obtener_todos_los_datos():
    repo = _repo()
    registros = []
    try:
        carpetas = repo.get_contents("datos/MULTICLIENTE")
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

    # INYECCIÓN OBLIGATORIA DE LA REMESA
    datos["n_remesa"] = subcarpeta.replace("REMESA_", "")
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

def borrar_carpeta_github(tipo_servicio, remesa):
    repo = _repo()
    try:
        ruta = f"archivos/{tipo_servicio}/{remesa}"
        contenidos = repo.get_contents(ruta)
        for archivo in contenidos:
            repo.delete_file(archivo.path, f"Eliminar {archivo.name}", archivo.sha, branch="main")
    except Exception as e:
        if "Not Found" not in str(e):
            st.error(f"Error al borrar archivos: {e}")

    try:
        ruta_datos = f"datos/{tipo_servicio}/{remesa}"
        contenidos = repo.get_contents(ruta_datos)
        for archivo in contenidos:
            repo.delete_file(archivo.path, f"Eliminar {archivo.name}", archivo.sha, branch="main")
    except Exception as e:
        if "Not Found" not in str(e):
            st.error(f"Error al borrar JSON: {e}")

# ==========================================
# GPS FORZADO
# ==========================================
def obtener_gps_forzado():
    gps = st.query_params.get("gps", None)
    if gps and gps != "Buscando GPS...":
        return gps
    else:
        components.html("""
            <script>
            if (navigator.geolocation) {
                navigator.geolocation.getCurrentPosition(
                    (position) => {
                        const coords = position.coords.latitude + "," + position.coords.longitude;
                        window.parent.location.href = window.parent.location.href.split('?')[0] + "?gps=" + coords;
                    },
                    (error) => {
                        window.parent.location.href = window.parent.location.href.split('?')[0] + "?gps=No_capturado";
                    },
                    { enableHighAccuracy: true, timeout: 5000, maximumAge: 0 }
                );
            }
            </script>
        """, height=0, width=0)
        return "Buscando GPS..."

# ==========================================
# ESTADO Y SESIÓN
# ==========================================
if "es_admin" not in st.session_state: st.session_state.es_admin = False
if "paso_actual" not in st.session_state: st.session_state.paso_actual = 0
if "datos_viaje" not in st.session_state: st.session_state.datos_viaje = {}
if "doc_actual" not in st.session_state: st.session_state.doc_actual = None

if st.session_state.doc_actual is None:
    doc_guardado, paso_guardado, remesa_guardada = leer_sesion_local()
    if doc_guardado:
        st.session_state.doc_actual = doc_guardado
        st.session_state.paso_actual = paso_guardado
        st.session_state.datos_viaje = {"n_remesa": remesa_guardada}

def guardar_sesion(doc):
    st.session_state.doc_actual = doc
    st.session_state.paso_actual = 0
    st.session_state.datos_viaje = {}
    guardar_sesion_local(doc, 0, "")

def cerrar_sesion():
    st.session_state.clear()
    limpiar_sesion_local()
    st.rerun()

# ==========================================
# ESTILOS Y HEADER
# ==========================================
st.set_page_config(page_title="Vigía Multi-Cliente", page_icon="🚚", layout="wide")
st.markdown("""
    <style>
    .stApp { background-color: #f4f7f6; }
    h1, h2, h3 { color: #1a365d; font-weight: 700; }
    [data-testid="stVerticalBlock"] > [style*="flex-direction: column;"] > [data-testid="stVerticalBlock"] {
        background-color: white; padding: 25px; border-radius: 15px;
        box-shadow: 0 8px 16px rgba(0,0,0,0.08); border-top: 6px solid #1e3a8a;
    }
    .card-title { color: #1a365d; font-size: 22px; font-weight: 800; margin-bottom: 15px; text-align: center; }
    .stButton button { background-color: #1e3a8a; color: white; border-radius: 8px; padding: 12px; font-weight: 600; font-size: 16px; width: 100%; border: none; transition: 0.3s; }
    .stButton button:hover { background-color: #2563eb; transform: translateY(-2px); }
    .stTextInput input { border-radius: 8px !important; border: 1px solid #cbd5e0; padding: 10px; }
    .danger-btn button { background-color: #dc2626 !important; }
    .danger-btn button:hover { background-color: #b91c1c !important; }
    </style>
""", unsafe_allow_html=True)

def get_image_base64(path):
    try:
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except:
        return ""

logo_b64 = get_image_base64("logo.png")

if logo_b64:
    st.markdown(
        f"""
        <div style="display: flex; align-items: center; justify-content: center; gap: 20px; background-color: white; padding: 15px 25px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.05); margin-bottom: 30px; border-bottom: 4px solid #1e3a8a;">
            <img src="data:image/png;base64,{logo_b64}" style="width: 160px; height: auto; object-fit: contain;">
        </div>
        """,
        unsafe_allow_html=True
    )
else:
    st.markdown("<h2 style='text-align: center;'>🛡️ VIGÍA MULTI-CLIENTE</h2>", unsafe_allow_html=True)

lista_conductores = obtener_lista_config("config/conductores.json")
lista_clientes = obtener_lista_config("config/clientes.json") or ["VIGIA", "RCN", "CEMEX"]
lista_placas = obtener_lista_config("config/placas.json") or ["ABC123"]

# ==========================================
# 1. PANTALLA DE INICIO (TARJETAS)
# ==========================================
if not st.session_state.get("doc_actual") and not st.session_state.get("es_admin"):
    col1, col2 = st.columns(2, gap="large")
    
    with col1:
        with st.container():
            st.markdown('<div class="card-title">👨‍✈️ ZONA CONDUCTOR</div>', unsafe_allow_html=True)
            with st.form("form_login_conductor"):
                doc_input = st.text_input("Ingresa tu Cédula", placeholder="Ej: 10203040")
                if st.form_submit_button("▶️ Ingresar a la Bitácora"):
                    if doc_input:
                        c_name = next((c["nombre"] for c in lista_conductores if c["documento"] == doc_input.strip()), None)
                        if c_name:
                            guardar_sesion(doc_input)
                            st.rerun()
                        else:
                            st.error("❌ Cédula no encontrada.")
                    else:
                        st.warning("Por favor, ingresa tu cédula.")
    
    with col2:
        with st.container():
            st.markdown('<div class="card-title">👑 ZONA ADMINISTRADOR</div>', unsafe_allow_html=True)
            with st.form("form_login_admin"):
                password = st.text_input("Contraseña", type="password", placeholder="Contraseña de Admin")
                if st.form_submit_button("🔑 Entrar como Administrador"):
                    if password == "admin123":
                        st.session_state.es_admin = True
                        st.rerun()
                    else:
                        st.error("Contraseña incorrecta")

# ==========================================
# 2. VISTA ADMINISTRADOR
# ==========================================
elif st.session_state.get("es_admin"):
    if st.button("⬅️ Volver al Inicio"):
        st.session_state.es_admin = False
        st.rerun()

    st.success("✅ Modo Administrador Activo")
    
    if st.button("🔄 Actualizar Datos desde GitHub", type="secondary"):
        st.cache_data.clear()
        st.rerun()

    tab_analisis, tab_descargas, tab_limpieza, tab_listas = st.tabs(["📈 Informe", "📥 Descargar Soportes", "🗑️ Limpieza Semanal", "⚙️ Administrar Listas"])
    
    with tab_analisis:
        st.info("Informe detallado generado a partir de los registros de Multi-Cliente.")
        df_raw = obtener_todos_los_datos()
        
        if df_raw.empty:
            st.warning("Aún no hay registros para mostrar. Realiza un ciclo completo primero.")
        else:
            df_raw['datetime'] = pd.to_datetime(df_raw['fecha_envio'] + ' ' + df_raw['hora_envio'], errors='coerce')
            df_raw['kilometraje'] = pd.to_numeric(df_raw['kilometraje'], errors='coerce')
            
            # Aseguramos que la remesa sea string para agrupar bien (soporta alfanumérico)
            df_raw['n_remesa'] = df_raw['n_remesa'].astype(str).str.strip()
            
            informes = []
            for id_ciclo, group in df_raw.groupby('n_remesa'):
                group = group.sort_values('datetime')
                
                # Buscamos los tipos permitiendo que falten, pero necesitamos inicio y fin
                p2 = group[group['_tipo'] == 'inicio_operativo']
                p5 = group[group['_tipo'] == 'cierre_jornada']
                
                if p2.empty or p5.empty: continue
                    
                km_ini_op = p2.iloc[0]['kilometraje']
                km_fin_op = p5.iloc[0]['kilometraje']
                t_ini_op = p2.iloc[0]['datetime']
                t_fin_op = p5.iloc[0]['datetime']
                
                p3 = group[group['_tipo'] == 'inicio_servicio']
                p4 = group[group['_tipo'] == 'fin_servicio']
                
                km_ini_serv = p3.iloc[0]['kilometraje'] if not p3.empty else km_ini_op
                km_fin_serv = p4.iloc[0]['kilometraje'] if not p4.empty else km_ini_serv
                
                total_km_op = km_fin_op - km_ini_op if pd.notna(km_ini_op) and pd.notna(km_fin_op) else 0
                total_km_serv = km_fin_serv - km_ini_serv if pd.notna(km_ini_serv) and pd.notna(km_fin_serv) else 0
                total_horas = (t_fin_op - t_ini_op).total_seconds() / 3600 if pd.notna(t_ini_op) and pd.notna(t_fin_op) else 0
                
                primer_registro = group.iloc[0]
                
                informes.append({
                    "Fecha Servicio": primer_registro.get('fecha_envio', 'N/A'),
                    "Conductor": primer_registro.get('conductor', 'N/A'),
                    "Placa": primer_registro.get('placa', 'N/A'),
                    "Remesa": id_ciclo,
                    "N° Servicio": primer_registro.get('num_servicio', 'N/A'),
                    "N° Orden": primer_registro.get('n_orden', 'N/A'),
                    "CeCo": primer_registro.get('ceco', 'N/A'),
                    "Km Inicio Op": km_ini_op,
                    "Km Inicio Serv": km_ini_serv,
                    "Km Fin Serv": km_fin_serv,
                    "Km Fin Op": km_fin_op,
                    "Hora Inicio Op": t_ini_op.strftime('%H:%M:%S') if pd.notna(t_ini_op) else 'N/A',
                    "Hora Fin Op": t_fin_op.strftime('%H:%M:%S') if pd.notna(t_fin_op) else 'N/A',
                    "Total KMs Operativos": total_km_op,
                    "Total KMs Servicio": total_km_serv,
                    "Total Horas": round(total_horas, 2),
                    "Alerta Fatiga": "⚠️ EXCEDE 12H" if total_horas > 12 else "OK"
                })
                
            if not informes:
                st.warning("No se encontraron ciclos completos. Asegúrate de haber completado los 5 pasos del mismo viaje.")
            else:
                df_informes = pd.DataFrame(informes)
                
                st.markdown("#### Totales Operativos")
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Total Servicios", len(df_informes))
                c2.metric("Total KMs Servicio", f"{df_informes['Total KMs Servicio'].sum():,.1f} km")
                c3.metric("Total KMs Operativos", f"{df_informes['Total KMs Operativos'].sum():,.1f} km")
                c4.metric("Total Horas", f"{df_informes['Total Horas'].sum():,.1f} h")
                
                def resaltar_fatiga(val):
                    return 'background-color: #fee2e2; color: #991b1b; font-weight: bold;' if val == "⚠️ EXCEDE 12H" else ''
                
                st.dataframe(
                    df_informes.style.map(resaltar_fatiga, subset=['Alerta Fatiga']),
                    use_container_width=True
                )
                
                buffer = io.BytesIO()
                with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                    df_informes.to_excel(writer, index=False, sheet_name='Informe_MultiCliente')
                
                st.download_button(
                    label="📥 Descargar Informe Detallado (Excel)",
                    data=buffer.getvalue(),
                    file_name=f"Informe_MultiCliente_{date.today()}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary"
                )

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
                            zip_buffer.seek(0)
                            st.download_button(
                                label="📥 Descargar ZIP de Soportes",
                                data=zip_buffer,
                                file_name=f"{seleccion.replace('/', '_')}.zip",
                                mime="application/zip",
                                type="primary"
                            )
        except Exception as e:
            st.error(f"Error al listar carpetas: {e}")

    with tab_limpieza:
        st.subheader("Limpieza de Soportes Semanales")
        st.warning("⚠️ Esta acción eliminará permanentemente los archivos de la remesa seleccionada en GitHub. Asegúrate de haberlos descargado antes de continuar.")
        
        try:
            repo = _repo()
            try:
                carpetas_limpieza = repo.get_contents("archivos/MULTICLIENTE")
                lista_limpieza = [c.name for c in carpetas_limpieza if c.type == "dir"]
            except:
                lista_limpieza = []
                
            if not lista_limpieza:
                st.info("No hay remesas para limpiar.")
            else:
                seleccion_limpieza = st.selectbox("Seleccione la remesa a eliminar:", lista_limpieza)
                
                st.markdown('<div class="danger-btn">', unsafe_allow_html=True)
                if st.button("🗑️ Eliminar Soportes de esta Remesa"):
                    with st.spinner("Eliminando archivos de GitHub..."):
                        borrar_carpeta_github("MULTICLIENTE", seleccion_limpieza)
                    st.success(f"✅ Archivos de la remesa {seleccion_limpieza} eliminados correctamente.")
                    st.cache_data.clear()
                    st.rerun()
                st.markdown('</div>', unsafe_allow_html=True)
        except Exception as e:
            st.error(f"Error al listar remesas: {e}")

    with tab_listas:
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
# 3. VISTA CONDUCTOR
# ==========================================
elif st.session_state.get("doc_actual"):
    coords_gps = obtener_gps_forzado()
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
            with st.spinner("Subiendo soportes..."):
                guardar_envio_github(tipo_servicio, datos, archivos, subcarpeta)
            st.success(f"✅ Registro exitoso. Hora: {datos['hora_envio']}")
        except Exception as e:
            st.error(f"❌ Error de conexión: {e}")

    tab_multi = st.tabs(["🚚 Bitácora Multi-Cliente"])
    
    with tab_multi[0]:
        st.markdown(f"<h2 style='text-align: center;'>Bitácora Multi-Cliente</h2>", unsafe_allow_html=True)
        st.markdown(f"<p style='text-align: center; color: #64748b;'>Conductor: <b>{conductor}</b></p>", unsafe_allow_html=True)
        st.markdown(f"<p style='text-align: center; color: #64748b;'>Hora: {obtener_hora_colombia().strftime('%H:%M:%S')}</p>", unsafe_allow_html=True)
        
        pasos = ["1. Datos", "2. Inicio Operativo", "3. Inicio Servicio", "4. Fin Servicio", "5. Cierre"]
        
        if st.session_state.paso_actual < len(pasos):
            progreso = (st.session_state.paso_actual + 1) / len(pasos)
            st.progress(progreso, text=f"Paso {st.session_state.paso_actual + 1} de {len(pasos)}")
        else:
            st.progress(1.0, text="✅ Registro Completado")

        if st.session_state.paso_actual == 0:
            with st.form("form_multi_1"):
                st.markdown("#### Información del Viaje")
                num_remesa = st.text_input("N° Remesa *")
                num_orden = st.text_input("N° de Orden *")
                num_asignado = st.text_input("N° Asignado")
                num_viaje = st.text_input("N° de Viaje")
                ceco = st.text_input("Centro de Costos (CeCo) *")
                placa_sel = st.selectbox("Placa *", lista_placas)
                cliente_sel = st.selectbox("Cliente *", lista_clientes)
                
                if st.form_submit_button("Guardar Datos y Continuar"):
                    st.session_state.datos_viaje = {
                        "n_remesa": num_remesa,
                        "n_orden": num_orden,
                        "n_asignado": num_asignado,
                        "n_viaje": num_viaje,
                        "ceco": ceco,
                        "placa": placa_sel,
                        "cliente": cliente_sel
                    }
                    st.session_state.paso_actual = 1
                    guardar_sesion_local(st.session_state.doc_actual, 1, num_remesa)
                    st.rerun()

        elif st.session_state.paso_actual == 1:
            with st.form("form_multi_2"):
                st.markdown("#### Inicio Operativo (Salida de Base)")
                km = st.number_input("Kilometraje Salida *", min_value=0.0)
                foto = st.camera_input("Foto Odómetro *", key="cam_m2")
                if st.form_submit_button("Registrar Salida y Continuar"):
                    if not foto: st.error("La fotografía es obligatoria.")
                    else:
                        datos = st.session_state.datos_viaje.copy()
                        datos.update({"conductor": conductor, "documento": st.session_state.doc_actual, "kilometraje": km})
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto)], f"REMESA_{datos.get('n_remesa', 'SIN_REMESA')}")
                        st.session_state.paso_actual = 2
                        guardar_sesion_local(st.session_state.doc_actual, 2, datos.get('n_remesa', ''))
                        st.rerun()

        elif st.session_state.paso_actual == 2:
            with st.form("form_multi_3"):
                st.markdown("#### Inicio Servicio (Llegada al Cliente)")
                km3 = st.number_input("Kilometraje Servicio *", min_value=0.0)
                foto3 = st.camera_input("Foto Odómetro *", key="cam_m3")
                if st.form_submit_button("Iniciar Servicio y Continuar"):
                    if not foto3: st.error("La fotografía es obligatoria.")
                    else:
                        datos = st.session_state.datos_viaje.copy()
                        datos.update({"conductor": conductor, "documento": st.session_state.doc_actual, "kilometraje": km3})
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto3)], f"REMESA_{datos.get('n_remesa', 'SIN_REMESA')}")
                        st.session_state.paso_actual = 3
                        guardar_sesion_local(st.session_state.doc_actual, 3, datos.get('n_remesa', ''))
                        st.rerun()

        elif st.session_state.paso_actual == 3:
            with st.form("form_multi_4"):
                st.markdown("#### Fin Servicio (Entrega)")
                km4 = st.number_input("Kilometraje Fin *", min_value=0.0)
                foto_odo = st.camera_input("Foto Odómetro *", key="cam_m4")
                st.markdown("**Adjuntar Planilla (PDF o Imagen)**")
                pdf = st.file_uploader("Sube la planilla *", type=["pdf", "jpg", "jpeg", "png"], key="m4_pdf")
                
                if st.form_submit_button("Finalizar Servicio y Continuar"):
                    if not foto_odo or not pdf: st.error("Todos los archivos son obligatorios.")
                    else:
                        datos = st.session_state.datos_viaje.copy()
                        datos.update({"conductor": conductor, "documento": st.session_state.doc_actual, "kilometraje": km4})
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto_odo), preparar_archivo(pdf)], f"REMESA_{datos.get('n_remesa', 'SIN_REMESA')}")
                        st.session_state.paso_actual = 4
                        guardar_sesion_local(st.session_state.doc_actual, 4, datos.get('n_remesa', ''))
                        st.rerun()

        elif st.session_state.paso_actual == 4:
            with st.form("form_multi_5"):
                st.markdown("#### Cierre de Jornada")
                km5 = st.number_input("Kilometraje Cierre *", min_value=0.0)
                foto5 = st.camera_input("Foto Odómetro *", key="cam_m5")
                if st.form_submit_button("Cerrar Jornada"):
                    if not foto5: st.error("La fotografía es obligatoria.")
                    else:
                        datos = st.session_state.datos_viaje.copy()
                        datos.update({"conductor": conductor, "documento": st.session_state.doc_actual, "kilometraje": km5})
                        procesar_envio("MULTICLIENTE", datos, [preparar_archivo(foto5)], f"REMESA_{datos.get('n_remesa', 'SIN_REMESA')}")
                        st.session_state.paso_actual = 5
                        guardar_sesion_local(st.session_state.doc_actual, 5, datos.get('n_remesa', ''))
                        st.rerun()

        if st.session_state.paso_actual == 5:
            st.success("✅ Jornada cerrada con éxito. ¡Buen trabajo!")
            st.markdown("---")
            if st.button("🔒 Finalizar y Siguiente Registro", type="primary"):
                st.session_state.paso_actual = 0
                st.session_state.datos_viaje = {}
                limpiar_sesion_local()
                st.rerun()
