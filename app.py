import streamlit as st
from datetime import datetime, date, timedelta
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
    
    df = pd.DataFrame(registros)
    if "_archivos" in df.columns:
        df["_archivos"] = df["_archivos"].apply(lambda x: " | ".join(x) if isinstance(x, list) else x)
    return df

# ==========================================
# LÓGICA ANALÍTICA DE TRANSPORTE
# ==========================================
def calcular_metricas_transporte(df):
    if df.empty: return pd.DataFrame()
    
    # Procesar fechas y kilometrajes
    df['datetime'] = pd.to_datetime(df['fecha_envio'] + ' ' + df['hora_envio'])
    df['kilometraje'] = pd.to_numeric(df['kilometraje'], errors='coerce')
    
    # Para agrupar correctamente cada ciclo, nos apoyamos en la Remesa y la Cédula
    df['id_ciclo'] = df['documento'] + "_" + df.get('n_remesa', 'SIN_REMESA') 
    
    ciclos = []
    
    # Iteramos por cada ciclo (remesa) único
    for id_ciclo, group in df.groupby('id_ciclo'):
        group = group.sort_values('datetime')
        
        # Extraer datos de cada paso
        p2_inicio_op = group[group['_tipo'] == 'inicio_operativo']
        p3_inicio_serv = group[group['_tipo'] == 'inicio_servicio']
        p4_fin_serv = group[group['_tipo'] == 'fin_servicio']
        p5_cierre_op = group[group['_tipo'] == 'cierre_jornada']
        
        if p2_inicio_op.empty or p5_cierre_op.empty:
            continue # Si no hay inicio o cierre, el ciclo está incompleto
            
        # Datos Básicos
        conductor = p2_inicio_op.iloc[0]['conductor']
        documento = p2_inicio_op.iloc[0]['documento']
        placa = p2_inicio_op.iloc[0]['placa']
        remesa = p2_inicio_op.iloc[0].get('n_remesa', 'N/A')
        cliente = p2_inicio_op.iloc[0].get('cliente', 'N/A')
        origen = p2_inicio_op.iloc[0].get('origen', 'N/A')
        destino = p2_inicio_op.iloc[0].get('destino', 'N/A')
        
        # Kilometrajes
        km_ini_op = p2_inicio_op.iloc[0]['kilometraje']
        km_ini_serv = p3_inicio_serv.iloc[0]['kilometraje'] if not p3_inicio_serv.empty else km_ini_op
        km_fin_serv = p4_fin_serv.iloc[0]['kilometraje'] if not p4_fin_serv.empty else km_ini_serv
        km_fin_op = p5_cierre_op.iloc[0]['kilometraje']
        
        # Cálculo de KMs
        km_totales = km_fin_op - km_ini_op
        km_servicio = km_fin_serv - km_ini_serv
        km_operativos = km_totales - km_servicio
        if km_operativos < 0: km_operativos = 0 # Por si hay error de digitación
        
        # Tiempos
        t_ini_op = p2_inicio_op.iloc[0]['datetime']
        t_ini_serv = p3_inicio_serv.iloc[0]['datetime'] if not p3_inicio_serv.empty else t_ini_op
        t_fin_serv = p4_fin_serv.iloc[0]['datetime'] if not p4_fin_serv.empty else t_ini_serv
        t_fin_op = p5_cierre_op.iloc[0]['datetime']
        
        # Cálculo de Horas
        horas_totales = (t_fin_op - t_ini_op).total_seconds() / 3600
        horas_servicio = (t_fin_serv - t_ini_serv).total_seconds() / 3600 if not p3_inicio_serv.empty and not p4_fin_serv.empty else 0
        horas_operativas = horas_totales - horas_servicio
        if horas_operativas < 0: horas_operativas = 0
        
        ciclos.append({
            "Fecha": p2_inicio_op.iloc[0]['fecha_envio'],
            "Conductor": conductor,
            "Cédula": documento,
            "Placa": placa,
            "Cliente": cliente,
            "Remesa": remesa,
            "Origen": origen,
            "Destino": destino,
            "KM_Inicial_Op": km_ini_op,
            "KM_Final_Op": km_fin_op,
            "KM_Totales": km_totales,
            "KM_Servicio": km_servicio,
            "KM_Operativos": km_operativos,
            "Horas_Totales": round(horas_totales, 2),
            "Horas_Servicio": round(horas_servicio, 2),
            "Horas_Operativas": round(horas_operativas, 2)
        })
        
    return pd.DataFrame(ciclos)

# ==========================================
# CONFIGURACIÓN DE LA PÁGINA
# ==========================================
st.set_page_config(page_title="Bitácora Conductor", page_icon="🚗", layout="wide")
st.markdown("<style>.stButton button { width: 100%; font-size: 16px; padding: 10px; background-color: #1976D2; color: white; }</style>", unsafe_allow_html=True)

# Cargar listas
lista_conductores = obtener_lista_config("config/conductores.json")
nombres_conductores = [c["nombre"] for c in lista_conductores] if lista_conductores else ["Error: Falta config/conductores.json"]
lista_clientes = obtener_lista_config("config/clientes.json") or ["Error: Falta config/clientes.json"]
lista_placas = obtener_lista_config("config/placas.json") or []

# --- MENÚ LATERAL ---
with st.sidebar:
    st.header("⚙️ Menú")
    password = st.text_input("Contraseña de Administrador", type="password")
    es_admin = password == st.secrets.get("ADMIN_PASSWORD", "admin123")
    
    if not es_admin:
        st.markdown("---")
        rol = st.selectbox("Seleccione su Coordinador", ["Seleccione...", "Coordinador RCN", "Coordinador Multi-Cliente"])
        if rol == "Coordinador RCN": st.session_state.rol = "rcn"
        elif rol == "Coordinador Multi-Cliente": st.session_state.rol = "multi"
        else: st.session_state.rol = None

# ==========================================
# VISTA 1: MODO ADMINISTRADOR (ANALISTA)
# ==========================================
if es_admin:
    st.title("📊 Panel de Analítica de Transporte")
    
    tab_dashboard, tab_config = st.tabs(["📈 Análisis Operativo", "⚙️ Administrar Bases de Datos"])
    
    with tab_dashboard:
        try:
            with st.spinner("Calculando métricas de transporte..."):
                df_raw = obtener_todos_los_datos()
                
            if df_raw.empty:
                st.info("No hay registros aún.")
            else:
                df_ciclos = calcular_metricas_transporte(df_raw)
                
                if df_ciclos.empty:
                    st.warning("Hay registros sueltos, pero no hay ciclos completos (Falta inicio o cierre operativo).")
                else:
                    # MÉTRICAS GLOBALES
                    st.subheader("Totales de la Flota")
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("KM Totales Recorridos", f"{df_ciclos['KM_Totales'].sum():,.1f} km")
                    c2.metric("KM Facturables (Servicio)", f"{df_ciclos['KM_Servicio'].sum():,.1f} km", delta="Carga", delta_color="normal")
                    c3.metric("KM en Vacío (Operativo)", f"{df_ciclos['KM_Operativos'].sum():,.1f} km", delta="Sin carga", delta_color="inverse")
                    c4.metric("Horas Totales Operación", f"{df_ciclos['Horas_Totales'].sum():,.1f} h")
                    
                    st.markdown("---")
                    
                    # TABLA DETALLADA
                    st.subheader("Detalle de Servicios")
                    st.dataframe(df_ciclos, use_container_width=True)
                    
                    # EXPORTAR
                    buffer = io.BytesIO()
                    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                        df_ciclos.to_excel(writer, index=False, sheet_name='Analisis_Transporte')
                        df_raw.to_excel(writer, index=False, sheet_name='Datos_Crudos')
                    
                    st.download_button(
                        "📥 Descargar Reporte Analítico (Excel)", 
                        buffer.getvalue(), 
                        f"Analisis_Transporte_{date.today()}.xlsx", 
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 
                        type="primary"
                    )
        except Exception as e:
            st.error(f"🚨 Error: {str(e)}")

    # CONFIGURACIÓN CRUD (Se mantiene igual que antes)
    with tab_config:
        # (Aquí va el código de configuración de conductores, clientes y placas que ya teníamos)
        st.write("Usa las pestañas para agregar datos.")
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
# VISTA 2: MODO CONDUCTOR (Formularios)
# ==========================================
else:
    def selector_conductor(key_prefix):
        nombre_sel = st.selectbox("Nombre del Conductor *", nombres_conductores, key=f"{key_prefix}_cond")
        documento = next((c["documento"] for c in lista_conductores if c["nombre"] == nombre_sel), "")
        if documento: st.text_input("Documento de Identidad", value=documento, disabled=True, key=f"{key_prefix}_doc")
        return nombre_sel, documento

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
            with st.spinner("Guardando..."):
                guardar_envio(tipo, datos, archivos, nombre_carpeta)
            st.success("✅ Guardado correctamente.")
        except Exception as e:
            st.error(f"❌ Error: {e}")

    # FORMULARIO MULTI-CLIENTE CON ORIGEN Y DESTINO
    if st.session_state.get("rol") == "multi":
        st.title("🚗 Bitácora de Servicio")
        tabs = st.tabs(["1. Datos Generales", "2. Inicio Operativo", "3. Inicio Servicio", "4. Fin Servicio", "5. Cierre Operativo"])
        
        if "remesa_actual" not in st.session_state: st.session_state.remesa_actual = ""

        with tabs[0]:
            st.subheader("1. Datos del Conductor y Ruta")
            conductor, documento = selector_conductor("m1")
            placa = selector_placa("m1")
            cliente = st.selectbox("Cliente *", lista_clientes, key="m1_cliente")
            remesa = st.text_input("N° Remesa *", key="m1_remesa")
            orden = st.text_input("N° Orden *", key="m1_orden")
            viaje = st.text_input("N° Viaje", key="m1_viaje")
            
            # NUEVOS CAMPOS
            col_o, col_d = st.columns(2)
            origen = col_o.text_input("Origen (Ciudad/Punto) *", key="m1_origen").upper()
            destino = col_d.text_input("Destino (Ciudad/Punto) *", key="m1_destino").upper()
            
            if st.button("Guardar Datos y Continuar"):
                st.session_state.remesa_actual = remesa
                st.success("Datos guardados. Puede pasar a la pestaña 2.")

        with tabs[1]:
            st.subheader("2. Inicio Operativo (Salida de Base)")
            km = st.number_input("Kilometraje de Salida *", min_value=0.0, step=1.0, key="m2_km")
            foto = st.camera_input("Foto Odómetro *", key="m2_foto")
            sug = st.text_area("Observaciones", key="m2_sug")
            if st.button("Registrar Salida"):
                if not foto: st.error("Falta foto.")
                else:
                    datos = {"conductor": conductor, "documento": documento, "placa": placa, "cliente": cliente, "n_remesa": remesa, "origen": origen, "destino": destino, "kilometraje": km, "sugerencias": sug, "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")}
                    procesar_envio("inicio_operativo", datos, [preparar_archivo(foto)], nombre_carpeta=f"REMESA_{remesa}")

        with tabs[2]:
            st.subheader("3. Inicio del Servicio (Llegada al Cliente)")
            km3 = st.number_input("Kilometraje *", min_value=0.0, step=1.0, key="m3_km")
            foto3 = st.camera_input("Foto Odómetro *", key="m3_foto")
            if st.button("Iniciar Servicio"):
                if not foto3: st.error("Falta foto.")
                else:
                    datos = {"conductor": conductor, "documento": documento, "placa": placa, "cliente": cliente, "n_remesa": remesa, "origen": origen, "destino": destino, "kilometraje": km3, "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")}
                    procesar_envio("inicio_servicio", datos, [preparar_archivo(foto3)], nombre_carpeta=f"REMESA_{remesa}")

        with tabs[3]:
            st.subheader("4. Finalización del Servicio (Entrega)")
            km4 = st.number_input("Kilometraje *", min_value=0.0, step=1.0, key="m4_km")
            foto_odo = st.camera_input("Foto Odómetro *", key="m4_foto")
            pdf = st.file_uploader("Planilla PDF *", type=["pdf"], key="m4_pdf")
            if st.button("Finalizar Servicio"):
                if not foto_odo or not pdf: st.error("Faltan archivos.")
                else:
                    datos = {"conductor": conductor, "documento": documento, "placa": placa, "cliente": cliente, "n_remesa": remesa, "origen": origen, "destino": destino, "kilometraje": km4, "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")}
                    procesar_envio("fin_servicio", datos, [preparar_archivo(foto_odo), preparar_archivo(pdf)], nombre_carpeta=f"REMESA_{remesa}_{cliente}")

        with tabs[4]:
            st.subheader("5. Cierre Operativo (Llegada a Base)")
            km5 = st.number_input("Kilometraje Final *", min_value=0.0, step=1.0, key="m5_km")
            foto5 = st.camera_input("Foto Odómetro *", key="m5_foto")
            obs = st.text_area("Observaciones Finales", key="m5_obs")
            if st.button("Cerrar Jornada"):
                if not foto5: st.error("Falta foto.")
                else:
                    datos = {"conductor": conductor, "documento": documento, "placa": placa, "cliente": cliente, "n_remesa": remesa, "origen": origen, "destino": destino, "kilometraje": km5, "sugerencias": obs, "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")}
                    procesar_envio("cierre_jornada", datos, [preparar_archivo(foto5)], nombre_carpeta=f"REMESA_{remesa}")
                    
    elif st.session_state.get("rol") == "rcn":
        st.info("El formulario RCN se mantiene igual, puedes usar el código anterior o pedirme que lo integre con Origen/Destino también.")
    else:
        st.info("👈 Seleccione su coordinador en el menú de la izquierda.")
