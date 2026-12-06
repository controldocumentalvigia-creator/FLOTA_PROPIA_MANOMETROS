import streamlit as st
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

@st.cache_data(ttl=10) # Caché corto para que actualice rápido
def obtener_lista_config(ruta_archivo):
    try:
        repo = _repo()
        file = repo.get_contents(ruta_archivo)
        return json.loads(file.decoded_content.decode("utf-8"))
    except Exception:
        return []

# NUEVA FUNCIÓN: Para guardar los cambios en los JSON de configuración
def guardar_config(ruta_archivo, datos):
    repo = _repo()
    try:
        file = repo.get_contents(ruta_archivo)
        sha = file.sha
        repo.update_file(
            path=ruta_archivo, 
            message=f"Actualizar config {ruta_archivo}", 
            content=json.dumps(datos, ensure_ascii=False, indent=2), 
            sha=sha, branch="main"
        )
    except GithubException as e:
        # Si el archivo no existe, lo crea
        if e.status == 404:
            repo.create_file(
                path=ruta_archivo, 
                message=f"Crear config {ruta_archivo}", 
                content=json.dumps(datos, ensure_ascii=False, indent=2), 
                branch="main"
            )
    st.cache_data.clear() # Limpiamos caché para que se vea reflejado de inmediato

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

def calcular_metricas(df):
    if df.empty: return pd.DataFrame()
    df['datetime'] = pd.to_datetime(df['fecha_envio'] + ' ' + df['hora_envio'])
    df['kilometraje'] = pd.to_numeric(df['kilometraje'], errors='coerce')

    resumen = df.groupby(['conductor', 'fecha_envio']).agg(
        KM_Inicial=('kilometraje', 'min'),
        KM_Final=('kilometraje', 'max'),
        Hora_Inicio=('datetime', 'min'),
        Hora_Fin=('datetime', 'max')
    ).reset_index()

    resumen['Total_KMs'] = resumen['KM_Final'] - resumen['KM_Inicial']
    resumen['Horas_Jornada'] = (resumen['Hora_Fin'] - resumen['Hora_Inicio']).dt.total_seconds() / 3600

    horas_trabajadas = []
    for _, row in resumen.iterrows():
        df_dia = df[(df['conductor'] == row['conductor']) & (df['fecha_envio'] == row['fecha_envio'])].sort_values('datetime')
        inicios = df_dia[df_dia['_tipo'] == 'inicio_servicio']['datetime'].tolist()
        fines = df_dia[df_dia['_tipo'] == 'fin_servicio']['datetime'].tolist()
        
        total_horas = sum((fines[i] - inicios[i]).total_seconds() / 3600 for i in range(min(len(inicios), len(fines))))
        horas_trabajadas.append(total_horas)

    resumen['Horas_Trabajadas'] = horas_trabajadas
    resumen['Horas_Disponibles'] = resumen['Horas_Jornada'] - resumen['Horas_Trabajadas']
    
    resumen = resumen[['conductor', 'fecha_envio', 'Total_KMs', 'Horas_Trabajadas', 'Horas_Disponibles', 'Horas_Jornada']]
    for col in ['Total_KMs', 'Horas_Trabajadas', 'Horas_Disponibles', 'Horas_Jornada']:
        resumen[col] = resumen[col].fillna(0).round(2)
    return resumen

# ==========================================
# CONFIGURACIÓN DE LA PÁGINA
# ==========================================
st.set_page_config(page_title="Bitácora Conductor", page_icon="🚗", layout="centered")
st.markdown("<style>.stButton button { width: 100%; font-size: 18px; padding: 14px; background-color: #1976D2; color: white; }</style>", unsafe_allow_html=True)

# Cargar listas
lista_conductores = obtener_lista_config("config/conductores.json")
nombres_conductores = [c["nombre"] for c in lista_conductores] if lista_conductores else ["Error: Falta config/conductores.json"]
lista_clientes = obtener_lista_config("config/clientes.json") or ["Error: Falta config/clientes.json"]
lista_placas = obtener_lista_config("config/placas.json") or []

# --- MENÚ LATERAL (ADMIN Y ROLES) ---
with st.sidebar:
    st.header("⚙️ Menú")
    password = st.text_input("Contraseña de Administrador", type="password")
    es_admin = password == st.secrets.get("ADMIN_PASSWORD", "admin123")
    
    if not es_admin:
        st.markdown("---")
        rol = st.selectbox("Seleccione su Coordinador", ["Seleccione...", "Coordinador RCN", "Coordinador Multi-Cliente"])
        if rol == "Coordinador RCN":
            st.session_state.rol = "rcn"
        elif rol == "Coordinador Multi-Cliente":
            st.session_state.rol = "multi"
        else:
            st.session_state.rol = None

# ==========================================
# VISTA 1: MODO ADMINISTRADOR (PANEL Y CONFIGURACIÓN)
# ==========================================
if es_admin:
    st.title("📊 Panel de Administración")
    
    tab_dashboard, tab_config = st.tabs(["📈 Dashboard y Reportes", "⚙️ Administrar Bases de Datos"])
    
    # --- PESTAÑA DE DASHBOARD ---
    with tab_dashboard:
        try:
            with st.spinner("Conectando con GitHub y calculando métricas..."):
                repo_test = _repo()
                st.success(f"✅ Conectado al repositorio: {repo_test.full_name}")
                
                df = obtener_todos_los_datos()
            
            if df.empty:
                st.info("El sistema está listo. Aún no hay registros de conductores.")
            else:
                df_resumen = calcular_metricas(df)
                
                col1, col2, col3 = st.columns(3)
                col1.metric("KMs Totales", f"{df_resumen['Total_KMs'].sum():,.1f} km")
                col2.metric("Hrs Trabajadas", f"{df_resumen['Horas_Trabajadas'].sum():,.1f} h")
                col3.metric("Hrs Disponibles", f"{df_resumen['Horas_Disponibles'].sum():,.1f} h")
                
                st.markdown("---")
                st.subheader("Resumen por Conductor y Día")
                st.dataframe(df_resumen.sort_values(by="fecha_envio", ascending=False), use_container_width=True)
                
                buffer = io.BytesIO()
                with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                    df_resumen.to_excel(writer, index=False, sheet_name='Resumen')
                    df.to_excel(writer, index=False, sheet_name='Datos_Crudos')
                
                st.download_button("📥 Descargar Reporte en Excel", buffer.getvalue(), f"Reporte_Flota_{date.today()}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")
                
        except Exception as e:
            st.error(f"🚨 Error de GitHub: {str(e)}")

    # --- PESTAÑA DE CONFIGURACIÓN (CRUD) ---
    with tab_config:
        st.subheader("Administrar Bases de Datos")
        st.write("Agrega nuevos registros y guarda para que se actualicen en la App.")
        
        t_config1, t_config2, t_config3 = st.tabs(["👥 Conductores", "🏢 Clientes", "🚛 Placas"])
        
        # 1. CONFIGURAR CONDUCTORES
        with t_config1:
            with st.form("form_conductor"):
                nuevo_nombre = st.text_input("Nombre completo del nuevo conductor").upper()
                nuevo_doc = st.text_input("Número de documento")
                btn_guardar_cond = st.form_submit_button("Guardar Conductor")
                
                if btn_guardar_cond:
                    if nuevo_nombre and nuevo_doc:
                        if any(c["documento"] == nuevo_doc for c in lista_conductores):
                            st.warning("Este número de documento ya existe.")
                        else:
                            lista_conductores.append({"nombre": nuevo_nombre, "documento": nuevo_doc})
                            guardar_config("config/conductores.json", lista_conductores)
                            st.success(f"Conductor {nuevo_nombre} guardado exitosamente.")
                    else:
                        st.error("Por favor llena todos los campos.")
            
            st.write("**Conductores actuales:**")
            st.dataframe(pd.DataFrame(lista_conductores), use_container_width=True)

        # 2. CONFIGURAR CLIENTES
        with t_config2:
            with st.form("form_cliente"):
                nuevo_cliente = st.text_input("Nombre del nuevo cliente").upper()
                btn_guardar_cli = st.form_submit_button("Guardar Cliente")
                
                if btn_guardar_cli:
                    if nuevo_cliente:
                        if nuevo_cliente in lista_clientes:
                            st.warning("Este cliente ya existe.")
                        else:
                            lista_clientes.append(nuevo_cliente)
                            guardar_config("config/clientes.json", lista_clientes)
                            st.success(f"Cliente {nuevo_cliente} guardado exitosamente.")
                    else:
                        st.error("Escribe el nombre del cliente.")
            
            st.write("**Clientes actuales:**")
            st.dataframe(pd.DataFrame(lista_clientes, columns=["Nombre Cliente"]), use_container_width=True)

        # 3. CONFIGURAR PLACAS
        with t_config3:
            with st.form("form_placa"):
                nueva_placa = st.text_input("Nueva Placa").upper()
                btn_guardar_placa = st.form_submit_button("Guardar Placa")
                
                if btn_guardar_placa:
                    if nueva_placa:
                        if nueva_placa in lista_placas:
                            st.warning("Esta placa ya está registrada.")
                        else:
                            lista_placas.append(nueva_placa)
                            guardar_config("config/placas.json", lista_placas)
                            st.success(f"Placa {nueva_placa} guardada exitosamente.")
                    else:
                        st.error("Escribe la placa.")
            
            st.write("**Placas actuales:**")
            if lista_placas:
                st.dataframe(pd.DataFrame(lista_placas, columns=["Placa"]), use_container_width=True)
            else:
                st.info("Aún no hay placas registradas.")

# ==========================================
# VISTA 2: MODO CONDUCTOR (Formularios)
# ==========================================
else:
    # Funciones auxiliares
    def selector_conductor(key_prefix):
        nombre_sel = st.selectbox("Nombre del Conductor *", nombres_conductores, key=f"{key_prefix}_cond")
        documento = next((c["documento"] for c in lista_conductores if c["nombre"] == nombre_sel), "")
        if documento:
            st.text_input("Documento de Identidad", value=documento, disabled=True, key=f"{key_prefix}_doc")
        return nombre_sel, documento

    def selector_placa(key_prefix):
        if not lista_placas:
            return st.text_input("Placa * (Escribe la placa manualmente)", key=f"{key_prefix}_placa").upper()
        else:
            return st.selectbox("Placa del Vehículo *", lista_placas, key=f"{key_prefix}_placa")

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
            with st.spinner("Guardando datos y organizando archivos en GitHub..."):
                envio_id = guardar_envio(tipo, datos, archivos, nombre_carpeta)
            st.success(f"✅ Registro guardado. ID: `{envio_id}`")
            st.balloons()
        except Exception as e:
            st.error(f"❌ Error al guardar: {e}")

    # --- FORMULARIO RCN (Coordinador 1) ---
    if st.session_state.get("rol") == "rcn":
        st.title("🚗 Bitácora RCN")
        conductor, documento = selector_conductor("rcn")
        placa = selector_placa("rcn")
        ceco = st.text_input("CeCo *")
        num_servicio = st.text_input("N° de Servicio *")
        proyecto = st.text_input("Nombre del Proyecto *")
        tipo_servicio = st.selectbox("Tipo de Servicio", ["URBANO", "PERIFERIA", "AMBOS"])
        col1, col2 = st.columns(2)
        hora_inicio = col1.time_input("Hora de Inicio")
        hora_fin = col2.time_input("Hora Fin")
        
        st.markdown("---")
        adicional = st.radio("¿Servicio Adicional?", ["NO", "SI"])
        if adicional == "SI":
            col3, col4 = st.columns(2)
            hora_add_inicio = col3.time_input("Hora Inicio Adicional")
            hora_add_fin = col4.time_input("Hora Fin Adicional")
        else:
            hora_add_inicio, hora_add_fin = None, None
            
        foto = st.camera_input("Fotografía de la Planilla *")
        
        if st.button("Enviar Registro RCN"):
            if not foto:
                st.error("Falta la foto.")
            else:
                datos = {
                    "conductor": conductor, "documento": documento, "placa": placa, "ceco": ceco,
                    "num_servicio": num_servicio, "proyecto": proyecto, "tipo_servicio": tipo_servicio,
                    "hora_inicio": str(hora_inicio), "hora_fin": str(hora_fin),
                    "servicio_adicional": adicional, "hora_add_inicio": str(hora_add_inicio) if adicional=="SI" else "",
                    "hora_add_fin": str(hora_add_fin) if adicional=="SI" else "",
                    "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")
                }
                procesar_envio("rcn_servicio", datos, [preparar_archivo(foto)], nombre_carpeta=f"RCN_{num_servicio}")

    # --- FORMULARIO MULTI-CLIENTE (Coordinador 2) ---
    elif st.session_state.get("rol") == "multi":
        st.title("🚗 Bitácora Multi-Cliente")
        tabs = st.tabs(["1. Datos", "2. Inicio Operativo", "3. Inicio Servicio", "4. Fin Servicio", "5. Cierre"])
        
        if "remesa_actual" not in st.session_state: st.session_state.remesa_actual = ""
        if "cliente_actual" not in st.session_state: st.session_state.cliente_actual = ""

        # Pestaña 1
        with tabs[0]:
            st.subheader("1. Datos del Conductor y Vehículo")
            conductor, documento = selector_conductor("m1")
            placa = selector_placa("m1")
            cliente = st.selectbox("Cliente *", lista_clientes, key="m1_cliente")
            remesa = st.text_input("N° Remesa *", key="m1_remesa")
            orden = st.text_input("N° Orden *", key="m1_orden")
            viaje = st.text_input("N° Viaje", key="m1_viaje")
            
            if st.button("Guardar Datos Básicos"):
                st.session_state.remesa_actual = remesa
                st.session_state.cliente_actual = cliente
                st.success("Datos guardados. Puede pasar a la pestaña 2.")

        # Pestaña 2
        with tabs[1]:
            st.subheader("2. Inicio Operativo")
            km = st.number_input("Kilometraje del vehículo *", min_value=0.0, step=1.0, format="%.1f", key="m2_km")
            foto = st.camera_input("Fotografía del odómetro *", key="m2_foto")
            sugerencias = st.text_area("Sugerencias", key="m2_sug")
            
            if st.button("Enviar Inicio Operativo"):
                if not foto: st.error("Falta la foto.")
                else:
                    datos = {"conductor": conductor, "documento": documento, "placa": placa, "kilometraje": km, "sugerencias": sugerencias, "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")}
                    procesar_envio("inicio_operativo", datos, [preparar_archivo(foto)], nombre_carpeta=f"REMESA_{st.session_state.remesa_actual}")

        # Pestaña 3
        with tabs[2]:
            st.subheader("3. Inicio del Servicio")
            km3 = st.number_input("Kilometraje del vehículo *", min_value=0.0, step=1.0, format="%.1f", key="m3_km")
            foto3 = st.camera_input("Fotografía del odómetro *", key="m3_foto")
            sugerencias3 = st.text_area("Sugerencias", key="m3_sug")
            
            if st.button("Enviar Inicio Servicio"):
                if not foto3: st.error("Falta la foto.")
                else:
                    datos = {"conductor": conductor, "documento": documento, "placa": placa, "kilometraje": km3, "sugerencias": sugerencias3, "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")}
                    procesar_envio("inicio_servicio", datos, [preparar_archivo(foto3)], nombre_carpeta=f"REMESA_{st.session_state.remesa_actual}")

        # Pestaña 4
        with tabs[3]:
            st.subheader("4. Finalización del Servicio")
            km4 = st.number_input("Kilometraje del vehículo *", min_value=0.0, step=1.0, format="%.1f", key="m4_km")
            foto_odo = st.camera_input("Fotografía del odómetro *", key="m4_foto")
            pdf_planilla = st.file_uploader("PDF Planillas *", type=["pdf"], key="m4_pdf")
            
            if st.button("Enviar Fin de Servicio"):
                if not foto_odo or not pdf_planilla: st.error("Faltan archivos obligatorios.")
                else:
                    datos = {"conductor": conductor, "documento": documento, "placa": placa, "kilometraje": km4, "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")}
                    archivos = [preparar_archivo(foto_odo), preparar_archivo(pdf_planilla)]
                    procesar_envio("fin_servicio", datos, archivos, nombre_carpeta=f"REMESA_{st.session_state.remesa_actual}_{st.session_state.cliente_actual}")

        # Pestaña 5
        with tabs[4]:
            st.subheader("5. Cierre de Jornada / Operativo")
            km5 = st.number_input("Kilometraje del vehículo *", min_value=0.0, step=1.0, format="%.1f", key="m5_km")
            foto5 = st.camera_input("Fotografía del odómetro *", key="m5_foto")
            obs = st.text_area("Observaciones finales", key="m5_obs")
            
            if st.button("Enviar Cierre"):
                if not foto5: st.error("Falta la foto.")
                else:
                    datos = {"conductor": conductor, "documento": documento, "placa": placa, "kilometraje": km5, "sugerencias": obs, "fecha_envio": str(date.today()), "hora_envio": datetime.now().strftime("%H:%M:%S")}
                    procesar_envio("cierre_jornada", datos, [preparar_archivo(foto5)], nombre_carpeta=f"REMESA_{st.session_state.remesa_actual}")
                    
    else:
        st.info("👈 Por favor, seleccione su coordinador en el menú de la izquierda para comenzar.")
