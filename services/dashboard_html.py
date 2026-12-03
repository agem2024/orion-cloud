"""
Executive Dashboard HTML Renderer for Sofia Lin Dispatch Bot.
Morales Plumbing official palette (#0A192F, #112240, #D4AF37, Inter). Zero emojis.
"""
import html
from typing import Any, Callable, Dict, List


def _e(val: Any) -> str:
    return html.escape(str(val or ""))


def render_executive_dashboard(
    metrics_24h: Dict[str, Any],
    metrics_7d: Dict[str, Any],
    appointments: List[Dict[str, Any]],
    call_events: List[Dict[str, Any]],
    recordings: List[Dict[str, Any]],
    messages: List[Dict[str, Any]],
    partial_leads: List[Dict[str, Any]],
    sign_recording_url_fn: Callable[[str], str],
) -> str:
    appt_rows = ""
    for a in appointments[:50]:
        appt_rows += (
            "<tr>"
            f"<td><code>{_e(a.get('code'))}</code></td>"
            f"<td>{_e(a.get('name') or a.get('customer_name'))}</td>"
            f"<td>{_e(a.get('phone') or a.get('customer_phone'))}</td>"
            f"<td>{_e(a.get('address') or a.get('service_address'))}</td>"
            f"<td>{_e(a.get('scheduled_time'))}</td>"
            f"<td>{_e(a.get('source') or a.get('channel'))}</td>"
            f"<td>{_e(a.get('customer_issue') or a.get('issue_description'))}</td>"
            "</tr>"
        )
    if not appt_rows:
        appt_rows = '<tr><td colspan="7" class="empty">Sin citas registradas.</td></tr>'

    rec_rows = ""
    for r in recordings[:30]:
        sid = str(r.get("recording_sid") or r.get("sid") or "")
        signed_url = sign_recording_url_fn(sid) if sid else "#"
        rec_rows += (
            "<tr>"
            f"<td><code>{_e(sid)}</code></td>"
            f"<td><code>{_e(r.get('call_sid'))}</code></td>"
            f"<td>{_e(r.get('created_at') or r.get('date'))}</td>"
            f"<td>{_e(r.get('duration'))}s</td>"
            f'<td><audio controls preload="none" src="{_e(signed_url)}"></audio></td>'
            f'<td><a class="btn" href="{_e(signed_url)}" download="{_e(sid)}.mp3">Descargar</a></td>'
            "</tr>"
        )
    if not rec_rows:
        rec_rows = '<tr><td colspan="6" class="empty">Sin grabaciones registradas.</td></tr>'

    ev_rows = ""
    for ev in call_events[:50]:
        ev_rows += (
            "<tr>"
            f"<td><code>{_e(ev.get('call_sid'))}</code></td>"
            f"<td>{_e(ev.get('from_number'))}</td>"
            f"<td><span class=\"tag\">{_e(ev.get('event_type'))}</span></td>"
            f"<td>{_e(ev.get('lang'))}</td>"
            f"<td>{_e(ev.get('detail'))}</td>"
            f"<td>{_e(ev.get('created_at'))}</td>"
            "</tr>"
        )
    if not ev_rows:
        ev_rows = '<tr><td colspan="6" class="empty">Sin eventos de llamada registrados.</td></tr>'

    lead_rows = ""
    for ld in partial_leads[:50]:
        lead_rows += (
            "<tr>"
            f"<td><code>{_e(ld.get('call_sid'))}</code></td>"
            f"<td>{_e(ld.get('from_number'))}</td>"
            f"<td><span class=\"tag warn\">{_e(ld.get('event_type'))}</span></td>"
            f"<td>{_e(ld.get('detail'))}</td>"
            f"<td>{_e(ld.get('created_at'))}</td>"
            "</tr>"
        )
    if not lead_rows:
        lead_rows = '<tr><td colspan="5" class="empty">Sin leads parciales ni transferencias perdidas.</td></tr>'

    msg_rows = ""
    for m in messages[:60]:
        msg_rows += (
            "<tr>"
            f"<td><code>{_e(m.get('session_id'))}</code></td>"
            f"<td>{_e(m.get('channel'))}</td>"
            f"<td>{_e(m.get('role'))}</td>"
            f"<td>{_e(m.get('lang'))}</td>"
            f"<td>{_e(m.get('content'))}</td>"
            f"<td>{_e(m.get('created_at'))}</td>"
            "</tr>"
        )
    if not msg_rows:
        msg_rows = '<tr><td colspan="6" class="empty">Sin mensajes registrados.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>MORALES PLUMBING - Centro Ejecutivo Sofia Lin</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
<style>
  body {{ margin:0; background:#0A192F; color:#CCD6F6; font-family:'Inter',Arial,sans-serif; padding:20px; }}
  .wrap {{ max-width:1280px; margin:0 auto; background:#112240; border:1px solid #233554; border-bottom:4px solid #D4AF37; border-radius:10px; overflow:hidden; }}
  .hdr {{ display:flex; justify-content:space-between; align-items:center; padding:22px 28px; background:linear-gradient(135deg,#0A192F 0%,#112240 100%); border-bottom:2px solid #233554; }}
  .hdr h1 {{ margin:0; font-size:20px; color:#FFFFFF; }}
  .hdr p {{ margin:4px 0 0; font-size:12px; color:#D4AF37; font-weight:700; }}
  .hdr-r {{ text-align:right; font-size:12px; color:#8892B0; }}
  .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(165px,1fr)); gap:12px; padding:20px 28px; background:#0D1F3C; border-bottom:1px solid #233554; }}
  .kpi {{ background:#112240; border:1px solid #233554; border-left:3px solid #D4AF37; border-radius:6px; padding:12px 14px; }}
  .kpi .lbl {{ font-size:11px; color:#8892B0; text-transform:uppercase; }}
  .kpi .val {{ font-size:22px; font-weight:700; color:#FFFFFF; margin-top:4px; }}
  .kpi .sub {{ font-size:11px; color:#D4AF37; margin-top:2px; }}
  .tabs {{ display:flex; gap:6px; padding:14px 28px 0; background:#0A192F; border-bottom:1px solid #233554; flex-wrap:wrap; }}
  .tab-btn {{ background:transparent; border:1px solid transparent; border-bottom:none; color:#8892B0; padding:10px 16px; cursor:pointer; font-weight:600; font-size:13px; border-radius:6px 6px 0 0; }}
  .tab-btn.active {{ background:#112240; color:#D4AF37; border-color:#233554; }}
  .panel {{ display:none; padding:20px 28px; overflow-x:auto; }}
  .panel.active {{ display:block; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; text-align:left; }}
  th {{ background:#0A192F; color:#D4AF37; padding:10px; border-bottom:2px solid #D4AF37; white-space:nowrap; }}
  td {{ padding:10px; border-bottom:1px solid #1E3A5F; vertical-align:top; }}
  .empty {{ text-align:center; color:#8892B0; padding:24px; }}
  .tag {{ background:rgba(100,255,218,0.12); color:#64FFDA; padding:2px 8px; border-radius:4px; font-size:11px; font-weight:600; }}
  .tag.warn {{ background:rgba(212,175,55,0.2); color:#D4AF37; }}
  .btn {{ color:#D4AF37; text-decoration:none; font-weight:700; padding:5px 10px; border:1px solid #D4AF37; border-radius:4px; display:inline-block; }}
  audio {{ height:32px; }}
  .ftr {{ padding:14px 28px; background:#0A192F; color:#8892B0; font-size:12px; text-align:center; border-top:1px solid #233554; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <div>
      <h1>MORALES PLUMBING - CENTRO EJECUTIVO SOFIA LIN</h1>
      <p>AI-INTEGRATED SERVICES | DESPACHO, GRABACIONES, LEADS Y MENSAJERIA</p>
    </div>
    <div class="hdr-r">
      <div>Lic. C-36 #1156542 | DIR #1000854210</div>
      <div>(669) 213-4422 | Despacho: (669) 234-2444</div>
    </div>
  </div>
  <div class="kpis">
    <div class="kpi"><div class="lbl">Llamadas (24h / 7d)</div><div class="val">{metrics_24h.get('total_calls', 0)} / {metrics_7d.get('total_calls', 0)}</div><div class="sub">Spam blq 7d: {metrics_7d.get('spam_blocked', 0)}</div></div>
    <div class="kpi"><div class="lbl">Citas (24h / 7d)</div><div class="val">{metrics_24h.get('appointments_count', 0)} / {metrics_7d.get('appointments_count', 0)}</div><div class="sub">Conv 7d: {metrics_7d.get('conversion_rate_pct', 0.0)}%</div></div>
    <div class="kpi"><div class="lbl">Transferencias 7d</div><div class="val">{metrics_7d.get('transfers_completed', 0)} OK / {metrics_7d.get('transfers_missed', 0)} Perd</div><div class="sub">Iniciadas: {metrics_7d.get('transfers_initiated', 0)}</div></div>
    <div class="kpi"><div class="lbl">Leads Parciales / P0 (7d)</div><div class="val">{metrics_7d.get('partial_leads', 0)} / {metrics_7d.get('emergencies_p0', 0)}</div><div class="sub">Grabaciones 7d: {metrics_7d.get('recordings_count', 0)}</div></div>
    <div class="kpi"><div class="lbl">Mensajes (24h / 7d)</div><div class="val">{metrics_24h.get('messages_total', 0)} / {metrics_7d.get('messages_total', 0)}</div><div class="sub">Canales activos</div></div>
  </div>
  <div class="tabs">
    <button class="tab-btn active" onclick="showTab('tab-appts', this)">Citas ({len(appointments)})</button>
    <button class="tab-btn" onclick="showTab('tab-recs', this)">Grabaciones ({len(recordings)})</button>
    <button class="tab-btn" onclick="showTab('tab-events', this)">Eventos Llamada ({len(call_events)})</button>
    <button class="tab-btn" onclick="showTab('tab-leads', this)">Leads Parciales y Alertas ({len(partial_leads)})</button>
    <button class="tab-btn" onclick="showTab('tab-msgs', this)">Mensajes ({len(messages)})</button>
  </div>
  <div id="tab-appts" class="panel active">
    <table><thead><tr><th>Codigo</th><th>Cliente</th><th>Telefono</th><th>Direccion</th><th>Horario</th><th>Canal</th><th>Problema</th></tr></thead><tbody>{appt_rows}</tbody></table>
  </div>
  <div id="tab-recs" class="panel">
    <table><thead><tr><th>Recording SID</th><th>Call SID</th><th>Fecha</th><th>Duracion</th><th>Reproductor</th><th>Descarga</th></tr></thead><tbody>{rec_rows}</tbody></table>
  </div>
  <div id="tab-events" class="panel">
    <table><thead><tr><th>Call SID</th><th>Telefono</th><th>Evento</th><th>Idioma</th><th>Detalle</th><th>Fecha</th></tr></thead><tbody>{ev_rows}</tbody></table>
  </div>
  <div id="tab-leads" class="panel">
    <table><thead><tr><th>Call SID</th><th>Telefono</th><th>Tipo</th><th>Detalle</th><th>Fecha</th></tr></thead><tbody>{lead_rows}</tbody></table>
  </div>
  <div id="tab-msgs" class="panel">
    <table><thead><tr><th>Session</th><th>Canal</th><th>Rol</th><th>Idioma</th><th>Contenido</th><th>Fecha</th></tr></thead><tbody>{msg_rows}</tbody></table>
  </div>
  <div class="ftr">MORALES PLUMBING | Lic. C-36 #1156542 | DIR #1000854210 | Phone: (669) 234-2444 | moralesplumbing026@gmail.com | www.morales-plumbing.com</div>
</div>
<script>
function showTab(id, btn) {{
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById(id).classList.add('active');
  btn.classList.add('active');
}}
</script>
</body>
</html>"""
