"""
KPI Reporting Builder (Daily / Weekly) for Sofia Lin Dispatch Bot.
Generates clean Telegram HTML and HTML/Plain Email summaries with zero emojis.
"""
import html
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from data_layer.local_store import get_period_metrics

try:
    PT_TZ = ZoneInfo("America/Los_Angeles")
except Exception:
    PT_TZ = timezone(timedelta(hours=-8))


def build_kpi_report(
    period: str = "daily",
    metrics: Optional[Dict[str, Any]] = None,
    dashboard_url: str = "",
    recordings_url: str = "",
) -> Dict[str, Any]:
    norm_period = "weekly" if str(period).lower() in ("weekly", "semanal", "7d") else "daily"
    days = 7 if norm_period == "weekly" else 1
    data = metrics if metrics is not None else get_period_metrics(days=days)
    now_pt = datetime.now(PT_TZ).strftime("%Y-%m-%d %H:%M %Z")

    title_es = "REPORTE SEMANAL DE DESPACHO (7 DIAS)" if norm_period == "weekly" else "REPORTE DIARIO DE DESPACHO (24 HORAS)"
    by_ch = data.get("messages_by_channel") or {}
    ch_lines = ", ".join(f"{k}: {v}" for k, v in sorted(by_ch.items())) or "Sin mensajes registrados"
    source_lbl = str(data.get("metrics_source") or "local_sqlite")

    links_tg_html = ""
    links_plain = ""
    if dashboard_url:
        links_tg_html += f'\n- <a href="{html.escape(dashboard_url)}">Abrir Panel Ejecutivo Sofia Lin</a>'
        links_plain += f"\nPanel Ejecutivo: {dashboard_url}"
    if recordings_url:
        links_tg_html += f'\n- <a href="{html.escape(recordings_url)}">Escuchar Grabaciones Recientes</a>'
        links_plain += f"\nGrabaciones: {recordings_url}"

    telegram_text = (
        f"<b>MORALES PLUMBING - {html.escape(title_es)}</b>\n"
        f"Corte: {html.escape(now_pt)} | Fuente: {html.escape(source_lbl)}\n\n"
        f"<b>Llamadas y Despacho:</b>\n"
        f"- Llamadas atendidas: {data.get('total_calls', 0)}\n"
        f"- Spam bloqueado: {data.get('spam_blocked', 0)}\n"
        f"- Transferencias iniciadas: {data.get('transfers_initiated', 0)} "
        f"(Contestadas: {data.get('transfers_completed', 0)} | Perdidas: {data.get('transfers_missed', 0)})\n"
        f"- Emergencias P0 detectadas: {data.get('emergencies_p0', 0)}\n"
        f"- Leads parciales (colgaron sin agendar): {data.get('partial_leads', 0)}\n"
        f"- Grabaciones registradas: {data.get('recordings_count', 0)}\n\n"
        f"<b>Conversion y Mensajeria:</b>\n"
        f"- Citas agendadas: {data.get('appointments_count', 0)}\n"
        f"- Tasa de conversion: {data.get('conversion_rate_pct', 0.0)}%\n"
        f"- Mensajes entrantes totales: {data.get('messages_total', 0)}\n"
        f"- Desglose por canal: {html.escape(ch_lines)}"
        f"{links_tg_html}\n\n"
        f"Lic. C-36 #1156542 | DIR #1000854210 | Ofic: (669) 213-4422 | Bid/Despacho: (669) 234-2444 | www.morales-plumbing.com"
    ).strip()

    email_subject = f"[MORALES PLUMBING] {title_es} - {now_pt}"
    email_text = (
        f"MORALES PLUMBING - {title_es}\n"
        f"Corte: {now_pt} | Fuente: {source_lbl}\n\n"
        f"Llamadas y Despacho:\n"
        f"- Llamadas atendidas: {data.get('total_calls', 0)}\n"
        f"- Spam bloqueado: {data.get('spam_blocked', 0)}\n"
        f"- Transferencias iniciadas: {data.get('transfers_initiated', 0)} "
        f"(Contestadas: {data.get('transfers_completed', 0)} | Perdidas: {data.get('transfers_missed', 0)})\n"
        f"- Emergencias P0 detectadas: {data.get('emergencies_p0', 0)}\n"
        f"- Leads parciales (colgaron sin agendar): {data.get('partial_leads', 0)}\n"
        f"- Grabaciones registradas: {data.get('recordings_count', 0)}\n\n"
        f"Conversion y Mensajeria:\n"
        f"- Citas agendadas: {data.get('appointments_count', 0)}\n"
        f"- Tasa de conversion: {data.get('conversion_rate_pct', 0.0)}%\n"
        f"- Mensajes entrantes totales: {data.get('messages_total', 0)}\n"
        f"- Desglose por canal: {ch_lines}"
        f"{links_plain}\n\n"
        f"Lic. C-36 #1156542 | DIR #1000854210 | Ofic: (669) 213-4422 | Bid/Despacho: (669) 234-2444 | www.morales-plumbing.com"
    ).strip()

    links_html = ""
    if dashboard_url:
        links_html += f'<p style="margin:6px 0;"><a href="{html.escape(dashboard_url)}" style="color:#0A192F;font-weight:700;">Abrir Panel Ejecutivo Sofia Lin</a></p>'
    if recordings_url:
        links_html += f'<p style="margin:6px 0;"><a href="{html.escape(recordings_url)}" style="color:#0A192F;font-weight:700;">Escuchar Grabaciones Recientes</a></p>'

    email_html = f"""
    <html>
    <body style="font-family:Inter,Arial,sans-serif;background:#f4f6f9;margin:0;padding:20px;">
      <div style="max-width:640px;margin:0 auto;background:#ffffff;border-radius:8px;overflow:hidden;border:1px solid #d1d5db;">
        <div style="background:linear-gradient(135deg,#0A192F 0%,#112240 100%);padding:24px;border-bottom:4px solid #D4AF37;">
          <h1 style="margin:0;color:#FFFFFF;font-size:20px;">MORALES PLUMBING</h1>
          <p style="margin:4px 0 0;color:#D4AF37;font-size:12px;font-weight:700;">{html.escape(title_es)} | {html.escape(now_pt)}</p>
        </div>
        <div style="padding:24px;color:#1f2937;font-size:14px;line-height:1.6;">
          <table style="width:100%;border-collapse:collapse;margin-bottom:16px;">
            <tr style="border-bottom:1px solid #e5e7eb;"><td style="padding:8px 0;"><strong>Llamadas atendidas</strong></td><td style="text-align:right;">{data.get('total_calls', 0)}</td></tr>
            <tr style="border-bottom:1px solid #e5e7eb;"><td style="padding:8px 0;"><strong>Spam bloqueado</strong></td><td style="text-align:right;">{data.get('spam_blocked', 0)}</td></tr>
            <tr style="border-bottom:1px solid #e5e7eb;"><td style="padding:8px 0;"><strong>Transferencias (Init / OK / Perdidas)</strong></td><td style="text-align:right;">{data.get('transfers_initiated', 0)} / {data.get('transfers_completed', 0)} / {data.get('transfers_missed', 0)}</td></tr>
            <tr style="border-bottom:1px solid #e5e7eb;"><td style="padding:8px 0;"><strong>Emergencias P0</strong></td><td style="text-align:right;">{data.get('emergencies_p0', 0)}</td></tr>
            <tr style="border-bottom:1px solid #e5e7eb;"><td style="padding:8px 0;"><strong>Leads parciales</strong></td><td style="text-align:right;">{data.get('partial_leads', 0)}</td></tr>
            <tr style="border-bottom:1px solid #e5e7eb;"><td style="padding:8px 0;"><strong>Citas agendadas</strong></td><td style="text-align:right;">{data.get('appointments_count', 0)}</td></tr>
            <tr style="border-bottom:1px solid #e5e7eb;"><td style="padding:8px 0;"><strong>Tasa de conversion</strong></td><td style="text-align:right;">{data.get('conversion_rate_pct', 0.0)}%</td></tr>
            <tr style="border-bottom:1px solid #e5e7eb;"><td style="padding:8px 0;"><strong>Mensajes entrantes</strong></td><td style="text-align:right;">{data.get('messages_total', 0)} ({html.escape(ch_lines)})</td></tr>
            <tr><td style="padding:8px 0;"><strong>Grabaciones registradas</strong></td><td style="text-align:right;">{data.get('recordings_count', 0)}</td></tr>
          </table>
          {links_html}
        </div>
        <div style="background:#0A192F;color:#cbd5e1;text-align:center;padding:14px;font-size:12px;">
          MORALES PLUMBING | Lic. C-36 #1156542 | DIR #1000854210 | Ofic: (669) 213-4422 | Bid: (669) 234-2444 | moralesplumbing026@gmail.com | www.morales-plumbing.com
        </div>
      </div>
    </body>
    </html>
    """

    return {
        "period": norm_period,
        "generated_at_pt": now_pt,
        "metrics": data,
        "telegram_parse_mode": "HTML",
        "telegram_text": telegram_text,
        "email_subject": email_subject,
        "email_text": email_text,
        "email_html": email_html,
    }
