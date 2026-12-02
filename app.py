"""
Sistema del Estudio — Demo Fase 1
Matriz del período, envíos, documentación, ficha del cliente y "mis pendientes".

Correr local:   streamlit run app.py
Login demo:     admin / adm1234  (se puede cambiar con st.secrets: ADMIN_USER / ADMIN_PASS)
Datos:          SQLite (estudio.db) con clientes de EJEMPLO. En Streamlit Cloud se reinicia sola.
"""

import hmac
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

TZ = ZoneInfo("America/Argentina/Buenos_Aires")
DB_PATH = Path(__file__).with_name("estudio.db")

# ---------------------------------------------------------------------------
# Estados (el ciclo de vida que sale de las columnas del Excel)
# ---------------------------------------------------------------------------
ESTADOS = [
    ("pend", "⬜ Pendiente"),
    ("doc", "📄 Falta doc."),
    ("proc", "🔄 En curso"),
    ("pres", "📨 Presentada"),
    ("pag", "💰 Pagada"),
    ("env", "✅ Enviada"),
]
LABEL = dict(ESTADOS)
CODE = {v: k for k, v in ESTADOS}
ORDEN = [c for c, _ in ESTADOS]
NA = "—"
LISTO = ("pres", "pag")  # listo para mandar al cliente

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def hoy() -> datetime:
    return datetime.now(TZ)


def periodo_label(p: str) -> str:
    y, m = p.split("-")
    return f"{MESES[int(m) - 1].capitalize()} {y}"


def periodos_disponibles() -> list[str]:
    d = hoy()
    out = []
    for delta in (-2, -1, 0, 1):
        m = d.month + delta
        y = d.year + (m - 1) // 12
        m = (m - 1) % 12 + 1
        out.append(f"{y}-{m:02d}")
    return out


# ---------------------------------------------------------------------------
# Base de datos
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY, nombre TEXT UNIQUE NOT NULL, rol TEXT NOT NULL  -- socio / empleado
);
CREATE TABLE IF NOT EXISTS clientes (
    id INTEGER PRIMARY KEY, cuit TEXT UNIQUE NOT NULL, razon_social TEXT NOT NULL,
    socio TEXT, responsable_id INTEGER REFERENCES usuarios(id),
    representante TEXT, cierre TEXT, particularidades TEXT DEFAULT '', activo INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS obligaciones (
    id INTEGER PRIMARY KEY, codigo TEXT UNIQUE NOT NULL, nombre TEXT NOT NULL, orden INTEGER
);
CREATE TABLE IF NOT EXISTS suscripciones (   -- la plantilla: cliente x obligación
    id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES clientes(id),
    obligacion_id INTEGER NOT NULL REFERENCES obligaciones(id),
    responsable_id INTEGER REFERENCES usuarios(id),  -- NULL = hereda del cliente
    datos_fijos TEXT DEFAULT '', activo INTEGER DEFAULT 1,
    UNIQUE (cliente_id, obligacion_id)
);
CREATE TABLE IF NOT EXISTS tareas (           -- la celda: suscripción x período
    id INTEGER PRIMARY KEY, suscripcion_id INTEGER NOT NULL REFERENCES suscripciones(id),
    periodo TEXT NOT NULL, estado TEXT NOT NULL DEFAULT 'pend',
    hecho_por TEXT, actualizado TEXT, obs TEXT DEFAULT '',
    UNIQUE (suscripcion_id, periodo)
);
CREATE TABLE IF NOT EXISTS envios (
    id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL, periodo TEXT NOT NULL,
    fecha TEXT NOT NULL, usuario TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS envio_items (
    envio_id INTEGER NOT NULL REFERENCES envios(id), tarea_id INTEGER NOT NULL REFERENCES tareas(id)
);
CREATE TABLE IF NOT EXISTS pedidos_doc (
    id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL, periodo TEXT NOT NULL,
    descripcion TEXT NOT NULL, estado TEXT NOT NULL DEFAULT 'pedido',  -- pedido / recordado / recibido
    fecha_pedido TEXT, fecha_recordado TEXT, fecha_recibido TEXT, recibido_por TEXT
);
CREATE TABLE IF NOT EXISTS historial (
    id INTEGER PRIMARY KEY, ts TEXT NOT NULL, usuario TEXT, cliente_id INTEGER, texto TEXT NOT NULL
);
"""


@st.cache_resource
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    if conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 0:
        seed(conn)
    return conn


def q(sql: str, params=()) -> list[sqlite3.Row]:
    return get_conn().execute(sql, params).fetchall()


def x(sql: str, params=()) -> int:
    conn = get_conn()
    cur = conn.execute(sql, params)
    conn.commit()
    return cur.lastrowid


def log(cliente_id, texto: str):
    x("INSERT INTO historial (ts, usuario, cliente_id, texto) VALUES (?,?,?,?)",
      (hoy().isoformat(timespec="minutes"), st.session_state.get("yo", "admin"), cliente_id, texto))


def seed(conn: sqlite3.Connection):
    """Datos de EJEMPLO. Clientes inventados."""
    c = conn.cursor()
    for nombre, rol in [("Leo", "empleado"), ("Juliana", "empleado"),
                        ("Esteban", "socio"), ("Matías", "socio")]:
        c.execute("INSERT INTO usuarios (nombre, rol) VALUES (?,?)", (nombre, rol))
    uid = {r["nombre"]: r["id"] for r in c.execute("SELECT id, nombre FROM usuarios")}

    obls = [("IVA", "IVA"), ("IIBB", "Ingresos Brutos"), ("SICORE", "SICORE"),
            ("SIRE", "SIRE-SUSS"), ("SeH", "Seguridad e Higiene"), ("Siradig", "Siradig"),
            ("CasasPart", "Casas Particulares"), ("VEPs", "Anticipos / VEPs")]
    for i, (cod, nom) in enumerate(obls):
        c.execute("INSERT INTO obligaciones (codigo, nombre, orden) VALUES (?,?,?)", (cod, nom, i))
    oid = {r["codigo"]: r["id"] for r in c.execute("SELECT id, codigo FROM obligaciones")}

    clientes = [
        ("30-00000001-1", "Clínica Sur SRL", "Esteban", "Leo",
         {"IVA": "pag", "IIBB": "pres", "SICORE": "env", "SeH": "env"}),
        ("30-00000002-2", "Consultora Atlas SRL", "Matías", "Leo",
         {"IVA": "proc", "IIBB": "pend"}),
        ("30-00000003-3", "Ferretería Del Plata SRL", "Compartido", "Juliana",
         {"IVA": "doc", "IIBB": "doc", "SICORE": "pend", "SeH": "pend"}),
        ("27-00000004-4", "Gómez, Laura", "Esteban", "Juliana",
         {"IVA": "env", "Siradig": "env"}),
        ("30-00000005-5", "Lácteos Ribera SRL", "Matías", "Leo",
         {"IVA": "pres", "IIBB": "pag", "SICORE": "pag", "SeH": "pend"}),
        ("30-00000006-6", "Panadería La Espiga", "Compartido", "Juliana",
         {"IVA": "pend", "IIBB": "pend", "SeH": "env"}),
        ("30-00000007-7", "Transporte Ensenada SA", "Esteban", "Leo",
         {"IVA": "env", "IIBB": "env", "SICORE": "env", "SIRE": "env", "SeH": "env"}),
    ]
    periodo = periodos_disponibles()[2]
    ahora = hoy().isoformat(timespec="minutes")
    for cuit, rs, socio, resp, estados in clientes:
        c.execute("INSERT INTO clientes (cuit, razon_social, socio, responsable_id, cierre) "
                  "VALUES (?,?,?,?,?)", (cuit, rs, socio, uid[resp], "Diciembre"))
        cid = c.lastrowid
        for cod, est in estados.items():
            resp_override = uid["Juliana"] if (rs == "Lácteos Ribera SRL" and cod == "SICORE") else None
            c.execute("INSERT INTO suscripciones (cliente_id, obligacion_id, responsable_id) VALUES (?,?,?)",
                      (cid, oid[cod], resp_override))
            c.execute("INSERT INTO tareas (suscripcion_id, periodo, estado, hecho_por, actualizado) "
                      "VALUES (?,?,?,?,?)", (c.lastrowid, periodo, est,
                                             None if est == "pend" else resp, None if est == "pend" else ahora))
    cid = {r["razon_social"]: r["id"] for r in c.execute("SELECT id, razon_social FROM clientes")}
    c.execute("INSERT INTO pedidos_doc (cliente_id, periodo, descripcion, estado, fecha_pedido) VALUES (?,?,?,?,?)",
              (cid["Ferretería Del Plata SRL"], periodo, "Libro IVA compras y ventas", "pedido", ahora[:10]))
    c.execute("INSERT INTO pedidos_doc (cliente_id, periodo, descripcion, estado, fecha_pedido, fecha_recordado) "
              "VALUES (?,?,?,?,?,?)",
              (cid["Panadería La Espiga"], periodo, "Extractos bancarios", "recordado", ahora[:10], ahora[:10]))
    conn.commit()


# ---------------------------------------------------------------------------
# Consultas de dominio
# ---------------------------------------------------------------------------
def asegurar_periodo(periodo: str):
    """Genera las tareas del período a partir de las suscripciones activas (la plantilla)."""
    x("""INSERT OR IGNORE INTO tareas (suscripcion_id, periodo, estado)
         SELECT s.id, ?, 'pend' FROM suscripciones s
         JOIN clientes c ON c.id = s.cliente_id
         WHERE s.activo = 1 AND c.activo = 1""", (periodo,))


def tareas_df(periodo: str) -> pd.DataFrame:
    rows = q("""
        SELECT t.id AS tarea_id, t.estado, t.hecho_por, t.actualizado,
               c.id AS cliente_id, c.razon_social, c.socio,
               o.codigo, o.orden,
               COALESCE(us.nombre, uc.nombre) AS responsable
        FROM tareas t
        JOIN suscripciones s ON s.id = t.suscripcion_id
        JOIN clientes c ON c.id = s.cliente_id
        JOIN obligaciones o ON o.id = s.obligacion_id
        LEFT JOIN usuarios us ON us.id = s.responsable_id
        LEFT JOIN usuarios uc ON uc.id = c.responsable_id
        WHERE t.periodo = ? AND s.activo = 1 AND c.activo = 1
    """, (periodo,))
    return pd.DataFrame([dict(r) for r in rows])


def docs_por_cliente(periodo: str) -> dict[int, str]:
    out = {}
    for r in q("SELECT cliente_id, estado, fecha_pedido FROM pedidos_doc WHERE periodo = ? "
               "AND estado != 'recibido'", (periodo,)):
        out[r["cliente_id"]] = ("Recordada" if r["estado"] == "recordado" else "Pedida") + \
                               (f" {r['fecha_pedido'][8:10]}/{r['fecha_pedido'][5:7]}" if r["fecha_pedido"] else "")
    return out


def set_estado(tarea_id: int, nuevo: str, cliente_id: int, texto: str):
    x("UPDATE tareas SET estado = ?, hecho_por = ?, actualizado = ? WHERE id = ?",
      (nuevo, st.session_state.get("yo"), hoy().isoformat(timespec="minutes"), tarea_id))
    log(cliente_id, texto)


def usuarios() -> list[str]:
    return [r["nombre"] for r in q("SELECT nombre FROM usuarios ORDER BY rol DESC, nombre")]


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------
def _secret(key: str, default: str) -> str:
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


def login() -> bool:
    if st.session_state.get("auth"):
        return True
    st.title("Sistema del Estudio")
    st.caption("Demo · Fase 1")
    with st.form("login"):
        u = st.text_input("Usuario")
        p = st.text_input("Contraseña", type="password")
        ok = st.form_submit_button("Entrar", width="stretch")
    if ok:
        if hmac.compare_digest(u, _secret("ADMIN_USER", "admin")) and \
           hmac.compare_digest(p, _secret("ADMIN_PASS", "adm1234")):
            st.session_state.auth = True
            st.rerun()
        st.error("Usuario o contraseña incorrectos.")
    return False


# ---------------------------------------------------------------------------
# Pantallas
# ---------------------------------------------------------------------------
def pantalla_matriz(periodo: str):
    st.header(f"Matriz · {periodo_label(periodo)}")
    df = tareas_df(periodo)
    if df.empty:
        st.info("No hay tareas para este período. Cargá clientes y obligaciones en Administración.")
        return

    f1, f2, f3 = st.columns([1, 1, 2])
    resp = f1.selectbox("Responsable", ["Todos"] + sorted(df["responsable"].dropna().unique()))
    socio = f2.selectbox("Socio", ["Todos"] + sorted(df["socio"].dropna().unique()))
    if resp != "Todos":
        df = df[df["responsable"] == resp]
    if socio != "Todos":
        df = df[df["socio"] == socio]

    docs = docs_por_cliente(periodo)
    cols = df.sort_values("orden")["codigo"].unique().tolist()
    clientes = df.groupby(["cliente_id", "razon_social", "socio"]).size().reset_index()[
        ["cliente_id", "razon_social", "socio"]].sort_values("razon_social")

    # métricas
    listos = df[df["estado"].isin(LISTO)]["cliente_id"].nunique()
    con_docs = len({c for c in clientes["cliente_id"] if c in docs or
                    (df[(df.cliente_id == c) & (df.estado == "doc")].shape[0] > 0)})
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Tareas sin empezar", int((df["estado"] == "pend").sum()))
    m2.metric("Clientes con documentación pendiente", con_docs)
    m3.metric("Clientes con algo listo sin enviar", listos)
    total = len(df)
    m4.metric("Avance del mes", f"{(df['estado'] == 'env').sum() / total:.0%}" if total else "-")

    # armar la grilla cliente x obligación
    lookup = {(r.cliente_id, r.codigo): r for r in df.itertuples()}
    data = []
    for c in clientes.itertuples():
        resp_c = df[df.cliente_id == c.cliente_id]["responsable"].mode().iat[0]
        row = {"_cid": c.cliente_id, "Cliente": c.razon_social, "Resp.": resp_c, "Socio": c.socio}
        for cod in cols:
            t = lookup.get((c.cliente_id, cod))
            row[cod] = LABEL[t.estado] if t else NA
        row["Documentación"] = docs.get(c.cliente_id, "Al día")
        row["Mail"] = "📧 Listo para enviar" if any(
            lookup.get((c.cliente_id, cod)) and lookup[(c.cliente_id, cod)].estado in LISTO for cod in cols) else ""
        data.append(row)
    grid = pd.DataFrame(data)

    opciones = [l for _, l in ESTADOS] + [NA]
    config = {"_cid": None,
              "Cliente": st.column_config.TextColumn(disabled=True, width="medium"),
              "Resp.": st.column_config.TextColumn(disabled=True, width="small"),
              "Socio": st.column_config.TextColumn(disabled=True, width="small"),
              "Documentación": st.column_config.TextColumn(disabled=True),
              "Mail": st.column_config.TextColumn(disabled=True)}
    for cod in cols:
        config[cod] = st.column_config.SelectboxColumn(cod, options=opciones, required=True, width="small")

    st.caption("Tocá una celda y elegí el nuevo estado. Se guarda solo.")
    ver = st.session_state.setdefault("mat_ver", 0)
    edit = st.data_editor(grid, column_config=config, hide_index=True, width="stretch",
                          key=f"mat_{periodo}_{ver}")

    # detectar cambios y guardarlos
    cambios = 0
    for i in range(len(grid)):
        cid = int(grid.at[i, "_cid"])
        for cod in cols:
            antes, despues = grid.at[i, cod], edit.at[i, cod]
            if antes == despues or antes == NA or despues == NA:
                continue
            t = lookup[(cid, cod)]
            set_estado(t.tarea_id, CODE[despues], cid,
                       f"{cod} {periodo}: {antes} → {despues}")
            cambios += 1
    if cambios:
        st.session_state.mat_ver += 1
        st.toast(f"Guardado ({cambios} cambio{'s' if cambios > 1 else ''})")
        st.rerun()

    with st.expander("Referencias"):
        st.write(" · ".join(l for _, l in ESTADOS) + f" · {NA} no aplica")
        st.write("Saldo a favor (SAF): pasá directo de Presentada a Enviada.")


def pantalla_envio(periodo: str):
    st.header("Registrar envío de mail")
    df = tareas_df(periodo)
    if df.empty:
        st.info("No hay tareas en este período.")
        return
    listos = df[df["estado"].isin(LISTO)]
    con_listo = listos.groupby("razon_social")["cliente_id"].first()
    if con_listo.empty:
        st.success("No hay nada listo sin enviar. 🎉")
        return
    nombre = st.selectbox("Cliente", con_listo.index.tolist())
    cid = int(con_listo[nombre])
    items = listos[listos.cliente_id == cid].sort_values("orden")

    st.write("Solo aparece lo listo y todavía no enviado. Viene todo tildado: "
             "si mandaste solo lo urgente, destildá lo que no fue.")
    elegidos = []
    for r in items.itertuples():
        if st.checkbox(f"**{r.codigo}** · {LABEL[r.estado]}", value=True, key=f"env_{r.tarea_id}"):
            elegidos.append(r)
    pendientes = df[(df.cliente_id == cid) & (~df.estado.isin(LISTO + ("env",)))]
    if not pendientes.empty:
        st.caption("Siguen sin estar listas: " + ", ".join(pendientes["codigo"]))

    if st.button(f"Confirmar envío ({len(elegidos)})", type="primary", disabled=not elegidos):
        eid = x("INSERT INTO envios (cliente_id, periodo, fecha, usuario) VALUES (?,?,?,?)",
                (cid, periodo, hoy().isoformat(timespec="minutes"), st.session_state.yo))
        for r in elegidos:
            x("INSERT INTO envio_items (envio_id, tarea_id) VALUES (?,?)", (eid, r.tarea_id))
            x("UPDATE tareas SET estado='env', hecho_por=?, actualizado=? WHERE id=?",
              (st.session_state.yo, hoy().isoformat(timespec="minutes"), r.tarea_id))
        log(cid, f"Envió mail ({periodo}): " + ", ".join(r.codigo for r in elegidos))
        st.session_state.mat_ver = st.session_state.get("mat_ver", 0) + 1
        st.success("Envío registrado.")
        st.rerun()


def pantalla_docs(periodo: str):
    st.header(f"Documentación · {periodo_label(periodo)}")
    clientes = q("SELECT id, razon_social FROM clientes WHERE activo=1 ORDER BY razon_social")
    nombres = {r["razon_social"]: r["id"] for r in clientes}

    with st.form("nuevo_pedido", clear_on_submit=True):
        st.subheader("Pedir documentación")
        a, b = st.columns([1, 2])
        cli = a.selectbox("Cliente", list(nombres))
        desc = b.text_input("Qué se pidió", placeholder="Ej.: libro IVA compras y ventas")
        if st.form_submit_button("Registrar pedido") and desc.strip():
            x("INSERT INTO pedidos_doc (cliente_id, periodo, descripcion, fecha_pedido) VALUES (?,?,?,?)",
              (nombres[cli], periodo, desc.strip(), hoy().date().isoformat()))
            log(nombres[cli], f"Pidió documentación: {desc.strip()}")
            st.rerun()

    st.subheader("Pendientes")
    pend = q("""SELECT p.*, c.razon_social FROM pedidos_doc p JOIN clientes c ON c.id = p.cliente_id
                WHERE p.periodo = ? AND p.estado != 'recibido' ORDER BY c.razon_social""", (periodo,))
    if not pend:
        st.success("No hay documentación pendiente.")
    for p in pend:
        a, b, c, d = st.columns([3, 2, 1, 1])
        a.markdown(f"**{p['razon_social']}** · {p['descripcion']}")
        b.caption(f"Pedida {p['fecha_pedido'] or ''}" +
                  (f" · recordada {p['fecha_recordado']}" if p["fecha_recordado"] else ""))
        if c.button("Recordé", key=f"rec_{p['id']}"):
            x("UPDATE pedidos_doc SET estado='recordado', fecha_recordado=? WHERE id=?",
              (hoy().date().isoformat(), p["id"]))
            log(p["cliente_id"], f"Recordó pedido: {p['descripcion']}")
            st.rerun()
        if d.button("Llegó", key=f"lleg_{p['id']}", type="primary"):
            llego_documentacion(p["cliente_id"], periodo, [p["id"]])
            st.rerun()

    recibidos = q("""SELECT p.*, c.razon_social FROM pedidos_doc p JOIN clientes c ON c.id = p.cliente_id
                     WHERE p.periodo = ? AND p.estado = 'recibido' ORDER BY p.fecha_recibido DESC""", (periodo,))
    if recibidos:
        with st.expander(f"Recibida ({len(recibidos)})"):
            for p in recibidos:
                st.write(f"{p['razon_social']} · {p['descripcion']} · {p['fecha_recibido']} ({p['recibido_por']})")


def llego_documentacion(cliente_id: int, periodo: str, pedido_ids: list[int] | None = None):
    """Marca pedidos como recibidos y pasa las tareas 'Falta doc.' del cliente a 'Pendiente'."""
    ids = pedido_ids or [r["id"] for r in q(
        "SELECT id FROM pedidos_doc WHERE cliente_id=? AND periodo=? AND estado!='recibido'", (cliente_id, periodo))]
    for pid in ids:
        x("UPDATE pedidos_doc SET estado='recibido', fecha_recibido=?, recibido_por=? WHERE id=?",
          (hoy().date().isoformat(), st.session_state.yo, pid))
    x("""UPDATE tareas SET estado='pend', hecho_por=?, actualizado=?
         WHERE periodo=? AND estado='doc'
           AND suscripcion_id IN (SELECT id FROM suscripciones WHERE cliente_id=?)""",
      (st.session_state.yo, hoy().isoformat(timespec="minutes"), periodo, cliente_id))
    log(cliente_id, "Llegó documentación")
    st.session_state.mat_ver = st.session_state.get("mat_ver", 0) + 1


def pantalla_pendientes(periodo: str):
    yo = st.session_state.yo
    st.header(f"Mis pendientes · {yo}")
    df = tareas_df(periodo)
    if df.empty:
        st.info("No hay tareas.")
        return
    mias = df[(df.responsable == yo) & (df.estado != "env")].sort_values(["razon_social", "orden"])
    if mias.empty:
        st.success("No tenés nada pendiente este período. 🎉")
    for r in mias.itertuples():
        with st.container(border=True):
            a, b = st.columns([3, 1])
            a.markdown(f"**{r.razon_social}**  \n{r.codigo} · {LABEL[r.estado]}")
            sig = ORDEN[min(ORDEN.index(r.estado) + 1, len(ORDEN) - 1)]
            if b.button(f"→ {LABEL[sig]}", key=f"av_{r.tarea_id}", width="stretch"):
                set_estado(r.tarea_id, sig, r.cliente_id, f"{r.codigo} {periodo}: {LABEL[r.estado]} → {LABEL[sig]}")
                st.session_state.mat_ver = st.session_state.get("mat_ver", 0) + 1
                st.rerun()

    st.divider()
    st.subheader("Llegó documentación")
    clientes = {r["razon_social"]: r["id"] for r in q(
        "SELECT id, razon_social FROM clientes WHERE activo=1 ORDER BY razon_social")}
    cli = st.selectbox("¿De qué cliente?", list(clientes), key="llego_cli")
    if st.button("Registrar que llegó", type="primary", width="stretch"):
        llego_documentacion(clientes[cli], periodo)
        st.success(f"Listo: documentación de {cli} recibida. Lo que estaba en 'Falta doc.' pasó a Pendiente.")


def pantalla_ficha(periodo: str):
    clientes = q("SELECT * FROM clientes WHERE activo=1 ORDER BY razon_social")
    if not clientes:
        st.info("No hay clientes.")
        return
    nombres = {r["razon_social"]: r for r in clientes}
    sel = st.selectbox("Cliente", list(nombres))
    c = nombres[sel]
    users = q("SELECT id, nombre FROM usuarios ORDER BY nombre")
    uid = {u["nombre"]: u["id"] for u in users}
    uname = {u["id"]: u["nombre"] for u in users}

    st.header(c["razon_social"])
    st.caption(f"CUIT {c['cuit']} · Cierre: {c['cierre'] or '-'}")

    izq, der = st.columns([2, 1])
    with der:
        with st.form(f"datos_{c['id']}"):
            st.subheader("Datos")
            socios = ["Esteban", "Matías", "Compartido"]
            socio = st.selectbox("Socio titular", socios,
                                 index=socios.index(c["socio"]) if c["socio"] in socios else 0)
            nombres_u = list(uid)
            resp = st.selectbox("Responsable", nombres_u,
                                index=nombres_u.index(uname.get(c["responsable_id"], nombres_u[0])))
            part = st.text_area("Particularidades", c["particularidades"] or "",
                                placeholder="Lo que un asistente nuevo tiene que saber de este cliente…")
            if st.form_submit_button("Guardar"):
                x("UPDATE clientes SET socio=?, responsable_id=?, particularidades=? WHERE id=?",
                  (socio, uid[resp], part, c["id"]))
                log(c["id"], "Editó datos del cliente")
                st.rerun()
        st.info("🔒 Claves: no se guardan acá. Están en Vaultwarden.")

    with izq:
        st.subheader("Obligaciones (plantilla)")
        obls = q("SELECT * FROM obligaciones ORDER BY orden")
        subs = {r["obligacion_id"]: r for r in q("SELECT * FROM suscripciones WHERE cliente_id=?", (c["id"],))}
        HEREDA = "(del cliente)"
        plantilla = pd.DataFrame([{
            "_oid": o["id"], "Obligación": o["nombre"],
            "Activa": bool(subs.get(o["id"]) and subs[o["id"]]["activo"]),
            "Responsable": uname.get(subs[o["id"]]["responsable_id"], HEREDA) if subs.get(o["id"]) else HEREDA,
            "Datos fijos": (subs[o["id"]]["datos_fijos"] if subs.get(o["id"]) else "") or "",
        } for o in obls])
        ed = st.data_editor(plantilla, hide_index=True, width="stretch", key=f"pl_{c['id']}",
                            column_config={
                                "_oid": None,
                                "Obligación": st.column_config.TextColumn(disabled=True),
                                "Responsable": st.column_config.SelectboxColumn(options=[HEREDA] + list(uid)),
                                "Datos fijos": st.column_config.TextColumn(help="Ej.: pago por Red Link, SIAP equipo 1"),
                            })
        if st.button("Guardar plantilla"):
            for r in ed.to_dict("records"):
                existe = int(r["_oid"]) in subs
                if not r["Activa"] and not existe:
                    continue  # no crear suscripciones vacías
                rid = None if r["Responsable"] in (HEREDA, None) else uid[r["Responsable"]]
                x("""INSERT INTO suscripciones (cliente_id, obligacion_id, responsable_id, datos_fijos, activo)
                     VALUES (?,?,?,?,?)
                     ON CONFLICT(cliente_id, obligacion_id) DO UPDATE SET
                       responsable_id=excluded.responsable_id, datos_fijos=excluded.datos_fijos,
                       activo=excluded.activo""",
                  (c["id"], int(r["_oid"]), rid, r["Datos fijos"] or "", int(bool(r["Activa"]))))
            asegurar_periodo(periodo)
            log(c["id"], "Actualizó la plantilla de obligaciones")
            st.session_state.mat_ver = st.session_state.get("mat_ver", 0) + 1
            st.success("Plantilla guardada.")
            st.rerun()

        st.subheader("Historial")
        hist = q("SELECT ts, usuario, texto FROM historial WHERE cliente_id=? ORDER BY id DESC LIMIT 20", (c["id"],))
        if hist:
            st.dataframe(pd.DataFrame([dict(h) for h in hist]).rename(
                columns={"ts": "Cuándo", "usuario": "Quién", "texto": "Qué"}), hide_index=True,
                width="stretch")
        else:
            st.caption("Sin movimientos todavía.")


def pantalla_admin(periodo: str):
    st.header("Administración")
    t1, t2 = st.tabs(["Clientes", "Usuarios"])
    with t1:
        users = [u["nombre"] for u in q("SELECT nombre FROM usuarios ORDER BY nombre")]
        with st.form("nuevo_cliente", clear_on_submit=True):
            st.subheader("Nuevo cliente")
            a, b = st.columns(2)
            cuit = a.text_input("CUIT")
            rs = b.text_input("Razón social")
            c1, c2, c3 = st.columns(3)
            socio = c1.selectbox("Socio titular", ["Esteban", "Matías", "Compartido"])
            resp = c2.selectbox("Responsable", users)
            cierre = c3.text_input("Cierre de ejercicio")
            if st.form_submit_button("Crear") and cuit.strip() and rs.strip():
                try:
                    uid = q("SELECT id FROM usuarios WHERE nombre=?", (resp,))[0]["id"]
                    cid = x("INSERT INTO clientes (cuit, razon_social, socio, responsable_id, cierre) "
                            "VALUES (?,?,?,?,?)", (cuit.strip(), rs.strip(), socio, uid, cierre.strip()))
                    log(cid, "Alta de cliente")
                    st.success("Cliente creado. Definí sus obligaciones en la Ficha.")
                except sqlite3.IntegrityError:
                    st.error("Ya existe un cliente con ese CUIT.")
        lista = q("""SELECT c.cuit AS CUIT, c.razon_social AS Cliente, c.socio AS Socio, u.nombre AS Responsable
                     FROM clientes c LEFT JOIN usuarios u ON u.id = c.responsable_id
                     WHERE c.activo = 1 ORDER BY c.razon_social""")
        st.dataframe(pd.DataFrame([dict(r) for r in lista]), hide_index=True, width="stretch")
    with t2:
        with st.form("nuevo_usuario", clear_on_submit=True):
            a, b = st.columns(2)
            nom = a.text_input("Nombre")
            rol = b.selectbox("Rol", ["empleado", "socio"])
            if st.form_submit_button("Agregar") and nom.strip():
                try:
                    x("INSERT INTO usuarios (nombre, rol) VALUES (?,?)", (nom.strip(), rol))
                    st.rerun()
                except sqlite3.IntegrityError:
                    st.error("Ese usuario ya existe.")
        st.dataframe(pd.DataFrame([dict(r) for r in q("SELECT nombre AS Nombre, rol AS Rol FROM usuarios")]),
                     hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
def main():
    st.set_page_config(page_title="Sistema del Estudio", page_icon="📋", layout="wide")
    if not login():
        return
    get_conn()

    with st.sidebar:
        st.markdown("### Sistema del Estudio")
        st.caption("Demo · datos de ejemplo")
        periodos = periodos_disponibles()
        periodo = st.selectbox("Período", periodos, index=2, format_func=periodo_label)
        st.session_state.yo = st.selectbox("Estoy trabajando como", usuarios())
        pagina = st.radio("Ir a", ["Matriz", "Mis pendientes", "Registrar envío",
                                   "Documentación", "Ficha del cliente", "Administración"])
        st.divider()
        if st.button("Salir"):
            st.session_state.clear()
            st.rerun()

    asegurar_periodo(periodo)
    {
        "Matriz": pantalla_matriz,
        "Mis pendientes": pantalla_pendientes,
        "Registrar envío": pantalla_envio,
        "Documentación": pantalla_docs,
        "Ficha del cliente": pantalla_ficha,
        "Administración": pantalla_admin,
    }[pagina](periodo)


if __name__ == "__main__":
    main()
