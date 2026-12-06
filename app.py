import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime, date
from PIL import Image
import io
import json
import pandas as pd
from github import Github, GithubException

# ==========================================
# CONFIGURACIÓN DE GITHUB Y FUNCIONES
# ==========================================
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
        repo.update_file(
            path=ruta_archivo, message=f"Actualizar config {ruta_archivo}",
            content=json.dumps(datos, ensure_ascii=False, indent=2), sha=sha, branch="main"
        )
    except GithubException as e:
        if e.status == 404:
            repo.create_file(
                path=ruta_archivo, message=f"Crear config {ruta_archivo}",
                content=json.dumps(datos, ensure_ascii=False, indent=2), branch="main"
            )
    st.cache_data.clear()

def guardar_envio(tipo: str, datos: dict, archivos: list, nombre_carpeta: str = None) -> str:
    repo = _repo()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    conductor = (datos.get("conductor") or "sin_nombre").replace(" ", "_")
    envio_id = f"{ts}_{conductor}"

    urls = []
    for i, file_info in enumerate(archivos):
        if not file_info: continue
        ext = file_info["name"].split(".")[-1].lower() if "." in file_info["name"] else "bin"
        
        subcarpeta = nombre_carpeta if nombre_carpeta else tipo
        subcarpeta = str(subcarpeta).replace(" ", "_").replace("/", "-")
        path = f"archivos/{subcarpeta}/{envio_id}_{i+1}.{ext}"
        
        repo.create_file(
            path=path, message=f"archivo {envio_id} #{i+1}",
            content=file_info["data"], branch="main",
        )
        urls.append(f"https://raw.githubusercontent.com/{repo.full_name}/main/{path}")

    datos["_tipo"] = tipo
    datos["_enviado_en"] = datetime.now().isoformat(timespec="seconds")
    datos["_archivos"] = urls
    datos["_carpeta_soporte"] = subcarpeta

    path_json = f"datos/{tipo}/{envio_id}.json"
    repo.create_file(
        path=path_json, message=f"registro {envio_id}",
        content=json.dumps(datos, ensure_ascii=False, indent=2), branch="main",
    )
    return envio_id

def obtener_todos_los_datos():
    repo = _repo()
    registros = []
    try:
        carpetas = repo.get_contents("datos")
        for carpeta in carpetas:
            if carpeta.type == "dir":
                for archivo in repo.get_contents(carpeta.path):
                    if archivo.name.endswith(".json"):
                        registros.append(json.loads(archivo.decoded_content.decode("utf-8")))
    except GithubException:
        pass 
    
    if not registros: return pd.DataFrame()
    return pd.DataFrame(registros)

# ==========================================
# COMPONENTES EN TIEMPO REAL (GPS y RELOJ)
# ==========================================
def obtener_datos_tiempo_real():
    components.html(
        """
        <script>
        function actualizarReloj() {
            const ahora = new Date();
            const horaMilitar = ahora.toLocaleTimeString('en-GB', { hour12: false });
            document.getElementById('reloj-militar').innerText = "Hora actual (Militar): " + horaMilitar;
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
        <div id="reloj-militar" style="font-family: monospace; font-size: 18px; color: #1976D2; font-weight: bold; padding: 10px 0;">
            Cargando reloj...
        </div>
        """, height=50, width=0
    )
    query_params = st.query_params
    if "gps" in query_params:
        return query_params["gps"]
    return "No capturado"

# ==========================================
# LÓGICA ANALÍTICA DE TRANSPORTE Y FATIGA
# ==========================================
def calcular_metricas_transporte(df):
    if df.empty: return pd.DataFrame()
    
    df['datetime'] = pd.to_datetime(df['fecha_envio'] + ' ' + df['hora_envio'])
    df['kilometraje'] = pd.to_numeric(df['kilometraje'], errors='coerce')
    
    df['id_ciclo'] = df['documento'] + "_" + df.get('n_remesa', df.get('num_servicio', 'SIN_ID'))
    
    ciclos = []
    for id_ciclo, group in df.groupby('id_ciclo'):
        group = group.sort_values('datetime')
        
        p2 = group[group['_tipo'] == 'inicio_operativo']
        p3 = group[group['_tipo'] == 'inicio_servicio']
        p4 = group[group['_tipo'] == 'fin_servicio']
        p5 = group[group['_tipo'] == 'cierre_jornada']
        
        if p2.empty or p5.empty: continue
            
        km_ini = p2.iloc[0]['kilometraje']
        km_ini_serv = p3.iloc[0]['kilometraje'] if not p3.empty else km_ini
        km_fin_serv = p4.iloc[0]['kilometraje'] if not p4.empty else km_ini_serv
        km_fin = p5.iloc[0]['kilometraje']
        
        t_ini = p2.iloc[0]['datetime']
        t_ini_serv = p3.iloc[0]['datetime'] if not p3.empty else t_ini
        t_fin_serv = p4.iloc[0]['datetime'] if not p4.empty else t_ini_serv
        t_fin = p5.iloc[0]['datetime']
        
        horas_jornada = (t_fin - t_ini).total_seconds() / 3600
        horas_servicio = (t_fin_serv - t_ini_serv).total_seconds() / 3600 if not p3.empty and not p4.empty else 0
        horas_fatiga = horas_servicio
        
        alerta_fatiga = "⚠️ EXCEDE 12 HORAS" if horas_fatiga > 12 else "OK"
        
        gps = "N/A"
        for _, row in group.iterrows():
            if "gps" in row and row["gps"] != "No capturado":
                gps = row["gps"]
                break

        ciclos.append({
            "Fecha": p2.iloc[0]['fecha_envio'],
            "Conductor": p2.iloc[0]['conductor'],
            "Cédula": p2.iloc[0]['documento'],
            "Placa": p2.iloc[0]['placa'],
            "Cliente": p2.iloc[0].get('cliente', 'RCN'),
            "Remesa/Servicio": p2.iloc[0].get('n_remesa', p2.iloc[0].get('num_servicio', 'N/A')),
            "Origen": p2.iloc[0].get('origen', 'N/A'),
            "Destino": p2.iloc[0].get('destino', 'N/A'),
            "KM_Totales": km_fin - km_ini,
            "KM_Servicio": km_fin_serv - km_ini_serv,
            "KM_Operativos": (km_fin - km_ini) - (km_fin_serv - km_ini_serv),
            "Horas_Totales_Jornada": round(horas_jornada, 2),
            "Horas_Efectivas_Servicio": round(horas_fatiga, 2),
            "Alerta_Fatiga": alerta_fatiga,
            "Link_Mapa": f"https://www.google.com/maps?q={gps}" if gps != "N/A" else "Sin GPS"
        })
        
    return pd.DataFrame(ciclos)

# ==========================================
# CONFIGURACIÓN DE LA PÁGINA Y PERSISTENCIA
# ==========================================
st.set_page_config(page_title="Bitácora Conductor", page_icon="🚗", layout="wide")
st.markdown("<style>.stButton button { width: 100%; font-size: 16px; padding: 10px; background-color: #1976D2; color: white; }</style>", unsafe_allow_html=True)

# --- SISTEMA DE PERSISTENCIA POR URL ---
query_params = st.query_params

def guardar_sesion(doc):
    st.query_params["doc"] = doc
    st.session_state.doc_actual = doc

def cerrar_sesion():
    st.query_params.clear()
    st.session_state.clear()
    st.rerun()

# Recuperar la cédula si existe en la URL
if "doc" in query_params:
    st.session_state.doc_actual = query_params["doc"]

# --------------------------------------------------
# LOGICA ADMIN / CONDUCTOR
# --------------------------------------------------
lista_conductores = obtener_lista_config("config/conductores.json")
nombres_conductores = [c["nombre"] for c in lista_conductores] if lista_conductores else []
lista_clientes = obtener_lista_config("config/clientes.json") or []
lista_placas = obtener_lista_config("config/placas.json") or []

with st.sidebar:
    st.header("⚙️ Menú")
    password = st.text_input("Contraseña de Administrador", type="password")
    es_admin = password == st.secrets.get("ADMIN_PASSWORD", "admin123")
    
    if not es_admin:
        st.markdown("---")
        # Si ya hay una sesión de conductor activa, mostramos botón de cerrar
        if "doc_actual" in st.session_state and st.session_state.doc_actual:
            st.success("✅ Sesión de conductor activa")
            st.button("Cerrar Sesión (Cambiar Conductor)", on_click=cerrar_sesion)
        else:
            rol = st.selectbox("Seleccione su Coordinador", ["Seleccione...", "Coordinador RCN", "Coordinador Multi-Cliente"])
            if rol == "Coordinador RCN": st.session_state.rol = "rcn"
            elif rol == "Coordinador Multi-Cliente": st.session_state.rol = "multi"
            else: st.session_state.rol = None

# ==========================================
# VISTA 1: MODO ADMINISTRADOR
# ==========================================
if es_admin:
    st.title("📊 Panel de Analítica de Transporte")
    tab_dashboard, tab_config = st.tabs(["📈 Análisis Operativo y Fatiga", "⚙️ Bases de Datos"])
    
    with tab_dashboard:
        try:
            with st.spinner("Calculando..."):
                df_raw = obtener_todos_los_datos()
            if df_raw.empty:
                st.info("No hay registros aún.")
            else:
                df_ciclos = calcular_metricas_transporte(df_raw)
                if df_ciclos.empty:
                    st.warning("No hay ciclos completos.")
                else:
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("KM Totales", f"{df_ciclos['KM_Totales'].sum():,.1f} km")
                    c2.metric("KM Servicio", f"{df_ciclos['KM_Servicio'].sum():,.1f} km")
                    c3.metric("KM Operativos", f"{df_ciclos['KM_Operativos'].sum():,.1f} km")
                    c4.metric("Horas Totales", f"{df_ciclos['Horas_Totales_Jornada'].sum():,.1f} h")
                    
                    st.markdown("---")
                    st.subheader("Detalle de Servicios y Control de Fatiga")
                    
                    def resaltar_fatiga(val):
                        color = 'background-color: #ffcccc; color: #cc0000; font-weight: bold;' if val == "⚠️ EXCEDE 12 HORAS" else ''
                        return color

                    st.dataframe(
                        df_ciclos.style.applymap(resaltar_fatiga, subset=['Alerta_Fatiga']), 
                        use_container_width=True,
                        column_config={"Link_Mapa": st.column_config.LinkColumn("Ubicación GPS")}
                    )
                    
                    buffer = io.BytesIO()
                    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                        df_ciclos.to_excel(writer, index=False, sheet_name='Analisis_Fatiga')
                        df_raw.to_excel(writer, index=False, sheet_name='Crudos')
                    st.download_button("📥 Descargar Excel", buffer.getvalue(), f"Reporte_{date.today()}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")
        except Exception as e:
            st.error(f"🚨 Error: {str(e)}")

    with tab_config:
        st.subheader("Administrar Bases de Datos")
        t1, t2, t3 = st.tabs(["Conductores", "Clientes", "Placas"])
        with t1:
            with st.form("f_c"):
                n = st.text_input("Nombre").upper(); d = st.text_input("Documento")
                if st.form_submit_button("Guardar"):
                    lista_conductores.append({"nombre": n, "documento": d}); guardar_config("config/conductores.json", lista_conductores); st.success("Guardado")
            st.dataframe(pd.DataFrame(lista_conductores), use_container_width=True)
        with t2:
            with st.form("f_cli"):
                c = st.text_input("Cliente").upper()
                if st.form_submit_button("Guardar"):
                    lista_clientes.append(c); guardar_config("config/clientes.json", lista_clientes); st.success("Guardado")
            st.dataframe(pd.DataFrame(lista_clientes, columns=["Cliente"]), use_container_width=True)
        with t3:
            with st.form("f_p"):
                p = st.text_input("Placa").upper()
                if st.form_submit_button("Guardar"):
                    lista_placas.append(p); guardar_config("config/placas.json", lista_placas); st.success("Guardado")
            st.dataframe(pd.DataFrame(lista_placas, columns=["Placa"]), use_container_width=True)

# ==========================================
# VISTA 2: MODO CONDUCTOR
# ==========================================
else:
    coords_gps = obtener_datos_tiempo_real()

    def selector_placa(key_prefix):
        if not lista_placas: return st.text_input("Placa *", key=f"{key_prefix}_placa").upper()
        else: return st.selectbox("Placa *", lista_placas, key=f"{key_prefix}_placa")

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

    def procesar_envio(tipo, datos, archivos, nombre_carpeta=None):
        try:
            datos["gps"] = coords_gps
            datos["hora_envio"] = datetime.now().strftime("%H:%M:%S")
            with st.spinner("Guardando..."):
                guardar_envio(tipo, datos, archivos, nombre_carpeta)
            st.success(f"✅ Guardado. Hora registrada: {datos['hora_envio']}")
        except Exception as e:
            st.error(f"❌ Error: {e}")

    # Lógica para identificar al conductor actual
    conductor = None
    doc_actual = st.session_state.get("doc_actual", "")
    
    if doc_actual:
        conductor = next((c["nombre"] for c in lista_conductores if c["documento"] == doc_actual.strip()), None)

    # --- FORMULARIO RCN ---
    if st.session_state.get("rol") == "rcn":
        st.title("🚗 Bitácora RCN")
        st.caption(f"Ubicación actual: {coords_gps}")
        
        if not conductor:
            doc_input = st.text_input("Ingrese su Cédula para iniciar *", key="rcn_login")
            if st.button("Ingresar"):
                if doc_input:
                    c_name = next((c["nombre"] for c in lista_conductores if c["documento"] == doc_input.strip()), None)
                    if c_name:
                        guardar_sesion(doc_input)
                        st.rerun()
                    else:
                        st.error("❌ Cédula no encontrada.")
        else:
            st.success(f"Conductor: {conductor} ({doc_actual})")
            tabs_rcn = st.tabs(["1. Inicio RCN", "2. Fin RCN"])
            
            with tabs_rcn[0]:
                st.subheader("Datos de Salida")
                placa = selector_placa("rcn")
                ceco = st.text_input("CeCo *")
                num_servicio = st.text_input("N° de Servicio *")
                proyecto = st.text_input("Nombre del Proyecto *")
                
                col_o, col_d = st.columns(2)
                origen = col_o.text_input("Origen *").upper()
                destino = col_d.text_input("Destino *").upper()
                
                tipo_servicio = st.selectbox("Tipo de Servicio", ["URBANO", "PERIFERIA", "AMBOS"])
                adicional = st.radio("¿Servicio Adicional?", ["NO", "SI"])
                km_inicio = st.number_input("Kilometraje Inicial *", min_value=0.0, step=1.0, key="rcn_km_ini")
                foto = st.camera_input("Fotografía de la Planilla *", key="cam_rcn")
                
                if st.button("Enviar Registro de Inicio"):
                    if not foto or not origen or not destino: st.error("Faltan campos.")
                    else:
                        datos = {
                            "conductor": conductor, "documento": doc_actual, "placa": placa, "ceco": ceco,
                            "num_servicio": num_servicio, "proyecto": proyecto, "origen": origen, "destino": destino,
                            "tipo_servicio": tipo_servicio, "servicio_adicional": adicional, 
                            "kilometraje": km_inicio, "fecha_envio": str(date.today())
                        }
                        procesar_envio("inicio_operativo", datos, [preparar_archivo(foto)], nombre_carpeta=f"RCN_{num_servicio}")
                        
            with tabs_rcn[1]:
                st.subheader("Datos de Cierre")
                obs = st.text_area("Observaciones Finales")
                km_fin = st.number_input("Kilometraje Final *", min_value=0.0, step=1.0, key="rcn_km_fin")
                foto_fin = st.camera_input("Fotografía Odómetro Final *", key="cam_rcn_fin")
                
                if st.button("Cerrar Jornada RCN"):
                    if not foto_fin: st.error("Falta la foto final.")
                    else:
                        datos = {"conductor": conductor, "documento": doc_actual, "placa": placa, "kilometraje": km_fin, "sugerencias": obs, "fecha_envio": str(date.today())}
                        procesar_envio("cierre_jornada", datos, [preparar_archivo(foto_fin)], nombre_carpeta=f"RCN_{num_servicio}")

    # --- FORMULARIO MULTI-CLIENTE ---
    elif st.session_state.get("rol") == "multi":
        st.title("🚗 Bitácora Multi-Cliente")
        st.caption(f"Ubicación actual: {coords_gps}")
        
        if not conductor:
            doc_input = st.text_input("Ingrese su Cédula para iniciar *", key="multi_login")
            if st.button("Ingresar"):
                if doc_input:
                    c_name = next((c["nombre"] for c in lista_conductores if c["documento"] == doc_input.strip()), None)
                    if c_name:
                        guardar_sesion(doc_input)
                        st.rerun()
                    else:
                        st.error("❌ Cédula no encontrada.")
        else:
            st.success(f"Conductor: {conductor} ({doc_actual})")
            
            if "remesa_actual" not in st.session_state: st.session_state.remesa_actual = ""
            tabs = st.tabs(["1. Datos", "2. Inicio Operativo", "3. Inicio Servicio", "4. Fin Servicio", "5. Cierre"])

            with tabs[0]:
                st.subheader("1. Datos del Conductor y Ruta")
                placa = selector_placa("m1")
                cliente = st.selectbox("Cliente *", lista_clientes, key="m1_cliente")
                remesa = st.text_input("N° Remesa *", key="m1_remesa")
                orden = st.text_input("N° Orden *", key="m1_orden")
                viaje = st.text_input("N° Viaje", key="m1_viaje")
                
                col_o, col_d = st.columns(2)
                origen = col_o.text_input("Origen *").upper()
                destino = col_d.text_input("Destino *").upper()
                
                if st.button("Guardar Datos y Continuar"):
                    st.session_state.remesa_actual = remesa
                    st.success("Datos guardados.")

            with tabs[1]:
                st.subheader("2. Inicio Operativo (Salida de Base)")
                km = st.number_input("Kilometraje de Salida *", min_value=0.0, step=1.0, key="m2_km")
                foto = st.camera_input("Foto Odómetro *", key="cam_m2")
                sug = st.text_area("Observaciones", key="m2_sug")
                if st.button("Registrar Salida"):
                    if not foto: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": doc_actual, "placa": placa, "cliente": cliente, "n_remesa": st.session_state.remesa_actual, "origen": origen, "destino": destino, "kilometraje": km, "sugerencias": sug, "fecha_envio": str(date.today())}
                        procesar_envio("inicio_operativo", datos, [preparar_archivo(foto)], nombre_carpeta=f"REMESA_{st.session_state.remesa_actual}")

            with tabs[2]:
                st.subheader("3. Inicio del Servicio")
                km3 = st.number_input("Kilometraje *", min_value=0.0, step=1.0, key="m3_km")
                foto3 = st.camera_input("Foto Odómetro *", key="cam_m3")
                if st.button("Iniciar Servicio"):
                    if not foto3: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": doc_actual, "placa": placa, "cliente": cliente, "n_remesa": st.session_state.remesa_actual, "origen": origen, "destino": destino, "kilometraje": km3, "fecha_envio": str(date.today())}
                        procesar_envio("inicio_servicio", datos, [preparar_archivo(foto3)], nombre_carpeta=f"REMESA_{st.session_state.remesa_actual}")

            with tabs[3]:
                st.subheader("4. Finalización del Servicio")
                km4 = st.number_input("Kilometraje *", min_value=0.0, step=1.0, key="m4_km")
                foto_odo = st.camera_input("Foto Odómetro *", key="cam_m4")
                pdf = st.file_uploader("Planilla PDF *", type=["pdf"], key="m4_pdf")
                if st.button("Finalizar Servicio"):
                    if not foto_odo or not pdf: st.error("Faltan archivos.")
                    else:
                        datos = {"conductor": conductor, "documento": doc_actual, "placa": placa, "cliente": cliente, "n_remesa": st.session_state.remesa_actual, "origen": origen, "destino": destino, "kilometraje": km4, "fecha_envio": str(date.today())}
                        procesar_envio("fin_servicio", datos, [preparar_archivo(foto_odo), preparar_archivo(pdf)], nombre_carpeta=f"REMESA_{st.session_state.remesa_actual}_{cliente}")

            with tabs[4]:
                st.subheader("5. Cierre Operativo")
                obs = st.text_area("Observaciones Finales", key="m5_obs")
                km5 = st.number_input("Kilometraje Final *", min_value=0.0, step=1.0, key="m5_km")
                foto5 = st.camera_input("Foto Odómetro *", key="cam_m5")
                if st.button("Cerrar Jornada"):
                    if not foto5: st.error("Falta foto.")
                    else:
                        datos = {"conductor": conductor, "documento": doc_actual, "placa": placa, "cliente": cliente, "n_remesa": st.session_state.remesa_actual, "origen": origen, "destino": destino, "kilometraje": km5, "sugerencias": obs, "fecha_envio": str(date.today())}
                        procesar_envio("cierre_jornada", datos, [preparar_archivo(foto5)], nombre_carpeta=f"REMESA_{st.session_state.remesa_actual}")
                    
    else:
        st.info("👈 Por favor, seleccione su coordinador en el menú de la izquierda.")
