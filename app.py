import re
import random
import hmac
import hashlib
import base64
import os
import json
import time
from datetime import datetime
from pathlib import Path
import pandas as pd
import plotly.express as px
import requests
import streamlit as st
import io
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from ai_features import get_ai_config, generate_ai_response, build_ai_metrics, rule_based_insights, forecast_from_daily_totals, answer_report_question, build_local_management_summary
from intelligence_dashboard import render_intelligence_dashboard
import streamlit.components.v1 as components
from supabase import create_client
from streamlit_cookies_controller import CookieController, RemoveEmptyElementContainer
from cryptography.fernet import Fernet, InvalidToken


def build_daily_report_files(report_date, leads, spend_kwd, market_rows, hiring, branch_rows):
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Inches(.55); sec.bottom_margin = Inches(.55)
    sec.left_margin = Inches(.65); sec.right_margin = Inches(.65)
    doc.styles["Normal"].font.name = "Aptos"
    doc.styles["Normal"].font.size = Pt(9)
    def shade(cell, fill):
        tcPr=cell._tc.get_or_add_tcPr()
        shd=OxmlElement("w:shd"); shd.set(qn("w:fill"),fill); tcPr.append(shd)
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    x=p.add_run("DREAMZTREE"); x.bold=True; x.font.size=Pt(12); x.font.color.rgb=RGBColor(15,116,110)
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    x=p.add_run("DAILY LEAD GENERATION REPORT"); x.bold=True; x.font.size=Pt(19)
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER; p.add_run(report_date.strftime("%d %b %Y")).italic=True
    total_hiring=sum(int(v) for v in hiring.values())
    def heading(txt):
        p=doc.add_paragraph(); p.paragraph_format.space_before=Pt(10)
        x=p.add_run(txt); x.bold=True; x.font.size=Pt(12); x.font.color.rgb=RGBColor(15,116,110)
    def add_table(headers, rows):
        t=doc.add_table(rows=1,cols=len(headers)); t.style="Table Grid"; t.alignment=WD_TABLE_ALIGNMENT.CENTER
        for i,h in enumerate(headers):
            c=t.rows[0].cells[i]; c.text=str(h); shade(c,"17324D")
            for rr in c.paragraphs[0].runs: rr.bold=True; rr.font.color.rgb=RGBColor(255,255,255)
        for row in rows:
            cells=t.add_row().cells
            for i,val in enumerate(row): cells[i].text=str(val)
        return t
    heading("Overall Performance")
    add_table(["Total Leads","Hiring","Total Ad Spend"],[[f"{leads:,}",f"{total_hiring:,}",f"{spend_kwd:.3f} KD"]])
    heading("Market Performance")
    rows=[[n,f"{int(l):,}",f"{int(hiring.get(n,0)):,}",f"{float(sp):.3f} KD"] for n,l,sp in market_rows]
    rows.append(["Total",f"{leads:,}",f"{total_hiring:,}",f"{spend_kwd:.3f} KD"])
    add_table(["Market","Leads","Hiring","Ad Spend"],rows)
    heading("Kuwait Lead Breakdown")
    add_table(["Branch","Leads"],[[n,f"{int(v):,}"] for n,v in branch_rows])
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    x=p.add_run("Dreamztree Training Academy | Daily Marketing Performance"); x.italic=True; x.font.size=Pt(8)
    word=io.BytesIO(); doc.save(word)
    styles=getSampleStyleSheet()
    title=ParagraphStyle("DTTitle",parent=styles["Title"],fontSize=18,textColor=colors.HexColor("#1c2738"),alignment=1)
    section=ParagraphStyle("DTSection",parent=styles["Heading2"],fontSize=12,textColor=colors.HexColor("#0f746e"),spaceBefore=12,spaceAfter=6)
    story=[Paragraph("DREAMZTREE",ParagraphStyle("Brand",parent=title,fontSize=11,textColor=colors.HexColor("#0f746e"))),Paragraph("DAILY LEAD GENERATION REPORT",title),Paragraph(report_date.strftime("%d %b %Y"),ParagraphStyle("Date",parent=styles["Normal"],alignment=1))]
    def pdf_table(data):
        t=Table(data,repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#17324d")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("FONTSIZE",(0,0),(-1,-1),9),("GRID",(0,0),(-1,-1),.4,colors.HexColor("#d8dee8")),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f3f6f9")]),("PADDING",(0,0),(-1,-1),7)]))
        story.append(t)
    story.append(Paragraph("Overall Performance",section))
    pdf_table([["Total Leads","Hiring","Total Ad Spend"],[f"{leads:,}",f"{total_hiring:,}",f"{spend_kwd:.3f} KD"]])
    story.append(Paragraph("Market Performance",section))
    pdf_table([["Market","Leads","Hiring","Ad Spend"]]+[[n,f"{int(l):,}",f"{int(hiring.get(n,0)):,}",f"{float(sp):.3f} KD"] for n,l,sp in market_rows]+[["Total",f"{leads:,}",f"{total_hiring:,}",f"{spend_kwd:.3f} KD"]])
    story.append(Paragraph("Kuwait Lead Breakdown",section))
    pdf_table([["Branch","Leads"]]+[[n,f"{int(v):,}"] for n,v in branch_rows])
    pdfbuf=io.BytesIO(); SimpleDocTemplate(pdfbuf,pagesize=A4,rightMargin=17*mm,leftMargin=17*mm).build(story)
    return word.getvalue(),pdfbuf.getvalue()


st.set_page_config(page_title="Dreamztree Meta Report", page_icon="D", layout="wide")


# ── Dreamztree Premium Analytics UI ───────────────────────────────────────
st.markdown(r"""
<style>
:root { --dt-green:#27d99a; --dt-green-soft:#14a878; --dt-bg:#0b1017; --dt-card:#141c26; --dt-border:rgba(148,163,184,.18); }
.stApp { background:radial-gradient(ellipse at 12% 0%,rgba(16,120,83,.12),transparent 34%),#0b1017; }
[data-testid="stHeader"] { background:transparent; }
[data-testid="stSidebar"] { background:linear-gradient(180deg,#0e151e,#101821)!important; border-right:1px solid rgba(148,163,184,.12); }
[data-testid="stSidebar"] > div:first-child { padding-top:1.1rem; }
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h1,
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h2 { letter-spacing:-.025em; }
[data-testid="stMain"] .block-container { padding-top:1.35rem; padding-bottom:2.2rem; max-width:1680px; }
h1,h2,h3 { letter-spacing:-.035em!important; color:#f3f7fb!important; }
h1 { font-weight:750!important; }
h2,h3 { font-weight:650!important; }
[data-testid="stMetric"] { background:linear-gradient(145deg,rgba(23,33,45,.96),rgba(15,22,31,.98)); border:1px solid var(--dt-border); border-radius:16px; padding:15px 17px; box-shadow:0 10px 24px rgba(0,0,0,.14); }
[data-testid="stMetricLabel"] { color:#a8b4c4!important; }
[data-testid="stMetricValue"] { color:#f3f8fc!important; font-weight:750!important; letter-spacing:-.03em; }
[data-testid="stMetricDelta"] { font-weight:600!important; }
[data-testid="stVerticalBlockBorderWrapper"] { border-color:var(--dt-border)!important; border-radius:17px!important; }
[data-testid="stDataFrame"],[data-testid="stTable"] { border:1px solid var(--dt-border); border-radius:12px; overflow:hidden; }
[data-testid="stTabs"] button { font-weight:600!important; }
[data-testid="stButton"] button, [data-testid="stDownloadButton"] button { border-radius:11px!important; border:1px solid rgba(148,163,184,.22)!important; transition:all .16s ease!important; font-weight:600!important; }
[data-testid="stButton"] button:hover, [data-testid="stDownloadButton"] button:hover { border-color:rgba(39,217,154,.65)!important; transform:translateY(-1px); }
[data-testid="stButton"] button[kind="primary"] { background:linear-gradient(135deg,#22d58f,#14a878)!important; color:#07130e!important; border:0!important; }
[data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea, [data-testid="stSelectbox"] div[data-baseweb="select"] { border-radius:11px!important; }
[data-testid="stFileUploader"] { border:1px dashed rgba(39,217,154,.3); border-radius:14px; background:rgba(18,29,39,.38); padding:5px; }
[data-testid="stExpander"] { border:1px solid var(--dt-border)!important; border-radius:13px!important; background:rgba(18,26,36,.5)!important; }
hr { border-color:rgba(148,163,184,.14)!important; }
[data-testid="stAlert"] { border-radius:13px!important; }
[data-testid="stPlotlyChart"] { border:1px solid rgba(148,163,184,.10); border-radius:15px; padding:4px; background:rgba(16,22,30,.38); }
@media(max-width:900px) {
 [data-testid="stMain"] .block-container { padding-left:1rem; padding-right:1rem; }
 [data-testid="stMetric"] { padding:12px; border-radius:13px; }
}
</style>
""", unsafe_allow_html=True)


# Encrypted browser cookie used only to restore authentication after a reload.
_AUTH_COOKIE_NAME = "dt_auth_session_v1"
_AUTH_COOKIE_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days; Supabase refresh token rules still apply.
# Keep one cookie-controller instance per Streamlit browser session. A module-level
# controller can accidentally share component state between concurrent sessions.
if "_dt_auth_cookie_controller" not in st.session_state:
    st.session_state["_dt_auth_cookie_controller"] = CookieController(
        key="dreamztree_auth_cookie_controller"
    )
_auth_cookie_controller = st.session_state["_dt_auth_cookie_controller"]
RemoveEmptyElementContainer()


def _auth_cipher():
    """Load the server-side Fernet key from Streamlit Secrets or environment."""
    key = str(os.environ.get("AUTH_COOKIE_KEY", "")).strip()
    if not key:
        try:
            key = str(st.secrets["AUTH_COOKIE_KEY"]).strip()
        except Exception:
            key = ""
    if not key:
        return None
    try:
        return Fernet(key.encode("utf-8"))
    except Exception:
        st.error("AUTH_COOKIE_KEY is invalid. Add a valid Fernet key in Streamlit Secrets.")
        return None


def _save_auth_cookie(payload):
    """Persist an encrypted, short-lived auth payload in the user's browser."""
    cipher = _auth_cipher()
    if cipher is None:
        st.error("Persistent login is not configured. Add AUTH_COOKIE_KEY to Streamlit Secrets.")
        return False
    try:
        token = cipher.encrypt(json.dumps(payload).encode("utf-8")).decode("ascii")
        # The installed streamlit-cookies-controller 0.0.4 API documents
        # set(name, value). Avoid unsupported keyword arguments.
        _auth_cookie_controller.set(_AUTH_COOKIE_NAME, token)
        # The component writes in the browser asynchronously. Give it time to
        # commit the cookie before the login flow triggers a Streamlit rerun.
        time.sleep(1.0)
        return True
    except Exception as exc:
        st.warning(f"Could not save the persistent login cookie: {exc}")
        return False


def _delete_auth_cookie():
    try:
        _auth_cookie_controller.remove(_AUTH_COOKIE_NAME)
    except Exception:
        pass


def _restore_auth_cookie(client):
    """Restore a signed-in user and retain a safe diagnostic if restoration fails."""
    if st.session_state.get("authenticated"):
        return True
    st.session_state.pop("_dt_auth_restore_error", None)

    try:
        cookies = _auth_cookie_controller.getAll()
        if not isinstance(cookies, dict) or _AUTH_COOKIE_NAME not in cookies:
            time.sleep(1.0)
            cookies = _auth_cookie_controller.getAll()
    except Exception as exc:
        st.session_state["_dt_auth_restore_error"] = (
            "The browser cookie component could not be read (" + type(exc).__name__ + ")."
        )
        return False

    if not isinstance(cookies, dict):
        st.session_state["_dt_auth_restore_error"] = "The browser cookie component has not finished loading."
        return False

    encrypted = cookies.get(_AUTH_COOKIE_NAME)
    if not encrypted:
        # A missing cookie is normal for a first-time visitor or a signed-out user.
        # Do not expose it as an authentication error on the public login screen.
        return False

    cipher = _auth_cipher()
    if cipher is None:
        st.session_state["_dt_auth_restore_error"] = "AUTH_COOKIE_KEY is missing or is not a valid Fernet key."
        return False
    try:
        payload = json.loads(cipher.decrypt(str(encrypted).encode("ascii"), ttl=_AUTH_COOKIE_TTL_SECONDS))
    except InvalidToken:
        # Do not delete the cookie yet: preserve evidence while diagnosing.
        st.session_state["_dt_auth_restore_error"] = (
            "The cookie could not be decrypted or has expired. Check that AUTH_COOKIE_KEY "
            "has not changed since the cookie was created."
        )
        return False
    except (ValueError, TypeError, json.JSONDecodeError):
        st.session_state["_dt_auth_restore_error"] = "The decrypted session data is not valid JSON."
        return False
    except Exception as exc:
        st.session_state["_dt_auth_restore_error"] = "Cookie decoding failed (" + type(exc).__name__ + ")."
        return False

    if not isinstance(payload, dict):
        st.session_state["_dt_auth_restore_error"] = "The session cookie does not contain a valid session record."
        return False

    method = payload.get("method")
    if method == "legacy":
        username = str(payload.get("username", "")).strip()
        if not username:
            st.session_state["_dt_auth_restore_error"] = "The legacy session cookie has no username."
            return False
        try:
            legacy_users = dict(st.secrets["auth"]["users"])
        except Exception:
            legacy_users = {}
        env_admin_user = os.environ.get("ADMIN_USERNAME", "").strip()
        env_admin_password = os.environ.get("ADMIN_PASSWORD", "")
        if env_admin_user and env_admin_password:
            legacy_users.setdefault(env_admin_user, env_admin_password)
        if username not in legacy_users:
            st.session_state["_dt_auth_restore_error"] = (
                "The cookie belongs to a legacy username that is not present in the current admin configuration."
            )
            return False
        st.session_state["authenticated"] = True
        st.session_state["authenticated_user"] = username
        st.session_state["auth_method"] = "legacy"
        return True

    if method == "supabase":
        refresh_token = str(payload.get("refresh_token", "")).strip()
        if not refresh_token or client is None:
            st.session_state["_dt_auth_restore_error"] = "The Supabase refresh token is missing or Supabase is not configured."
            return False
        try:
            refreshed = client.auth.refresh_session(refresh_token)
            session = getattr(refreshed, "session", None)
            user = getattr(refreshed, "user", None)
            if not session or not user:
                st.session_state["_dt_auth_restore_error"] = "Supabase did not return a valid refreshed session and user."
                return False
            st.session_state["supabase_access_token"] = session.access_token
            st.session_state["supabase_refresh_token"] = session.refresh_token
            st.session_state["authenticated"] = True
            st.session_state["authenticated_user"] = user.email or payload.get("email", "")
            st.session_state["auth_method"] = "supabase"
            try:
                client.auth.set_session(session.access_token, session.refresh_token)
            except Exception:
                pass
            _save_auth_cookie({
                "method": "supabase",
                "refresh_token": session.refresh_token,
                "email": user.email or payload.get("email", ""),
            })
            return True
        except Exception as exc:
            # Preserve the cookie during diagnosis; the next login can overwrite it.
            st.session_state["_dt_auth_restore_error"] = (
                "Supabase rejected or could not refresh the saved session (" + type(exc).__name__ + ")."
            )
            return False

    st.session_state["_dt_auth_restore_error"] = "The session cookie contains an unknown authentication method."
    return False

# The lamp pull is a small Streamlit custom component so pointer dragging can
# redraw the real SVG cord in the browser (st.markdown scripts cannot do this).
_DT_LAMP_COMPONENT_DIR = Path(__file__).resolve().parent / ".dt_lamp_drag_component"
_DT_LAMP_COMPONENT_DIR.mkdir(parents=True, exist_ok=True)
_DT_LAMP_COMPONENT_HTML = r'''<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
html,body{margin:0;width:100%;height:100%;overflow:hidden;background:transparent}*{box-sizing:border-box}
#stage{position:relative;width:72px;height:250px;background:transparent;touch-action:none;user-select:none;-webkit-user-select:none}
svg{position:absolute;inset:0;width:72px;height:250px;overflow:visible;touch-action:none}
#cord{fill:none;stroke:#17191d;stroke-width:2.2;stroke-linecap:round;filter:drop-shadow(0 1px 1px #000)}
#highlight{fill:none;stroke:rgba(210,215,225,.34);stroke-width:.65;stroke-linecap:round}
#bead{cursor:grab;touch-action:none;filter:drop-shadow(0 2px 2px rgba(0,0,0,.7))}
#bead:active{cursor:grabbing}
#beadCore{fill:url(#gold);stroke:#6f4b16;stroke-width:.8}
#shine{fill:none;stroke:rgba(255,245,190,.85);stroke-width:1.1;stroke-linecap:round}
</style></head><body><div id="stage" aria-label="Pull the lamp cord">
<svg viewBox="0 0 72 250" role="img" aria-label="Lamp pull cord">
<defs><linearGradient id="gold" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#9b6c24"/><stop offset=".32" stop-color="#f1ca69"/><stop offset=".58" stop-color="#fff0aa"/><stop offset="1" stop-color="#a87322"/></linearGradient></defs>
<path id="cord" d="M36 0 Q36 84 36 183"/><path id="highlight" d="M36.6 1 Q36.6 84 36.6 183"/>
<g id="bead" transform="translate(36 183)"><circle id="beadCore" r="6.1"/><path id="shine" d="M-2.5 -3.4 Q-4 -1.8 -3.3 .2"/></g>
</svg></div>
<script>
(function(){
 const stage=document.getElementById('stage'),cord=document.getElementById('cord'),hi=document.getElementById('highlight'),bead=document.getElementById('bead');
 const anchorX=36, restY=183; let drag=false,startY=0,offsetY=0,offsetX=0,raf=0,pulls=0,velocity=0,lastY=0,lastT=0;
 function draw(x,y){const bend=x*.24;const midY=(restY+y)*.5;const d=`M ${anchorX} 0 Q ${anchorX+bend} ${midY} ${anchorX+x} ${restY+y}`;cord.setAttribute('d',d);hi.setAttribute('d',`M ${anchorX+.7} 1 Q ${anchorX+bend+.7} ${midY} ${anchorX+x+.7} ${restY+y}`);bead.setAttribute('transform',`translate(${anchorX+x} ${restY+y})`)}
 function spring(){cancelAnimationFrame(raf);let y=offsetY,v=velocity,x=offsetX;let prev=performance.now(),start=prev;function tick(now){const dt=Math.min((now-prev)/1000,.032);prev=now;const a=-210*y-25*v;v+=a*dt;y+=v*dt;if(Math.abs(y)<.16&&Math.abs(v)<1.2){y=0;draw(0,0);return}draw(x*Math.exp(-(now-start)*.012),y);raf=requestAnimationFrame(tick)}raf=requestAnimationFrame(tick)}
 function down(e){if(e.button!==undefined&&e.button!==0)return;drag=true;stage.setPointerCapture?.(e.pointerId);bead.setPointerCapture?.(e.pointerId);startY=e.clientY;lastY=startY;lastT=performance.now();offsetY=0;velocity=0;cancelAnimationFrame(raf);e.preventDefault()}
 function move(e){if(!drag)return;const now=performance.now(),dt=Math.max(.008,(now-lastT)/1000);const dy=e.clientY-startY;offsetY=Math.max(0,Math.min(86,dy));offsetX=Math.max(-18,Math.min(18,(e.clientX-(stage.getBoundingClientRect().left+anchorX))*.3));velocity=(e.clientY-lastY)/dt;lastY=e.clientY;lastT=now;draw(offsetX,offsetY);e.preventDefault()}
 function up(e){if(!drag)return;drag=false;const pulled=offsetY>8;const releaseY=offsetY;velocity=Math.max(-500,Math.min(500,velocity*.45));if(!pulled){offsetY=0;offsetX=0;draw(0,0);return}pulls++;window.parent.postMessage({isStreamlitMessage:true,type:'streamlit:setComponentValue',value:{pulls:pulls,stamp:Date.now()}},'*');offsetY=releaseY;spring();e.preventDefault()}
 bead.addEventListener('pointerdown',down);stage.addEventListener('pointermove',move);stage.addEventListener('pointerup',up);stage.addEventListener('pointercancel',up);stage.addEventListener('lostpointercapture',()=>{if(drag){drag=false;spring()}});
 window.addEventListener('message',e=>{const d=e.data||{};if(d.type==='streamlit:render'){if(d.args&&typeof d.args.pulls==='number')pulls=Math.max(pulls,d.args.pulls);}});
 window.parent.postMessage({isStreamlitMessage:true,type:'streamlit:componentReady',apiVersion:1},'*');window.parent.postMessage({isStreamlitMessage:true,type:'streamlit:setFrameHeight',height:250},'*');draw(0,0);
})();
</script></body></html>'''
_DT_LAMP_COMPONENT_FILE = _DT_LAMP_COMPONENT_DIR / "index.html"
if not _DT_LAMP_COMPONENT_FILE.exists() or _DT_LAMP_COMPONENT_FILE.read_text(encoding="utf-8") != _DT_LAMP_COMPONENT_HTML:
    _DT_LAMP_COMPONENT_FILE.write_text(_DT_LAMP_COMPONENT_HTML, encoding="utf-8")
_dt_lamp_drag = components.declare_component("dt_lamp_drag", path=str(_DT_LAMP_COMPONENT_DIR))

# Default mapping from the existing Dreamztree report. Edit or extend in the Mapping editor.
DEFAULT_MAPPINGS = [
    ("Jincy |01| healthacreleads campaign", "Jincy", "Healthcare", "Mangaf"),
    ("hishana/bahrain/computer/29/11", "Hishana", "Computer", "Bahrain"),
    ("healthcare | hishana | bahrain | 2/12/2025", "Hishana", "Healthcare", "Bahrain"),
    ("healthcare placement | arya | 15/12/2025 engagement", "Arya", "Healthcare", "Salmiya"),
    ("german | ligin | 20/1/26 engagement campaign", "Ligin", "German", "Salmiya"),
    ("healthcare | ligin | 22/1/26 engagement campaign", "Ligin", "Healthcare", "Salmiya"),
    ("healthcare | seetha | 19 /2/26 engagement campaign", "Seetha", "Healthcare", "Bahrain"),
    ("computer | hishana | 19/2/26", "Hishana", "Computer", "Bahrain"),
    ("computer | seetha | 19/2/26", "Seetha", "Computer", "Bahrain"),
    ("mangaf | german |27/2/26", "Aswathy", "German", "Salmiya"),
    ("ligin | ielts | 28/2/26", "Ligin", "IELTS", "Salmiya"),
    ("jincy | logistics | 2/3/26", "Jincy", "Logistics", "Mangaf"),
    ("arya | philipi | 14/3/26", "Arya", "Philipi", "Salmiya"),
    ("sethu | boost video | 15/3/26", "Sethu", "Boost Video", "Mangaf"),
    ("jincy | safety course | 26/3/26", "Jincy", "Safety Course", "Mangaf"),
    ("healthcare | seetha | 27/3/26", "Seetha", "Healthcare", "Bahrain"),
    ("practical video | arya | 28/3/26", "Arya", "Practical Video", "Salmiya"),
    ("teacher training | arya | 30/3/26", "Arya", "Teacher Training", "Salmiya"),
    ("computer | arya | 30/3/26", "Arya", "Computer", "Salmiya"),
    ("sethu | testimonial healthcare | 2/4/26", "Sethu", "Healthcare", "Mangaf"),
    ("jincy | professional career courses | 3/4/26", "Jincy", "Professional Courses", "Mangaf"),
    ("prometric | arya | 4/3/26", "Arya", "Prometric", "Salmiya"),
    ("jincy | teacher training | 13/4/26", "Jincy", "Teacher Training", "Mangaf"),
    ("jincy | german  | 13/4/26", "Jincy", "German", "Mangaf"),
    ("hishana | tuition | 13/4/26", "Hishana", "Tuition", "Bahrain"),
    ("ligin | prometric | 16/4/26", "Ligin", "Prometric", "Salmiya"),
    ("arya  | healthcare(intership) | 18/4/26", "Arya", "Healthcare", "Salmiya"),
    ("arya  | spa | 30/4/26", "Arya", "Spa", "Salmiya"),
    ("jincy | autocad | 30/4/26", "Jincy", "Autocad", "Mangaf"),
    ("jincy | hospital administration | 5/5/26", "Jincy", "Hospital Admin", "Mangaf"),
    ("jincy | language training | 6/5/26", "Jincy", "Language Training", "Mangaf"),
    ("caregiving anakha 09/05/2026", "Anakha", "Caregiving", "Bahrain"),
    ("hishana new | healthcare | 11/5/26", "Hishana", "Healthcare", "Bahrain"),
    ("hishana | phonics | 10/5/26", "Hishana", "Phonics", "Bahrain"),
    ("hishna new | tuition | 10/5/26", "Hishana", "Tuition", "Bahrain"),
    ("hishana | healthcare | 11/5/26", "Hishana", "Healthcare", "Bahrain"),
    ("ligin | healthcare  | 16/5/26", "Ligin", "Healthcare", "Salmiya"),
    ("jincy | ielts  | 16/5/26", "Jincy", "IELTS", "Mangaf"),
    ("arya  | spa video | 18/5/26", "Arya", "Spa", "Salmiya"),
    ("jincy   | influencer ad new | 18/5/26", "Jincy", "Influencer Ad", "Mangaf"),
    ("seetha  | tuition  | 18/5/26", "Seetha", "Tuition", "Bahrain"),
    ("vedhika | healthcare | 19/5/26", "Vedhika", "Healthcare", "Kerala"),
    ("arya  | spa ad new | 20/5/26", "Arya", "Spa", "Salmiya"),
    ("vedhika | healthcare | 20/5/26", "Vedhika", "Healthcare", "Kerala"),
    ("jincy | language training | 20/5/26", "Jincy", "Language Training", "Mangaf"),
    ("hishana  | healthcare | 21/5/26", "Hishana", "Healthcare", "Bahrain"),
    ("seetha | healthcare | 25/5/26", "Seetha", "Healthcare", "Bahrain"),
    ("seetha | tution | 29-05-2026", "Seetha", "Tuition", "Bahrain"),
    ("sethu | tuition | 27-05-2026", "Sethu", "Tuition", "Mangaf"),
    ("seetha  | healthcare | 1/6/26", "Seetha", "Healthcare", "Bahrain"),
    ("anakha | healthcare | 3/6/26", "Anakha", "Healthcare", "Bahrain"),
    ("montessori | ligin  | 5/6/26", "Ligin", "Montessori", "Salmiya"),
    ("ligin | hospital administration | 05 | 06 | 2026", "Ligin", "Hospital Admin", "Salmiya"),
    ("healthcare  | vedhika | 9/6/26", "Vedhika", "Healthcare", "Kerala"),
    ("anakha | summer camp | 9/6/26", "Anakha", "Summer Camp", "Bahrain"),
    ("anakha | healthcare | 10/6/26", "Anakha", "Healthcare", "Bahrain"),
    ("ligin  | josun video | 11/6/26", "Ligin", "Josun Video", "Salmiya"),
    ("tuition  | anakha | 12/6/26", "Anakha", "Tuition", "Bahrain"),
    ("jincy | computer  |  14/6/26", "Jincy", "Computer", "Mangaf"),
    ("jincy  | post bsc | 14/6/26", "Jincy", "Post BSC", "Mangaf"),
    ("nissi | nanny course  | 16/6/26", "Nissi", "Nanny Course", "Mangaf"),
    ("vipin  | healthcare  | 16/6/26", "Vipin", "Healthcare", "Kerala"),
    ("aswathy | healthcare  | 18/6/26", "Aswathy", "Healthcare", "Kerala"),
    ("anupama | healthcare | 18/6/26", "Anupama", "Healthcare", "Kerala"),
    ("anupama | healthcare | 20/6/26", "Anupama", "Healthcare", "Kerala"),
    ("seetha  | ielts | 24/6/26", "Seetha", "IELTS", "Bahrain"),
    ("seetha  | cg | 24/6/26", "Seetha", "Caregiving", "Bahrain"),
    ("anupama | practical video | 24/6/26", "Anupama", "Practical Video", "Kerala"),
    ("nissi | computer | 25/6/26", "Nissi", "Computer", "Mangaf"),
    ("sushma | ielts | 25/6/26", "Sushma", "IELTS", "Mangaf"),
    ("shelbin hiring gda&gna 6/29/2026 campaign", "Shelbin", "Hiring", "Kerala"),
    ("sushma autocad  7/7/2026 campaign", "Sushma", "Autocad", "Mangaf"),
    ("nursing  tutor h shelbin 08/07/2026", "Shelbin", "Nursing Tutor", "Kerala"),
    ("roshni cg 08/07/2026", "Roshni", "Caregiving", "Kerala"),
    ("hishana pte 10/07/2026", "Hishana", "PTE", "Bahrain"),
    ("nissi cg 16/07/2026", "Nissi", "Caregiving", "Mangaf"),
    ("hiring | german | dani | 24/6/26", "Dani", "German", "Kerala"),
    ("dani  cg 20/07/2026", "Dani", "Caregiving", "Kerala"),
    ("hospital am shelbin 31/07/2026", "Shelbin", "Hospital Admin", "Kerala"),
    ("ham sushma 31/07/2026", "Sushma", "HAM", "Mangaf"),
    ("sushma teacher 31/07/2026", "Sushma", "Teacher Training", "Mangaf"),
    ("shelbin hr 04/08/2026", "Shelbin", "HR", "Kerala"),
    ("dani | healthcare  | 7/8/26", "Dani", "Healthcare", "Kerala"),
    ("anupama j&v 11/08/2026", "Anupama", "J&V", "Kerala"),
    ("jincy j&v 12/08/2026", "Jincy", "J&V Video", "Mangaf"),
    ("jincy | logistics | 13/8/26", "Jincy", "Logistics", "Mangaf"),
    ("hishana | ielts | 13/8/26", "Hishana", "IELTS", "Bahrain"),
    ("sushma | language training | 14/8/26", "Sushma", "Language Training", "Mangaf"),
    ("hishana  | computer | 14/8/26", "Hishana", "Computer", "Bahrain"),
    ("seetha | language training | 14/8/26", "Seetha", "Language Training", "Bahrain"),
    ("sushma | safety course | 17/8/26", "Sushma", "Safety Course", "Mangaf"),
    ("arya gda 24/08/2026", "Arya", "GDA", "Salmiya"),
    ("hishana tuition 24/08/2026", "Hishana", "Tuition", "Bahrain"),
    ("arya cg phili 27/08/2026", "Arya", "Caregiving", "Salmiya"),
    ("nissi tuition 27/08/2026", "Nissi", "Tuition", "Mangaf"),
    ("hishana tuition 27/08/2026", "Hishana", "Tuition", "Bahrain"),
    ("nissi house keeping 28/08/2026", "Nissi", "House Keeping", "Mangaf"),
    ("nissi | tuition video | 31/8/26", "Nissi", "Tuition Video", "Mangaf"),
    ("hishana tuition 31/08/2026", "Hishana", "Tuition", "Bahrain"),
    ("aswathy cg 29/08/2026", "Aswathy", "Caregiving", "Kerala"),
    ("ligin | german | 3/9/26", "Ligin", "German", "Salmiya"),
    ("ligin teacher training 3/9/26", "Ligin", "Teacher Training", "Salmiya"),
    ("jincy | language training | 4/9/26", "Jincy", "Language Training", "Mangaf"),
    ("jincy safety 05/09/2026", "Jincy", "Safety Course", "Mangaf"),
    ("hishana | healthcare | 5/9/26", "Hishana", "Healthcare", "Bahrain"),
    ("hishana german 05/09/2026", "Hishana", "German", "Bahrain"),
    ("shabna commerce 05/09/2026", "Shabna", "Commerce", "Bahrain"),
    ("jincy | healthcare | call | 7/9/26", "Jincy", "Healthcare", "Mangaf"),
    ("arya call cg 07/09/2026", "Arya", "Caregiving", "Salmiya"),
    ("renjith medical hiring 07/09/2026", "Renjith", "Medical Hiring", "Kerala"),
    ("renjith coordinator hiring 09/09/2026", "Renjith", "Coordinator Hiring", "Kerala"),
    ("anju hiring 11/09/2026", "Anju", "Hiring", "Kerala"),
    ("hishana phys tuition 12/09/2026", "Hishana", "Phys Tuition", "Bahrain"),
    ("roshni hiring gda 12/09/2026", "Roshni", "Hiring GDA", "Kerala"),
    ("roshni | healthcare | 14/9/26", "Roshni", "Healthcare", "Kerala"),
    ("roshni german 21/09/2026", "Roshni", "German", "Kerala"),
    ("jincy | digital marketing | 23/9/26", "Jincy", "Digital Marketing", "Mangaf"),
    ("vipin kerala | healthcare | 1/10/26", "Vipin", "Healthcare", "Kerala"),
    ("aswathy kuwait computer 02/10/2026", "Aswathy", "Computer", "Mangaf"),
    ("hishana tuition 03/10/2026", "Hishana", "Tuition", "Bahrain"),
    ("hishana tuition 05/10/2026", "Hishana", "Tuition", "Bahrain"),
    ("test - arya gda 24/08/2026", "Arya", "GDA", "Salmiya"),
    ("arya cg 08/10/2026", "Arya", "Caregiving", "Salmiya"),
    ("roshni cg 10/10/2026", "Roshni", "Caregiving", "Kerala"),
    ("arya | healthcare | 12/10/26", "Arya", "Healthcare", "Salmiya"),
    ("aswathy kuwait | healthcare | 12/10/26", "Aswathy", "Healthcare", "Mangaf"),
    ("shabna | healthcare | testimonials | 15/10/26", "Shabna", "Healthcare", "Bahrain"),
    ("nissi tuition 15/10/2026", "Nissi", "Tuition", "Mangaf"),
    ("aswathy tuition kuwait 15/10/2026", "Aswathy", "Tuition", "Mangaf"),
    ("awsathy cg 16/10/2026", "Aswathy", "Caregiving", "Kerala"),
    ("awsathy cg kerala 16/10/2026", "Aswathy", "Caregiving", "Kerala"),
    ("ajay dm 17/10/2026", "Ajay", "Digital Marketing", "Kerala"),
    ("vipin dca 20/10/2026", "Vipin", "DCA", "Kerala"),
    ("vipin cg 08/09/2026", "Vipin", "Caregiving", "Kerala"),
    ("nissi hiring 09/09/2026", "Nissi", "Hiring", "Mangaf"),
    ("vipin cg", "Vipin", "Caregiving", "Kerala"),
    ("shabna | healthcare 19 /2/26 engagement campaign", "Shabna", "Healthcare", "Bahrain"),
    ("shabna|computer | 19/2/26", "Shabna", "Computer", "Bahrain"),
    ("aswathy kuwait | boost video | 15/3/26", "Aswathy", "Boost Video", "Mangaf"),
    ("aswathy kuwait| testimonial healthcare | 2/4/26", "Aswathy", "Healthcare", "Mangaf"),
    ("shabna | healthcare | 1/6/26", "Shabna", "Healthcare", "Bahrain"),
    ("shabna | language training | 14/8/26", "Shabna", "Language Training", "Bahrain"),
    ("jincy healthcare 24/08/2026", "Jincy", "Healthcare", "Mangaf"),
    ("aswathy kerala | healthcare | 1/10/26", "Aswathy", "Healthcare", "Kerala"),
    ("aswathy cg kerala 16/10/2026", "Aswathy", "Caregiving", "Kerala"),
    ("hishana cg call 17/10/2026", "Hishana", "Caregiving", "Bahrain"),
    ("jincy cg 21/10/2026", "Jincy", "Caregiving", "Mangaf"),
    ("Arun | Healthcare | 6/11/26", "Arun", "Healthcare", "Salmiya"),
    ("Arun | Digital Marketing | 6/11/26", "Arun", "Digital Marketing", "Salmiya"),
    ("Arun | SPA | 6/11/26", "Arun", "SPA", "Salmiya"),
    # Campaigns visible in the 17 Nov 2026 review list. Unknown fields stay blank.
    ("Arya Dental 11/11/2026", "Arya", "Dental", "Salmiya"),
    ("Sushma Airline 12/11/2026", "Sushma", "Airline", "Mangaf"),
    ("Sherin Tele Hiring 13/11/2026", "Sherin", "Hiring", "Kerala"),
    ("Nissi TTC 13/11/2026", "Nissi", "TTC", "Mangaf"),
    ("Arya Workshop 14/11/2026", "Arya", "Workshop", "Salmiya"),
    ("Jincy Workshop Safety", "Jincy", "Workshop Safety", "Mangaf"),
    ("Arya DM 11/11/2026", "Arya", "Digital Marketing", "Salmiya"),
    ("Shabna Winter Camp 12/11/2026", "Shabna", "Winter Camp", "Bahrain"),
    ("Sushma Computer 13/11/2026", "Sushma", "Computer", "Mangaf"),
    ("Sushma Construction 13/11/2026", "Sushma", "Construction Industrial", "Mangaf"),
    ("Nissi Hiring Tele caller 14/11/2026", "Nissi", "Hiring", "Mangaf"),
    ("Anupama J&V 11/08/2026", "Anupama", "J&V", "Kerala"),
    ("Anupama Practical Video", "Anupama", "Healthcare", "Kerala"),
    ("Jincy Influencer Ad new", "Jincy", "Influencer Ad", "Mangaf"),
    ("Hishana All Course", "Hishana", "All Course", "Bahrain"),
    ("Aswathy Kuwait Boost Video", "Aswathy", "Boost Video", "Mangaf"),
    ("Arya CG Winter Offer 16/11/2026", "Arya", "Caregiving Winter Offer", "Salmiya"),
    ("Shabna Commerce 05/09/2026", "Shabna", "Commerce", "Bahrain"),
    ("Shabna French & Computer Sciences Tuition 30/10/2026", "Shabna", "French & Computer Sciences Tuition", "Bahrain"),
    ("montessori | Ligin | 5/6/26", "Ligin", "Montessori", "Salmiya"),
    ("Awsathy Kerala | Healthcare | 1/10/26", "Aswathy", "Healthcare", "Kerala"),
    ("Vipin DCA 20/10/2026", "Vipin", "DCA", "Kerala"),
    ("Nanny Hiring Vipin 07/11/2026", "Vipin", "Hiring", "Kerala"),
    ("Febin Accountant Hiring 12/11/2026", "Febin", "Hiring", "Kerala"),
]

BRANCH_ORDER = ["Mangaf", "Salmiya", "Bahrain", "Kerala"]
STAFF_ORDER = {
    "Mangaf": ["Jincy", "Sethu", "Nissi", "Sushma", "Aswathy"],
    "Salmiya": ["Arun", "Arya", "Ligin", "Aswathy"],
    "Bahrain": ["Hishana", "Anakha", "Seetha", "Shabna"],
    "Kerala": ["Anupama", "Vedhika", "Vipin", "Aswathy", "Roshni", "Shelbin", "Ajay", "Dani", "Renjith", "Anju", "Biju"],
}
MANUAL_FALLBACK_KWD_FACTOR = 0.308  # Previous organization setting; used only if API fails or manual mode is selected.

@st.cache_data(ttl=86400, show_spinner=False)
def fetch_usd_kwd_rate():
    """Fetch the latest published USD->KWD reference rate; cache for 24 hours.

    Frankfurter's ECB-based feed does not cover every currency, including KWD,
    so use the free open.er-api.com latest-rates endpoint instead.
    """
    url = "https://open.er-api.com/v6/latest/USD"
    response = requests.get(url, timeout=8)
    response.raise_for_status()
    payload = response.json()
    if payload.get("result") != "success":
        raise ValueError("The exchange-rate provider did not return success.")
    rate = float(payload["rates"]["KWD"])
    rate_date = str(payload.get("time_last_update_utc", "")).strip()
    if rate <= 0 or not rate_date:
        raise ValueError("The API returned an invalid rate or missing update date.")
    return rate, rate_date

def normalize(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()

def read_mapping_file(upload):
    if upload is None:
        return pd.DataFrame(DEFAULT_MAPPINGS, columns=["Campaign", "Staff", "Course", "Branch"])
    try:
        df = pd.read_excel(upload) if upload.name.lower().endswith((".xlsx", ".xls")) else pd.read_csv(upload)
        cols = {normalize(c): c for c in df.columns}
        needed = ["campaign", "staff", "course", "branch"]
        if not all(x in cols for x in needed):
            st.error("Mapping file must have columns: Campaign, Staff, Course, Branch.")
            return pd.DataFrame(DEFAULT_MAPPINGS, columns=["Campaign", "Staff", "Course", "Branch"])
        return df[[cols[x] for x in needed]].rename(columns={cols[x]: x.title() for x in needed}).fillna("")
    except Exception as e:
        st.error(f"Could not read mapping file: {e}")
        return pd.DataFrame(DEFAULT_MAPPINGS, columns=["Campaign", "Staff", "Course", "Branch"])

def infer_campaign(name, mappings):
    """Resolve campaign using exact/partial mappings, staff aliases, course clues and branch rules."""
    original_name = str(name or "")
    key = normalize(original_name)
    tokens = set(key.split())

    # Canonical staff-to-branch rules. Aswathy's branch depends on the course.
    staff_branch_rules = {
        "Jincy": "Mangaf", "Sethu": "Mangaf", "Nissi": "Mangaf", "Sushma": "Mangaf",
        "Arun": "Salmiya", "Arya": "Salmiya", "Ligin": "Salmiya",
        "Hishana": "Bahrain", "Anakha": "Bahrain", "Seetha": "Bahrain", "Shabna": "Bahrain",
        "Anupama": "Kerala", "Vedhika": "Kerala", "Vipin": "Kerala", "Roshni": "Kerala",
        "Shelbin": "Kerala", "Ajay": "Kerala", "Dani": "Kerala", "Renjith": "Kerala",
        "Anju": "Kerala", "Biju": "Kerala", "Febin": "Kerala", "Aswathy": "",
    }
    staff_aliases = {
        "Aswathy": ["aswathy", "awsathy", "aswathi"],
        "Hishana": ["hishana", "hishna"],
        "Shabna": ["shabna", "shabana"],
        "Vipin": ["vipin", "vipin"],
        "Anupama": ["anupama"],
    }

    # Start with any exact mapping, but keep filling missing fields rather than returning early.
    staff = course = branch = ""
    exact = mappings[mappings["Campaign"].astype(str).map(normalize) == key]
    if not exact.empty:
        row = exact.iloc[0]
        staff = str(row.get("Staff", "") or "").strip()
        course = str(row.get("Course", "") or "").strip()
        branch = str(row.get("Branch", "") or "").strip()

    # Staff can appear anywhere in the campaign, including known spelling variants.
    hits = []
    for canonical in staff_branch_rules:
        aliases = staff_aliases.get(canonical, [canonical.lower()])
        if any(re.search(r"\b" + re.escape(normalize(alias)) + r"\b", key) for alias in aliases):
            hits.append(canonical)
    hits = list(dict.fromkeys(hits))
    if not staff and len(hits) == 1:
        staff = hits[0]

    # Identify a course from the whole campaign string. Longer/more-specific terms first.
    course_aliases = [
        (r"\bcaregiving\b|\bcaregiver\b", "Caregiving"),
        (r"\ball\s+courses?\b", "All Course"),
        (r"\bpractical\s+video\b", "Practical Video"),
        (r"\bj\s*&\s*v\b|\bj\s+and\s+v(?:\s+video)?\b|\bj\s+v(?:\s+video)?\b", "J&V"),
        (r"\btestimonial\s+healthcare\b", "Healthcare"),
        (r"\bnursing\s+tutor\b", "Nursing Tutor"),
        (r"\bhospital\s+administration\b|\bhospital\s+admin\b", "Hospital Admin"),
        (r"\boffice\s+management\b", "Office Management"),
        (r"\bhigher\s+education\b", "Higher Education"),
        (r"\bteacher\s+training\b", "Teacher Training"),
        (r"\blanguage\s+training\b", "Language Training"),
        (r"\bdigital\s+marketing\b|\bdm\b", "Digital Marketing"),
        (r"\bworkshop\s+safety\b", "Workshop Safety"),
        (r"\bsafety\s+course\b|\bsafety\b", "Safety Course"),
        (r"\bhealthcare\b|\bhealth\s+care\b", "Healthcare"),
        (r"\bcomputer\b", "Computer"), (r"\bgerman\b", "German"),
        # Keep hiring campaigns separate from regular tuition campaigns.
        (r"\btuition\s+hiring\b|\btution\s+hiring\b", "Tuition Hiring"),
        (r"\btuition\b|\btution\b", "Tuition"), (r"\bielts\b", "IELTS"),
        (r"\bprometric\b", "Prometric"), (r"\bmontessori\b", "Montessori"),
        (r"\bphonics\b", "Phonics"), (r"\bautocad\b", "Autocad"),
        (r"\blogistics\b", "Logistics"), (r"\bnanny\s+course\b", "Nanny Course"),
        (r"\bhouse\s+keeping\b", "House Keeping"), (r"\bsummer\s+camp\b", "Summer Camp"), (r"\bwinter\s+camp\b", "Winter Camp"),
        (r"\bmedical\s+hiring\b", "Medical Hiring"), (r"\bcoordinator\s+hiring\b", "Coordinator Hiring"),
        (r"\bhiring\b", "Hiring"), (r"\bcommerce\b", "Commerce"),
        (r"\bspa\b", "Spa"), (r"\bgda\b", "GDA"), (r"\bgna\b", "GNA"),
        (r"\bcg\b", "Caregiving"), (r"\bdca\b", "DCA"), (r"\bpte\b", "PTE"),
        (r"\bham\b", "HAM"), (r"\bhr\b", "HR"), (r"\bphili(?:pi)?\b", "Philipi"),
        (r"\binfluencer\s+ad\b", "Influencer Ad"), (r"\bconstruction(?:\s+industrial)?\b", "Construction Industrial"),
        (r"\bboost\s+video\b", "Boost Video"), (r"\bcomputer\s+course\b", "Computer"),
    ]
    if not course:
        for pattern, label in course_aliases:
            if re.search(pattern, key):
                course = label
                break

    # Treat "Hiring" as a campaign qualifier for EVERY course/staff member.
    # Examples: "Nissi | Tuition Hiring", "Arya | Caregiver Hiring",
    # or "New Staff | German | Hiring" are classified separately from
    # their non-hiring course campaigns without adding person-specific rules.
    has_hiring_qualifier = bool(re.search(r"\bhiring\b", key))
    if has_hiring_qualifier and course and not course.lower().endswith("hiring"):
        course = f"{course} Hiring"

    # Recognize an explicit branch in the campaign.
    explicit_branch = next((b for b in BRANCH_ORDER if re.search(r"\b" + re.escape(normalize(b)) + r"\b", key)), "")
    if not branch and explicit_branch:
        branch = explicit_branch

    # Use mapping evidence to infer missing fields from any two known fields when unique.
    m = mappings.copy().fillna("")
    for col in ["Staff", "Course", "Branch"]:
        m[col] = m[col].astype(str).str.strip()
    if staff and course and not branch:
        rows = m[(m.Staff.map(normalize) == normalize(staff)) & (m.Course.map(normalize) == normalize(course))]
        options = set(rows.Branch[rows.Branch != ""])
        if len(options) == 1:
            branch = next(iter(options))
    if staff and branch and not course:
        rows = m[(m.Staff.map(normalize) == normalize(staff)) & (m.Branch.map(normalize) == normalize(branch))]
        # Only infer a course if the campaign wording or historical match identifies one uniquely.
        campaign_rows = rows[rows.Campaign.astype(str).map(normalize).map(lambda x: any(t in key.split() for t in x.split() if len(t) > 3))]
        options = set(campaign_rows.Course[campaign_rows.Course != ""])
        if len(options) == 1:
            course = next(iter(options))
    if course and branch and not staff:
        rows = m[(m.Course.map(normalize) == normalize(course)) & (m.Branch.map(normalize) == normalize(branch))]
        options = set(rows.Staff[rows.Staff != ""])
        if len(options) == 1:
            staff = next(iter(options))

    # Staff-to-branch rules fill the branch after staff/course detection.
    if staff == "Aswathy":
        c = normalize(course)
        if "computer" in c or "tuition" in c or "boost video" in c:
            branch = branch or "Mangaf"
        elif "german" in c:
            branch = branch or "Salmiya"
        elif any(word in c.split() for word in ["healthcare", "cg", "caregiving"]):
            branch = branch or "Kerala"
        elif explicit_branch:
            branch = explicit_branch
    elif staff and not branch:
        branch = staff_branch_rules.get(staff, "")

    # Staff branch rules are authoritative for staff with one fixed branch.
    if staff in staff_branch_rules and staff != "Aswathy":
        branch = staff_branch_rules[staff]

    # Last chance: exact historical mapping by campaign similarity/known course+staff.
    if staff and course and not branch:
        rows = m[(m.Staff.map(normalize) == normalize(staff)) & (m.Course.map(normalize) == normalize(course))]
        options = set(rows.Branch[rows.Branch != ""])
        if len(options) == 1:
            branch = next(iter(options))

    if staff and course and branch:
        return staff, course, branch, ("Exact mapping" if not exact.empty else "Auto-inferred")
    return staff, course, branch, "Needs review"

def inject_premium_theme():
    """Dreamztree charcoal premium theme with restrained, app-wide motion."""
    st.markdown(r"""
    <style>
    :root {
      --dt-bg:#17191c; --dt-sidebar:#141619; --dt-panel:#202328;
      --dt-panel-raised:#272b31; --dt-border:#30353c; --dt-text:#f5f6f7;
      --dt-muted:#9ba2ac; --dt-accent:#8b5cf6; --dt-accent-soft:rgba(139,92,246,.16);
      --dt-success:#35b879; --dt-warning:#e6a943; --dt-danger:#e26767;
      --dt-fast:150ms; --dt-motion:180ms; --dt-slow:250ms;
      color-scheme:dark;
    }
    @keyframes dt-enter { from{opacity:0;transform:translateY(7px)} to{opacity:1;transform:translateY(0)} }
    @keyframes dt-ambient {
      0%,100%{background-position:0% 0%,100% 100%}
      50%{background-position:5% 4%,95% 96%}
    }
    @keyframes dt-shimmer { 0%{background-position:-180% 0} 100%{background-position:180% 0} }

    .stApp {
      background:
        radial-gradient(ellipse at 12% 8%,rgba(139,92,246,.055),transparent 35%),
        radial-gradient(ellipse at 88% 82%,rgba(74,115,151,.045),transparent 38%),
        var(--dt-bg) !important;
      background-size:120% 120%,120% 120%,auto;
      animation:dt-ambient 36s ease-in-out infinite;
      color:var(--dt-text);
    }
    [data-testid="stAppViewContainer"],[data-testid="stMainBlockContainer"]{background:transparent}
    [data-testid="stHeader"]{background:rgba(20,22,25,.9);border-bottom:1px solid var(--dt-border);backdrop-filter:blur(12px)}
    [data-testid="stSidebar"]{background:var(--dt-sidebar);border-right:1px solid var(--dt-border);transition:width var(--dt-slow) ease}
    [data-testid="stSidebar"] *{color:var(--dt-text)}
    .block-container{max-width:1460px;padding-top:.55rem;padding-bottom:2.5rem}
    h1,h2,h3,h4{color:var(--dt-text);letter-spacing:-.025em;font-weight:650}
    p,label,[data-testid="stMarkdownContainer"]{color:var(--dt-text)}
    [data-testid="stCaptionContainer"],.section-note{color:var(--dt-muted)}

    .hero{
      background:linear-gradient(145deg,#24282e,#1d2025);
      border:1px solid var(--dt-border);border-left:3px solid var(--dt-accent);
      border-radius:14px;padding:22px 24px;margin-bottom:20px;
      box-shadow:0 8px 26px rgba(0,0,0,.12);
      animation:dt-enter 420ms ease-out both;
    }
    .eyebrow{color:#aaa6f4;font-size:.72rem;font-weight:700;text-transform:uppercase;letter-spacing:.12em}
    .hero-title{color:var(--dt-text);font-size:clamp(1.55rem,2.5vw,2.1rem);line-height:1.2;font-weight:700;margin:.4rem 0 .5rem}
    .hero-copy{color:var(--dt-muted);font-size:.94rem}

    [data-testid="stMetric"]{
      background:linear-gradient(145deg,#24282e,#1d2025);
      border:1px solid var(--dt-border);border-radius:14px;padding:16px 18px;
      box-shadow:0 5px 18px rgba(0,0,0,.10);
      animation:dt-enter 420ms ease-out both;
      transition:transform var(--dt-motion) ease,border-color var(--dt-motion) ease,box-shadow var(--dt-motion) ease;
    }
    [data-testid="stMetric"]:hover{border-color:rgba(133,128,232,.62);transform:translateY(-2px);box-shadow:0 10px 26px rgba(0,0,0,.2)}
    [data-testid="stMetricLabel"]{color:var(--dt-muted)!important;font-size:.82rem}
    [data-testid="stMetricValue"]{color:var(--dt-text)!important;font-weight:700}
    [data-testid="stMetricDelta"]{font-weight:600}

    .stButton>button,.stDownloadButton>button,[data-testid="stFormSubmitButton"]>button{
      border-radius:10px;border:1px solid #3a4049;
      transition:transform var(--dt-fast) ease,border-color var(--dt-motion) ease,background var(--dt-motion) ease,box-shadow var(--dt-motion) ease;
    }
    .stButton>button:hover,.stDownloadButton>button:hover,[data-testid="stFormSubmitButton"]>button:hover{
      transform:translateY(-1px);border-color:var(--dt-accent);
      box-shadow:0 5px 16px rgba(133,128,232,.12)
    }
    .stButton>button:active,.stDownloadButton>button:active{transform:scale(.985)}
    input,textarea,[data-baseweb="select"]>div{transition:border-color var(--dt-motion) ease,box-shadow var(--dt-motion) ease}
    input:focus,textarea:focus,[data-baseweb="select"]>div:focus-within{
      border-color:var(--dt-accent)!important;box-shadow:0 0 0 2px var(--dt-accent-soft)!important
    }

    div[data-testid="stTabs"]{border-bottom:1px solid var(--dt-border)}
    div[data-testid="stTabs"] button{color:var(--dt-muted);border-radius:8px 8px 0 0;transition:color var(--dt-motion) ease,background var(--dt-motion) ease}
    div[data-testid="stTabs"] button:hover{color:var(--dt-text);background:var(--dt-accent-soft)}
    div[data-testid="stTabs"] button[aria-selected="true"]{color:#d8d4ff;background:var(--dt-accent-soft);border-bottom:2px solid var(--dt-accent)}
    [data-testid="stDataFrame"],[data-testid="stTable"]{border:1px solid var(--dt-border);border-radius:12px;overflow:hidden}
    [data-testid="stExpander"]{
      background:rgba(32,35,40,.82);border:1px solid var(--dt-border);border-radius:12px;
      transition:border-color var(--dt-motion) ease,box-shadow var(--dt-motion) ease
    }
    [data-testid="stExpander"]:hover{border-color:#505765;box-shadow:0 7px 20px rgba(0,0,0,.12)}
    [data-testid="stExpander"] details>summary{background:rgba(139,92,246,.055);color:var(--dt-text);transition:background var(--dt-motion) ease}
    [data-testid="stExpander"] details>summary:hover{background:rgba(133,128,232,.11)}
    [data-testid="stAlert"]{border-radius:12px;animation:dt-enter 240ms ease-out both}
    [data-testid="stPlotlyChart"]{
      border:1px solid rgba(48,53,60,.72);border-radius:14px;overflow:hidden;
      animation:dt-enter 520ms ease-out both;transition:border-color var(--dt-motion) ease,box-shadow var(--dt-motion) ease
    }
    [data-testid="stPlotlyChart"]:hover{border-color:rgba(133,128,232,.45);box-shadow:0 8px 24px rgba(0,0,0,.13)}
    [data-testid="stFileUploader"] section{
      border:1px dashed #555d69;border-radius:14px;background:rgba(32,35,40,.62);
      transition:border-color var(--dt-motion) ease,background var(--dt-motion) ease
    }
    [data-testid="stFileUploader"] section:hover{border-color:var(--dt-accent);background:rgba(133,128,232,.07)}
    [data-testid="stProgressBar"]>div>div{
      background:linear-gradient(90deg,#7c3aed,#a78bfa,#7c3aed);
      background-size:200% 100%;animation:dt-shimmer 1.5s linear infinite
    }
    .dt-landing,.dt-report-intro{
      background:linear-gradient(135deg,#202329,#1a1d22)!important;
      border:1px solid var(--dt-border)!important;
      box-shadow:0 10px 32px rgba(0,0,0,.14)!important;
      animation:dt-enter 420ms ease-out both
    }
    .dt-landing-kicker,.dt-brand-tag{color:#aaa6f4!important}
    .dt-landing-copy,.dt-report-intro p{color:#b5bdc8!important}
    .dt-landing-actions a{transition:transform var(--dt-motion) ease,border-color var(--dt-motion) ease,background var(--dt-motion) ease!important}
    .dt-landing-actions a:hover{transform:translateY(-2px)}
    @media(max-width:768px){
      .block-container{padding-top:1rem;padding-left:1rem;padding-right:1rem}
      [data-testid="stMetric"]{padding:12px}
    }
    @media(prefers-reduced-motion:reduce){
      *,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;scroll-behavior:auto!important;transition-duration:.01ms!important}
    }
    </style>
    """, unsafe_allow_html=True)

    # Stronger, clearly visible motion layer. CSS-only so authentication,
    # calculations, session state and report data remain untouched.
    st.markdown(r"""
    <style>
    @keyframes dt-rise-in {
      0% { opacity:0; transform:translate3d(0,28px,0) scale(.975); filter:blur(3px); }
      65% { opacity:1; filter:blur(0); }
      100% { opacity:1; transform:translate3d(0,0,0) scale(1); filter:blur(0); }
    }
    @keyframes dt-chart-in {
      0% { opacity:0; transform:translateY(24px) scale(.965); }
      100% { opacity:1; transform:translateY(0) scale(1); }
    }
    @keyframes dt-glow-pulse {
      0%,100% { box-shadow:0 5px 18px rgba(0,0,0,.14),0 0 0 rgba(133,128,232,0); }
      50% { box-shadow:0 9px 28px rgba(0,0,0,.22),0 0 22px rgba(133,128,232,.13); }
    }
    @keyframes dt-accent-sweep {
      0% { background-position:-220% 0; }
      100% { background-position:220% 0; }
    }
    @keyframes dt-nav-in { from { transform:translateX(-9px); opacity:.45; } to { transform:translateX(0); opacity:1; } }

    /* Main dashboard sections enter with a visible stagger. */
    [data-testid="stMainBlockContainer"] > div > div > div[data-testid="stVerticalBlock"] > div {
      animation:dt-rise-in .78s cubic-bezier(.2,.75,.25,1) both;
    }
    [data-testid="stMainBlockContainer"] > div > div > div[data-testid="stVerticalBlock"] > div:nth-child(1) { animation-delay:.04s; }
    [data-testid="stMainBlockContainer"] > div > div > div[data-testid="stVerticalBlock"] > div:nth-child(2) { animation-delay:.12s; }
    [data-testid="stMainBlockContainer"] > div > div > div[data-testid="stVerticalBlock"] > div:nth-child(3) { animation-delay:.20s; }
    [data-testid="stMainBlockContainer"] > div > div > div[data-testid="stVerticalBlock"] > div:nth-child(4) { animation-delay:.28s; }

    /* KPI cards: stronger entrance, sequential timing, and a restrained idle glow. */
    [data-testid="stMetric"] {
      animation:dt-rise-in .82s cubic-bezier(.2,.75,.25,1) both, dt-glow-pulse 4.8s ease-in-out 1.2s 1;
      will-change:transform,opacity;
    }
    [data-testid="stMetric"]:nth-child(1) { animation-delay:.08s,1.1s; }
    [data-testid="stMetric"]:nth-child(2) { animation-delay:.20s,1.2s; }
    [data-testid="stMetric"]:nth-child(3) { animation-delay:.32s,1.3s; }
    [data-testid="stMetric"]:nth-child(4) { animation-delay:.44s,1.4s; }
    [data-testid="stMetric"]:hover { transform:translateY(-6px) scale(1.015); border-color:rgba(150,145,255,.85)!important; box-shadow:0 16px 34px rgba(0,0,0,.28),0 0 0 1px rgba(133,128,232,.18)!important; }

    /* Charts visibly rise and settle after the KPI row. */
    [data-testid="stPlotlyChart"] { animation:dt-chart-in 1.05s cubic-bezier(.2,.75,.25,1) .25s both!important; }
    [data-testid="stPlotlyChart"]:hover { transform:translateY(-3px); border-color:rgba(150,145,255,.7)!important; box-shadow:0 14px 32px rgba(0,0,0,.24)!important; }

    /* Stronger but still polished interaction feedback. */
    .stButton>button,.stDownloadButton>button,[data-testid="stFormSubmitButton"]>button { position:relative; overflow:hidden; }
    .stButton>button:hover,.stDownloadButton>button:hover,[data-testid="stFormSubmitButton"]>button:hover { transform:translateY(-3px) scale(1.015)!important; box-shadow:0 8px 24px rgba(133,128,232,.22)!important; }
    [data-testid="stSidebar"] [data-testid="stPageLink"] a,[data-testid="stSidebar"] button { transition:transform .22s ease,background .22s ease,border-color .22s ease!important; }
    [data-testid="stSidebar"] [data-testid="stPageLink"] a:hover,[data-testid="stSidebar"] button:hover { transform:translateX(5px); background:rgba(133,128,232,.12)!important; }
    [data-testid="stProgressBar"]>div>div { background-size:220% 100%!important; animation:dt-accent-sweep 1.15s linear infinite!important; }
    [data-testid="stExpander"] details[open] [data-testid="stExpanderDetails"] { animation:dt-rise-in .38s ease-out both; }
    [data-testid="stAlert"] { animation:dt-rise-in .55s ease-out both; }

    @media(prefers-reduced-motion:reduce) {
      [data-testid="stMainBlockContainer"] > div > div > div[data-testid="stVerticalBlock"] > div,
      [data-testid="stMetric"],[data-testid="stPlotlyChart"],[data-testid="stAlert"] { animation:none!important; }
      [data-testid="stMetric"],[data-testid="stPlotlyChart"],.stButton>button,.stDownloadButton>button { transition:none!important; }
    }
    </style>
    """, unsafe_allow_html=True)

def load_campaign_report(upload, mappings):
    """Load and classify a Meta export using the same rules as the main report."""
    raw = pd.read_excel(upload)
    if raw.empty or len(raw.columns) < 3:
        raise ValueError("The Excel report is empty or does not contain the expected columns.")

    original_cols = list(raw.columns)
    normalized_cols = [normalize(c) for c in original_cols]

    def find_col(predicate, fallback):
        for i, c in enumerate(normalized_cols):
            if predicate(c):
                return original_cols[i]
        if fallback >= len(original_cols):
            raise ValueError("Could not identify Campaign, Results and Amount Spent columns.")
        return original_cols[fallback]

    campaign_col = find_col(lambda c: "campaign" in c, 0)
    result_col = find_col(lambda c: "result" in c and "initial" not in c, 1)
    spent_col = find_col(lambda c: "spent" in c or "amount" in c, 2)
    df = raw[[campaign_col, result_col, spent_col]].copy()
    df.columns = ["Campaign", "Results", "Spent"]
    df["Campaign"] = df["Campaign"].fillna("").astype(str)
    df["Results"] = pd.to_numeric(df["Results"], errors="coerce").fillna(0).astype(int)
    df["Spent"] = pd.to_numeric(df["Spent"], errors="coerce").fillna(0.0)
    # Keep lead campaigns with blank/zero results when they have spend, so the report
    # assistant can flag them for review. Exclude rows with neither leads nor spend,
    # and exclude awareness/reach-scale result counts.
    df = df[((df["Results"] > 0) & (df["Results"] <= 10000)) | ((df["Results"] == 0) & (df["Spent"] > 0))].reset_index(drop=True)

    assignments = []
    for _, row in df.iterrows():
        staff, course, branch, status = infer_campaign(row["Campaign"], mappings)
        assignments.append({
            "Campaign": row["Campaign"],
            "Results": int(row["Results"]),
            "Spent": float(row["Spent"]),
            "Staff": staff,
            "Course": course,
            "Branch": branch,
            "Status": status,
        })
    return pd.DataFrame(assignments)


def summarize_campaign_performance(frame, exchange_rate):
    """Summaries include only campaigns with identifiable staff and branch."""
    if frame.empty:
        empty = pd.DataFrame(columns=["Campaign", "Results", "Spent", "Staff", "Course", "Branch", "Cost_KWD"])
        return empty, 0, 0.0, None

    valid = frame[
        frame["Staff"].astype(str).str.strip().ne("")
        & frame["Branch"].astype(str).str.strip().ne("")
    ].copy()
    valid["Course"] = valid["Course"].astype(str).str.strip().replace("", "Unclassified course")
    valid["Cost_KWD"] = valid["Spent"].astype(float) * exchange_rate
    if valid.empty:
        return valid, 0, 0.0, None
    top = valid.sort_values(["Results", "Spent"], ascending=[False, True]).iloc[0]
    return valid, int(valid["Results"].sum()), float(valid["Spent"].sum() * exchange_rate), top



def get_supabase_client():
    """Create or restore the Supabase client for this Streamlit session."""
    if "supabase_client" in st.session_state:
        client = st.session_state["supabase_client"]
        access_token = st.session_state.get("supabase_access_token")
        refresh_token = st.session_state.get("supabase_refresh_token")
        if access_token and refresh_token:
            try:
                client.auth.set_session(access_token, refresh_token)
            except Exception:
                # Keep the existing client; the login screen can request a fresh sign-in.
                pass
        return client

    # Render uses environment variables; Streamlit Cloud can still use secrets.toml.
    supabase_url = str(os.environ.get("SUPABASE_URL", "")).strip()
    publishable_key = str(os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")).strip()
    if not supabase_url or not publishable_key:
        try:
            config = st.secrets["supabase"]
            supabase_url = supabase_url or str(config["url"]).strip()
            publishable_key = publishable_key or str(config["publishable_key"]).strip()
        except Exception:
            pass

    if not supabase_url or not publishable_key:
        return None

    try:
        client = create_client(supabase_url, publishable_key)
        st.session_state["supabase_client"] = client
        access_token = st.session_state.get("supabase_access_token")
        refresh_token = st.session_state.get("supabase_refresh_token")
        if access_token and refresh_token:
            try:
                client.auth.set_session(access_token, refresh_token)
            except Exception:
                pass
        return client
    except Exception as exc:
        st.session_state["supabase_setup_error"] = str(exc)
        return None


def _show_login_header():
    """Render the new supplied animated lamp room behind the real Streamlit auth form."""
    pull_step = int(st.session_state.get("dt_lamp_pull_count", 0))
    room_class = ("room on pull-step-{}".format(pull_step) if st.session_state.get("dt_lamp_on", False) else "room pull-step-{}".format(pull_step))
    css = r"""/* ===================================================
   COZY ANIMATED LAMP LOGIN - MODERN INTERACTIVE STYLES
   =================================================== */

* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

:root {
  --font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  
  /* Dynamic Lamp Theme Colors (Default: Warm Gold) */
  --lamp-clr: #ffd54f;
  --lamp-glow-core: #fff9c4;
  --lamp-glow-strong: rgba(255, 213, 79, 0.65);
  --lamp-glow-soft: rgba(255, 193, 7, 0.25);
  --lamp-beam-start: rgba(255, 235, 150, 0.85);
  --lamp-beam-mid: rgba(255, 213, 79, 0.25);
  --lamp-desk-glow: radial-gradient(ellipse at center, rgba(255, 220, 100, 0.35) 0%, rgba(255, 180, 50, 0.08) 55%, transparent 75%);
  
  /* Dark Atmosphere Colors */
  --bg-dark-off: #08090c;
  --bg-dark-on: #0e1117;
  --glass-bg: rgba(22, 27, 34, 0.65);
  --glass-border: rgba(255, 255, 255, 0.12);
  --text-main: #f0f6fc;
  --text-muted: #8b949e;
  --card-shadow-off: 0 30px 60px rgba(0, 0, 0, 0.8);
  --card-shadow-on: 0 25px 50px -12px rgba(0, 0, 0, 0.7), 0 0 30px -5px var(--lamp-glow-soft);
}

/* Mood Color Variations */
[data-theme="cyber"] {
  --lamp-clr: #00e5ff;
  --lamp-glow-core: #e0f7fa;
  --lamp-glow-strong: rgba(0, 229, 255, 0.65);
  --lamp-glow-soft: rgba(0, 188, 212, 0.25);
  --lamp-beam-start: rgba(128, 243, 255, 0.85);
  --lamp-beam-mid: rgba(0, 229, 255, 0.25);
  --lamp-desk-glow: radial-gradient(ellipse at center, rgba(0, 229, 255, 0.35) 0%, rgba(0, 188, 212, 0.08) 55%, transparent 75%);
}

[data-theme="sunset"] {
  --lamp-clr: #ff5252;
  --lamp-glow-core: #ffebee;
  --lamp-glow-strong: rgba(255, 82, 82, 0.65);
  --lamp-glow-soft: rgba(233, 30, 99, 0.25);
  --lamp-beam-start: rgba(255, 138, 128, 0.85);
  --lamp-beam-mid: rgba(255, 82, 82, 0.25);
  --lamp-desk-glow: radial-gradient(ellipse at center, rgba(255, 82, 82, 0.35) 0%, rgba(233, 30, 99, 0.08) 55%, transparent 75%);
}

[data-theme="aurora"] {
  --lamp-clr: #00e676;
  --lamp-glow-core: #e8f5e9;
  --lamp-glow-strong: rgba(0, 230, 118, 0.65);
  --lamp-glow-soft: rgba(76, 175, 80, 0.25);
  --lamp-beam-start: rgba(185, 246, 202, 0.85);
  --lamp-beam-mid: rgba(0, 230, 118, 0.25);
  --lamp-desk-glow: radial-gradient(ellipse at center, rgba(0, 230, 118, 0.35) 0%, rgba(76, 175, 80, 0.08) 55%, transparent 75%);
}

[data-theme="violet"] {
  --lamp-clr: #d500f9;
  --lamp-glow-core: #f3e5f5;
  --lamp-glow-strong: rgba(213, 0, 249, 0.65);
  --lamp-glow-soft: rgba(171, 71, 188, 0.25);
  --lamp-beam-start: rgba(234, 128, 252, 0.85);
  --lamp-beam-mid: rgba(213, 0, 249, 0.25);
  --lamp-desk-glow: radial-gradient(ellipse at center, rgba(213, 0, 249, 0.35) 0%, rgba(171, 71, 188, 0.08) 55%, transparent 75%);
}

html, body {
  width: 100%;
  height: 100%;
  overflow: hidden;
  font-family: var(--font-family);
  background-color: var(--bg-dark-off);
  color: var(--text-main);
  user-select: none;
  -webkit-font-smoothing: antialiased;
}

button, input {
  font-family: inherit;
}

/* ===================================================
   ROOM & AMBIENCE
   =================================================== */

.room {
  position: relative;
  width: 100vw;
  height: 100vh;
  display: flex;
  overflow: hidden;
  background: radial-gradient(circle at 35% 45%, #131720 0%, var(--bg-dark-off) 85%);
  transition: background .8s cubic-bezier(0.16, 1, 0.3, 1);
}

.room.on {
  background: radial-gradient(circle at 35% 45%, #19202c 0%, var(--bg-dark-on) 85%);
}

/* Night Sky Backdrop with Subtle Window Frame */
.night-sky {
  position: absolute;
  top: 40px;
  left: 60px;
  width: 160px;
  height: 240px;
  border-radius: 12px;
  border: 4px solid rgba(255, 255, 255, 0.05);
  background: linear-gradient(180deg, #050811 0%, #0c1220 100%);
  overflow: hidden;
  box-shadow: inset 0 0 20px rgba(0, 0, 0, 0.8), 0 10px 30px rgba(0, 0, 0, 0.4);
  pointer-events: none;
  opacity: 0.6;
  transition: opacity 0.8s ease;
  z-index: 1;
}

.room.on .night-sky {
  opacity: 0.25;
}

.ambient-window {
  width: 100%;
  height: 100%;
  position: relative;
}

.window-frame {
  position: absolute;
  top: 50%;
  left: 0;
  right: 0;
  height: 3px;
  background: rgba(255, 255, 255, 0.07);
}

.window-frame::after {
  content: '';
  position: absolute;
  left: 50%;
  top: -120px;
  bottom: -120px;
  width: 3px;
  background: rgba(255, 255, 255, 0.07);
}

.stars-cluster {
  position: absolute;
  inset: 0;
  background-image: 
    radial-gradient(1px 1px at 20px 30px, #fff, rgba(0,0,0,0)),
    radial-gradient(1px 1px at 40px 70px, #fff, rgba(0,0,0,0)),
    radial-gradient(1.5px 1.5px at 90px 40px, #aed581, rgba(0,0,0,0)),
    radial-gradient(1px 1px at 130px 80px, #fff, rgba(0,0,0,0)),
    radial-gradient(1.5px 1.5px at 110px 140px, #81d4fa, rgba(0,0,0,0)),
    radial-gradient(1px 1px at 50px 180px, #fff, rgba(0,0,0,0));
  animation: twinkle 4s ease-in-out infinite alternate;
}

@keyframes twinkle {
  0% { opacity: 0.3; }
  100% { opacity: 0.9; }
}

/* Room Light Radial Gradient */
.room-light {
  position: absolute;
  top: -20%;
  left: -10%;
  width: 1100px;
  height: 1100px;
  border-radius: 50%;
  pointer-events: none;
  z-index: 2;
  opacity: 0;
  transform: scale(0.6);
  background: radial-gradient(circle, var(--lamp-glow-soft) 0%, rgba(0,0,0,0) 70%);
  transition: opacity 0.8s cubic-bezier(0.16, 1, 0.3, 1), transform 0.8s cubic-bezier(0.16, 1, 0.3, 1);
}

.room.on .room-light {
  opacity: 1;
  transform: scale(1.4);
}

/* Atmospheric Floating Fireflies / Dust Motes */
.fireflies {
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 15;
  overflow: hidden;
}

.firefly {
  position: absolute;
  border-radius: 50%;
  background: var(--lamp-clr);
  box-shadow: 0 0 12px 3px var(--lamp-glow-strong), 0 0 24px var(--lamp-clr);
  animation: fireflyMove var(--duration) ease-in-out var(--delay) infinite alternate;
  pointer-events: none;
  transition: background-color 0.5s ease, box-shadow 0.5s ease;
}

@keyframes fireflyMove {
  0% { transform: translate(var(--x1), var(--y1)) scale(0.8); opacity: 0.2; }
  33% { transform: translate(var(--x2), var(--y2)) scale(1.2); opacity: 0.8; }
  66% { transform: translate(var(--x3), var(--y3)) scale(0.9); opacity: 0.4; }
  100% { transform: translate(var(--x4), var(--y4)) scale(1); opacity: 0.7; }
}

/* ===================================================
   LAMP ASSEMBLY & REALISTIC 3D LIGHTING
   =================================================== */

.lamp-side {
  flex: 1.1;
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  z-index: 10;
}

.lamp-container {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  transform: scale(1.15);
  transform-origin: center bottom;
  -webkit-tap-highlight-color: transparent;
  transition: transform 0.3s ease;
}

/* Interactive Prompt Tooltip */
.pull-hint {
  position: absolute;
  top: 15px;
  left: calc(50% + 80px);
  background: rgba(20, 24, 33, 0.85);
  backdrop-filter: blur(8px);
  border: 1px solid rgba(255, 255, 255, 0.15);
  color: #e6edf3;
  padding: 8px 14px;
  border-radius: 20px;
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  gap: 8px;
  pointer-events: none;
  opacity: 0.9;
  transform: translateY(0);
  animation: floatHint 2.5s ease-in-out infinite;
  transition: opacity 0.5s ease, transform 0.5s ease;
  z-index: 20;
}

.room.on .pull-hint {
  opacity: 0;
  transform: translateY(-15px);
}

@keyframes floatHint {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-6px); }
}

/* Lamp Finial */
.lamp-top-finial {
  width: 18px;
  height: 8px;
  background: linear-gradient(180deg, #d4af37 0%, #856404 100%);
  border-radius: 6px 6px 0 0;
  box-shadow: 0 -2px 5px rgba(0, 0, 0, 0.5);
  z-index: 12;
}

/* Lamp Head Shade */
.lamp-head {
  width: 154px;
  height: 60px;
  background: linear-gradient(135deg, #24292e 0%, #161b22 60%, #0d1117 100%);
  border-radius: 154px 154px 8px 8px;
  box-shadow: inset 0 3px 6px rgba(255, 255, 255, 0.2), 
              inset 0 -2px 6px rgba(0, 0, 0, 0.8),
              0 15px 30px rgba(0, 0, 0, 0.95);
  position: relative;
  z-index: 11;
  border-bottom: 3px solid #111418;
  transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.5s ease;
  display: flex;
  justify-content: center;
  align-items: flex-end;
}

.lamp-inner-bulb {
  width: 32px;
  height: 14px;
  background: #2a2e37;
  border-radius: 50% 50% 0 0;
  margin-bottom: 2px;
  transition: background 0.4s ease, box-shadow 0.4s ease;
}

.room.on .lamp-inner-bulb {
  background: var(--lamp-glow-core);
  box-shadow: 0 0 20px 8px var(--lamp-clr);
}

.room.on .lamp-head {
  box-shadow: inset 0 -4px 15px var(--lamp-glow-soft), 
              inset 0 3px 6px rgba(255, 255, 255, 0.25),
              0 15px 30px rgba(0, 0, 0, 0.9);
}

/* Filament Core Glow */
.lamp-glow {
  position: absolute;
  top: 52px;
  width: 110px;
  height: 28px;
  background: #ffffff;
  border-radius: 50%;
  box-shadow: 0 0 45px 25px var(--lamp-glow-strong), 0 0 90px 45px var(--lamp-glow-soft);
  opacity: 0;
  transition: opacity 0.4s cubic-bezier(0.16, 1, 0.3, 1);
  z-index: 10;
  pointer-events: none;
}

.room.on .lamp-glow {
  opacity: 1;
}

/* Volumetric Light Beam */
.light-beam {
  position: absolute;
  top: 55px;
  width: 620px;
  height: 400px;
  clip-path: polygon(42% 0, 58% 0, 100% 100%, 0 100%);
  background: linear-gradient(180deg, var(--lamp-beam-start) 0%, var(--lamp-beam-mid) 50%, rgba(0, 0, 0, 0) 100%);
  opacity: 0;
  transition: opacity 0.5s cubic-bezier(0.16, 1, 0.3, 1), transform 0.2s cubic-bezier(0.16, 1, 0.3, 1);
  z-index: 6;
  pointer-events: none;
  filter: blur(12px);
  transform-origin: 50% 0%;
}

.room.on .light-beam {
  opacity: 0.95;
}

/* Lamp Hardware Details */
.lamp-neck-joint {
  width: 14px;
  height: 10px;
  background: linear-gradient(90deg, #b8860b 0%, #ffd700 50%, #856404 100%);
  border-radius: 3px;
  z-index: 9;
}

.lamp-stem {
  width: 8px;
  height: 310px;
  background: linear-gradient(90deg, #111418 0%, #2f3640 45%, #111418 100%);
  position: relative;
  z-index: 8;
  box-shadow: 0 0 10px rgba(0,0,0,0.8);
  transition: box-shadow 0.4s ease;
}

.room.on .lamp-stem {
  box-shadow: 0 0 15px var(--lamp-glow-soft);
}

.lamp-joint {
  width: 18px;
  height: 12px;
  background: linear-gradient(90deg, #856404 0%, #ffd700 50%, #856404 100%);
  border-radius: 4px;
  margin-top: -6px;
  z-index: 9;
}

.lamp-base {
  width: 120px;
  height: 20px;
  background: linear-gradient(180deg, #24292e 0%, #161b22 100%);
  border-radius: 40px 40px 6px 6px;
  box-shadow: inset 0 2px 4px rgba(255, 255, 255, 0.15), 0 12px 24px rgba(0, 0, 0, 0.9);
  position: relative;
  z-index: 9;
  border-bottom: 3px solid #090c10;
  display: flex;
  justify-content: center;
  align-items: center;
}

.base-ridge {
  width: 80px;
  height: 3px;
  background: rgba(255, 255, 255, 0.08);
  border-radius: 2px;
}

/* Desk Light Reflection Pool */
.desk-surface {
  position: absolute;
  bottom: -45px;
  width: 650px;
  height: 120px;
  background: var(--lamp-desk-glow);
  border-radius: 50%;
  opacity: 0;
  transition: opacity 0.5s ease;
  z-index: 3;
  pointer-events: none;
}

.room.on .desk-surface {
  opacity: 1;
}

/* ===================================================
   INTERACTIVE PULL STRING WITH SPRING PHYSICS
   =================================================== */

.string-svg {
  position: absolute;
  top: 55px;
  left: calc(50% + 58px);
  width: 4px;
  height: 100px;
  overflow: visible;
  z-index: 10;
  pointer-events: none;
}

.string-svg path {
  stroke: #7d8590;
  stroke-width: 2.2;
  stroke-linecap: round;
  fill: none;
  filter: drop-shadow(0 2px 3px rgba(0, 0, 0, 0.8));
}

.string-handle {
  position: absolute;
  top: 145px;
  left: calc(50% + 52px);
  width: 14px;
  height: 26px;
  background: linear-gradient(180deg, #f7d56e 0%, #c49826 60%, #7e5e0f 100%);
  border-radius: 7px;
  box-shadow: inset 0 2px 3px rgba(255, 255, 255, 0.6), 0 4px 10px rgba(0, 0, 0, 0.8);
  cursor: grab;
  z-index: 12;
  touch-action: none;
  user-select: none;
  display: flex;
  justify-content: center;
  align-items: center;
  outline: none;
  transition: box-shadow 0.2s ease, filter 0.2s ease;
}

.string-handle:hover {
  filter: brightness(1.15);
  box-shadow: inset 0 2px 3px rgba(255, 255, 255, 0.8), 0 6px 14px rgba(0, 0, 0, 0.9), 0 0 12px var(--lamp-glow-soft);
}

.string-handle.dragging {
  cursor: grabbing;
  filter: brightness(1.25);
  box-shadow: 0 8px 20px rgba(0, 0, 0, 0.95);
}

.handle-bead {
  width: 4px;
  height: 12px;
  background: rgba(0, 0, 0, 0.25);
  border-radius: 2px;
}

/* ===================================================
   GLASSMORPHIC LOGIN CARD 2.0
   =================================================== */

.login-side {
  flex: 1.2;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 20;
  padding-right: 8%;
}

.login-card {
  width: 100%;
  max-width: 450px;
  padding: 40px;
  border-radius: 28px;
  display: flex;
  flex-direction: column;
  gap: 22px;
  position: relative;
  overflow: hidden;
  opacity: 0;
  transform: translateX(45px) scale(0.96);
  filter: blur(12px);
  pointer-events: none;
  box-shadow: var(--card-shadow-off);
  transition: opacity 0.6s cubic-bezier(0.16, 1, 0.3, 1),
              transform 0.6s cubic-bezier(0.16, 1, 0.3, 1),
              filter 0.6s ease,
              box-shadow 0.6s ease;
}

.room.on .login-card {
  opacity: 1;
  transform: translateX(0) scale(1);
  filter: blur(0);
  pointer-events: auto;
  box-shadow: var(--card-shadow-on);
  transition-delay: 0.15s;
}

.glass {
  background: var(--glass-bg);
  backdrop-filter: blur(24px) saturate(180%);
  -webkit-backdrop-filter: blur(24px) saturate(180%);
  border: 1px solid var(--glass-border);
}

.glass-line {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 1.5px;
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.4), var(--lamp-clr), transparent);
}

/* Card Glow Spotlight Overlay */
.card-glow-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
  border-radius: inherit;
  background: radial-gradient(circle at var(--mouse-x, 50%) var(--mouse-y, 50%), var(--lamp-glow-soft) 0%, transparent 65%);
  opacity: 0;
  transition: opacity 0.4s ease;
  z-index: 1;
}

.room.on .card-glow-overlay {
  opacity: 0.35;
}

/* Form Switcher Tabs */
.form-tabs {
  position: relative;
  display: flex;
  background: rgba(13, 17, 23, 0.6);
  padding: 4px;
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  z-index: 2;
}

.tab-slider {
  position: absolute;
  top: 4px;
  left: 4px;
  width: calc(50% - 4px);
  height: calc(100% - 8px);
  background: rgba(255, 255, 255, 0.12);
  border-radius: 12px;
  border: 1px solid rgba(255, 255, 255, 0.15);
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
  transition: transform 0.3s cubic-bezier(0.16, 1, 0.3, 1);
}

.form-tabs.signup-active .tab-slider {
  transform: translateX(100%);
}

.tab-btn {
  flex: 1;
  padding: 10px 0;
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  z-index: 3;
  transition: color 0.3s ease;
}

.tab-btn.active {
  color: #fff;
}

/* Card Heading */
.login-heading {
  text-align: center;
  position: relative;
  z-index: 2;
}

.login-heading h2 {
  font-size: 30px;
  font-weight: 700;
  color: #fff;
  letter-spacing: -0.5px;
  margin-bottom: 6px;
}

.login-heading p {
  color: var(--text-muted);
  font-size: 14px;
  font-weight: 400;
}

/* ===================================================
   INPUTS & FORM FIELDS
   =================================================== */

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 18px;
  position: relative;
  z-index: 2;
}

.inputs {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.signup-only-field {
  max-height: 0;
  opacity: 0;
  overflow: hidden;
  margin: 0;
  transform: translateY(-8px);
  transition: max-height 0.35s cubic-bezier(0.16, 1, 0.3, 1),
              opacity 0.35s ease,
              transform 0.35s ease,
              margin 0.35s ease;
}

.form-tabs.signup-active ~ .login-heading ~ .auth-form .signup-only-field,
.auth-form.mode-signup .signup-only-field {
  max-height: 70px;
  opacity: 1;
  transform: translateY(0);
}

.input-wrap {
  position: relative;
  display: flex;
  align-items: center;
}

.input-icon {
  position: absolute;
  left: 16px;
  top: 50%;
  transform: translateY(-50%);
  width: 20px;
  height: 20px;
  color: var(--text-muted);
  pointer-events: none;
  transition: color 0.25s ease;
  display: flex;
  align-items: center;
  justify-content: center;
}

.input-icon svg {
  width: 100%;
  height: 100%;
}

.input-wrap input {
  width: 100%;
  padding: 15px 16px 15px 48px;
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(13, 17, 23, 0.55);
  color: #fff;
  font-size: 15px;
  font-weight: 500;
  outline: none;
  box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.4);
  transition: border-color 0.25s ease, box-shadow 0.25s ease, background 0.25s ease;
}

.input-wrap input:focus {
  border-color: var(--lamp-clr);
  background: rgba(13, 17, 23, 0.85);
  box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.4), 0 0 0 3px var(--lamp-glow-soft);
}

.input-wrap input:focus ~ .input-icon {
  color: var(--lamp-clr);
}

.input-wrap input::placeholder {
  color: #6e7681;
  font-weight: 400;
}

/* Password Visibility Toggle */
.password-wrap input {
  padding-right: 48px;
}

.toggle-password {
  position: absolute;
  right: 14px;
  top: 50%;
  transform: translateY(-50%);
  background: none;
  border: none;
  color: var(--text-muted);
  width: 24px;
  height: 24px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: color 0.25s ease, transform 0.2s ease;
}

.toggle-password:hover {
  color: #fff;
  transform: translateY(-50%) scale(1.1);
}

.toggle-password svg {
  width: 20px;
  height: 20px;
}

/* Live Password Strength Meter */
.password-meter {
  display: none;
  flex-direction: column;
  gap: 4px;
  padding: 0 4px;
  transition: opacity 0.3s ease;
}

.password-meter.active {
  display: flex;
}

.meter-bar {
  width: 100%;
  height: 4px;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 4px;
  overflow: hidden;
}

.meter-fill {
  display: block;
  height: 100%;
  width: 0%;
  border-radius: 4px;
  transition: width 0.3s ease, background-color 0.3s ease;
}

.meter-text {
  font-size: 11px;
  color: var(--text-muted);
  text-align: right;
  font-weight: 500;
}

/* Options Row (Remember Me & Forgot Password) */
.options-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
}

.remember-label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  color: var(--text-muted);
  transition: color 0.2s ease;
}

.remember-label:hover {
  color: #fff;
}

.remember-label input {
  display: none;
}

.checkbox-custom {
  width: 18px;
  height: 18px;
  border-radius: 6px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  background: rgba(13, 17, 23, 0.6);
  position: relative;
  transition: all 0.2s ease;
}

.remember-label input:checked ~ .checkbox-custom {
  background: var(--lamp-clr);
  border-color: var(--lamp-clr);
}

.remember-label input:checked ~ .checkbox-custom::after {
  content: '';
  position: absolute;
  left: 6px;
  top: 2px;
  width: 4px;
  height: 9px;
  border: solid #000;
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
}

.forgot-link {
  color: var(--lamp-clr);
  text-decoration: none;
  font-weight: 500;
  transition: opacity 0.2s ease, text-shadow 0.2s ease;
}

.forgot-link:hover {
  opacity: 0.85;
  text-shadow: 0 0 8px var(--lamp-glow-soft);
}

/* ===================================================
   BUTTONS & SOCIAL LOGIN
   =================================================== */

.sign-in-btn {
  position: relative;
  padding: 16px;
  border-radius: 16px;
  border: none;
  background: var(--lamp-clr);
  color: #0d1117;
  font-size: 16px;
  font-weight: 700;
  cursor: pointer;
  box-shadow: 0 6px 20px var(--lamp-glow-soft);
  transition: transform 0.2s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.25s ease, filter 0.2s ease;
  overflow: hidden;
}

.sign-in-btn:hover {
  transform: translateY(-2px);
  box-shadow: 0 10px 25px var(--lamp-glow-strong);
  filter: brightness(1.08);
}

.sign-in-btn:active {
  transform: translateY(1px);
}

/* Button Loading Spinner */
.btn-loader {
  display: flex;
  align-items: center;
  justify-content: center;
}

.spinner {
  width: 20px;
  height: 20px;
  border: 3px solid rgba(0, 0, 0, 0.2);
  border-top-color: #000;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

/* Social Divider */
.divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 4px 0;
}

.divider span {
  flex: 1;
  height: 1px;
  background: rgba(255, 255, 255, 0.1);
}

.divider b {
  color: #6e7681;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.5px;
  white-space: nowrap;
}

/* Social Buttons */
.socials {
  display: flex;
  gap: 12px;
}

.social-btn {
  flex: 1;
  padding: 12px;
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(255, 255, 255, 0.04);
  color: #f0f6fc;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  transition: transform 0.2s ease, background 0.25s ease, border-color 0.25s ease;
}

.social-btn:hover {
  background: rgba(255, 255, 255, 0.1);
  border-color: rgba(255, 255, 255, 0.25);
  transform: translateY(-2px);
}

.social-btn:active {
  transform: translateY(0);
}

.social-svg {
  width: 18px;
  height: 18px;
}

/* Feedback Toast Notification */
.feedback-toast {
  position: absolute;
  bottom: 20px;
  left: 50%;
  transform: translateX(-50%) translateY(30px);
  background: #1f6feb;
  color: #fff;
  padding: 10px 18px;
  border-radius: 30px;
  font-size: 13px;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 8px;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.5);
  opacity: 0;
  pointer-events: none;
  transition: transform 0.35s cubic-bezier(0.16, 1, 0.3, 1), opacity 0.35s ease;
  z-index: 30;
}

.feedback-toast.show {
  opacity: 1;
  transform: translateX(-50%) translateY(0);
}

.feedback-toast.success {
  background: #238636;
}

.feedback-toast.error {
  background: #da3633;
}

/* Error Shake Animation */
.shake {
  animation: shakeCard 0.4s cubic-bezier(0.36, 0.07, 0.19, 0.97) both;
}

@keyframes shakeCard {
  10%, 90% { transform: translate3d(-2px, 0, 0); }
  20%, 80% { transform: translate3d(3px, 0, 0); }
  30%, 50%, 70% { transform: translate3d(-5px, 0, 0); }
  40%, 60% { transform: translate3d(5px, 0, 0); }
}

/* ===================================================
   RESPONSIVE DESIGN
   =================================================== */

@media (max-width: 950px) {
  .room {
    flex-direction: column;
    overflow-y: auto;
    overflow-x: hidden;
  }

  .lamp-side {
    flex: 0 0 52vh;
    min-height: 400px;
    padding-top: 20px;
  }

  .login-side {
    padding: 20px 20px 60px;
    flex: 0 0 auto;
  }

  .night-sky {
    display: none;
  }

  .top-controls {
    top: 16px;
    right: 16px;
  }

  .lamp-container {
    transform: scale(0.95);
  }

  .login-card {
    max-width: 420px;
    padding: 30px 24px;
  }

  .pull-hint {
    left: 50%;
    transform: translateX(-50%);
    top: 0;
  }
}

@media (max-height: 680px) and (min-width: 951px) {
  .lamp-container {
    transform: scale(0.85);
  }

  .login-card {
    padding: 26px 30px;
    gap: 16px;
  }
}

/* Streamlit pull-cord elastic interaction */
@keyframes dt-cord-elastic {0% { transform:translateY(0) scaleY(1); }12% { transform:translateY(54px) scaleY(1.55); }27% { transform:translateY(-15px) scaleY(.82); }43% { transform:translateY(18px) scaleY(1.22); }59% { transform:translateY(-9px) scaleY(.91); }74% { transform:translateY(7px) scaleY(1.08); }88% { transform:translateY(-3px) scaleY(.97); }100% { transform:translateY(0) scaleY(1); }}
/* Streamlit integration overrides: keep the supplied lamp room, but use real Streamlit auth widgets. */
html, body { overflow-x:hidden !important; overflow-y:auto !important; }
.stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"] { background:#08090c !important; }
[data-testid="stMain"], [data-testid="stMainBlockContainer"], .main { background:transparent !important; }
.room { position:fixed !important; inset:0 !important; left:0 !important; right:0 !important; width:auto !important; max-width:100vw !important; height:100vh !important; z-index:0 !important; pointer-events:none !important; }
.room .lamp-side { position:fixed !important; left:0 !important; top:0 !important; width:44vw !important; height:100vh !important; pointer-events:none !important; }
.room .lamp-container { pointer-events:none !important; }
.room .string-svg, .room .string-handle { visibility:hidden !important; opacity:0 !important; pointer-events:none !important; }
/* Spring animation for the visible gold pull bead and its cord. */
@keyframes dt-bead-spring {0%{transform:translateY(0) scaleY(1)}9%{transform:translateY(48px) scaleY(1.30)}22%{transform:translateY(-12px) scaleY(.91)}38%{transform:translateY(15px) scaleY(1.13)}54%{transform:translateY(-7px) scaleY(.95)}70%{transform:translateY(5px) scaleY(1.05)}85%{transform:translateY(-2px) scaleY(.99)}100%{transform:translateY(0) scaleY(1)}}
@keyframes dt-cord-spring {0%{transform:scaleY(1)}9%{transform:scaleY(1.72)}22%{transform:scaleY(.94)}38%{transform:scaleY(1.28)}54%{transform:scaleY(.97)}70%{transform:scaleY(1.10)}85%{transform:scaleY(.995)}100%{transform:scaleY(1)}}
@keyframes dt-bead-spring {0%{transform:translateY(0)}9%{transform:translateY(58px)}22%{transform:translateY(-10px)}38%{transform:translateY(17px)}54%{transform:translateY(-7px)}70%{transform:translateY(5px)}85%{transform:translateY(-2px)}100%{transform:translateY(0)}}
/* Stretch the whole SVG cord from its top anchor, not just the invisible SVG path. */
.room[class*="pull-step-"] .string-svg { animation:dt-cord-spring .95s cubic-bezier(.22,.61,.36,1) both!important; transform-origin:top left!important; transform-box:border-box!important; overflow:visible!important; }
.room[class*="pull-step-"] .string-svg path { animation:none!important; }
.room[class*="pull-step-"] .string-handle { animation:dt-bead-spring .95s cubic-bezier(.22,.61,.36,1) both!important; transform-origin:top center!important; }
.room .night-sky { position:fixed !important; left:3vw !important; top:9vh !important; }
.block-container { position:relative !important; z-index:5 !important; }
/* Clearly visible frosted-glass surface across the complete login panel. */
.block-container:has([data-testid="stTabs"]) {
  background:
    radial-gradient(ellipse at 14% 0%, rgba(125,190,235,.24), transparent 48%),
    linear-gradient(135deg, rgba(35,61,88,.94) 0%, rgba(25,35,61,.96) 54%, rgba(30,29,57,.95) 100%) !important;
  border: 1px solid rgba(190,222,255,.34) !important;
  border-radius: 34px !important;
  padding: 34px 42px 30px !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,.20),
    inset 0 0 42px rgba(139,190,235,.075),
    0 28px 80px rgba(0,0,0,.38),
    0 0 46px rgba(105,164,220,.13) !important;
  -webkit-backdrop-filter: blur(24px) saturate(150%) !important;
  backdrop-filter: blur(24px) saturate(150%) !important;
}
/* Realistic storm lightning strikes on the login screen. Decorative layers never intercept clicks. */
@keyframes dtStormStrikeA {
  0%, 64%, 67%, 100% { opacity:0; }
  65% { opacity:.95; }
  65.7% { opacity:.12; }
  66.2% { opacity:.82; }
  66.8% { opacity:0; }
}
@keyframes dtStormStrikeB {
  0%, 31%, 34%, 100% { opacity:0; }
  32% { opacity:.9; }
  32.6% { opacity:.08; }
  33.1% { opacity:.72; }
  33.7% { opacity:0; }
}
@keyframes dtStormSkyFlash {
  0%, 64%, 67%, 100% { background-color:rgba(125,205,255,0); }
  65% { background-color:rgba(165,220,255,.13); }
  65.7% { background-color:rgba(125,190,255,.015); }
  66.2% { background-color:rgba(165,220,255,.09); }
  66.8% { background-color:rgba(125,205,255,0); }
}
.block-container:has([data-testid="stTabs"]) {
  position:relative !important;
  isolation:isolate !important;
  animation:dtLightningGlow 8s linear infinite;
}
.stApp:has(.block-container [data-testid="stTabs"])::before,
.stApp:has(.block-container [data-testid="stTabs"])::after {
  content:"";
  position:fixed !important;
  inset:0 !important;
  width:100vw !important;
  height:100vh !important;
  z-index:99999 !important;
  pointer-events:none !important;
  background-repeat:no-repeat !important;
  background-size:min(31vw,390px) 94vh !important;
  mix-blend-mode:screen;
  will-change:opacity,filter;
}
.stApp:has(.block-container [data-testid="stTabs"])::before {
  background-position:82% 0 !important;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 260 900'%3E%3Cdefs%3E%3Cfilter id='g' x='-150%25' y='-50%25' width='400%25' height='200%25'%3E%3CfeGaussianBlur stdDeviation='9'/%3E%3C/filter%3E%3C/defs%3E%3Cg fill='none' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M178 -20 L145 95 L174 116 L112 236 L146 249 L75 390 L105 403 L24 590 L54 600 L-8 760' stroke='%2358bfff' stroke-width='30' opacity='.62' filter='url(%23g)'/%3E%3Cpath d='M178 -20 L145 95 L174 116 L112 236 L146 249 L75 390 L105 403 L24 590 L54 600 L-8 760' stroke='%239beaff' stroke-width='10' opacity='.95'/%3E%3Cpath d='M145 95 L75 150 L28 248 M112 236 L190 300 L216 390 M75 390 L20 440 L-8 520 M24 590 L105 650 L132 730' stroke='%23b9f2ff' stroke-width='5' opacity='.92'/%3E%3Cpath d='M145 95 L75 150 L28 248 M112 236 L190 300 L216 390 M75 390 L20 440 L-8 520 M24 590 L105 650 L132 730' stroke='%2358bfff' stroke-width='17' opacity='.42' filter='url(%23g)'/%3E%3C/g%3E%3C/svg%3E") !important;
  animation:dtStormStrikeA 8.4s steps(1,end) infinite, dtStormSkyFlash 8.4s steps(1,end) infinite;
}
.stApp:has(.block-container [data-testid="stTabs"])::after {
  background-position:8% 8% !important;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 260 900'%3E%3Cg fill='none' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M92 -30 L126 90 L96 120 L164 250 L128 265 L204 410 L172 424 L242 590' stroke='%2358bfff' stroke-width='27' opacity='.58'/%3E%3Cpath d='M92 -30 L126 90 L96 120 L164 250 L128 265 L204 410 L172 424 L242 590' stroke='%23ffffff' stroke-width='8' opacity='.96'/%3E%3Cpath d='M126 90 L195 150 L238 238 M164 250 L78 320 L48 402 M204 410 L252 468 M172 424 L102 505 L76 585' stroke='%23c5f4ff' stroke-width='5' opacity='.9'/%3E%3C/g%3E%3C/svg%3E") !important;
  animation:dtStormStrikeB 8.4s steps(1,end) infinite;
}
@media (prefers-reduced-motion: reduce) {
  .stApp:has(.block-container [data-testid="stTabs"])::before,
  .stApp:has(.block-container [data-testid="stTabs"])::after { animation:none !important; opacity:0 !important; }
}

@keyframes dtLightningFlash {
  0%, 30%, 72%, 100% { opacity:.24; filter:brightness(1.15); }
  8%, 12%, 48%, 53% { opacity:1; filter:brightness(2.4); }
  9.5%, 13.5%, 50%, 55% { opacity:.62; filter:brightness(1.7); }
}
@keyframes dtLightningGlow {
  0%, 30%, 72%, 100% { box-shadow:inset 0 1px 0 rgba(255,255,255,.20), inset 0 0 42px rgba(139,190,235,.075), 0 28px 80px rgba(0,0,0,.38), 0 0 30px rgba(105,164,220,.10); }
  8%, 12%, 48%, 53% { box-shadow:inset 0 1px 0 rgba(255,255,255,.42), inset 0 0 65px rgba(139,190,235,.20), 0 28px 80px rgba(0,0,0,.38), 0 0 70px rgba(65,205,255,.48), 0 0 110px rgba(150,120,255,.28); }
  9.5%, 13.5%, 50%, 55% { box-shadow:inset 0 1px 0 rgba(255,255,255,.28), inset 0 0 48px rgba(139,190,235,.12), 0 28px 80px rgba(0,0,0,.38), 0 0 48px rgba(65,205,255,.28); }
}
.block-container:has([data-testid="stTabs"]) {
  position:relative !important;
  isolation:isolate !important;
  animation:dtLightningGlow 3.6s linear infinite;
}
.block-container:has([data-testid="stTabs"])::before,
.block-container:has([data-testid="stTabs"])::after {
  content:"";
  position:absolute;
  z-index:100000 !important;
  width:54px;
  height:230px;
  pointer-events:none;
  opacity:.24;
  background:linear-gradient(180deg, #ffffff 0%, rgba(115,225,255,.98) 34%, rgba(155,135,255,.9) 68%, transparent 100%);
  filter:drop-shadow(0 0 7px rgba(95,215,255,1)) drop-shadow(0 0 18px rgba(125,145,255,.95)) drop-shadow(0 0 30px rgba(95,190,255,.55));
  clip-path:polygon(52% 0,100% 0,62% 35%,91% 35%,14% 100%,39% 54%,4% 54%);
  mix-blend-mode:screen;
  animation:dtLightningFlash 3.6s ease-in-out infinite;
  will-change:opacity,filter;
}
.block-container:has([data-testid="stTabs"])::before { left:-26px; top:10%; }
.block-container:has([data-testid="stTabs"])::after { right:-26px; bottom:8%; animation-delay:-1.8s; transform:scaleX(-1) rotate(8deg); }
.block-container:has([data-testid="stTabs"]) > div {
  position:relative;
  z-index:1;
}
@media (prefers-reduced-motion: reduce) {
  .block-container:has([data-testid="stTabs"]),
  .block-container:has([data-testid="stTabs"])::before,
  .block-container:has([data-testid="stTabs"])::after { animation:none !important; }
}
.block-container:has([data-testid="stTabs"]) { width:min(680px, 48vw) !important; max-width:680px !important; margin-left:auto !important; margin-right:5vw !important; padding-top:7vh !important; }
.block-container:has([data-testid="stTabs"]) [data-testid="stTabs"],
.block-container:has([data-testid="stTabs"]) [data-testid="stForm"] { max-width:100% !important; width:100% !important; }
.block-container:has([data-testid="stTabs"]) [data-testid="stForm"] {
  background:
    linear-gradient(135deg, rgba(218,238,255,.13) 0%, rgba(116,159,204,.075) 42%, rgba(24,31,55,.34) 100%),
    rgba(13,22,39,.72) !important;
  border:1px solid rgba(190,222,255,.27) !important;
  border-radius:26px !important;
  padding:22px !important;
  -webkit-backdrop-filter:blur(26px) saturate(145%) !important;
  backdrop-filter:blur(26px) saturate(145%) !important;
  box-shadow:
    inset 0 1px 0 rgba(255,255,255,.19),
    inset 0 -1px 0 rgba(132,179,224,.09),
    0 22px 60px rgba(0,0,0,.24),
    0 0 34px rgba(106,165,218,.075) !important;
  position:relative !important;
  overflow:visible !important;
}
.block-container:has([data-testid="stTabs"]) [data-testid="stTabs"] button { color:#f0f6fc !important; }
.block-container:has([data-testid="stTabs"]) [data-testid="stTabs"] button[aria-selected="true"] { color:var(--lamp-clr) !important; }
/* Position the transparent custom component over the physical cord location. */
.st-key-dt_lamp_drag_component { position:fixed !important; left:calc(26.4vw - 36px) !important; top:calc(44.2vh - 145px) !important; width:72px !important; height:250px !important; min-width:72px !important; max-width:72px !important; padding:0 !important; margin:0 !important; z-index:100000 !important; background:transparent !important; overflow:visible !important; }
.st-key-dt_lamp_drag_component iframe { width:72px !important; height:250px !important; border:0 !important; background:transparent !important; display:block !important; }
/* Realistic dark room: layered vignette, wall falloff and subtle floor reflections. */
html, body, .stApp, [data-testid="stAppViewContainer"] { background:#07090d !important; }
[data-testid="stAppViewContainer"]::before {
  content:""; position:fixed; inset:0; z-index:0; pointer-events:none;
  background:
    radial-gradient(ellipse at 22% 42%, var(--lamp-glow-soft) 0%, transparent 35%),
    radial-gradient(ellipse at 78% 82%, rgba(38,48,62,.16) 0%, transparent 44%),
    linear-gradient(90deg, rgba(0,0,0,.12), rgba(4,6,10,.12) 45%, rgba(0,0,0,.52)),
    linear-gradient(180deg, #090b10 0%, #0c1017 58%, #050609 100%);
  transition:background 1.1s ease, opacity 1.1s ease;
}
.room { isolation:isolate; }
.room::after { content:""; position:fixed; inset:0; z-index:3; pointer-events:none; background:radial-gradient(ellipse at center, transparent 28%, rgba(0,0,0,.24) 72%, rgba(0,0,0,.62) 100%); }
.night-sky { filter:brightness(.58) saturate(.72); transition:filter 1.2s ease, opacity 1.2s ease; }
.room.on .night-sky { filter:brightness(.36) saturate(.58); }
.lamp-glow { transition:opacity 1s ease, filter 1s ease; }
.light-beam { opacity:.12; filter:blur(1.4px); transition:opacity 1.15s cubic-bezier(.2,.7,.2,1), filter 1.15s ease; }
.room.on .light-beam { opacity:.92; filter:blur(.35px); }
.desk-surface { transition:opacity 1.2s ease, filter 1.2s ease; }
.room.on .desk-surface { filter:blur(2px) saturate(1.15); }
/* Gentle login entrance: smooth fade, small rise and blur-to-focus. */
@keyframes dt-auth-fade-rise {
  0% { opacity:0; transform:translate3d(0,24px,0) scale(.992); filter:blur(5px); }
  65% { opacity:1; filter:blur(.6px); }
  100% { opacity:1; transform:translate3d(0,0,0) scale(1); filter:blur(0); }
}
.block-container:has([data-testid="stTabs"]) [data-testid="stTabs"] { animation:dt-auth-fade-rise 1.05s cubic-bezier(.22,.75,.25,1) both !important; animation-delay:.12s !important; }
.block-container:has([data-testid="stTabs"]) [data-testid="stForm"] { animation:dt-auth-fade-rise 1.2s cubic-bezier(.22,.75,.25,1) both !important; animation-delay:.28s !important; will-change:opacity,transform,filter; }
.block-container:has([data-testid="stTabs"]) [data-testid="stForm"] input,
.block-container:has([data-testid="stTabs"]) [data-testid="stForm"] button { transition:background-color .35s ease, border-color .35s ease, box-shadow .35s ease, transform .35s cubic-bezier(.2,.7,.2,1) !important; }
@media (prefers-reduced-motion: reduce) {
  .block-container:has([data-testid="stTabs"]) [data-testid="stTabs"], .block-container:has([data-testid="stTabs"]) [data-testid="stForm"] { animation:none !important; }
  .light-beam, .lamp-glow, .desk-surface, .night-sky { transition:none !important; }
}
@media(max-width:850px) {
 .room .lamp-side { width:100vw !important; height:46vh !important; top:0 !important; }
 .room .lamp-container { transform:scale(.65) !important; transform-origin:top center !important; }
 .block-container:has([data-testid="stTabs"]) { width:auto !important; max-width:620px !important; margin:34vh 14px 0 !important; padding-top:0 !important; }
 .st-key-dt_lamp_drag_component { left:calc(50vw - 36px) !important; top:calc(18vh - 23px) !important; }
}
"""
    markup = '<main class="room {room_class}" id="room">\n  <div class="night-sky"><div class="stars-cluster"></div><div class="ambient-window"><div class="window-frame"></div><div class="window-pane"><div class="window-glow"></div></div></div></div>\n  <div class="room-light" id="roomLight"></div><div class="fireflies" id="fireflies"></div>\n  <section class="lamp-side"><div class="lamp-container" id="lampContainer">\n    <div class="lamp-glow"></div><div class="lamp-top-finial"></div>\n    <div class="lamp-head" id="lampHead"><div class="lamp-inner-bulb"></div></div>\n    <div class="light-beam" id="lightBeam"><div class="dust-motes"></div></div>\n    <div class="lamp-neck-joint"></div><div class="lamp-stem"></div><div class="lamp-joint"></div>\n    <div class="lamp-base"><div class="base-ridge"></div></div><div class="desk-surface" id="deskSurface"></div>\n    <svg class="string-svg" aria-hidden="true"><path id="stringPath" d="M 0 0 L 0 95"></path></svg>\n    <div class="string-handle" id="stringHandle" aria-label="Pull lamp switch string"><div class="handle-bead"></div></div>\n  </div></section>\n</main>'.format(room_class=room_class)
    st.markdown("<style>" + css + "</style>" + markup, unsafe_allow_html=True)




def inject_christmas_snow():
    """Render falling snow and the optional Christmas music player."""
    import random
    random.seed(24)
    flakes = []
    for i in range(58):
        left = random.randint(0, 100)
        size = random.randint(3, 8)
        duration = random.randint(11, 23)
        delay = random.randint(-22, 0)
        drift = random.randint(-65, 65)
        opacity = random.uniform(0.35, 0.85)
        flakes.append(
            f'<span class="dt-snowflake" style="left:{left}%;width:{size}px;height:{size}px;'
            f'--fall-duration:{duration}s;--fall-delay:{delay}s;--snow-drift:{drift}px;'
            f'--snow-opacity:{opacity:.2f};"></span>'
        )

    # Compact Christmas music player. Music starts only when the user presses Play.
    components.html(r'''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
html,body{margin:0;background:transparent;overflow:hidden;font-family:Arial,sans-serif}
.player{position:fixed;top:0;right:0;display:flex;gap:6px;align-items:center;justify-content:flex-end;width:100%;}
select,button{height:36px;border:1px solid rgba(205,220,245,.30);border-radius:999px;
 background:rgba(28,35,48,.97);color:#edf4ff;font-size:11px;font-weight:650;padding:0 11px;
 box-shadow:0 5px 20px rgba(0,0,0,.24);outline:none}
select{width:145px;cursor:pointer}button{cursor:pointer;white-space:nowrap}
button:hover,select:hover{background:rgba(48,59,78,.99)}
</style></head><body>
<div class="player"><select id="song" aria-label="Choose Christmas song">
<option value="jingle">Jingle Bells</option><option value="wewish">We Wish You a Merry Christmas</option>
<option value="deck">Deck the Halls</option><option value="silent">Silent Night</option>
</select><button id="soundToggle" type="button">▶ Play</button></div>
<script>
(()=>{
 const frame=window.frameElement;
 if(frame){frame.style.position='fixed';frame.style.top='18px';frame.style.right='22px';frame.style.width='310px';frame.style.height='44px';frame.style.zIndex='1000000';frame.style.border='0';frame.style.background='transparent';frame.style.overflow='hidden';}
 const btn=document.getElementById('soundToggle'),picker=document.getElementById('song');
 let ctx=null,master=null,on=false,runId=0;
 const N={C4:261.63,D4:293.66,E4:329.63,F4:349.23,G4:392,A4:440,B4:493.88,C5:523.25,D5:587.33,E5:659.25,F5:698.46,G5:783.99,A5:880};
 const tunes={
  jingle:[[N.E5,1],[N.E5,1],[N.E5,2],[N.E5,1],[N.E5,1],[N.E5,2],[N.E5,1],[N.G5,1],[N.C5,1.5],[N.D5,.5],[N.E5,3],[N.F5,1],[N.F5,1],[N.F5,1],[N.F5,1],[N.F5,1],[N.E5,1],[N.E5,1],[N.E5,.5],[N.E5,.5],[N.D5,1],[N.D5,1],[N.E5,1],[N.D5,2],[N.G5,2]],
  wewish:[[N.C4,1],[N.F4,1],[N.F4,1],[N.G4,1],[N.F4,1],[N.E4,1],[N.D4,2],[N.D4,1],[N.G4,1],[N.G4,1],[N.A4,1],[N.G4,1],[N.F4,1],[N.E4,2],[N.E4,1],[N.A4,1],[N.A4,1],[N.B4,1],[N.A4,1],[N.G4,1],[N.F4,2]],
  deck:[[N.G4,1],[N.F4,1],[N.E4,1],[N.D4,1],[N.C4,1],[N.D4,1],[N.E4,1],[N.C4,1],[N.D4,1],[N.E4,1],[N.F4,1],[N.D4,1],[N.E4,1],[N.F4,1],[N.G4,1],[N.A4,1],[N.G4,1],[N.F4,1],[N.E4,1],[N.D4,1],[N.C4,2]],
  silent:[[N.G4,2],[N.A4,2],[N.G4,1],[N.E4,2],[N.G4,2],[N.A4,2],[N.G4,1],[N.E4,2],[N.D5,2],[N.D5,1],[N.B4,2],[N.C5,2],[N.C5,1],[N.G4,2]]
 };
 function note(freq,when,duration){
  const osc=ctx.createOscillator(),gain=ctx.createGain(),harm=ctx.createOscillator(),hg=ctx.createGain();
  osc.type='sine';osc.frequency.setValueAtTime(freq,when);harm.type='sine';harm.frequency.setValueAtTime(freq*2.01,when);
  gain.gain.setValueAtTime(.0001,when);gain.gain.exponentialRampToValueAtTime(.105,when+.02);gain.gain.exponentialRampToValueAtTime(.0001,when+duration*.88);
  hg.gain.setValueAtTime(.0001,when);hg.gain.exponentialRampToValueAtTime(.027,when+.015);hg.gain.exponentialRampToValueAtTime(.0001,when+Math.min(duration*.65,.4));
  osc.connect(gain);gain.connect(master);harm.connect(hg);hg.connect(master);osc.start(when);harm.start(when);osc.stop(when+duration);harm.stop(when+Math.min(duration,.45));
 }
 function phrase(){let t=ctx.currentTime+.06;const beat=.31;for(const [freq,b] of tunes[picker.value]){const d=b*beat;note(freq,t,d);t+=d+.025;}return t-ctx.currentTime;}
 async function start(){ctx=ctx||new(window.AudioContext||window.webkitAudioContext)();await ctx.resume();master=ctx.createGain();master.gain.value=.48;master.connect(ctx.destination);on=true;const id=++runId;
  const play=()=>{if(!on||id!==runId)return;const duration=phrase();setTimeout(play,(duration+.55)*1000);};play();btn.textContent='Ⅱ Stop';}
 function stop(){on=false;runId++;if(master&&ctx)master.gain.setTargetAtTime(0,ctx.currentTime,.035);btn.textContent='▶ Play';}
 btn.addEventListener('click',async()=>{if(on){stop();}else{try{await start();}catch(e){btn.textContent='Audio unavailable';}}});
 picker.addEventListener('change',()=>{if(on){stop();start();}});
})();
</script></body></html>''', height=1, scrolling=False)

    # Use a transparent full-viewport component iframe so HTML is rendered,
    # never displayed as literal text in the Streamlit page.
    snow_html = r'''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
html,body{margin:0;width:100%;height:100%;background:transparent;overflow:hidden}
.snow{position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;overflow:hidden}
.flake{position:absolute;top:-48px;display:block;width:var(--size);height:var(--size);
 opacity:var(--o);animation:fall var(--d) linear var(--delay) infinite;will-change:transform}
.flake svg{display:block;width:100%;height:100%;overflow:visible;filter:drop-shadow(0 0 3px rgba(220,238,255,.38));animation:crystal-spin var(--spin) linear infinite}
.flake path{fill:none;stroke:rgba(244,249,255,.88);stroke-width:2.5;stroke-linecap:round;stroke-linejoin:round}
@keyframes fall{0%{transform:translate3d(0,-6vh,0) rotate(0deg)}50%{transform:translate3d(var(--drift),52vh,0) rotate(180deg)}100%{transform:translate3d(calc(var(--drift)*-.45),110vh,0) rotate(360deg)}}
@keyframes crystal-spin{to{transform:rotate(60deg)}}
@media(prefers-reduced-motion:reduce){.flake,.flake svg{animation:none!important;display:none!important}}
</style></head><body><div class="snow" aria-hidden="true">''' + ''.join(
        f'<i class="flake" style="left:{random.randint(0,100)}%;--size:{random.randint(15,30)}px;--d:{random.randint(14,26)}s;--spin:{random.randint(7,15)}s;--delay:{random.randint(-26,0)}s;--drift:{random.randint(-55,55)}px;--o:{random.uniform(.30,.62):.2f}"><svg viewBox="0 0 100 100" aria-hidden="true"><g transform="translate(50 50)">' + ''.join(
            f'<path d="M0 0 V-43 M0 -34 L-10 -24 M0 -34 L10 -24 M0 -22 L-9 -13 M0 -22 L9 -13 M0 -43 L-7 -34 M0 -43 L7 -34" transform="rotate({angle})"/>' for angle in range(0, 360, 60)
        ) + '</g></svg></i>'
        for _ in range(24)
    ) + r'''</div></body></html>'''
    snow_html = snow_html.replace('</body>', "<script>const f=window.frameElement;if(f){f.style.position='fixed';f.style.inset='0';f.style.width='100vw';f.style.height='100vh';f.style.zIndex='0';f.style.border='0';f.style.background='transparent';f.style.pointerEvents='none';}</script></body>")
    components.html(snow_html, height=1, scrolling=False)




OWNER_ADMIN_EMAILS = {"ytplays6890@gmail.com"}

def _is_admin_account(email):
    return str(email or "").strip().lower() in OWNER_ADMIN_EMAILS

def require_login():
    """Use Supabase Auth and restore trusted owner status on every rerun."""
    if st.session_state.get("authenticated"):
        method = st.session_state.get("auth_method", "")
        email = st.session_state.get("authenticated_user", "")
        st.session_state["is_admin"] = (method == "legacy") or _is_admin_account(email)
        return

    inject_christmas_snow()
    client = get_supabase_client()
    if _restore_auth_cookie(client):
        method = st.session_state.get("auth_method", "")
        email = st.session_state.get("authenticated_user", "")
        st.session_state["is_admin"] = (method == "legacy") or _is_admin_account(email)
        return
    # Cookie restoration diagnostics stay in session state for server-side
    # troubleshooting; never display implementation details to end users.
    if client is None:
        st.title("Dreamztree Meta Report")
        st.error("Supabase authentication is not configured yet.")
        st.markdown(
            "Set the `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` environment variables "
            "in your hosting provider's settings, or configure `[supabase]` in Streamlit Secrets."
        )
        if st.session_state.get("supabase_setup_error"):
            st.caption("Connection detail: " + st.session_state["supabase_setup_error"])
        st.stop()

    # Apple-inspired, single-column login screen with restrained motion.
    st.markdown("""
    <style>
      [data-testid="stAppViewContainer"] {
        background:
          radial-gradient(ellipse at 50% 12%, rgba(83,101,133,.16), transparent 42%),
          radial-gradient(ellipse at 8% 78%, rgba(91,83,133,.10), transparent 36%),
          #080b11 !important;
      }
      [data-testid="stHeader"] { background: transparent !important; }

      /* One unified glass login card, matching the supplied reference. */
      /* Streamlit current and legacy main content wrappers */
      .main .block-container,
      [data-testid="stMainBlockContainer"],
      .stMainBlockContainer {
        box-sizing: border-box !important;
        width: min(100% - 32px, 760px) !important;
        max-width: 760px !important;
        min-width: 0 !important;
        margin: 5vh auto 2rem !important;
        position: relative !important;
        padding: 42px 48px 36px !important;
        border: 1px solid rgba(177,190,211,.34) !important;
        border-radius: 38px !important;
        background:
          radial-gradient(ellipse at 12% 5%, rgba(147,166,194,.12), transparent 42%),
          linear-gradient(145deg, rgba(34,40,51,.90), rgba(17,21,29,.94) 58%, rgba(24,28,38,.91)) !important;
        box-shadow:
          0 28px 90px rgba(0,0,0,.48),
          inset 0 1px 0 rgba(255,255,255,.10),
          inset 0 -1px 0 rgba(255,255,255,.025) !important;
        backdrop-filter: blur(28px) saturate(135%);
        -webkit-backdrop-filter: blur(28px) saturate(135%);
        animation: dtLoginEnter .9s cubic-bezier(.2,.7,.2,1) both;
      }
      @keyframes dtLoginEnter {
        from { opacity: 0; transform: translateY(18px) scale(.985); filter: blur(5px); }
        to   { opacity: 1; transform: translateY(0) scale(1); filter: blur(0); }
      }
      @keyframes dtAmbient {
        0%, 100% { opacity: .28; transform: translate3d(-1.5%,0,0); }
        50%      { opacity: .52; transform: translate3d(1.5%,0,0); }
      }
      [data-testid="stAppViewContainer"]::before {
        content: ""; position: fixed; inset: -18%; pointer-events: none; z-index: 0;
        background: radial-gradient(ellipse at 50% 48%, rgba(116,132,164,.10), transparent 48%);
        animation: dtAmbient 12s ease-in-out infinite;
      }

      /* Subtle CSS-only aurora ribbons behind the login card. */
      /* Keep the app surface transparent so the aurora layer is visible. */
      [data-testid="stAppViewContainer"], [data-testid="stMain"], .main {
        background: transparent !important;
      }
      [data-testid="stAppViewContainer"]::after {
        content: ""; position: fixed; inset: -24% -18%;
        z-index: 1; pointer-events: none; opacity: .92;
        background:
          radial-gradient(ellipse 58% 28% at 16% 42%, rgba(35,220,190,.30), transparent 72%),
          radial-gradient(ellipse 54% 26% at 52% 34%, rgba(65,135,255,.30), transparent 74%),
          radial-gradient(ellipse 58% 30% at 84% 48%, rgba(166,91,255,.27), transparent 72%),
          linear-gradient(112deg, transparent 16%, rgba(51,218,194,.12) 36%, rgba(103,126,255,.16) 52%, rgba(181,105,250,.12) 68%, transparent 86%);
        background-size: 145% 145%, 150% 150%, 140% 140%, 180% 180%;
        background-position: 0% 50%, 100% 40%, 40% 60%, 50% 50%;
        transform: translate3d(0,0,0) rotate(-7deg) scale(1.08);
        transform-origin: center;
        animation: dtAuroraDrift 26s ease-in-out infinite alternate;
        will-change: transform, background-position, opacity;
      }
      /* Place login content above the aurora without blocking its visibility. */
      .main .block-container, .main .block-container > div {
        position: relative; z-index: 2;
      }
      @keyframes dtAuroraDrift {
        0% {
          transform: translate3d(-1.2%,1%,0) rotate(-8deg) scale(1.08);
          background-position: 0% 48%, 100% 42%, 35% 58%, 45% 50%;
          opacity: .38;
        }
        50% {
          transform: translate3d(1%, -1.2%,0) rotate(-5deg) scale(1.12);
          background-position: 55% 52%, 38% 48%, 80% 44%, 65% 48%;
          opacity: .62;
        }
        100% {
          transform: translate3d(-.6%,.8%,0) rotate(-9deg) scale(1.10);
          background-position: 100% 46%, 0% 54%, 20% 52%, 35% 52%;
          opacity: .46;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        [data-testid="stAppViewContainer"]::after { animation: none !important; }
      }
      .main .block-container > div { position: relative; z-index: 10; }
      /* Keep native login controls interactive above decorative overlays. */
      [data-testid="stForm"], [data-testid="stTextInput"],
      [data-testid="stTextInput"] > div, [data-testid="stTextInput"] input {
        position: relative !important;
        z-index: 20 !important;
        pointer-events: auto !important;
      }
      [data-testid="stTextInput"] input {
        user-select: text !important;
        -webkit-user-select: text !important;
        cursor: text !important;
      }

      .dt-auth-shell {
        box-sizing: border-box; width: 100%; max-width: none;
        margin: 0 auto 28px; padding: 4px 0 0;
        background: transparent !important; border: 0 !important;
        box-shadow: none !important; text-align: center;
        animation: dtLoginEnter .85s cubic-bezier(.2,.7,.2,1) both;
      }
      .dt-auth-title {
        color: #f7f8fb; font-size: clamp(36px, 4vw, 48px); line-height: 1.12;
        font-weight: 700; letter-spacing: -.045em; margin: 0 0 12px;
      }
      .dt-auth-subtitle {
        color: #b1b8c5; font-size: 18px; line-height: 1.5; margin: 0;
      }

      [data-testid="stTabs"] {
        width: 100%; margin: 0 auto !important;
        animation: dtLoginEnter .9s .08s both;
      }
      [data-testid="stTabs"] [data-baseweb="tab-list"] {
        display: flex !important; width: 100%;
        padding: 4px !important; gap: 4px !important;
        border: 1px solid rgba(255,255,255,.075) !important;
        border-radius: 22px !important;
        background: rgba(8,11,17,.26) !important;
      }
      [data-testid="stTabs"] [data-baseweb="tab"] {
        flex: 1 1 50%; justify-content: center;
        min-height: 54px; border-radius: 18px !important;
        color: #e4e7ed !important;
        transition: background .25s ease, box-shadow .25s ease, color .25s ease;
      }
      [data-testid="stTabs"] [data-baseweb="tab"] p {
        font-size: 16px !important; font-weight: 600 !important;
      }
      [data-testid="stTabs"] button[aria-selected="true"] {
        color: #fff !important;
        background: linear-gradient(180deg, rgba(133,145,164,.48), rgba(92,103,122,.42)) !important;
        box-shadow: inset 0 1px 0 rgba(255,255,255,.17), 0 3px 12px rgba(0,0,0,.14) !important;
      }
      [data-testid="stTabs"] [data-baseweb="tab-highlight"],
      [data-testid="stTabs"] [data-baseweb="tab-border"] {
        display: none !important;
      }

      [data-testid="stForm"] {
        box-sizing: border-box; width: 100%;
        margin: 18px auto 0 !important; padding: 0 !important;
        background: transparent !important; border: 0 !important;
        box-shadow: none !important;
        animation: dtLoginEnter 1s .15s both;
      }
      [data-testid="stTextInput"] { margin-bottom: 14px; }
      [data-testid="stTextInput"] label {
        color: #f0f2f6 !important; font-size: 16px !important;
        font-weight: 500 !important; margin-bottom: 8px !important;
      }
      [data-testid="stTextInput"] input {
        box-sizing: border-box;
        background: rgba(29,34,44,.78) !important;
        border: 1px solid rgba(157,171,194,.27) !important;
        border-radius: 17px !important; color: #f7f8fb !important;
        min-height: 58px !important; padding: 0 18px !important;
        font-size: 16px !important;
        transition: border-color .22s ease, box-shadow .22s ease, background .22s ease;
      }
      [data-testid="stTextInput"] input::placeholder { color: #929baa !important; }
      [data-testid="stTextInput"] input:focus {
        border-color: rgba(206,218,237,.72) !important;
        box-shadow: 0 0 0 3px rgba(174,190,216,.12), 0 8px 24px rgba(0,0,0,.12) !important;
        background: rgba(37,43,55,.94) !important;
      }
      [data-testid="stForm"] [data-testid="stFormSubmitButton"] button,
      [data-testid="stForm"] button[kind="primary"] {
        background: linear-gradient(180deg, #ffffff, #e9edf3) !important;
        color: #11151c !important; border: 1px solid rgba(255,255,255,.8) !important;
        border-radius: 17px !important; min-height: 60px !important;
        font-size: 18px !important; font-weight: 700 !important;
        box-shadow: 0 8px 22px rgba(0,0,0,.18), inset 0 1px 0 #fff !important;
        transition: transform .22s ease, box-shadow .22s ease, filter .22s ease;
      }
      [data-testid="stForm"] [data-testid="stFormSubmitButton"] button:hover,
      [data-testid="stForm"] button[kind="primary"]:hover {
        filter: brightness(1.04); transform: translateY(-2px);
        box-shadow: 0 13px 28px rgba(0,0,0,.25), inset 0 1px 0 #fff !important;
      }
      [data-testid="stAlert"] { border-radius: 14px; }
      @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after { animation: none !important; transition: none !important; }
      }
      @media (max-width: 640px) {
         .main .block-container,
        [data-testid="stMainBlockContainer"],
        .stMainBlockContainer {
          width: calc(100% - 24px) !important; max-width: 760px !important; margin: 3vh auto 2rem !important;
          padding: 32px 22px 28px !important; border-radius: 26px !important;
        }
        .dt-auth-shell { margin-bottom: 28px; }
        .dt-auth-subtitle { font-size: 15px; }
        [data-testid="stTabs"] [data-baseweb="tab"] { min-height: 48px; }
        [data-testid="stTextInput"] input { min-height: 56px !important; }
        [data-testid="stForm"] [data-testid="stFormSubmitButton"] button { min-height: 58px !important; }
      }

      /* Real storm lightning for the active require_login screen. */
      @keyframes dtRealStrikeOne {
        0%, 18%, 21%, 100% { opacity: 0; }
        18.25% { opacity: .98; }
        18.8% { opacity: .08; }
        19.15% { opacity: .82; }
        19.55% { opacity: 0; }
      }
      @keyframes dtRealStrikeTwo {
        0%, 61%, 64%, 100% { opacity: 0; }
        61.2% { opacity: .95; }
        61.65% { opacity: .05; }
        62.05% { opacity: .72; }
        62.45% { opacity: 0; }
      }
      /* Background-only storm layer: behind the login card and village artwork. */
      .dt-storm-lightning {
        position: fixed !important; inset: 0 !important;
        width: 100vw !important; height: 100vh !important;
        z-index: 1 !important; pointer-events: none !important;
        overflow: hidden !important; mix-blend-mode: screen;
        isolation: isolate;
      }
      .main .block-container { position: relative !important; z-index: 10 !important; }
      .dt-winter-village { z-index: 20 !important; }
      .dt-storm-lightning svg {
        position: absolute; inset: 0; width: 100%; height: 100%;
        overflow: visible;
      }
      .dt-storm-bolt-left {
        opacity: 0; animation: dtRealStrikeOne 7s steps(1,end) infinite;
      }
      .dt-storm-bolt-right {
        opacity: 0; animation: dtRealStrikeTwo 8.5s steps(1,end) infinite;
      }
      .dt-storm-lightning .bolt-glow {
        fill: none; stroke: #65cfff; stroke-width: 22;
        stroke-linecap: round; stroke-linejoin: round; opacity: .65;
        filter: blur(12px);
      }
      .dt-storm-lightning .bolt-core {
        fill: none; stroke: #f4fcff; stroke-width: 4.2;
        stroke-linecap: round; stroke-linejoin: round;
        filter: drop-shadow(0 0 5px #fff) drop-shadow(0 0 14px #75d8ff);
      }
      .dt-storm-lightning .bolt-branch {
        fill: none; stroke: #d9f6ff; stroke-width: 2.1;
        stroke-linecap: round; opacity: .95;
        filter: drop-shadow(0 0 7px #79dfff);
      }
      @media (max-width: 640px) {
        .dt-storm-lightning { opacity: .72; }
      }
      /* Lightweight winter village foreground: static SVG with tiny window glow only. */
      .dt-winter-village {
        position: fixed; left: 0; right: 0; bottom: 40px;
        height: clamp(112px, 15vh, 158px);
        z-index: 20; pointer-events: none; overflow: hidden;
        opacity: .62; line-height: 0;
        /* Feather the upper skyline and both horizontal ends into the page background. */
        -webkit-mask-image:
          linear-gradient(to bottom, transparent 0%, rgba(0,0,0,.10) 28%, #000 68%),
          linear-gradient(to right, transparent 0%, #000 9%, #000 91%, transparent 100%);
        -webkit-mask-composite: source-in;
        mask-image:
          linear-gradient(to bottom, transparent 0%, rgba(0,0,0,.10) 28%, #000 68%),
          linear-gradient(to right, transparent 0%, #000 9%, #000 91%, transparent 100%);
        mask-composite: intersect;
      }
      /* Keep village artwork in front of the login card; pointer-events remain disabled so controls still work. */
      .main .block-container {
        position: relative !important;
        z-index: 10 !important;
      }
      .dt-winter-village svg { width: 100%; height: 100%; display: block; }
      .dt-village-window { fill: #ffd58a; opacity: .62; animation: dtWindowGlow 5s ease-in-out infinite alternate; }
      .dt-village-window:nth-of-type(2n) { animation-delay: 1.8s; }
      @keyframes dtWindowGlow { from { opacity:.28; } to { opacity:.82; } }
      @media (max-width: 640px) {
        .dt-winter-village { bottom: 28px; height: 104px; opacity: .56; }
      }
      @media (prefers-reduced-motion: reduce) {
        .dt-village-window { animation: none !important; }
      }

      /* Login-only layout safeguards: prevent viewport overflow without changing app behavior. */
      html, body, .stApp, [data-testid="stAppViewContainer"],
      [data-testid="stMain"], [data-testid="stMainBlockContainer"], .main {
        max-width: 100% !important;
        overflow-x: clip !important;
      }
      .block-container:has([data-testid="stTabs"]) {
        box-sizing: border-box !important;
        width: min(760px, calc(100vw - 32px)) !important;
        max-width: 760px !important;
        margin: 4vh auto 2rem !important;
      }
      @media (max-width: 850px) {
        .block-container:has([data-testid="stTabs"]) {
          width: calc(100vw - 28px) !important;
          max-width: 620px !important;
          margin: 34vh auto 2rem !important;
          padding: 30px 22px 28px !important;
        }
      }
      @media (max-width: 640px) {
        .block-container:has([data-testid="stTabs"]) {
          width: calc(100vw - 24px) !important;
          margin: 34vh auto 2rem !important;
          padding: 28px 18px 24px !important;
          border-radius: 26px !important;
        }
        .dt-auth-title { font-size: clamp(30px, 8vw, 40px) !important; }
        .dt-auth-subtitle { font-size: 15px !important; }
      }
    </style>
    <div class="dt-storm-lightning" aria-hidden="true">
      <svg viewBox="0 0 1600 900" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">
        <g class="dt-storm-bolt-right">
          <path class="bolt-glow" d="M1320 -30 L1278 96 L1310 119 L1238 236 L1271 253 L1188 391 L1220 407 L1137 560 L1172 574 L1088 760"/>
          <path class="bolt-core" d="M1320 -30 L1278 96 L1310 119 L1238 236 L1271 253 L1188 391 L1220 407 L1137 560 L1172 574 L1088 760"/>
          <path class="bolt-branch" d="M1278 96 L1194 154 L1152 249 M1238 236 L1338 292 L1374 384 M1188 391 L1107 451 L1072 536 M1137 560 L1230 626 L1260 720"/>
        </g>
        <g class="dt-storm-bolt-left">
          <path class="bolt-glow" d="M238 -20 L280 91 L250 118 L322 245 L287 261 L368 397 L336 416 L420 575 L383 590 L464 748"/>
          <path class="bolt-core" d="M238 -20 L280 91 L250 118 L322 245 L287 261 L368 397 L336 416 L420 575 L383 590 L464 748"/>
          <path class="bolt-branch" d="M280 91 L190 151 L151 242 M322 245 L414 308 L452 400 M368 397 L286 458 L249 541 M420 575 L326 641 L292 728"/>
        </g>
      </svg>
    </div>
    <div class="dt-winter-village" aria-hidden="true">
      <svg viewBox="0 0 1600 240" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="dtVillageSky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stop-color="#14263a" stop-opacity="0"/>
            <stop offset="1" stop-color="#07101c" stop-opacity=".96"/>
          </linearGradient>
          <linearGradient id="dtVillageSnow" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stop-color="#7894ad" stop-opacity=".12"/>
            <stop offset=".48" stop-color="#526d87" stop-opacity=".34"/>
            <stop offset="1" stop-color="#101e2d" stop-opacity=".82"/>
          </linearGradient>
        </defs>
        <path d="M0 155 Q170 95 340 150 T680 145 T1020 135 T1360 145 T1600 125 V240 H0Z" fill="#102338" opacity=".48"/>
        <path d="M0 190 Q180 140 360 184 T720 176 T1080 180 T1440 165 T1600 180 V240 H0Z" fill="url(#dtVillageSky)"/>
        <g fill="#091522" opacity=".96">
          <path d="M70 205V128L112 91L154 128V205Z"/><path d="M95 130V108H130V130Z"/>
          <path d="M225 213V150L270 112L315 150V213Z"/>
          <path d="M1280 212V145L1332 99L1384 145V212Z"/><path d="M1430 210V130L1472 94L1514 130V210Z"/>
        </g>
        <g fill="#0b1c2c">
          <path d="M0 225L48 115L96 225Z"/><path d="M34 225L84 91L134 225Z"/>
          <path d="M154 232L205 112L256 232Z"/><path d="M1190 230L1245 100L1300 230Z"/>
          <path d="M1360 232L1415 105L1470 232Z"/><path d="M1490 232L1545 88L1600 232Z"/>
        </g>
        <g fill="#d8e9f7" opacity=".44">
          <path d="M48 115L36 143L48 136L60 143Z"/><path d="M84 91L71 124L84 116L97 124Z"/>
          <path d="M205 112L192 143L205 135L218 143Z"/><path d="M1245 100L1231 133L1245 125L1259 133Z"/>
          <path d="M1415 105L1401 138L1415 130L1429 138Z"/><path d="M1545 88L1530 123L1545 114L1560 123Z"/>
        </g>
        <g fill="#101d2b">
          <path d="M390 215V155L430 121L470 155V215Z"/><path d="M475 220V165L515 132L555 165V220Z"/>
          <path d="M1010 218V153L1055 115L1100 153V218Z"/>
        </g>
        <g class="dt-village-window">
          <rect x="405" y="169" width="13" height="20" rx="2"/><rect x="442" y="169" width="13" height="20" rx="2"/>
          <rect x="490" y="179" width="13" height="19" rx="2"/><rect x="527" y="179" width="13" height="19" rx="2"/>
          <rect x="1028" y="166" width="14" height="20" rx="2"/><rect x="1068" y="166" width="14" height="20" rx="2"/>
          <rect x="91" y="151" width="13" height="19" rx="2"/><rect x="1270" y="165" width="13" height="19" rx="2"/>
          <rect x="1450" y="148" width="13" height="19" rx="2"/>
        </g>
        <!-- Dark, soft snowbank silhouette: avoids a bright horizontal stripe across the sign-in button. -->
        <path d="M0 226 Q200 206 400 228 T800 221 T1200 228 T1600 215 V240 H0Z" fill="#0b1928" opacity=".78"/>
        <path d="M0 226 Q200 206 400 228 T800 221 T1200 228 T1600 215" fill="none" stroke="#7894ad" stroke-opacity=".16" stroke-width="3"/>
      </svg>
    </div>
    <div class="dt-auth-shell">
      <div class="dt-auth-title">Welcome back.</div>
      <div class="dt-auth-subtitle">Sign in to access your campaign reports.</div>
    </div>
    """, unsafe_allow_html=True)

    sign_in_tab, create_tab = st.tabs(["Sign in", "Create account"])

    with sign_in_tab:
        with st.form("supabase_signin_form", clear_on_submit=False):
            email_or_admin = st.text_input("Email address or username", placeholder="Enter your email or username")
            password = st.text_input("Password", type="password", placeholder="Enter your password")
            signin_clicked = st.form_submit_button(
                "Sign in", type="primary", use_container_width=True
            )

        if signin_clicked:
            login_id = email_or_admin.strip()
            if not login_id or not password:
                st.error("Enter your email/username and password.")
            else:
                # Keep the existing private admin login working during migration.
                try:
                    legacy_users = dict(st.secrets["auth"]["users"])
                except Exception:
                    legacy_users = {}
                # Optional single admin login for hosts that use environment variables.
                env_admin_user = os.environ.get("ADMIN_USERNAME", "").strip()
                env_admin_password = os.environ.get("ADMIN_PASSWORD", "")
                if env_admin_user and env_admin_password:
                    legacy_users.setdefault(env_admin_user, env_admin_password)

                legacy_password = legacy_users.get(login_id)
                if legacy_password is not None and hmac.compare_digest(
                    password, str(legacy_password)
                ):
                    st.session_state["authenticated"] = True
                    st.session_state["authenticated_user"] = login_id
                    st.session_state["auth_method"] = "legacy"
                    st.session_state["is_admin"] = True
                    st.session_state["login_just_succeeded"] = True
                    _save_auth_cookie({"method": "legacy", "username": login_id})
                    st.rerun()
                elif "@" in login_id:
                    try:
                        with st.spinner("Authenticating securely…"):
                            response = client.auth.sign_in_with_password(
                                {"email": login_id, "password": password}
                            )
                        if response and response.user:
                            if getattr(response, "session", None):
                                st.session_state["supabase_access_token"] = response.session.access_token
                                st.session_state["supabase_refresh_token"] = response.session.refresh_token
                                _save_auth_cookie({"method": "supabase", "refresh_token": response.session.refresh_token, "email": response.user.email or login_id})
                            st.session_state["authenticated"] = True
                            st.session_state["authenticated_user"] = (
                                response.user.email or login_id
                            )
                            st.session_state["auth_method"] = "supabase"
                            st.session_state["is_admin"] = _is_admin_account(response.user.email or login_id)
                            st.session_state["login_just_succeeded"] = True
                            st.rerun()
                        else:
                            st.error("Sign-in failed. Check your email and password.")
                    except Exception:
                        st.error(
                            "Could not sign in. Check your email and password, and "
                            "confirm your email address if verification is enabled."
                        )
                else:
                    st.error("Incorrect username or password.")

    with create_tab:
        st.caption("Create a personal account using your work email address.")
        with st.form("supabase_signup_form", clear_on_submit=True):
            new_email = st.text_input("Work email address", key="signup_email")
            new_username = st.text_input("Your name", key="signup_name")
            new_password = st.text_input(
                "Create password", type="password", key="signup_password"
            )
            confirm_password = st.text_input(
                "Confirm password", type="password", key="signup_confirm_password"
            )
            signup_clicked = st.form_submit_button(
                "Create account", type="primary", use_container_width=True
            )

        if signup_clicked:
            new_email = new_email.strip().lower()
            new_username = new_username.strip()
            if not new_email or "@" not in new_email:
                st.error("Enter a valid email address.")
            elif not new_username:
                st.error("Enter your name.")
            elif len(new_password) < 8:
                st.error("Use a password with at least 8 characters.")
            elif new_password != confirm_password:
                st.error("The passwords do not match.")
            else:
                try:
                    with st.spinner("Creating your secure account…"):
                        response = client.auth.sign_up(
                            {
                                "email": new_email,
                                "password": new_password,
                                "options": {"data": {"username": new_username}},
                            }
                        )
                    if response and response.session and response.user:
                        st.session_state["supabase_access_token"] = response.session.access_token
                        st.session_state["supabase_refresh_token"] = response.session.refresh_token
                        _save_auth_cookie({"method": "supabase", "refresh_token": response.session.refresh_token, "email": response.user.email or new_email})
                        st.session_state["authenticated"] = True
                        st.session_state["authenticated_user"] = (
                            response.user.email or new_email
                        )
                        st.session_state["auth_method"] = "supabase"
                        st.session_state["is_admin"] = _is_admin_account(response.user.email or new_email)
                        st.session_state["login_just_succeeded"] = True
                        # Profile details are optional; Auth remains the source of truth.
                        try:
                            client.table("profiles").upsert(
                                {
                                    "id": response.user.id,
                                    "username": new_username,
                                }
                            ).execute()
                        except Exception:
                            pass
                        st.success("Account created. Signing you in…")
                        st.rerun()
                    else:
                        st.success(
                            "Registration received. Check your email for a verification "
                            "link, then return here and sign in."
                        )
                
                except Exception as e:
                    st.error(f"Account creation failed: {e}")


    st.stop()


def _ludo_default_state():
    return {
        "players": [], "tokens": {}, "turn": 0, "dice": None,
        "rolled": False, "winner": None, "updated_at": datetime.utcnow().isoformat()
    }


def render_ludo_online():
    'Classic-style four-token online Ludo using the existing Supabase room table.'
    st.markdown("### 🎲 Ludo Online · Classic gameplay")
    st.caption("Play online with colleagues, or choose Play Ludo with 3 bots when nobody is available. Four tokens each, roll a 6 to leave base, capture opponents, and reach home.")
    client = get_supabase_client()
    if client is None:
        st.error("Supabase is not configured. Check the URL and publishable key in Streamlit Secrets.")
        return
    try:
        user = client.auth.get_user().user
        if not user:
            raise ValueError("No authenticated user")
    except Exception:
        st.warning("Please sign in with your Supabase email and password to play online.")
        return
    uid = str(user.id)
    email = str(user.email or "")
    meta = getattr(user, "user_metadata", None) or {}
    name = str(meta.get("username") or meta.get("name") or email.split("@")[0] or "Player")[:30]
    token = st.session_state.get("supabase_access_token", "")
    try:
        cfg = st.secrets["supabase"]
        url, key = str(cfg["url"]).rstrip("/"), str(cfg["publishable_key"])
    except Exception:
        st.error("Missing Supabase URL or publishable key in Streamlit Secrets.")
        return
    if not token:
        st.warning("No active Supabase session token. Sign out and sign in with your Supabase email/password.")
        return
    left, right = st.columns(2)
    with left:
        if st.button("🎲 Create classic Ludo room", type="primary", use_container_width=True):
            code = ''.join(random.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
            state = _ludo_default_state()
            state["players"] = [{"id": uid, "name": name, "color": "red"}]
            state["tokens"] = {uid: [-1, -1, -1, -1]}
            try:
                client.table("ludo_rooms").insert({"room_code": code, "created_by": uid, "state": state}).execute()
                st.session_state["ludo_room_code"] = code
                st.success(f"Room created: {code}. Share this code with colleagues.")
                st.rerun()
            except Exception as exc:
                st.error("Could not create room. Run the Ludo SQL setup first.")
                st.caption(str(exc))
    with left:
        if st.button("🤖 Play Ludo with 3 bots", use_container_width=True, key="ludo_vs_bots"):
            code = ''.join(random.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
            state = _ludo_default_state()
            state["players"] = [
                {"id": uid, "name": name, "color": "red"},
                {"id": "bot-blue", "name": "Blue Bot", "color": "blue", "is_bot": True},
                {"id": "bot-yellow", "name": "Yellow Bot", "color": "yellow", "is_bot": True},
                {"id": "bot-green", "name": "Green Bot", "color": "green", "is_bot": True},
            ]
            state["tokens"] = {uid: [-1, -1, -1, -1], "bot-blue": [-1, -1, -1, -1], "bot-yellow": [-1, -1, -1, -1], "bot-green": [-1, -1, -1, -1]}
            try:
                client.table("ludo_rooms").insert({"room_code": code, "created_by": uid, "state": state}).execute()
                st.session_state["ludo_room_code"] = code
                st.success(f"Bot game created: {code}. You are Red; play against three bots.")
                st.rerun()
            except Exception as exc:
                st.error("Could not create bot game. Check the Ludo SQL setup.")
                st.caption(str(exc))
    with right:
        code_in = st.text_input("Colleague's room code", max_chars=6, key="ludo_join_code").strip().upper()
        if st.button("Join Ludo room", use_container_width=True):
            try:
                rows = client.table("ludo_rooms").select("room_code,state").eq("room_code", code_in).limit(1).execute().data or []
                if not rows:
                    st.error("Room not found. Check the code.")
                else:
                    state = rows[0].get("state") or _ludo_default_state()
                    players = state.setdefault("players", [])
                    if not any(str(pl.get("id")) == uid for pl in players):
                        if len(players) >= 4:
                            st.error("This room already has four players.")
                            return
                        colors = ["red", "blue", "green", "yellow"]
                        used = {pl.get("color") for pl in players}
                        color = next(c for c in colors if c not in used)
                        players.append({"id": uid, "name": name, "color": color})
                        state.setdefault("tokens", {})[uid] = [-1, -1, -1, -1]
                        state["turn"] = 0
                        state["dice"] = None
                        state["rolled"] = False
                        client.table("ludo_rooms").update({"state": state}).eq("room_code", code_in).execute()
                    st.session_state["ludo_room_code"] = code_in
                    st.rerun()
            except Exception as exc:
                st.error("Could not join room. Check the SQL setup and table policies.")
                st.caption(str(exc))
    room = st.session_state.get("ludo_room_code", "")
    if not room:
        st.info("Create a room or enter a colleague's room code to start.")
        return
    try:
        rows = client.table("ludo_rooms").select("state").eq("room_code", room).limit(1).execute().data or []
        if not rows:
            st.warning("Room not found. Create or join another room.")
            return
        state = rows[0].get("state") or _ludo_default_state()
        players = state.get("players", [])
        st.markdown(f"### Current room: `{room}`")
        st.write("Players: " + (" · ".join(f"{pl.get('name', 'Player')} ({pl.get('color', '')})" for pl in players) if players else "Waiting for players"))
        payload = json.dumps({"url": url, "key": key, "token": token, "room": room, "uid": uid}).replace("</", "<\\/")
        html = r'''<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box}body{margin:0;font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:radial-gradient(ellipse at 50% 0%,#253b68 0%,#10182e 62%);color:#f8fafc}.panel{padding:clamp(12px,2.2vw,22px);border:1px solid #ffffff20;border-radius:22px;background:linear-gradient(145deg,#17233d,#0c1428);box-shadow:0 22px 60px #02061780,inset 0 1px #ffffff12}#status{text-align:center;color:#a7f3d0;font-weight:800;margin:8px 0 14px;font-size:clamp(14px,2vw,17px);letter-spacing:.01em;min-height:24px}.boardwrap{max-width:680px;margin:16px auto 10px;padding:10px;border-radius:22px;background:linear-gradient(145deg,#f8fafc,#cbd5e1 52%,#94a3b8);box-shadow:0 14px 32px #02061770,inset 0 2px 2px #fff}.boardwrap canvas{width:100%;height:auto;display:block;border-radius:14px;touch-action:manipulation;filter:drop-shadow(0 4px 6px #0f172a30)}.row{display:flex;gap:10px;justify-content:center;margin:14px;flex-wrap:wrap}.row button{padding:12px 20px;border:1px solid #ffffff28;border-radius:13px;font-weight:800;background:linear-gradient(135deg,#f472b6,#8b5cf6 55%,#3b82f6);color:white;cursor:pointer;box-shadow:0 7px 18px #6366f155;transition:transform .16s ease,filter .16s ease,box-shadow .16s ease}.row button:hover:not(:disabled){transform:translateY(-2px);filter:brightness(1.08);box-shadow:0 10px 24px #6366f177}.row button:active:not(:disabled){transform:translateY(1px) scale(.99)}.row button:disabled{opacity:.42;filter:grayscale(.35);box-shadow:none}.hint{text-align:center;color:#cbd5e1;font-size:13px;line-height:1.6;max-width:680px;margin:12px auto 2px}.chips{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin:8px 0 12px}.chip{padding:7px 11px;border-radius:999px;background:#ffffff0c;border:1px solid #ffffff18;font-size:12px;font-weight:700;box-shadow:inset 0 1px #ffffff0c}
</style></head><body><div class="panel"><div id="status">Connecting…</div><div class="chips" id="players"></div><div class="boardwrap"><canvas id="board" width="600" height="600"></canvas></div><div class="row"><button id="roll">🎲 Roll dice</button><button id="refresh">↻ Refresh</button></div><div class="hint">Classic rules: roll a 6 to enter a token, click one of your glowing tokens to move, capture opponents, and reach home exactly. A 6 or capture earns another turn.</div></div><script>
const C=PAYLOAD,api=C.url+'/rest/v1/',H={'apikey':C.key,'Authorization':'Bearer '+C.token,'Content-Type':'application/json'};const cv=document.getElementById('board'),ctx=cv.getContext('2d'),status=document.getElementById('status'),playerBox=document.getElementById('players');let state=null,busy=false,localDice=null,canMove=[];const W=600,S=40,colors={red:'#e53935',blue:'#2585e8',green:'#22a65a',yellow:'#f3c623'},light={red:'#ffcdd2',blue:'#bbdefb',green:'#c8e6c9',yellow:'#fff3b0'};
// 52-cell classic perimeter path, with separate six-cell home lanes.
const ring=[[6,0],[6,1],[6,2],[6,3],[6,4],[6,5],[5,6],[4,6],[3,6],[2,6],[1,6],[0,6],[0,7],[0,8],[1,8],[2,8],[3,8],[4,8],[5,8],[6,9],[6,10],[6,11],[6,12],[6,13],[6,14],[7,14],[8,14],[8,13],[8,12],[8,11],[8,10],[8,9],[9,8],[10,8],[11,8],[12,8],[13,8],[14,8],[14,7],[14,6],[13,6],[12,6],[11,6],[10,6],[9,6],[8,5],[8,4],[8,3],[8,2],[8,1],[8,0],[7,0]];
const order=['red','blue','yellow','green'],start={red:1,blue:14,yellow:27,green:40};
const home={red:[[7,1],[7,2],[7,3],[7,4],[7,5],[7,6]],blue:[[13,7],[12,7],[11,7],[10,7],[9,7],[8,7]],yellow:[[7,13],[7,12],[7,11],[7,10],[7,9],[7,8]],green:[[1,7],[2,7],[3,7],[4,7],[5,7],[6,7]]};
const base={red:[[1.7,1.7],[3.1,1.7],[1.7,3.1],[3.1,3.1]],blue:[[10.9,1.7],[12.3,1.7],[10.9,3.1],[12.3,3.1]],green:[[1.7,10.9],[3.1,10.9],[1.7,12.3],[3.1,12.3]],yellow:[[10.9,10.9],[12.3,10.9],[10.9,12.3],[12.3,12.3]]};
const safe=[1,9,14,22,27,35,40,48];function xy(c){return [(c[0]+.5)*S,(c[1]+.5)*S]};function cur(){return (state?.players||[])[state?.turn||0]};function tokenPos(pl,i){let pos=(state.tokens?.[pl.id]||[-1,-1,-1,-1])[i];if(pos<0)return base[pl.color][i];if(pos<51){let ix=(start[pl.color]+pos)%52;return ring[ix]}if(pos<57)return home[pl.color][pos-51];return [7,7]}
function rounded(x,y,w,h,r,fill,stroke){ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fillStyle=fill;ctx.fill();if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=1.2;ctx.stroke()}}
function cell(x,y,col){let px=x*S,py=y*S;ctx.fillStyle=col;ctx.fillRect(px,py,S,S);ctx.strokeStyle='#94a3b8';ctx.lineWidth=1.1;ctx.strokeRect(px+.5,py+.5,S-1,S-1);ctx.strokeStyle='#ffffffaa';ctx.beginPath();ctx.moveTo(px+2,py+2);ctx.lineTo(px+S-2,py+2);ctx.stroke()}
function draw(){ctx.clearRect(0,0,W,W);let bg=ctx.createLinearGradient(0,0,W,W);bg.addColorStop(0,'#ffffff');bg.addColorStop(1,'#e2e8f0');ctx.fillStyle=bg;ctx.fillRect(0,0,W,W);ctx.save();ctx.shadowColor='#0f172a28';ctx.shadowBlur=8;ctx.shadowOffsetY=3;[['red',0,0],['blue',9,0],['green',0,9],['yellow',9,9]].forEach(([c,x,y])=>{let baseGrad=ctx.createLinearGradient(x*S,y*S,(x+6)*S,(y+6)*S);baseGrad.addColorStop(0,light[c]);baseGrad.addColorStop(1,colors[c]+'22');rounded(x*S+1,y*S+1,6*S-2,6*S-2,10,baseGrad,'#ffffff');let g=ctx.createLinearGradient((x+1)*S,(y+1)*S,(x+5)*S,(y+5)*S);g.addColorStop(0,colors[c]);g.addColorStop(1,light[c]);rounded((x+1)*S+1,(y+1)*S+1,4*S-2,4*S-2,8,g,'#ffffffaa');rounded((x+1.5)*S,(y+1.5)*S,3*S,3*S,24,'#ffffff','#e2e8f0');});ctx.restore();
ring.forEach((p,i)=>{let c='#fff';if(i===start.red)c=light.red;if(i===start.blue)c=light.blue;if(i===start.green)c=light.green;if(i===start.yellow)c=light.yellow;if(safe.includes(i))c='#fef3c7';cell(p[0],p[1],c)});
Object.entries(home).forEach(([col,arr])=>arr.forEach(p=>cell(p[0],p[1],light[col])));for(let x=6;x<=8;x++)for(let y=6;y<=8;y++){ctx.fillStyle='#f8fafc';ctx.fillRect(x*S,y*S,S,S)}
// Center four-colour finish triangle.
ctx.beginPath();ctx.moveTo(6*S,6*S);ctx.lineTo(9*S,6*S);ctx.lineTo(7.5*S,7.5*S);ctx.closePath();ctx.fillStyle=colors.red;ctx.fill();ctx.beginPath();ctx.moveTo(9*S,6*S);ctx.lineTo(9*S,9*S);ctx.lineTo(7.5*S,7.5*S);ctx.fillStyle=colors.blue;ctx.fill();ctx.beginPath();ctx.moveTo(9*S,9*S);ctx.lineTo(6*S,9*S);ctx.lineTo(7.5*S,7.5*S);ctx.fillStyle=colors.yellow;ctx.fill();ctx.beginPath();ctx.moveTo(6*S,9*S);ctx.lineTo(6*S,6*S);ctx.lineTo(7.5*S,7.5*S);ctx.fillStyle=colors.green;ctx.fill();
const ps=state?.players||[];ps.forEach(pl=>{for(let i=0;i<4;i++){let p=tokenPos(pl,i),[x,y]=xy(p),active=pl.id===C.uid&&canMove.includes(i),r=13;ctx.save();ctx.shadowColor='#0f172a55';ctx.shadowBlur=active?17:7;ctx.shadowOffsetY=active?3:4;let grad=ctx.createRadialGradient(x-r*.38,y-r*.45,2,x,y,r*1.25);let baseColor=colors[pl.color];grad.addColorStop(0,'#ffffff');grad.addColorStop(.18,light[pl.color]);grad.addColorStop(.52,baseColor);grad.addColorStop(1,'#172033');ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fillStyle=grad;ctx.fill();ctx.restore();ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.lineWidth=active?3.5:1.8;ctx.strokeStyle=active?'#fef08a':'#ffffff';ctx.stroke();ctx.beginPath();ctx.arc(x-r*.32,y-r*.34,3.4,0,Math.PI*2);ctx.fillStyle='#ffffffcc';ctx.fill();ctx.fillStyle='#fff';ctx.font='900 10px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.shadowColor='#00000055';ctx.shadowBlur=2;ctx.fillText(String(i+1),x,y+1);ctx.shadowBlur=0;if(active){let pulse=3+Math.sin(Date.now()/180)*2;ctx.beginPath();ctx.arc(x,y,r+pulse,0,Math.PI*2);ctx.strokeStyle='#fef08a';ctx.lineWidth=2;ctx.stroke()}}});ctx.textBaseline='alphabetic';ctx.textAlign='left';ctx.save();ctx.shadowColor='#ffffff';ctx.shadowBlur=5;ctx.fillStyle='#0f172a';ctx.font='900 17px system-ui';ctx.fillText('DICE',S*6.05,S*7.55);ctx.restore();let dice=localDice||state?.dice||'—';rounded(S*7.05,S*7.08,S*.95,S*.95,8,'#ffffff','#94a3b8');ctx.fillStyle='#111827';ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='900 24px system-ui';ctx.fillText(String(dice),S*7.525,S*7.55);ctx.textAlign='left';ctx.textBaseline='alphabetic';}
async function req(path,opt={}){let r=await fetch(api+path,{...opt,headers:{...H,...(opt.headers||{})}});if(!r.ok)throw Error('Supabase '+r.status+' '+(await r.text()).slice(0,150));return r}
async function load(){try{let r=await req('ludo_rooms?room_code=eq.'+encodeURIComponent(C.room)+'&select=state'),a=await r.json();if(!a.length){status.textContent='Room not found';return}state=a[0].state||{};if(!state.tokens){state.tokens={};(state.players||[]).forEach(p=>state.tokens[p.id]=[-1,-1,-1,-1]);state.dice=null;state.rolled=false}let ps=state.players||[],cp=cur();playerBox.innerHTML=ps.map(p=>'<span class="chip" style="border:1px solid '+colors[p.color]+'">● '+esc(p.name)+' · '+p.color+'</span>').join('');canMove=[];if(cp?.id===C.uid&&state.rolled&&state.dice)canMove=legalMoves(C.uid,state.dice);document.getElementById('roll').disabled=busy||!cp||cp.id!==C.uid||!!state.rolled||!!state.winner;status.textContent=state.winner?'🏆 Winner: '+state.winner.name:('Room '+C.room+' · '+(cp?cp.name+' to play':'Waiting for players')+(cp?.id===C.uid?' — your turn':''));draw();if(cp?.is_bot&&!state.winner&&!busy)setTimeout(runBotTurn,700)}catch(e){status.textContent='Connection error: '+e.message}}
async function runBotTurn(){if(!state||busy||state.winner)return;let cp=cur();if(!cp?.is_bot||cp.id===C.uid)return;busy=true;try{let d=1+Math.floor(Math.random()*6),arr=state.tokens[cp.id]||[-1,-1,-1,-1],moves=[];arr.forEach((p,i)=>{if((p===-1&&d===6)||(p>=0&&p<57&&p+d<=57))moves.push(i)});if(!moves.length){state.turn=(state.turn+1)%state.players.length;state.dice=null;state.rolled=false;await req('ludo_rooms?room_code=eq.'+encodeURIComponent(C.room),{method:'PATCH',headers:{'Prefer':'return=minimal'},body:JSON.stringify({state})});}else{let choices=moves.map(i=>({i,p:arr[i],next:arr[i]<0?0:arr[i]+d}));choices.sort((a,b)=>{let av=(a.p<0?10:0)+(a.next===57?100:0)+(a.next>0&&a.next<51?3:0);let bv=(b.p<0?10:0)+(b.next===57?100:0)+(b.next>0&&b.next<51?3:0);return bv-av});let pick=choices[0],old=arr[pick.i],next=pick.next;arr[pick.i]=next;state.tokens[cp.id]=arr;let captured=false;if(next<51){let abs=(start[cp.color]+next)%52;if(!safe.includes(abs)){state.players.filter(p=>p.id!==cp.id).forEach(p=>{let pa=state.tokens[p.id]||[-1,-1,-1,-1];pa.forEach((pos,j)=>{if(pos>=0&&pos<51&&(start[p.color]+pos)%52===abs){pa[j]=-1;captured=true}});state.tokens[p.id]=pa})}}if(arr.every(v=>v===57))state.winner=cp;let bonus=d===6||captured||next===57;state.dice=null;state.rolled=false;if(!state.winner&&!bonus)state.turn=(state.turn+1)%state.players.length;await req('ludo_rooms?room_code=eq.'+encodeURIComponent(C.room),{method:'PATCH',headers:{'Prefer':'return=minimal'},body:JSON.stringify({state})})}}catch(e){status.textContent='Bot move failed: '+e.message}finally{busy=false;await load()}}
function esc(s){return String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function legalMoves(id,d){let a=state.tokens?.[id]||[-1,-1,-1,-1],out=[];a.forEach((p,i)=>{if(p===-1&&d===6)out.push(i);else if(p>=0&&p<57&&p+d<=57)out.push(i)});return out}
async function save(){if(busy)return;busy=true;try{state.updated_at=new Date().toISOString();await req('ludo_rooms?room_code=eq.'+encodeURIComponent(C.room),{method:'PATCH',headers:{'Prefer':'return=minimal'},body:JSON.stringify({state})})}catch(e){status.textContent='Save failed: '+e.message}finally{busy=false}}
document.getElementById('roll').onclick=async()=>{if(!state||state.winner||busy)return;let cp=cur();if(!cp||cp.id!==C.uid){status.textContent='Wait for your turn';return}if(state.rolled){status.textContent='Select a highlighted token first';return}localDice=1+Math.floor(Math.random()*6);state.dice=localDice;state.rolled=true;canMove=legalMoves(C.uid,localDice);if(!canMove.length){state.rolled=false;state.dice=null;state.turn=(state.turn+1)%state.players.length;status.textContent='No legal move. Turn passes.'}else status.textContent='You rolled '+localDice+'. Click a highlighted token.';draw();await save();await load()};
cv.addEventListener('click',async ev=>{if(!state||busy||state.winner)return;let cp=cur();if(!cp||cp.id!==C.uid||!state.rolled)return;const r=cv.getBoundingClientRect(),x=(ev.clientX-r.left)*600/r.width,y=(ev.clientY-r.top)*600/r.height;let picked=-1,bestD=1e9;for(let i of canMove){let [tx,ty]=xy(tokenPos(cp,i)),d=Math.hypot(x-tx,y-ty);if(d<25&&d<bestD){picked=i;bestD=d}}if(picked<0){status.textContent='Click one of your highlighted tokens.';return}let d=state.dice,arr=state.tokens[C.uid]||[-1,-1,-1,-1],old=arr[picked],next=old<0?0:old+d;if(old<0&&d!==6)return;if(next>57){status.textContent='Need an exact roll to reach home';return}arr[picked]=next;state.tokens[C.uid]=arr;let captured=false;if(next<51){let abs=(start[cp.color]+next)%52;if(!safe.includes(abs)){(state.players||[]).filter(p=>p.id!==C.uid).forEach(p=>{let pa=state.tokens[p.id]||[-1,-1,-1,-1];pa.forEach((pos,j)=>{if(pos>=0&&pos<51&&(start[p.color]+pos)%52===abs){pa[j]=-1;captured=true}});state.tokens[p.id]=pa})}}if(arr.every(v=>v===57)){state.winner=cp;status.textContent='🏆 You won!'}let bonus=d===6||captured||next===57;state.rolled=false;state.dice=null;localDice=null;if(!state.winner&&!bonus)state.turn=(state.turn+1)%state.players.length;canMove=[];draw();await save();await load()});
document.getElementById('refresh').onclick=load;function refresh(){load()}function animateTokens(){if(state)draw();requestAnimationFrame(animateTokens)}load();requestAnimationFrame(animateTokens);setInterval(refresh,1600);
</script></body></html>'''.replace('PAYLOAD', payload)
        components.html(html, height=930, scrolling=False)
        st.caption("Classic-style online Ludo: four tokens per player, dice-based moves, captures, safe squares, home lanes, and turn sharing. Keep the room open on each player's device.")
    except Exception as exc:
        st.error(f"Could not load Ludo room: {exc}")

def render_snake_apple():
    st.markdown("### 🐍 Snake & Apple")
    st.caption("Use arrow keys or WASD to collect apples. Avoid the walls and your own tail.")
    html = r'''<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;background:#10182e;color:white;font-family:system-ui}.wrap{padding:12px;background:linear-gradient(135deg,#172554,#14532d);border-radius:16px}.top{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;font-weight:800}.game{display:block;width:100%;max-width:600px;margin:12px auto;border-radius:12px;background:#0b1220;touch-action:none}.buttons{display:flex;justify-content:center;gap:8px;flex-wrap:wrap}.buttons button{padding:10px 16px;border:0;border-radius:10px;background:#86efac;color:#052e16;font-weight:900}.hint{text-align:center;color:#d1fae5;font-size:13px}</style></head><body><div class="wrap"><div class="top"><span>🐍 SNAKE & APPLE</span><span>Score: <b id="score">0</b></span><span>Best: <b id="best">0</b></span></div><canvas id="c" class="game" width="600" height="420"></canvas><div class="buttons"><button id="up">⬆</button><button id="left">⬅</button><button id="down">⬇</button><button id="right">➡</button><button id="restart">Restart</button></div><p class="hint">Arrow keys / WASD or buttons to move. Eat apples to grow. Avoid walls and your tail.</p></div><script>
const c=document.getElementById('c'),x=c.getContext('2d'),N=30,cols=20,rows=14;let snake,dir,next,apple,score,over,best=+(localStorage.getItem('dtSnakeBest')||0);document.getElementById('best').textContent=best;function place(){do{apple={x:Math.floor(Math.random()*cols),y:Math.floor(Math.random()*rows)}}while(snake.some(p=>p.x===apple.x&&p.y===apple.y))}function reset(){snake=[{x:7,y:7},{x:6,y:7},{x:5,y:7}];dir={x:1,y:0};next={x:1,y:0};score=0;over=false;place();document.getElementById('score').textContent=score}function turn(a,b){if(a!==-dir.x||b!==-dir.y)next={x:a,y:b}}window.addEventListener('keydown',e=>{let k=e.key.toLowerCase(),m={'arrowup':[0,-1],w:[0,-1],'arrowdown':[0,1],s:[0,1],'arrowleft':[-1,0],a:[-1,0],'arrowright':[1,0],d:[1,0]}[k];if(m){e.preventDefault();turn(...m)}});[['up',0,-1],['down',0,1],['left',-1,0],['right',1,0]].forEach(([id,a,b])=>document.getElementById(id).onclick=()=>turn(a,b));document.getElementById('restart').onclick=reset;function draw(){x.clearRect(0,0,c.width,c.height);x.fillStyle='#0b1220';x.fillRect(0,0,c.width,c.height);for(let y=0;y<rows;y++)for(let xx=0;xx<cols;xx++){x.fillStyle=(xx+y)%2?'#142b2b':'#183737';x.fillRect(xx*N,y*N,N,N)}x.fillStyle='#ef4444';x.beginPath();x.arc(apple.x*N+N/2,apple.y*N+N/2,N*.36,0,Math.PI*2);x.fill();x.fillStyle='#86efac';x.fillRect(apple.x*N+N*.48,apple.y*N+2,4,8);snake.forEach((p,i)=>{x.fillStyle=i?'#22c55e':'#a3e635';x.beginPath();x.roundRect(p.x*N+2,p.y*N+2,N-4,N-4,6);x.fill()});if(over){x.fillStyle='#000a';x.fillRect(0,0,c.width,c.height);x.fillStyle='white';x.textAlign='center';x.font='bold 34px system-ui';x.fillText('GAME OVER',c.width/2,c.height/2);x.font='18px system-ui';x.fillText('Press Restart to play again',c.width/2,c.height/2+32)}}function step(){if(!over){dir=next;let h={x:snake[0].x+dir.x,y:snake[0].y+dir.y};if(h.x<0||h.x>=cols||h.y<0||h.y>=rows||snake.some(p=>p.x===h.x&&p.y===h.y)){over=true}else{snake.unshift(h);if(h.x===apple.x&&h.y===apple.y){score+=10;document.getElementById('score').textContent=score;if(score>best){best=score;localStorage.setItem('dtSnakeBest',best);document.getElementById('best').textContent=best}place()}else snake.pop()}}draw()}reset();const SNAKE_STEP_MS=180;setInterval(step,SNAKE_STEP_MS);
</script></body></html>'''
    components.html(html, height=610, scrolling=False)


def render_games_page():
    st.markdown("""
    <style>
    .games-hero{padding:24px 28px;border-radius:22px;background:linear-gradient(120deg,#6425d0,#e83e8c 52%,#ff9f43);color:white;margin:8px 0 20px;box-shadow:0 12px 35px #8b5cf633}
    .games-hero h1{margin:0;font-size:2.2rem}.games-hero p{margin:6px 0 0;color:#fffde8}
    </style><div class="games-hero"><h1>🎮 Dreamztree Game Zone</h1><p>Play quick arcade games, challenge your skills and beat your best scores.</p></div>
    """, unsafe_allow_html=True)
    game = st.radio("Choose a game", ["🎮 Arcade Challenges", "🧠 Brain Test", "🔢 Mini Sudoku", "🦖 Dino Runner"], horizontal=True, label_visibility="collapsed", key="games_page_choice")
    if game == "🎮 Arcade Challenges":
        st.markdown("### ⚡ New Arcade Challenges")
        st.caption("Six new games plus Quiz Battle and 2048. Built for touchscreens, phones and desktops.")
        arcade_html = r"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}body{margin:0;background:#0b1020;color:#f8fafc;font-family:system-ui,-apple-system,Segoe UI,sans-serif}
.shell{padding:13px;border-radius:18px;background:linear-gradient(145deg,#111b36,#24134b);border:1px solid #ffffff20}
.tabs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;margin-bottom:13px}
.tabs button,.action{border:0;border-radius:10px;padding:10px 8px;font-weight:800;cursor:pointer;background:#263554;color:#e2e8f0}
.tabs button.active,.action{background:linear-gradient(120deg,#8b5cf6,#ec4899);color:white}
.panel{background:#ffffff0b;border:1px solid #ffffff1a;border-radius:15px;padding:15px;min-height:370px}
h2{margin:0 0 5px;font-size:22px}.muted{color:#b8c5dc;font-size:13px}.score{font-weight:900;color:#fde68a}
canvas{display:block;width:100%;max-width:620px;height:auto;margin:12px auto;border-radius:12px;background:#101a33;touch-action:none;border:1px solid #ffffff20}
.controls{display:flex;justify-content:center;gap:9px;flex-wrap:wrap;margin:10px 0}.controls button{min-width:64px;min-height:42px}
.action{padding:10px 15px}.quizopt{display:block;width:100%;text-align:left;margin:8px 0;padding:12px;border:1px solid #ffffff22;border-radius:10px;background:#253451;color:white;cursor:pointer}
.board{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;max-width:360px;margin:16px auto}.cell{aspect-ratio:1;display:grid;place-items:center;border-radius:8px;background:#26334d;font-size:clamp(18px,4vw,27px);font-weight:900;color:white}
@media(max-width:520px){.shell{padding:9px}.panel{padding:10px}.tabs{grid-template-columns:repeat(2,minmax(0,1fr))}.tabs button{font-size:12px;padding:10px 5px}}
</style></head><body><div class="shell"><div class="tabs" id="tabs">
<button class="active" data-tab="race">🏎️ Cyber Racing</button><button data-tab="tower">🧱 Tower Builder</button><button data-tab="fruit">🍉 Fruit Slice</button><button data-tab="runner">🏃 Neon Runner</button><button data-tab="bubble">🫧 Bubble Shooter</button><button data-tab="golf">⛳ Mini Golf</button><button data-tab="quiz">🏆 Quiz Battle</button><button data-tab="2048">🔢 2048</button>
</div><div class="panel" id="panel"></div></div>
<script>
const panel=document.getElementById('panel'),tabs=[...document.querySelectorAll('[data-tab]')];let raf=0,keys={},tab='race';
function stop(){if(raf)cancelAnimationFrame(raf);raf=0;keys={}}
function btn(t,fn){const b=document.createElement('button');b.className='action';b.textContent=t;b.onclick=fn;return b}
function canvas(title,desc){panel.innerHTML='<h2>'+title+'</h2><p class="muted">'+desc+'</p><div class="score" id="score">Score: 0</div><canvas id="c" width="600" height="330"></canvas><div class="controls" id="controls"></div><p class="muted" id="hint">Use the on-screen controls or keyboard.</p>';return {c:document.getElementById('c'),x:document.getElementById('c').getContext('2d'),score:document.getElementById('score'),controls:document.getElementById('controls'),hint:document.getElementById('hint')}}
function control(box,label,down,up){let b=btn(label,()=>{});box.appendChild(b);b.addEventListener('pointerdown',e=>{e.preventDefault();down()});if(up){['pointerup','pointercancel','pointerleave'].forEach(v=>b.addEventListener(v,e=>{e.preventDefault();up()}))}}
function start(){stop();tabs.forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));({race,tower,fruit,runner,bubble,golf,quiz, '2048':game2048}[tab])()}
tabs.forEach(b=>b.onclick=()=>{tab=b.dataset.tab;start()});
function race(){let g=canvas('🏎️ Cyber Racing','Dodge traffic, survive as long as possible and beat your high score.');let {c,x,score,controls}=g,car=270,obs=[],points=0,over=false,frame=0;control(controls,'◀ LEFT',()=>keys.left=true,()=>keys.left=false);control(controls,'RIGHT ▶',()=>keys.right=true,()=>keys.right=false);control(controls,'↻ RESTART',()=>{stop();race()});function loop(){frame++;x.fillStyle='#101a33';x.fillRect(0,0,600,330);x.fillStyle='#273449';x.fillRect(125,0,350,330);x.strokeStyle='#f8fafc';x.setLineDash([24,20]);x.lineWidth=5;x.lineDashOffset=-frame*5;x.beginPath();x.moveTo(300,0);x.lineTo(300,330);x.stroke();x.setLineDash([]);if(!over){if(keys.left)car-=5;if(keys.right)car+=5;car=Math.max(145,Math.min(415,car));if(frame%48===0)obs.push({x:150+Math.random()*260,y:-45});obs.forEach(o=>o.y+=4+points/180);obs=obs.filter(o=>o.y<360);points+=1;obs.forEach(o=>{if(Math.abs(o.x-car)<38&&o.y>245&&o.y<315)over=true})}x.fillStyle='#38bdf8';x.fillRect(car,267,42,52);x.fillStyle='#bae6fd';x.fillRect(car+7,274,28,13);obs.forEach(o=>{x.fillStyle='#fb7185';x.fillRect(o.x, o.y,42,54);x.fillStyle='#fecdd3';x.fillRect(o.x+7,o.y+7,28,12)});score.textContent='Score: '+Math.floor(points);if(over){x.fillStyle='#0009';x.fillRect(0,0,600,330);x.fillStyle='white';x.font='bold 32px system-ui';x.textAlign='center';x.fillText('CRASH! Score '+Math.floor(points),300,160);x.font='16px system-ui';x.fillText('Press RESTART to race again',300,195)}else raf=requestAnimationFrame(loop)}window.onkeydown=e=>{if(e.key==='ArrowLeft'||e.key==='a')keys.left=true;if(e.key==='ArrowRight'||e.key==='d')keys.right=true};window.onkeyup=e=>{keys.left=false;keys.right=false};loop()}
function tower(){
 let g=canvas('🧱 Tower Builder','Stack moving blocks! Tap DROP BLOCK or tap the game area when the block overlaps.'),
 {c,x,score,controls}=g;
 let blocks=[],moving=null,level=0,perfects=0,over=false;
 function reset(){blocks=[{x:190,w:220,y:285}];moving={x:0,w:220,dir:1,speed:2.8};level=0;perfects=0;over=false;}
 function frame(){
  if(moving&&!over){
   moving.x+=moving.dir*moving.speed;
   if(moving.x<=0){moving.x=0;moving.dir=1;}
   if(moving.x+moving.w>=600){moving.x=600-moving.w;moving.dir=-1;}
  }
  x.fillStyle='#10172d';x.fillRect(0,0,600,330);
  for(let i=0;i<24;i++){x.fillStyle='#ffffff0a';x.fillRect(i*27,0,1,330);}
  x.fillStyle='#263653';x.fillRect(0,310,600,20);
  blocks.forEach((v,i)=>{x.fillStyle='hsl('+(265+i*19)%360+',75%,62%)';x.fillRect(v.x,v.y,v.w,25);x.fillStyle='#ffffff66';x.fillRect(v.x,v.y,v.w,4);});
  if(moving&&!over){x.fillStyle='#f472b6';x.fillRect(moving.x,blocks[blocks.length-1].y-28,moving.w,25);x.fillStyle='#ffffff88';x.fillRect(moving.x,blocks[blocks.length-1].y-28,moving.w,4);}
  score.textContent='Floors: '+level+' · Perfect drops: '+perfects;
  if(over){x.fillStyle='#020617cc';x.fillRect(0,0,600,330);x.fillStyle='white';x.textAlign='center';x.font='bold 30px system-ui';x.fillText('Tower collapsed!',300,145);x.font='17px system-ui';x.fillText('You built '+level+' floors · '+perfects+' perfect drops',300,180);}
  else raf=requestAnimationFrame(frame);
 }
 function drop(){
  if(over||!moving)return;
  const prev=blocks[blocks.length-1],left=Math.max(prev.x,moving.x),right=Math.min(prev.x+prev.w,moving.x+moving.w),w=right-left;
  if(w<13){over=true;moving=null;return;}
  if(Math.abs(w-prev.w)<9)perfects++;
  blocks.push({x:left,w,y:prev.y-28});level++;
  if(blocks.length>9)blocks.forEach(v=>v.y+=28);
  moving={x:moving.dir>0?0:600-w,w,dir:moving.dir,speed:Math.min(7,2.8+level*.22)};
 }
 control(controls,'DROP BLOCK',drop);
 control(controls,'↻ RESTART',()=>{stop();reset();frame();});
 c.addEventListener('pointerdown',drop);
 reset();frame();
}
function fruit(){
 const g=canvas('🍉 Fruit Slice','Swipe through flying fruits to split them. Avoid bombs. Real-time motion, gravity, juice particles and slice trails.');
 const {c,x,score,controls}=g;
 let fruits=[],halves=[],particles=[],trails=[],points=0,frame=0,left=45,over=false,running=true,dragging=false,last=null,spawnEvery=78,elapsed=0,speedLevel=0;
 const skins=[{fill:'#ef4444',light:'#fca5a5',inner:'#fde68a',name:'apple'},{fill:'#22c55e',light:'#86efac',inner:'#fef3c7',name:'lime'},{fill:'#f59e0b',light:'#fde68a',inner:'#fff7ed',name:'orange'},{fill:'#a855f7',light:'#d8b4fe',inner:'#f5d0fe',name:'berry'},{fill:'#ec4899',light:'#f9a8d4',inner:'#fce7f3',name:'melon'}];
 function pos(e){const r=c.getBoundingClientRect();return {x:(e.clientX-r.left)*c.width/r.width,y:(e.clientY-r.top)*c.height/r.height};}
 function spawn(){
  const bomb=Math.random()<.16,skin=skins[Math.floor(Math.random()*skins.length)];
  const x0=75+Math.random()*450, y0=350, pace=1+speedLevel*.13, vx=(Math.random()-.5)*3.0*pace, vy=(-8.5-Math.random()*2.2)*pace;
  fruits.push({x:x0,y:y0,vx,vy,r:bomb?19:22+Math.random()*7,rot:Math.random()*6.28,vr:(Math.random()-.5)*.12,bomb,skin,alive:true,age:0});
 }
 function burst(px,py,color,n=15){
  for(let i=0;i<n;i++){const a=Math.random()*Math.PI*2,sp=1+Math.random()*5;particles.push({x:px,y:py,vx:Math.cos(a)*sp,vy:Math.sin(a)*sp-1,life:24+Math.random()*18,max:42,size:2+Math.random()*4,color});}
 }
 function split(f,cutX,cutY,dx,dy){
  f.alive=false;
  if(f.bomb){burst(f.x,f.y,'#cbd5e1',30);over=true;return;}
  points+=1;
  const mag=Math.hypot(dx,dy)||1,nx=-dy/mag,ny=dx/mag;
  for(const side of [-1,1])halves.push({x:f.x+nx*side*5,y:f.y+ny*side*5,vx:f.vx+nx*side*2.8,vy:f.vy+ny*side*2.8-1.2,rot:f.rot,vr:f.vr+side*.12,r:f.r,skin:f.skin,side,life:58});
  burst(f.x,f.y,f.skin.light,20);burst(f.x,f.y,f.skin.inner,10);
 }
 function segmentHits(ax,ay,bx,by,f){
  const dx=bx-ax,dy=by-ay,len2=dx*dx+dy*dy||1;
  const t=Math.max(0,Math.min(1,((f.x-ax)*dx+(f.y-ay)*dy)/len2));
  const hx=ax+t*dx,hy=ay+t*dy;
  return Math.hypot(f.x-hx,f.y-hy)<f.r*.88;
 }
 function pointerDown(e){e.preventDefault();dragging=true;last=pos(e);try{c.setPointerCapture(e.pointerId);}catch(err){}}
 function pointerMove(e){
  if(!dragging||!last||over)return;e.preventDefault();
  const p=pos(e),dx=p.x-last.x,dy=p.y-last.y;
  if(Math.hypot(dx,dy)>2){
   trails.push({x1:last.x,y1:last.y,x2:p.x,y2:p.y,life:12});
   fruits.forEach(f=>{if(f.alive&&segmentHits(last.x,last.y,p.x,p.y,f))split(f,p.x,p.y,dx,dy);});
  }
  last=p;
 }
 function pointerUp(){dragging=false;last=null;}
 c.addEventListener('pointerdown',pointerDown);c.addEventListener('pointermove',pointerMove);
 c.addEventListener('pointerup',pointerUp);c.addEventListener('pointercancel',pointerUp);c.addEventListener('pointerleave',pointerUp);
 function drawFruit(f){
  x.save();x.translate(f.x,f.y);x.rotate(f.rot);
  if(f.bomb){
   const gr=x.createRadialGradient(-6,-8,2,0,0,f.r);gr.addColorStop(0,'#94a3b8');gr.addColorStop(1,'#1e293b');
   x.fillStyle=gr;x.beginPath();x.arc(0,0,f.r,0,Math.PI*2);x.fill();
   x.strokeStyle='#fbbf24';x.lineWidth=3;x.beginPath();x.moveTo(5,-f.r+3);x.quadraticCurveTo(16,-f.r-13,10,-f.r-18);x.stroke();
   x.fillStyle='#f8fafc';x.font='bold 19px system-ui';x.textAlign='center';x.fillText('✦',0,7);
  }else{
   const gr=x.createRadialGradient(-f.r*.35,-f.r*.45,2,0,0,f.r*1.2);gr.addColorStop(0,f.skin.light);gr.addColorStop(.55,f.skin.fill);gr.addColorStop(1,'#7f1d1d');
   x.fillStyle=gr;x.beginPath();x.arc(0,0,f.r,0,Math.PI*2);x.fill();
   x.fillStyle='#ffffff88';x.beginPath();x.ellipse(-f.r*.3,-f.r*.35,f.r*.2,f.r*.1,-.5,0,Math.PI*2);x.fill();
   x.strokeStyle='#365314';x.lineWidth=3;x.beginPath();x.moveTo(0,-f.r+2);x.lineTo(3,-f.r-7);x.stroke();
  }
  x.restore();
 }
 function drawHalf(h){
  x.save();x.translate(h.x,h.y);x.rotate(h.rot);
  x.beginPath();x.rect(-h.r-2,-h.r-2,2*h.r+4,2*h.r+4);x.clip();
  x.beginPath();x.arc(0,0,h.r,0,Math.PI*2);x.clip();
  x.beginPath();if(h.side<0){x.rect(-h.r-2,-h.r-2,h.r+2,2*h.r+4);}else{x.rect(0,-h.r-2,h.r+2,2*h.r+4);}x.clip();
  x.fillStyle=h.skin.fill;x.beginPath();x.arc(0,0,h.r,0,Math.PI*2);x.fill();
  x.fillStyle=h.skin.inner;x.beginPath();x.arc(0,0,h.r*.72,0,Math.PI*2);x.fill();
  x.fillStyle='#ffffffaa';for(let i=0;i<5;i++){x.beginPath();x.ellipse((i-2)*5,Math.sin(i*2)*7,2,4,i*.7,0,Math.PI*2);x.fill();}
  x.restore();
 }
 function restart(){stop();fruits=[];halves=[];particles=[];trails=[];points=0;frame=0;left=45;elapsed=0;speedLevel=0;spawnEvery=78;over=false;running=true;dragging=false;last=null;loop();}
 control(controls,'↻ RESTART',restart);
 function loop(){
  if(!running)return;frame++;elapsed=frame/60;if(frame%60===0)left--;speedLevel=Math.min(5,Math.floor(elapsed/8));spawnEvery=Math.max(25,78-speedLevel*10);
  if(frame%spawnEvery===0){spawn();if(speedLevel>=2&&Math.random()<.22)spawn();if(speedLevel>=4&&Math.random()<.28)spawn();}
  x.fillStyle='#0b1225';x.fillRect(0,0,600,330);
  const bg=x.createLinearGradient(0,0,600,330);bg.addColorStop(0,'#172554');bg.addColorStop(1,'#111827');x.fillStyle=bg;x.globalAlpha=.48;x.fillRect(0,0,600,330);x.globalAlpha=1;
  x.strokeStyle='#ffffff0d';x.lineWidth=1;for(let i=0;i<12;i++){x.beginPath();x.moveTo(i*55,0);x.lineTo(i*55,330);x.stroke();}
  fruits.forEach(f=>{if(!f.alive)return;f.x+=f.vx;f.y+=f.vy;f.vy+=.23+speedLevel*.018;f.vx*=.999;f.rot+=f.vr;f.age++;drawFruit(f);if(f.y>390||f.x<-70||f.x>670)f.alive=false;});
  halves.forEach(h=>{h.x+=h.vx;h.y+=h.vy;h.vy+=.28;h.vx*=.995;h.rot+=h.vr;h.life--;drawHalf(h);});
  halves=halves.filter(h=>h.life>0&&h.y<390);
  particles.forEach(p=>{p.x+=p.vx;p.y+=p.vy;p.vy+=.12;p.vx*=.98;p.life--;x.globalAlpha=Math.max(0,p.life/p.max);x.fillStyle=p.color;x.beginPath();x.arc(p.x,p.y,p.size,0,Math.PI*2);x.fill();});
  x.globalAlpha=1;particles=particles.filter(p=>p.life>0);
  trails.forEach(t=>{x.globalAlpha=Math.max(0,t.life/12);x.strokeStyle='#e0f2fe';x.lineWidth=7*(t.life/12)+1;x.lineCap='round';x.shadowColor='#67e8f9';x.shadowBlur=16;x.beginPath();x.moveTo(t.x1,t.y1);x.lineTo(t.x2,t.y2);x.stroke();t.life--;});
  x.globalAlpha=1;x.shadowBlur=0;trails=trails.filter(t=>t.life>0);fruits=fruits.filter(f=>f.alive);
  score.textContent='Score: '+points+' · Time: '+left+'s · Speed: '+(speedLevel===0?'SLOW':speedLevel<3?'MEDIUM':'FAST')+' · Avoid the bombs!';
  if(left<=0)over=true;
  if(over){running=false;x.fillStyle='#020617bb';x.fillRect(0,0,600,330);x.fillStyle='#fff';x.textAlign='center';x.font='bold 31px system-ui';x.fillText('GAME OVER',300,140);x.font='bold 23px system-ui';x.fillText('Score: '+points,300,178);x.font='15px system-ui';x.fillText('Tap RESTART to play again',300,207);}
  else raf=requestAnimationFrame(loop);
 }
 loop();
}
function runner(){let g=canvas('🏃 Neon Runner','Jump over glowing barriers. Tap JUMP or press Space.');let {c,x,score,controls}=g,py=255,vy=0,obs=[],points=0,frame=0,over=false;control(controls,'⬆ JUMP',()=>{if(py>=254)vy=-12});control(controls,'↻ RESTART',()=>{stop();runner()});window.onkeydown=e=>{if(e.code==='Space'||e.key==='ArrowUp'){e.preventDefault();if(py>=254)vy=-12}};function loop(){frame++;x.fillStyle='#080d22';x.fillRect(0,0,600,330);x.strokeStyle='#22d3ee';x.lineWidth=3;x.beginPath();x.moveTo(0,285);x.lineTo(600,285);x.stroke();if(!over){py+=vy;vy+=.55;if(py>255){py=255;vy=0}if(frame%65===0)obs.push({x:610});obs.forEach(o=>o.x-=5);obs=obs.filter(o=>o.x>-40);points++;obs.forEach(o=>{if(o.x<115&&o.x>65&&py>220)over=true})}x.fillStyle='#a78bfa';x.fillRect(85,py,35,30);x.fillStyle='#22d3ee';obs.forEach(o=>x.fillRect(o.x,245,24,40));score.textContent='Distance: '+Math.floor(points/5);if(over){x.fillStyle='white';x.font='bold 30px system-ui';x.textAlign='center';x.fillText('RUN OVER! '+Math.floor(points/5),300,160)}else raf=requestAnimationFrame(loop)}loop()}
function bubble(){
 let g=canvas('🫧 Bubble Shooter','Aim with your mouse or finger, then tap to shoot. Match 3 or more connected bubbles.'),
 {c,x,score,controls}=g;
 const colors=['#fb7185','#60a5fa','#facc15','#4ade80','#c084fc'];
 const rows=7,cols=8,stepX=70,stepY=37,baseX=55,baseY=32;
 let grid=[],selected=0,shots=0,popped=0,projectile=null,aim={x:300,y:55},finished=false;
 function reset(){
  grid=Array.from({length:rows},(_,r)=>Array.from({length:cols},(_,q)=>({col:(r<5?colors[Math.floor(Math.random()*4)]:null)})));
  shots=0;popped=0;projectile=null;finished=false;selected=Math.floor(Math.random()*4);
 }
 function center(r,q){return {x:baseX+q*stepX,y:baseY+r*stepY};}
 function draw(){
  x.fillStyle='#101a33';x.fillRect(0,0,600,330);
  x.fillStyle='#1e293b';x.fillRect(10,10,580,305);
  for(let r=0;r<rows;r++)for(let q=0;q<cols;q++){
   const cell=grid[r][q];if(!cell.col)continue;const p=center(r,q);
   x.beginPath();x.fillStyle=cell.col;x.arc(p.x,p.y,16,0,Math.PI*2);x.fill();
   x.beginPath();x.fillStyle='#ffffff55';x.arc(p.x-5,p.y-6,5,0,Math.PI*2);x.fill();
  }
  const sx=300,sy=300,dx=aim.x-sx,dy=aim.y-sy,len=Math.hypot(dx,dy)||1;
  if(!projectile&&!finished){x.setLineDash([6,6]);x.strokeStyle='#e2e8f0';x.lineWidth=2;x.beginPath();x.moveTo(sx,sy);x.lineTo(sx+dx/len*145,sy+dy/len*145);x.stroke();x.setLineDash([]);}
  x.fillStyle='#64748b';x.beginPath();x.arc(sx,sy,23,Math.PI,0);x.fill();
  x.fillStyle=colors[selected];x.beginPath();x.arc(sx,sy-10,14,0,Math.PI*2);x.fill();
  if(projectile){x.fillStyle=projectile.col;x.beginPath();x.arc(projectile.x,projectile.y,14,0,Math.PI*2);x.fill();}
  score.textContent='Popped: '+popped+'  ·  Shots: '+shots;
  if(finished){x.fillStyle='#020617cc';x.fillRect(0,0,600,330);x.fillStyle='white';x.textAlign='center';x.font='bold 28px system-ui';x.fillText('Board cleared! 🎉',300,155);x.font='16px system-ui';x.fillText('Press NEW GAME to play again',300,185);}
  else if(grid[rows-1].some(v=>v.col)){x.fillStyle='#fca5a5';x.textAlign='center';x.font='bold 18px system-ui';x.fillText('Careful — bubbles are getting low!',300,285);}
 }
 function neighbors(r,q){
  return [[r-1,q],[r+1,q],[r,q-1],[r,q+1]].filter(([rr,qq])=>rr>=0&&rr<rows&&qq>=0&&qq<cols);
 }
 function placeShot(){
  if(!projectile)return;
  let best=null,bestD=Infinity;
  for(let r=0;r<rows;r++)for(let q=0;q<cols;q++){
   if(grid[r][q].col)continue;
   const p=center(r,q),d=Math.hypot(p.x-projectile.x,p.y-projectile.y);
   if(d<bestD){bestD=d;best={r,q};}
  }
  if(!best){projectile=null;return;}
  const {r,q}=best;grid[r][q].col=projectile.col;projectile=null;shots++;
  const stack=[[r,q]],seen=new Set([r+','+q]),group=[];
  while(stack.length){
   const [rr,qq]=stack.pop();group.push([rr,qq]);
   neighbors(rr,qq).forEach(([nr,nq])=>{
    const key=nr+','+nq;
    if(!seen.has(key)&&grid[nr][nq].col===grid[r][q].col){seen.add(key);stack.push([nr,nq]);}
   });
  }
  if(group.length>=3){group.forEach(([rr,qq])=>grid[rr][qq].col=null);popped+=group.length;}
  if(grid.every(row=>row.every(v=>!v.col)))finished=true;
 }
 function tick(){
  if(projectile){
   projectile.x+=projectile.vx;projectile.y+=projectile.vy;
   let hit=projectile.y<18||projectile.x<18||projectile.x>582;
   for(let r=0;r<rows&&!hit;r++)for(let q=0;q<cols;q++){
    if(!grid[r][q].col)continue;const p=center(r,q);
    if(Math.hypot(projectile.x-p.x,projectile.y-p.y)<29){hit=true;break;}
   }
   if(hit)placeShot();
  }
  draw();
  if(!finished)raf=requestAnimationFrame(tick);
 }
 function coords(e){const r=c.getBoundingClientRect();return {x:(e.clientX-r.left)*600/r.width,y:(e.clientY-r.top)*330/r.height};}
 c.addEventListener('pointermove',e=>{const p=coords(e);aim={x:p.x,y:Math.min(aim.y,p.y)};});
 c.addEventListener('pointerdown',e=>{
  if(projectile||finished)return;
  const p=coords(e),dx=p.x-300,dy=p.y-290;
  if(dy>=-8)return;
  const len=Math.hypot(dx,dy)||1;
  projectile={x:300,y:290,vx:dx/len*10,vy:dy/len*10,col:colors[selected]};
 });
 colors.forEach((co,i)=>{const b=btn(['Pink','Blue','Yellow','Green','Purple'][i]);b.style.background=co;b.onclick=()=>{selected=i;draw();};controls.appendChild(b);});
 control(controls,'NEW GAME',()=>{stop();reset();tick();});
 reset();tick();
}
function golf(){
 let g=canvas('⛳ Mini Golf','Complete 10 different courses. Drag backwards from the ball to aim, then release to putt.'),
 {c,x,score,controls}=g;
 const courses=[
  {name:'First Putt',start:[82,260],hole:[515,72],walls:[{x:205,y:80,w:22,h:150}]},
  {name:'Twin Gates',start:[82,260],hole:[520,65],walls:[{x:190,y:25,w:22,h:205},{x:370,y:100,w:22,h:205}]},
  {name:'Zigzag',start:[75,265],hole:[525,65],walls:[{x:170,y:30,w:22,h:185},{x:330,y:115,w:22,h:185},{x:455,y:30,w:22,h:125}]},
  {name:'Narrow Pass',start:[80,165],hole:[520,165],walls:[{x:190,y:25,w:22,h:105},{x:190,y:200,w:22,h:105},{x:370,y:25,w:22,h:105},{x:370,y:200,w:22,h:105}]},
  {name:'Crosswind',start:[75,270],hole:[520,55],walls:[{x:170,y:95,w:180,h:18},{x:340,y:190,w:180,h:18}]},
  {name:'Double Bend',start:[80,55],hole:[520,270],walls:[{x:180,y:25,w:22,h:210},{x:340,y:95,w:22,h:210},{x:470,y:25,w:22,h:150}]},
  {name:'The Maze',start:[70,270],hole:[530,55],walls:[{x:150,y:80,w:22,h:225},{x:275,y:25,w:22,h:210},{x:400,y:100,w:22,h:205}]},
  {name:'Corner Shot',start:[75,270],hole:[520,65],walls:[{x:160,y:25,w:22,h:190},{x:300,y:130,w:22,h:175},{x:430,y:25,w:22,h:190}]},
  {name:'Tight Tunnel',start:[70,165],hole:[530,165],walls:[{x:180,y:25,w:22,h:115},{x:180,y:190,w:22,h:115},{x:330,y:25,w:22,h:115},{x:330,y:190,w:22,h:115},{x:460,y:25,w:22,h:115},{x:460,y:190,w:22,h:115}]},
  {name:'Grand Finale',start:[70,270],hole:[530,55],walls:[{x:150,y:90,w:22,h:215},{x:260,y:25,w:22,h:210},{x:370,y:100,w:22,h:205},{x:470,y:25,w:22,h:145}]}
 ];
 let level=0,ball={x:82,y:260,vx:0,vy:0},hole={x:515,y:72},walls=[],strokes=0,total=0,drag=null,done=false;
 function loadLevel(n){level=n;const k=courses[level];ball={x:k.start[0],y:k.start[1],vx:0,vy:0};hole={x:k.hole[0],y:k.hole[1]};walls=k.walls;strokes=0;drag=null;done=false;}
 function rounded(px,py,w,h,r,color){x.fillStyle=color;x.beginPath();x.roundRect(px,py,w,h,r);x.fill();}
 function draw(){
  x.fillStyle='#0f172a';x.fillRect(0,0,600,330);rounded(12,12,576,306,22,'#166534');
  x.strokeStyle='#86efac';x.lineWidth=3;x.setLineDash([8,8]);x.strokeRect(24,24,552,282);x.setLineDash([]);
  x.fillStyle='#052e16';x.beginPath();x.arc(hole.x,hole.y,19,0,Math.PI*2);x.fill();
  x.strokeStyle='#f8fafc';x.lineWidth=3;x.beginPath();x.moveTo(hole.x+5,hole.y-5);x.lineTo(hole.x+5,hole.y-55);x.stroke();
  x.fillStyle='#fb7185';x.beginPath();x.moveTo(hole.x+5,hole.y-55);x.lineTo(hole.x+35,hole.y-46);x.lineTo(hole.x+5,hole.y-36);x.fill();
  walls.forEach(w=>{rounded(w.x,w.y,w.w,w.h,8,'#94a3b8');rounded(w.x+4,w.y+4,5,Math.max(1,w.h-8),3,'#e2e8f0');});
  if(!done){
   ball.x+=ball.vx;ball.y+=ball.vy;
   if(ball.x<34||ball.x>566){ball.vx*=-.72;ball.x=Math.max(34,Math.min(566,ball.x));}
   if(ball.y<34||ball.y>296){ball.vy*=-.72;ball.y=Math.max(34,Math.min(296,ball.y));}
   walls.forEach(w=>{if(ball.x+8>w.x&&ball.x-8<w.x+w.w&&ball.y+8>w.y&&ball.y-8<w.y+w.h){if(ball.x<w.x||ball.x>w.x+w.w)ball.vx*=-.78;else ball.vy*=-.78;}});
   ball.vx*=.986;ball.vy*=.986;if(Math.abs(ball.vx)+Math.abs(ball.vy)<.13){ball.vx=0;ball.vy=0;}
   if(Math.hypot(ball.x-hole.x,ball.y-hole.y)<20&&Math.hypot(ball.vx,ball.vy)<2.2){ball.x=hole.x;ball.y=hole.y;ball.vx=0;ball.vy=0;done=true;total+=strokes;}
  }
  if(drag&&!done){x.strokeStyle='#facc15';x.lineWidth=4;x.setLineDash([7,5]);x.beginPath();x.moveTo(ball.x,ball.y);x.lineTo(drag.x,drag.y);x.stroke();x.setLineDash([]);x.fillStyle='white';x.font='13px system-ui';x.fillText('Power '+Math.min(100,Math.round(Math.hypot(ball.x-drag.x,ball.y-drag.y)*1.4))+'%',18,300);}
  x.beginPath();x.fillStyle='white';x.arc(ball.x,ball.y,9,0,Math.PI*2);x.fill();
  score.textContent='Course '+(level+1)+'/10 · '+courses[level].name+' · Strokes: '+strokes+' · Total: '+total;
  if(done){x.fillStyle='#ffffff';x.textAlign='center';x.font='bold 23px system-ui';x.fillText(level===9?'🏆 All 10 courses complete!':'Course cleared!',300,165);x.font='15px system-ui';x.fillText('Completed in '+strokes+' strokes',300,190);}
  else raf=requestAnimationFrame(draw);
 }
 function point(e){const r=c.getBoundingClientRect();return {x:(e.clientX-r.left)*600/r.width,y:(e.clientY-r.top)*330/r.height};}
 c.addEventListener('pointerdown',e=>{const p=point(e);if(!done&&!ball.vx&&!ball.vy&&Math.hypot(p.x-ball.x,p.y-ball.y)<34){drag=p;c.setPointerCapture(e.pointerId);}});
 c.addEventListener('pointermove',e=>{if(drag)drag=point(e);});
 c.addEventListener('pointerup',()=>{if(!drag||done)return;const dx=ball.x-drag.x,dy=ball.y-drag.y,len=Math.hypot(dx,dy),power=Math.min(12,len*.075);if(len>5){ball.vx=dx/len*power;ball.vy=dy/len*power;strokes++;}drag=null;});
 control(controls,'NEXT LEVEL',()=>{if(done&&level<9){stop();loadLevel(level+1);draw();}});
 control(controls,'RESTART COURSE',()=>{stop();loadLevel(level);draw();});
 control(controls,'NEW GAME',()=>{stop();total=0;loadLevel(0);draw();});
 loadLevel(0);draw();
}
function quiz(){
 const bank=[
 ['Science','Which planet has the most prominent ring system?',['Saturn','Mars','Venus','Mercury'],0],
 ['Geography','What is the capital of Japan?',['Kyoto','Tokyo','Osaka','Nagoya'],1],
 ['Technology','What does CPU stand for?',['Central Processing Unit','Computer Power Utility','Core Program Upload','Central Performance User'],0],
 ['Nature','What is the largest mammal on Earth?',['African elephant','Blue whale','Giraffe','Orca'],1],
 ['Maths','What is 15% of 200?',['20','25','30','35'],2],
 ['History','The ancient pyramids of Giza are in which country?',['Mexico','Greece','Egypt','Peru'],2],
 ['Space','Which star is closest to Earth?',['Sirius','Polaris','The Sun','Proxima Centauri'],2],
 ['Sports','How many players from one football team are on the field at kickoff?',['9','10','11','12'],2],
 ['Literature','Who wrote Romeo and Juliet?',['Charles Dickens','William Shakespeare','Jane Austen','Mark Twain'],1],
 ['Human Body','Which organ pumps blood around the body?',['Lungs','Liver','Heart','Kidneys'],2],
 ['Geography','Which is the smallest continent by land area?',['Europe','Australia','South America','Antarctica'],1],
 ['Science','What is the chemical symbol for gold?',['Ag','Gd','Au','Go'],2],
 ['Technology','Which of these is a web browser?',['Linux','Firefox','Python','Bluetooth'],1],
 ['Nature','What do bees collect from flowers to make honey?',['Nectar','Dew','Sap','Pollen only'],0],
 ['Maths','What is the square of 12?',['124','132','144','156'],2],
 ['History','Who was the first person to walk on the Moon?',['Buzz Aldrin','Yuri Gagarin','Neil Armstrong','Michael Collins'],2],
 ['Space','Which planet is famous for its Great Red Spot?',['Jupiter','Neptune','Uranus','Mercury'],0],
 ['Sports','In tennis, what word means a score of zero?',['Nil','Love','Blank','Duck'],1],
 ['Food','Which vitamin is commonly produced in skin through sunlight exposure?',['Vitamin A','Vitamin B12','Vitamin C','Vitamin D'],3],
 ['Geography','The River Nile flows into which sea?',['Red Sea','Arabian Sea','Mediterranean Sea','Black Sea'],2],
 ['Science','At sea level, water boils at what temperature in Celsius?',['90°C','95°C','100°C','110°C'],2],
 ['Technology','What does URL stand for?',['Uniform Resource Locator','Universal Reading Link','User Route List','Unified Reference Line'],0],
 ['Nature','What is a baby frog called?',['Cub','Tadpole','Chick','Larva'],1],
 ['Maths','What is 7 × 9?',['56','63','72','79'],1],
 ['History','Which civilisation built Machu Picchu?',['Maya','Roman','Inca','Aztec'],2],
 ['Space','What force keeps planets in orbit around the Sun?',['Magnetism','Friction','Gravity','Electricity'],2],
 ['Sports','How many rings are on the Olympic symbol?',['Four','Five','Six','Seven'],1],
 ['Literature','Who created the fictional detective Sherlock Holmes?',['Arthur Conan Doyle','Agatha Christie','Jules Verne','H. G. Wells'],0],
 ['Human Body','How many chambers does a human heart have?',['Two','Three','Four','Five'],2],
 ['Geography','Which country has the largest population?',['India','United States','Indonesia','Brazil'],0],
 ['Science','Which gas makes up most of Earth’s atmosphere?',['Oxygen','Nitrogen','Carbon dioxide','Hydrogen'],1],
 ['Technology','Which company developed the Android operating system initially?',['Apple','Microsoft','Google','IBM'],2],
 ['Nature','What is the process by which plants make food using sunlight?',['Respiration','Photosynthesis','Fermentation','Pollination'],1],
 ['Maths','What is the perimeter of a square with sides of 6 cm?',['12 cm','18 cm','24 cm','36 cm'],2],
 ['History','In which year did World War II end?',['1943','1944','1945','1946'],2],
 ['Space','Which planet is known as the Red Planet?',['Venus','Mars','Jupiter','Saturn'],1],
 ['Sports','In cricket, how many runs is a boundary worth when the ball reaches the rope without bouncing?',['Two','Four','Five','Six'],3],
 ['Food','Which grain is traditionally used to make risotto?',['Basmati rice','Arborio rice','Barley','Quinoa'],1],
 ['Geography','Mount Fuji is located in which country?',['China','South Korea','Japan','Thailand'],2],
 ['Science','What is the hardest naturally occurring mineral?',['Quartz','Diamond','Topaz','Granite'],1],
 ['Technology','What does the “www” in a website address mean?',['World Wide Web','Web Window Widget','Wide World Wire','World Web Window'],0],
 ['Nature','Which animal is known for changing its skin colour to blend in?',['Cheetah','Chameleon','Kangaroo','Panda'],1],
 ['Maths','What is the next prime number after 7?',['9','10','11','13'],2],
 ['History','The Great Wall is most associated with which country?',['Japan','China','India','Mongolia'],1],
 ['Space','What is the name of our galaxy?',['Andromeda','Whirlpool','Milky Way','Sombrero'],2],
 ['Sports','Which sport uses a shuttlecock?',['Squash','Badminton','Table tennis','Lacrosse'],1],
 ['Literature','Who wrote The Jungle Book?',['Rudyard Kipling','Roald Dahl','J. R. R. Tolkien','C. S. Lewis'],0],
 ['Human Body','Which part of the eye controls how much light enters?',['Retina','Cornea','Iris','Optic nerve'],2],
 ['Geography','Which desert is the largest hot desert in the world?',['Gobi','Sahara','Kalahari','Atacama'],1],
 ['Science','What is the pH value of a neutral solution at 25°C?',['0','5','7','14'],2],
 ['Technology','Which language is primarily used to style web pages?',['HTML','CSS','SQL','C'],1],
 ['Nature','What is the name for animals that are active mainly at night?',['Diurnal','Nocturnal','Aquatic','Arboreal'],1],
 ['Maths','How many degrees are in a right angle?',['45','60','90','180'],2],
 ['History','Who was the first President of the United States?',['Abraham Lincoln','George Washington','John Adams','Thomas Jefferson'],1],
 ['Space','Which planet has the shortest year?',['Mercury','Earth','Mars','Neptune'],0],
 ['Sports','How many points is a successful free throw worth in basketball?',['One','Two','Three','Four'],0],
 ['Food','Which spice gives many curry dishes a yellow colour?',['Cinnamon','Turmeric','Paprika','Clove'],1],
 ['Geography','What is the capital of Canada?',['Toronto','Vancouver','Ottawa','Montreal'],2],
 ['Science','Which instrument measures temperature?',['Barometer','Thermometer','Hygrometer','Anemometer'],1],
 ['Technology','What is the common file extension for a JavaScript file?',['.java','.js','.py','.css'],1],
 ['Nature','Which bird is famous for its ability to mimic human speech?',['Eagle','Parrot','Penguin','Ostrich'],1],
 ['Maths','What is three-quarters written as a percentage?',['25%','50%','75%','80%'],2],
 ['History','Which ship famously sank in 1912 after hitting an iceberg?',['Britannic','Lusitania','Titanic','Endurance'],2],
 ['Space','What is the name of the first artificial satellite launched into space?',['Apollo 11','Sputnik 1','Voyager 1','Hubble'],1],
 ['Sports','Which country hosted the 2016 Summer Olympics?',['China','Brazil','United Kingdom','Japan'],1],
 ['Literature','Which fictional school does Harry Potter attend?',['Narnia Academy','Hogwarts','Nevermore','Wellington'],1],
 ['Human Body','Which blood cells help the body fight infections?',['Red blood cells','White blood cells','Platelets','Plasma cells'],1],
 ['Geography','Which ocean lies between Africa and Australia?',['Atlantic','Arctic','Indian','Southern'],2],
 ['Science','Which state of matter has a fixed volume but no fixed shape?',['Solid','Liquid','Gas','Plasma'],1],
 ['Technology','What does Wi-Fi allow devices to do?',['Print without ink','Connect to a wireless network','Increase screen brightness','Charge wirelessly'],1],
 ['Nature','What is the fastest land animal?',['Lion','Cheetah','Horse','Leopard'],1],
 ['Maths','What is 144 divided by 12?',['10','11','12','14'],2],
 ['History','Which ancient city was buried by the eruption of Mount Vesuvius?',['Athens','Pompeii','Sparta','Carthage'],1],
 ['Space','What is the name of the closest large galaxy to the Milky Way?',['Andromeda','Triangulum','Whirlpool','Pinwheel'],0],
 ['Sports','In volleyball, how many players per team are on court?',['Five','Six','Seven','Eight'],1],
 ['Food','Which country is widely associated with the origin of sushi?',['Thailand','Japan','Vietnam','South Korea'],1],
 ['Geography','What is the capital of Australia?',['Sydney','Melbourne','Canberra','Perth'],2],
 ['Science','Which particle has a negative electric charge?',['Proton','Neutron','Electron','Photon'],2],
 ['Technology','What is phishing?',['A way to compress files','A fraudulent attempt to steal sensitive information','A computer cooling method','A type of monitor'],1],
 ['Nature','What is a group of lions called?',['Pack','Flock','Pride','Colony'],2],
 ['Maths','What is 5 cubed (5 × 5 × 5)?',['25','75','100','125'],3],
 ['History','Which explorer’s 1492 voyage reached the Caribbean?',['Ferdinand Magellan','Christopher Columbus','James Cook','Marco Polo'],1],
 ['Space','Which planet is farthest from the Sun in our solar system?',['Uranus','Saturn','Neptune','Jupiter'],2],
 ['Sports','Which sport is played at Wimbledon?',['Golf','Tennis','Cricket','Rugby'],1],
 ['Literature','Who wrote the novel 1984?',['George Orwell','Aldous Huxley','Ernest Hemingway','F. Scott Fitzgerald'],0],
 ['Human Body','Which bones protect the brain?',['Ribs','Vertebrae','Skull','Pelvis'],2],
 ['Geography','Which line divides Earth into the Northern and Southern Hemispheres?',['Prime Meridian','Equator','Tropic of Cancer','International Date Line'],1],
 ['Science','Which metal is liquid at ordinary room temperature?',['Iron','Mercury','Aluminium','Copper'],1],
 ['Nature','Which ecosystem is dominated by grasses and has few trees?',['Grassland','Tundra','Coral reef','Rainforest'],0],
 ['Maths','What is the median of 3, 8, and 10?',['3','8','10','21'],1],
 ['History','Which empire was ruled from Constantinople for much of its history?',['Mongol Empire','Byzantine Empire','Mali Empire','Mughal Empire'],1],
 ['Space','What do we call a rock from space that reaches Earth’s surface?',['Asteroid','Meteorite','Comet','Nebula'],1],
 ['Sports','In chess, which piece moves in an L-shape?',['Bishop','Rook','Knight','Queen'],2],
 ['Food','Which ingredient is essential for traditional bread to rise through fermentation?',['Yeast','Vinegar','Salt only','Oil'],0]
 ];
 const usedKey='dreamztree_quiz_used_v3',roundKey='dreamztree_quiz_round_v3';
 let used=new Set();
 function shuffle(a){for(let i=a.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]];}return a;}
 function makeRound(){
  let available=bank.map((_,i)=>i).filter(i=>!used.has(i)),cycled=false;
  if(available.length<15){used.clear();available=bank.map((_,i)=>i);cycled=true;}
  const chosen=shuffle(available).slice(0,15);chosen.forEach(i=>used.add(i));
  try{sessionStorage.setItem(usedKey,JSON.stringify([...used]));}catch(e){}
  return {chosen,cycled};
 }
 try{used=new Set(JSON.parse(sessionStorage.getItem(usedKey)||'[]'));}catch(e){used=new Set();}
 let round=makeRound(),q=0,points=0,locked=false,roundNo=Number(sessionStorage.getItem(roundKey)||0)+1;
 function render(){
  if(q>=15){finish();return;}
  const item=bank[round.chosen[q]],opts=item[2].map((label,i)=>({label,correct:i===item[3]}));
  shuffle(opts);locked=false;
  panel.innerHTML='<h2>🏆 Quiz Battle</h2><p class="muted">Fresh questions every round · 15 questions per round</p><div class="score">Round '+roundNo+' · Question '+(q+1)+' / 15 · Score '+points+'</div><div style="height:7px;background:#334155;border-radius:9px;overflow:hidden;margin:10px 0 16px"><div style="height:100%;width:'+((q+1)/15*100)+'%;background:linear-gradient(90deg,#8b5cf6,#ec4899)"></div></div><p class="muted">'+item[0]+'</p><h3 style="line-height:1.4">'+item[1]+'</h3><div id="quizopts"></div><p id="quizmsg" class="muted" aria-live="polite"></p>';
  const box=document.getElementById('quizopts');
  opts.forEach(opt=>{
   const b=document.createElement('button');b.className='quizopt';b.textContent=opt.label;
   b.onclick=()=>{
    if(locked)return;locked=true;
    if(opt.correct){points++;document.getElementById('quizmsg').textContent='Correct! +1 point';}
    else{document.getElementById('quizmsg').textContent='Not quite. Correct answer: '+item[2][item[3]];}
    [...box.children].forEach(z=>z.disabled=true);
    panel.appendChild(btn(q===14?'VIEW RESULTS':'NEXT QUESTION',()=>{q++;render();}));
   };
   box.appendChild(b);
  });
 }
 function finish(){
  try{sessionStorage.setItem(roundKey,String(roundNo));}catch(e){}
  panel.innerHTML='<h2>🎉 Round '+roundNo+' completed!</h2><div class="score" style="font-size:25px">Your score: '+points+' / 15</div><p class="muted">'+(points===15?'Perfect score! Outstanding!':points>=11?'Excellent work!':points>=7?'Good effort — keep practising!':'Keep going. You can improve next round!')+'</p><p class="muted">Your next round will have 15 new questions. Questions are not repeated until the full question bank has been played.</p>';
  panel.appendChild(btn('PLAY NEXT ROUND · 15 NEW QUESTIONS',()=>{roundNo++;round=makeRound();q=0;points=0;render();}));
  panel.appendChild(btn('REPLAY THIS ROUND',()=>{q=0;points=0;render();}));
 }
 render();
}
function game2048(){let board=Array(16).fill(0),scoreN=0;function add(){let z=board.map((v,i)=>v?null:i).filter(v=>v!==null);if(z.length)board[z[Math.floor(Math.random()*z.length)]]=Math.random()<.9?2:4}function draw(){panel.innerHTML='<h2>🔢 2048 Challenge</h2><p class="muted">Use arrow keys or swipe. Combine matching numbers to reach 2048.</p><p class="score">Score: '+scoreN+'</p><div class="board">'+board.map(v=>'<div class="cell" style="background:'+(v?'hsl('+(35+Math.log2(v)*18)+',65%,42%)':'#26334d')+'">'+(v||'')+'</div>').join('')+'</div>';panel.appendChild(btn('NEW GAME',()=>{board=Array(16).fill(0);scoreN=0;add();add();draw()}))}function move(d){let old=board.slice();for(let l=0;l<4;l++){let ids=[];for(let j=0;j<4;j++){let r=d==='up'?j:d==='down'?3-j:l,c=d==='left'?j:d==='right'?3-j:l;ids.push(r*4+c)}let vals=ids.map(i=>board[i]).filter(Boolean);for(let j=0;j<vals.length-1;j++)if(vals[j]===vals[j+1]){vals[j]*=2;scoreN+=vals[j];vals.splice(j+1,1)}while(vals.length<4)vals.push(0);ids.forEach((id,j)=>board[id]=vals[j])}if(old.some((v,i)=>v!==board[i]))add();draw()}window.onkeydown=e=>{let m={ArrowUp:'up',ArrowDown:'down',ArrowLeft:'left',ArrowRight:'right'};if(m[e.key]){e.preventDefault();move(m[e.key])}};let sx=0,sy=0;panel.ontouchstart=e=>{sx=e.touches[0].clientX;sy=e.touches[0].clientY};panel.ontouchend=e=>{let dx=e.changedTouches[0].clientX-sx,dy=e.changedTouches[0].clientY-sy;if(Math.max(Math.abs(dx),Math.abs(dy))>25)move(Math.abs(dx)>Math.abs(dy)?(dx>0?'right':'left'):(dy>0?'down':'up'))};board=[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0];add();add();draw()}
start();
</script></body></html>"""
        components.html(arcade_html, height=650, scrolling=False)
        return
    if game == "🧠 Brain Test":
        st.markdown("### 🧠 Brain Test · Quick Challenge")
        questions = [
            ("What has keys but cannot open locks?", ["A door", "A piano", "A map", "A clock"], 1, "A piano has keys, but no locks."),
            ("What comes next: 2, 4, 8, 16, __?", ["18", "24", "30", "32"], 3, "Each number doubles, so the answer is 32."),
            ("You overtake the person in second place. What place are you in?", ["First", "Second", "Third", "Last"], 1, "You take their place: second."),
            ("Which month has 28 days?", ["February only", "April", "All months", "June"], 2, "Every month has at least 28 days."),
        ]
        if "brain_test_q" not in st.session_state: st.session_state.brain_test_q = 0
        if "brain_test_score" not in st.session_state: st.session_state.brain_test_score = 0
        if "brain_test_answered" not in st.session_state: st.session_state.brain_test_answered = False
        qn=st.session_state.brain_test_q
        if qn < len(questions):
            q,opts,correct,explain=questions[qn]
            st.progress(qn/len(questions), text=f"Question {qn+1} of {len(questions)} · Score {st.session_state.brain_test_score}")
            st.markdown(f"#### {q}")
            ans=st.radio("Choose your answer",opts,key=f"brain_answer_{qn}",label_visibility="collapsed")
            if st.button("Check answer",type="primary",key=f"brain_check_{qn}"):
                if not st.session_state.brain_test_answered:
                    if opts.index(ans)==correct: st.session_state.brain_test_score+=1; st.success("Correct! ✨")
                    else: st.error(f"Not quite. {explain}")
                    st.session_state.brain_test_answered=True
            if st.session_state.brain_test_answered and st.button("Next question ➜",key=f"brain_next_{qn}"):
                st.session_state.brain_test_q+=1; st.session_state.brain_test_answered=False; st.rerun()
        else:
            st.balloons(); st.success(f"Challenge complete! You scored {st.session_state.brain_test_score}/{len(questions)}.")
            if st.button("Play again",key="brain_restart"):
                for k in ["brain_test_q","brain_test_score","brain_test_answered"]: st.session_state.pop(k,None)
                st.rerun()
    elif game == "🔢 Mini Sudoku":
        st.markdown("### 🔢 Mini Sudoku · Classic 9×9")
        st.caption("Fill each row, column, and 3×3 box with digits 1–9. Fixed clues cannot be changed.")
        solution = [
            [5,3,4,6,7,8,9,1,2], [6,7,2,1,9,5,3,4,8], [1,9,8,3,4,2,5,6,7],
            [8,5,9,7,6,1,4,2,3], [4,2,6,8,5,3,7,9,1], [7,1,3,9,2,4,8,5,6],
            [9,6,1,5,3,7,2,8,4], [2,8,7,4,1,9,6,3,5], [3,4,5,2,8,6,1,7,9]
        ]
        puzzle = [
            [5,3,0,0,7,0,0,0,0], [6,0,0,1,9,5,0,0,0], [0,9,8,0,0,0,0,6,0],
            [8,0,0,0,6,0,0,0,3], [4,0,0,8,0,3,0,0,1], [7,0,0,0,2,0,0,0,6],
            [0,6,0,0,0,0,2,8,0], [0,0,0,4,1,9,0,0,5], [0,0,0,0,8,0,0,7,9]
        ]
        if "sudoku9_board" not in st.session_state: st.session_state.sudoku9_board=[r[:] for r in puzzle]
        board=st.session_state.sudoku9_board
        for r in range(9):
            cols=st.columns(9, gap="small")
            for c in range(9):
                with cols[c]:
                    if puzzle[r][c]: st.markdown(f"<div style='text-align:center;padding:8px 0;font-weight:800;background:#dbeafe;color:#1d4ed8;border-radius:5px;border:1px solid #93c5fd'>{puzzle[r][c]}</div>",unsafe_allow_html=True)
                    else:
                        val=st.selectbox(f"r{r+1}c{c+1}",[0,1,2,3,4,5,6,7,8,9],index=board[r][c],key=f"sudoku9_{r}_{c}",format_func=lambda x:"·" if x==0 else str(x),label_visibility="collapsed")
                        board[r][c]=val
        a,b=st.columns(2)
        with a:
            if st.button("Check Sudoku",type="primary",use_container_width=True,key="sudoku9_check"):
                if board==solution: st.success("Perfect! Every row, column, and 3×3 box is correct. 🏆")
                else:
                    errors=[]
                    for r in range(9):
                        for c in range(9):
                            if board[r][c] and board[r][c]!=solution[r][c]: errors.append((r+1,c+1))
                    if errors: st.warning(f"There are {len(errors)} incorrect filled cell(s). Check the highlighted-by-position cells: "+", ".join(f"R{r}C{c}" for r,c in errors[:12]))
                    else: st.info("No incorrect filled digits so far. Keep filling the empty cells!")
        with b:
            if st.button("Reset puzzle",use_container_width=True,key="sudoku9_reset"):
                st.session_state.sudoku9_board=[r[:] for r in puzzle]
                for r in range(9):
                    for c in range(9): st.session_state.pop(f"sudoku9_{r}_{c}",None)
                st.rerun()
    elif game == "🧠 Memory Match":
        st.markdown("### 🧠 Memory Match · Find the pairs")
        st.caption("Choose two cards at a time and find all matching emoji pairs.")
        if "memory_match_cards" not in st.session_state:
            cards = ["🚀", "🌴", "🎮", "⭐", "🚀", "🌴", "🎮", "⭐"]
            random.shuffle(cards)
            st.session_state.memory_match_cards = cards
            st.session_state.memory_match_found = []
            st.session_state.memory_match_tries = 0
            st.session_state.memory_match_pick = []
        cards = st.session_state.memory_match_cards
        found = st.session_state.memory_match_found
        picks = st.session_state.memory_match_pick
        st.write(f"**Pairs found:** {len(found)//2}/4 · **Attempts:** {st.session_state.memory_match_tries}")
        grid = st.columns(4)
        for idx, card in enumerate(cards):
            with grid[idx % 4]:
                if idx in found:
                    st.button(card, key=f"memory_card_{idx}", disabled=True, use_container_width=True)
                elif idx in picks:
                    st.button(card, key=f"memory_card_{idx}", disabled=True, use_container_width=True)
                else:
                    if st.button("❔", key=f"memory_card_{idx}", use_container_width=True):
                        picks.append(idx)
                        if len(picks) == 2:
                            st.session_state.memory_match_tries += 1
                            a, b = picks
                            if cards[a] == cards[b]:
                                found.extend([a, b])
                            else:
                                st.session_state.memory_match_last_miss = [a, b]
                            st.session_state.memory_match_pick = []
                            st.rerun()
        if len(found) == len(cards):
            st.balloons()
            st.success(f"Brilliant! You found all pairs in {st.session_state.memory_match_tries} attempts.")
        elif st.session_state.get("memory_match_last_miss"):
            st.info("Those cards didn't match. Pick another pair to continue.")
            if st.button("Continue", key="memory_continue"):
                st.session_state.memory_match_last_miss = []
                st.rerun()
        if st.button("🔄 New memory game", key="memory_restart"):
            for k in ["memory_match_cards", "memory_match_found", "memory_match_tries", "memory_match_pick", "memory_match_last_miss"]:
                st.session_state.pop(k, None)
            st.rerun()

    elif game == "🎯 Number Hunt":
        st.markdown("### 🎯 Number Hunt · Guess the secret number")
        st.caption("A secret number from 1 to 50 is waiting. You have 7 attempts.")
        if "number_hunt_secret" not in st.session_state:
            st.session_state.number_hunt_secret = random.randint(1, 50)
            st.session_state.number_hunt_tries = 0
            st.session_state.number_hunt_over = False
            st.session_state.number_hunt_message = "Make your first guess!"
        guess = st.number_input("Your guess", min_value=1, max_value=50, value=25, step=1, key="number_hunt_guess")
        if st.button("🎯 Check guess", type="primary", key="number_hunt_check", disabled=st.session_state.number_hunt_over):
            st.session_state.number_hunt_tries += 1
            secret = st.session_state.number_hunt_secret
            if guess == secret:
                st.session_state.number_hunt_message = f"Correct! You found it in {st.session_state.number_hunt_tries} attempt(s). 🏆"
                st.session_state.number_hunt_over = True
                st.balloons()
            elif st.session_state.number_hunt_tries >= 7:
                st.session_state.number_hunt_message = f"Out of attempts! The number was {secret}."
                st.session_state.number_hunt_over = True
            elif guess < secret:
                st.session_state.number_hunt_message = "Too low! Try a higher number. ⬆️"
            else:
                st.session_state.number_hunt_message = "Too high! Try a lower number. ⬇️"
        st.info(st.session_state.number_hunt_message)
        st.progress(min(st.session_state.number_hunt_tries / 7, 1.0), text=f"Attempts used: {st.session_state.number_hunt_tries}/7")
        if st.button("🔄 New number", key="number_hunt_restart"):
            for k in ["number_hunt_secret", "number_hunt_tries", "number_hunt_over", "number_hunt_message", "number_hunt_guess"]:
                st.session_state.pop(k, None)
            st.rerun()

    else:
        st.markdown("### 🦖 Dino Runner · Dreamztree Edition")
        st.info("🎮 **How to play:** Press **SPACE** or **↑ UP ARROW** to JUMP. Hold **↓ DOWN ARROW** to DUCK under flying birds. On-screen **JUMP**, **DUCK**, and **RESTART** buttons also work. Click inside the game first to activate laptop keyboard controls.")
        components.html(r"""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>
        *{box-sizing:border-box}body{margin:0;font-family:system-ui;background:#10172a;color:white}.wrap{padding:12px;border-radius:18px;background:linear-gradient(135deg,#141e46,#4b1c80 60%,#c02f86);border:1px solid #ffffff30;overflow:hidden}.top{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}.pill{background:#ffffff20;border:1px solid #ffffff30;padding:7px 12px;border-radius:999px;font-weight:800}.stage{position:relative;margin-top:10px;border-radius:12px;overflow:hidden;background:#7dd3fc}.stage canvas{display:block;width:100%;height:auto;touch-action:manipulation}.actions{display:flex;gap:12px;margin-top:12px;position:relative;z-index:5}.actions button{flex:1;min-height:58px;border:0;border-radius:14px;padding:14px 10px;font-size:17px;font-weight:900;cursor:pointer;touch-action:manipulation;color:#25113f;background:linear-gradient(135deg,#fde047,#fb923c);box-shadow:0 4px 0 #b45309}.actions button:last-child{background:linear-gradient(135deg,#67e8f9,#818cf8);box-shadow:0 4px 0 #4338ca}.hint{text-align:center;font-size:12px;opacity:.9;margin-top:10px}
        </style></head><body><div class="wrap"><div class="top"><strong>🌈 DREAMZTREE RUNNER</strong><span class="pill">⭐ Stars: <span id="stars">0</span></span><span class="pill">🏁 Score: <span id="score">0</span></span><span class="pill">🏆 Best: <span id="best">0</span></span></div><div class="actions"><button id="jump" type="button">⬆ JUMP</button><button id="duck" type="button">⬇ DUCK</button><button id="restart" type="button">↻ RESTART</button></div><div class="stage"><canvas id="game" width="900" height="300" aria-label="Dino runner game"></canvas></div><div class="hint"><b>HOW TO PLAY:</b> Tap JUMP to leap over cacti. Press and hold DUCK to avoid flying birds. Tap RESTART after game over. Keyboard: Space/↑ = jump, ↓ = duck.</div></div>
        <script>
        const cv=document.getElementById('game'),ctx=cv.getContext('2d');let W=cv.width,H=cv.height,ground=244,player,obs,stars,score,starCount,speed,frame,over,shield,night,best=+(localStorage.getItem('dtDinoBest')||0),keys={};document.getElementById('best').textContent=best;
        function reset(){player={x:90,y:ground-48,w:42,h:48,vy:0,duck:false};obs=[];stars=[];score=0;starCount=0;speed=3.6;frame=0;over=false;shield=0;night=false;}
        function rect(x,y,w,h,c){ctx.fillStyle=c;ctx.fillRect(x,y,w,h)}function circle(x,y,r,c){ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill()}
        function drawDino(){let p=player;let h=p.duck?27:48,y=p.duck?ground-h:p.y; // colorful pixel-inspired dinosaur
          rect(p.x+5,y+13,27,h-13,'#16a34a');rect(p.x+22,y+2,24,22,'#22c55e');rect(p.x+35,y+9,15,9,'#4ade80');rect(p.x+35,y+10,5,5,'#fff');rect(p.x+37,y+11,2,3,'#172554');rect(p.x+20,y+22,17,8,'#15803d');rect(p.x+8,y+h-8,10,8,'#14532d');rect(p.x+27,y+h-8,10,8,'#14532d');rect(p.x+2,y+18,9,7,'#86efac');if(shield>0){ctx.strokeStyle='#fef08a';ctx.lineWidth=4;ctx.beginPath();ctx.ellipse(p.x+25,y+h/2,35,h/2+14,0,0,Math.PI*2);ctx.stroke();circle(p.x+45,y-5,4,'#fff7ae')}}
        function spawn(){if(frame>110&&frame%Math.max(78,Math.floor(155-speed*3))===0){let bird=Math.random()<.16&&score>140;obs.push({x:W+10,w:bird?42:24,h:bird?22:35,y:bird?ground-65:ground-35,bird,passed:false})}if(frame>70&&frame%170===0)stars.push({x:W+5,y:ground-70-Math.random()*55,r:11})}
        function drawBackground(){let isNight=Math.floor(score/180)%2===1;let g=ctx.createLinearGradient(0,0,0,H);if(isNight){g.addColorStop(0,'#172554');g.addColorStop(1,'#7c3aed')}else{g.addColorStop(0,'#38bdf8');g.addColorStop(1,'#d9f99d')}ctx.fillStyle=g;ctx.fillRect(0,0,W,H);if(isNight){for(let i=0;i<35;i++)circle((i*83+frame*.15)%W,(i*37)%150,1.5,'#fff7ad');circle(760,52,21,'#fef3c7')}else{circle(760,50,25,'#fde047');circle(140,55,18,'#fff');circle(160,55,23,'#fff');circle(181,58,15,'#fff');circle(420,80,15,'#fff');circle(440,77,20,'#fff');circle(461,82,13,'#fff')}ctx.fillStyle=isNight?'#312e81':'#86efac';ctx.beginPath();ctx.moveTo(0,ground);for(let x=0;x<=W;x+=80)ctx.lineTo(x,ground-35-Math.sin((x+frame*1.2)/90)*17);ctx.lineTo(W,ground);ctx.fill();rect(0,ground,W,H-ground,isNight?'#166534':'#22c55e');rect(0,ground,W,4,'#facc15');for(let x=-(frame*speed%50);x<W;x+=50)rect(x,ground+24,20,3,'#bbf7d0')}
        function drawObstacle(o){if(o.bird){let flap=Math.sin(frame*.3)*5;rect(o.x+9,o.y+6,26,12,'#7c3aed');rect(o.x+18,o.y+3,18,10,'#a78bfa');rect(o.x+2,o.y+8,12,5,'#f0abfc');rect(o.x+30,o.y+5,4,4,'#fff');rect(o.x+33,o.y+6,2,2,'#111827');rect(o.x+7,o.y+5+flap,14,5,'#c4b5fd')}else{rect(o.x+6,o.y+8,14,o.h-8,'#f97316');rect(o.x,o.y+19,9,10,'#fb923c');rect(o.x+14,o.y+2,10,o.h-2,'#ea580c');rect(o.x+4,o.y+15,3,3,'#ffedd5')}}
        function drawStar(s){ctx.save();ctx.translate(s.x,s.y);ctx.rotate(frame*.04);ctx.fillStyle='#fde047';ctx.strokeStyle='#fff7ae';ctx.lineWidth=2;ctx.beginPath();for(let i=0;i<10;i++){let a=i*Math.PI/5-Math.PI/2,r=i%2?5:12;ctx.lineTo(Math.cos(a)*r,Math.sin(a)*r)}ctx.closePath();ctx.fill();ctx.stroke();ctx.restore()}
        function loop(){drawBackground();if(!over){frame++;score+=.12;speed=Math.min(11,5+score/110);if(shield>0)shield--;spawn();player.duck=!!keys.ArrowDown||!!keys.KeyS;player.y+=player.vy;player.vy+=.72;if(player.y>ground-player.h){player.y=ground-player.h;player.vy=0}obs.forEach(o=>o.x-=speed);stars.forEach(s=>s.x-=speed);obs=obs.filter(o=>o.x>-60);stars=stars.filter(s=>s.x>-30);for(let o of obs){let ph=player.duck?27:48,py=player.duck?ground-ph:player.y;if(player.x+player.w-13>o.x+5&&player.x+11<o.x+o.w-4&&py+ph-9>o.y+5&&py+8<o.y+o.h-3){if(shield>0){o.x=-100;shield=0}else{over=true;best=Math.max(best,Math.floor(score));localStorage.setItem('dtDinoBest',best);document.getElementById('best').textContent=best}}}for(let s of stars){if(!s.got&&Math.abs((player.x+25)-s.x)<32&&Math.abs((player.y+20)-s.y)<35){s.got=true;starCount++;shield=420;score+=25}}stars=stars.filter(s=>!s.got);}
        obs.forEach(drawObstacle);stars.forEach(drawStar);drawDino();document.getElementById('score').textContent=Math.floor(score);document.getElementById('stars').textContent=starCount;if(shield>0){ctx.fillStyle='#fef08a';ctx.font='bold 15px system-ui';ctx.fillText('STAR SHIELD ✨',20,25)}if(over){ctx.fillStyle='#111827bb';ctx.fillRect(0,0,W,H);ctx.textAlign='center';ctx.fillStyle='#fff';ctx.font='bold 34px system-ui';ctx.fillText('GAME OVER!',W/2,H/2-8);ctx.font='bold 17px system-ui';ctx.fillText('Tap RESTART to run again',W/2,H/2+25);ctx.textAlign='left'}requestAnimationFrame(loop)}
        function jump(){if(over){reset();return}if(player.y>=ground-player.h-1)player.vy=-13}
const jumpBtn=document.getElementById('jump'),duckBtn=document.getElementById('duck'),restartBtn=document.getElementById('restart');
jumpBtn.addEventListener('click',e=>{e.preventDefault();jump()});
jumpBtn.addEventListener('pointerdown',e=>{e.preventDefault();jump()});
duckBtn.addEventListener('pointerdown',e=>{e.preventDefault();keys.ArrowDown=true});
['pointerup','pointercancel','pointerleave'].forEach(ev=>duckBtn.addEventListener(ev,e=>{e.preventDefault();keys.ArrowDown=false}));
duckBtn.addEventListener('lostpointercapture',()=>keys.ArrowDown=false);
restartBtn.addEventListener('click',e=>{e.preventDefault();reset()});window.addEventListener('keydown',e=>{keys[e.code]=true;if(['Space','ArrowUp','KeyW'].includes(e.code)){e.preventDefault();jump()}});document.addEventListener('keydown',e=>{if(['Space','ArrowUp','KeyW'].includes(e.code)){e.preventDefault();jump()}if(['ArrowDown','KeyS'].includes(e.code)){e.preventDefault();keys.ArrowDown=true}});document.addEventListener('keyup',e=>{if(['ArrowDown','KeyS'].includes(e.code))keys.ArrowDown=false});window.addEventListener('keyup',e=>{keys[e.code]=false});cv.setAttribute('tabindex','0');document.body.tabIndex=0;document.body.addEventListener('pointerdown',()=>window.focus());cv.addEventListener('pointerdown',e=>{cv.focus();if(e.target===cv)jump()});reset();loop();
        </script></body></html>""", height=560, scrolling=False)


@st.fragment(run_every="20s")
def _game_zone_popup():
    """Show a compact bottom-right Game Zone invitation every 30 seconds."""
    import time

    now = time.time()

    # Never show the Game Zone invitation while the Game Zone is open.
    if st.query_params.get("page", "dashboard") == "game":
        return

    if "game_popup_last_shown" not in st.session_state:
        st.session_state.game_popup_last_shown = now
        return
    if now - float(st.session_state.game_popup_last_shown) < 29:
        return

    st.markdown("""
    <style>
    div[data-testid="stVerticalBlock"]:has(.dt-game-toast-anchor) {
      position: relative;
    }
    .dt-game-toast {
      position: fixed;
      right: 22px;
      bottom: 24px;
      z-index: 99999;
      width: min(330px, calc(100vw - 32px));
      padding: 16px;
      border-radius: 18px;
      color: #fff;
      background: linear-gradient(135deg, #29205f, #92278f 60%, #f05a6b);
      border: 1px solid rgba(255,255,255,.25);
      box-shadow: 0 14px 40px rgba(0,0,0,.38);
      animation: dt-toast-in .45s ease-out both;
    }
    .dt-game-toast strong {display:block;font-size:16px;margin-bottom:5px}
    .dt-game-toast span {display:block;font-size:13px;opacity:.92}
    @keyframes dt-toast-in {
      from {opacity:0;transform:translateY(18px)}
      to {opacity:1;transform:translateY(0)}
    }
    @media(max-width:600px) {
      .dt-game-toast {right:12px;bottom:16px;width:calc(100vw - 24px)}
    }
    </style>
    <div class="dt-game-toast-anchor"></div>
    <div class="dt-game-toast">
      <strong>🎮 Need a quick break?</strong>
      <span>Try Reaction Rush, Whack-a-Mole, or Dino Runner!</span>
    </div>
    """, unsafe_allow_html=True)

    left, right = st.columns([5, 2])
    with right:
        if st.button("🎮 Play now", key="game_popup_play", type="primary", use_container_width=True):
            st.session_state.game_popup_last_shown = time.time()
            st.query_params["page"] = "game"
            st.rerun()
        if st.button("✕ Not now", key="game_popup_later", use_container_width=True):
            st.session_state.game_popup_last_shown = time.time()
            st.rerun()


def render_team_chat():
    """Render authenticated group chat and one-to-one private messages."""
    st.title("💬 Dreamztree Team Chat")
    st.caption("Group messages and private messages for signed-in team members.")

    client = get_supabase_client()
    if client is None:
        st.error("Supabase is not configured. Check the app's Supabase settings.")
        return

    # Chat requires a real Supabase Auth session. Legacy-only admin logins do not
    # have a database user identity and therefore cannot safely use private chat.
    try:
        auth_response = client.auth.get_user()
        user = auth_response.user
        if not user:
            st.warning("Team Chat requires a Supabase account session. Please sign out and sign in with your work email account.")
            return
    except Exception:
        st.warning("Team Chat requires a Supabase account session. Please sign out and sign in with your work email account.")
        return

    user_id = str(user.id)
    email = user.email or ""
    metadata = getattr(user, "user_metadata", None) or {}
    display_name = str(metadata.get("username") or metadata.get("name") or email or "Team member").strip()

    try:
        client.table("team_chat_profiles").upsert({
            "id": user_id,
            "username": display_name,
            "email": email,
            "updated_at": datetime.now().isoformat(),
        }).execute()
        people_response = (
            client.table("team_chat_profiles")
            .select("id, username, email")
            .neq("id", user_id)
            .order("username")
            .execute()
        )
        people = people_response.data or []
    except Exception as exc:
        st.error("Could not load chat members. Confirm that the Team Chat SQL setup completed successfully.")
        st.caption(f"Technical detail: {exc}")
        return

    mode = st.radio("Chat type", ["Group Chat", "Private Message"], horizontal=True, key="team_chat_mode")
    recipient_id = None
    if mode == "Private Message":
        if not people:
            st.info("No other team members have opened Team Chat yet. Ask each colleague to sign in and open Team Chat once.")
            return
        options = {}
        for person in people:
            label = f"{person.get('username') or person.get('email') or 'Team member'} ({person.get('email') or 'No email'})"
            options[label] = person["id"]
        selected_person = st.selectbox("Send a private message to", list(options.keys()), key="team_chat_recipient")
        recipient_id = options[selected_person]

    try:
        query = (
            client.table("team_chat_messages")
            .select("id, sender_id, recipient_id, message, created_at")
            .order("created_at")
            .limit(100)
        )
        if mode == "Group Chat":
            query = query.is_("recipient_id", "null")
        else:
            query = query.or_(
                f"and(sender_id.eq.{user_id},recipient_id.eq.{recipient_id}),"
                f"and(sender_id.eq.{recipient_id},recipient_id.eq.{user_id})"
            )
        messages = query.execute().data or []
    except Exception as exc:
        st.error("Could not load messages. Confirm the database tables and access policies are set up.")
        st.caption(f"Technical detail: {exc}")
        return

    st.markdown("---")
    st.subheader("Messages")
    if not messages:
        st.info("No messages yet. Start the conversation!")
    for item in messages:
        is_me = str(item.get("sender_id")) == user_id
        sender_label = "You" if is_me else "Team member"
        created_at = str(item.get("created_at") or "")
        st.markdown(f"**{sender_label}** · {created_at}\n\n{item.get('message', '')}")
        st.divider()

    with st.form("team_chat_send_form", clear_on_submit=True):
        message = st.text_area("Your message", max_chars=2000, placeholder="Write a message...")
        send = st.form_submit_button("Send message", type="primary")
    if send:
        message = message.strip()
        if not message:
            st.warning("Please type a message first.")
        else:
            try:
                client.table("team_chat_messages").insert({
                    "sender_id": user_id,
                    "recipient_id": recipient_id,
                    "message": message,
                }).execute()
                st.rerun()
            except Exception as exc:
                st.error("Message could not be sent. Confirm that you are signed in with a Supabase account.")
                st.caption(f"Technical detail: {exc}")


def render_post_login_transition():
    """Show a brief, one-time welcome transition after a successful login."""
    st.markdown(r"""
    <style>
      @keyframes dt-welcome-overlay {
        0% { opacity: 0; visibility: visible; }
        12% { opacity: 1; }
        82% { opacity: 1; }
        100% { opacity: 0; visibility: hidden; }
      }
      /* Animate only opacity and transform; avoid blur/filter changes that can stutter. */
      @keyframes dt-welcome-logo {
        0% { opacity: 0; transform: translate3d(0, 14px, 0) scale(.94); }
        24% { opacity: .35; }
        62% { opacity: 1; transform: translate3d(0, 0, 0) scale(1); }
        100% { opacity: 1; transform: translate3d(0, 0, 0) scale(1); }
      }
      @keyframes dt-welcome-line {
        0%,34% { opacity: 0; transform: translate3d(0, 8px, 0); }
        68%,88% { opacity: 1; transform: translate3d(0, 0, 0); }
        100% { opacity: 0; transform: translate3d(0, -2px, 0); }
      }
      .dt-welcome-overlay {
        position: fixed; inset: 0; z-index: 999999; pointer-events: none;
        display: flex; align-items: center; justify-content: center;
        background: radial-gradient(ellipse at center, rgba(24,42,67,.97), rgba(7,10,16,.985) 72%);
        animation: dt-welcome-overlay 3.2s linear forwards;
        will-change: opacity; contain: layout paint;
      }
      .dt-welcome-content { text-align: center; padding: 24px; color: #f3f6fb; }
      .dt-welcome-mark {
        width: 170px; height: 170px; margin: 0 auto 18px;
        display: flex; align-items: center; justify-content: center;
        background: transparent; border: 0; box-shadow: none; border-radius: 0;
        animation: dt-welcome-logo 2.7s cubic-bezier(.16, 1, .3, 1) both;
        will-change: transform, opacity; transform: translateZ(0); backface-visibility: hidden;
      }
      .dt-welcome-mark img {
        display: block; width: 100%; height: 100%; object-fit: contain;
        filter: none; transform: translateZ(0); backface-visibility: hidden;
      }
      .dt-welcome-title { margin: 0; font-size: clamp(24px,3.5vw,38px); font-weight: 720; letter-spacing: -.045em; }
      .dt-welcome-subtitle { margin: 9px 0 0; color: #9eafc5; font-size: 13px; letter-spacing: .14em; text-transform: uppercase; animation: dt-welcome-line 2.7s cubic-bezier(.16, 1, .3, 1) both; }
      @media (prefers-reduced-motion: reduce) {
        .dt-welcome-overlay, .dt-welcome-mark, .dt-welcome-subtitle { animation-duration: .01ms !important; }
      }
    </style>
    <div class="dt-welcome-overlay" aria-hidden="true">
      <div class="dt-welcome-content">
        <div class="dt-welcome-mark"><img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAABT4AAAW3CAYAAABpEW6xAAAgAElEQVR4nOzdyXLbRhiFUSnl939lZuHIkWgOGBrd/3BOlXfJIgSiUF9uAx8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAALQHAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAC0BwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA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AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAALQHAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAC0BwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA0MntdvsXjqmbVHamOtwAAAAASUVORK5CYII=" alt="Dreamztree logo"></div>
        <h1 class="dt-welcome-title">Welcome to Dreamztree</h1>
        <p class="dt-welcome-subtitle">Marketing Intelligence</p>
      </div>
    </div>
    """, unsafe_allow_html=True)



def inject_performance_patch():
    """Keep effects lightweight without globally disabling dashboard animations."""
    st.markdown(r"""
    <style>
      /* Prevent expensive full-screen filters while retaining small UI transitions. */
      .fireflies,.stars-cluster,.night-sky,.lamp-glow,.light-beam,.desk-surface {
        filter:none;
      }
      .dt-welcome-overlay { will-change:opacity; }
      @media(prefers-reduced-motion:reduce) {
        *,*::before,*::after { animation:none!important; transition:none!important; }
      }
    </style>
    """, unsafe_allow_html=True)

def inject_dashboard_snow():
    """Lightweight dendritic snowfall for the dashboard only."""
    import random
    random.seed(42)
    flakes = []
    for _ in range(12):
        arms = ''.join(
            f'<path d="M0 0 V-42 M0 -31 L-8 -23 M0 -31 L8 -23 M0 -18 L-6 -12 M0 -18 L6 -12" transform="rotate({angle})"/>'
            for angle in range(0, 360, 60)
        )
        flakes.append(
            f'<i class="flake" style="left:{random.randint(2,98)}%;--size:{random.randint(14,22)}px;'
            f'--duration:{random.randint(24,38)}s;--delay:{random.randint(-35,0)}s;'
            f'--drift:{random.randint(-28,28)}px;--opacity:{random.uniform(.22,.38):.2f}">'
            f'<svg viewBox="0 0 100 100" aria-hidden="true"><g transform="translate(50 50)">{arms}</g></svg></i>'
        )
    snow_html = r'''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
html,body{margin:0;width:100%;height:100%;background:transparent;overflow:hidden}
.snow{position:fixed;inset:0;width:100vw;height:100vh;overflow:hidden;pointer-events:none}
.flake{position:absolute;top:-32px;width:var(--size);height:var(--size);opacity:var(--opacity);
 animation:dashboard-fall var(--duration) linear var(--delay) infinite;will-change:transform}
.flake svg{display:block;width:100%;height:100%;overflow:visible}
.flake path{fill:none;stroke:rgba(238,246,255,.76);stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
@keyframes dashboard-fall{
 0%{transform:translate3d(0,-5vh,0) rotate(0deg)}
 50%{transform:translate3d(var(--drift),52vh,0) rotate(180deg)}
 100%{transform:translate3d(calc(var(--drift)*-.35),108vh,0) rotate(360deg)}
}
@media(prefers-reduced-motion:reduce){.flake{animation:none!important;display:none!important}}
</style></head><body><div class="snow" aria-hidden="true">''' + ''.join(flakes) + r'''</div>
<script>
const frame=window.frameElement;
if(frame){
 frame.style.position='fixed';frame.style.left='0';frame.style.top='0';
 frame.style.width='100vw';frame.style.height='100vh';frame.style.zIndex='999999';
 frame.style.border='0';frame.style.background='transparent';frame.style.pointerEvents='none';
}
</script></body></html>'''
    components.html(snow_html, height=1, scrolling=False)


def inject_dashboard_music():
    """Add a compact, user-controlled Christmas music player to the dashboard."""
    components.html(r'''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
html,body{margin:0;background:transparent;overflow:hidden;font-family:Arial,sans-serif}
.player{position:fixed;top:0;right:0;display:flex;gap:6px;align-items:center;justify-content:flex-end;width:100%}
select,button{height:36px;border:1px solid rgba(205,220,245,.30);border-radius:999px;
 background:rgba(28,35,48,.97);color:#edf4ff;font-size:11px;font-weight:650;padding:0 11px;
 box-shadow:0 5px 20px rgba(0,0,0,.24);outline:none}
select{width:145px;cursor:pointer}button{cursor:pointer;white-space:nowrap}
button:hover,select:hover{background:rgba(48,59,78,.99)}
@media(max-width:600px){select{width:122px}.player{gap:5px}}
</style></head><body>
<div class="player"><select id="dashboardSong" aria-label="Choose Christmas song">
<option value="jingle">Jingle Bells</option><option value="wewish">We Wish You a Merry Christmas</option>
<option value="deck">Deck the Halls</option><option value="silent">Silent Night</option>
</select><button id="dashboardSoundToggle" type="button">▶ Play</button></div>
<script>
(()=>{
 const frame=window.frameElement;
 if(frame){frame.style.position='fixed';frame.style.top='166px';frame.style.right='24px';frame.style.width='310px';frame.style.height='44px';frame.style.zIndex='1000001';frame.style.border='0';frame.style.background='transparent';frame.style.overflow='hidden';}
 const btn=document.getElementById('dashboardSoundToggle'),picker=document.getElementById('dashboardSong');
 let ctx=null,master=null,on=false,runId=0;
 const N={C4:261.63,D4:293.66,E4:329.63,F4:349.23,G4:392,A4:440,B4:493.88,C5:523.25,D5:587.33,E5:659.25,F5:698.46,G5:783.99,A5:880};
 const tunes={
  jingle:[[N.E5,1],[N.E5,1],[N.E5,2],[N.E5,1],[N.E5,1],[N.E5,2],[N.E5,1],[N.G5,1],[N.C5,1.5],[N.D5,.5],[N.E5,3],[N.F5,1],[N.F5,1],[N.F5,1],[N.F5,1],[N.F5,1],[N.E5,1],[N.E5,1],[N.E5,.5],[N.E5,.5],[N.D5,1],[N.D5,1],[N.E5,1],[N.D5,2],[N.G5,2]],
  wewish:[[N.C4,1],[N.F4,1],[N.F4,1],[N.G4,1],[N.F4,1],[N.E4,1],[N.D4,2],[N.D4,1],[N.G4,1],[N.G4,1],[N.A4,1],[N.G4,1],[N.F4,1],[N.E4,2],[N.E4,1],[N.A4,1],[N.A4,1],[N.B4,1],[N.A4,1],[N.G4,1],[N.F4,2]],
  deck:[[N.G4,1],[N.F4,1],[N.E4,1],[N.D4,1],[N.C4,1],[N.D4,1],[N.E4,1],[N.C4,1],[N.D4,1],[N.E4,1],[N.F4,1],[N.D4,1],[N.E4,1],[N.F4,1],[N.G4,1],[N.A4,1],[N.G4,1],[N.F4,1],[N.E4,1],[N.D4,1],[N.C4,2]],
  silent:[[N.G4,2],[N.A4,2],[N.G4,1],[N.E4,2],[N.G4,2],[N.A4,2],[N.G4,1],[N.E4,2],[N.D5,2],[N.D5,1],[N.B4,2],[N.C5,2],[N.C5,1],[N.G4,2]]
 };
 function note(freq,when,duration){
  const osc=ctx.createOscillator(),gain=ctx.createGain(),harm=ctx.createOscillator(),hg=ctx.createGain();
  osc.type='sine';osc.frequency.setValueAtTime(freq,when);harm.type='sine';harm.frequency.setValueAtTime(freq*2.01,when);
  gain.gain.setValueAtTime(.0001,when);gain.gain.exponentialRampToValueAtTime(.105,when+.02);gain.gain.exponentialRampToValueAtTime(.0001,when+duration*.88);
  hg.gain.setValueAtTime(.0001,when);hg.gain.exponentialRampToValueAtTime(.027,when+.015);hg.gain.exponentialRampToValueAtTime(.0001,when+Math.min(duration*.65,.4));
  osc.connect(gain);gain.connect(master);harm.connect(hg);hg.connect(master);osc.start(when);harm.start(when);osc.stop(when+duration);harm.stop(when+Math.min(duration,.45));
 }
 function phrase(){let t=ctx.currentTime+.06;const beat=.31;for(const [freq,b] of tunes[picker.value]){const d=b*beat;note(freq,t,d);t+=d+.025;}return t-ctx.currentTime;}
 async function start(){ctx=ctx||new(window.AudioContext||window.webkitAudioContext)();await ctx.resume();master=ctx.createGain();master.gain.value=.48;master.connect(ctx.destination);on=true;const id=++runId;
  const play=()=>{if(!on||id!==runId)return;const duration=phrase();setTimeout(play,(duration+.55)*1000);};play();btn.textContent='Ⅱ Stop';}
 function stop(){on=false;runId++;if(master&&ctx)master.gain.setTargetAtTime(0,ctx.currentTime,.035);btn.textContent='▶ Play';}
 btn.addEventListener('click',async()=>{if(on){stop();}else{try{await start();}catch(e){btn.textContent='Audio unavailable';}}});
 picker.addEventListener('change',()=>{if(on){stop();start();}});
})();
</script></body></html>''', height=1, scrolling=False)


def inject_santa_walk_animation():
    """Render a lightweight, decorative Santa walk across the dashboard."""
    santa_gif = base64.b64decode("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")
    santa_uri = "data:image/gif;base64," + base64.b64encode(santa_gif).decode("ascii")
    html = '''
    <style>
      .dt-santa-walker {
        position:fixed; left:0; bottom:8px; z-index:999;
        width:clamp(92px,11vw,142px); height:auto;
        pointer-events:none; line-height:0;
        animation:dt-santa-cross 30s linear infinite;
        filter:drop-shadow(0 5px 12px rgba(0,0,0,.28));
      }
      .dt-santa-walker img {
        display:block; width:100%; height:auto;
        border-radius:16px; background:#fafafa;
      }
      @keyframes dt-santa-cross {
        from { transform:translateX(-155px); }
        to { transform:translateX(calc(100vw + 155px)); }
      }
      @media (prefers-reduced-motion: reduce) {
        .dt-santa-walker { animation:none; left:auto; right:10px; opacity:.82; }
      }
      @media (max-width:640px) {
        .dt-santa-walker { width:82px; bottom:5px; }
      }
    </style>
    <div class="dt-santa-walker" aria-hidden="true">
      <img src="SANTA_GIF_DATA_URI" alt="Santa walking" />
    </div>
    '''
    st.markdown(html.replace("SANTA_GIF_DATA_URI", santa_uri), unsafe_allow_html=True)


def main():
    require_login()
    st.session_state.pop("login_just_succeeded", False)
    inject_premium_theme()
    inject_performance_patch()
    inject_dashboard_snow()
    inject_dashboard_music()
    inject_santa_walk_animation()
    st.markdown(r"""
    <style>
      [data-testid="stExpander"] { border:0!important; border-radius:16px!important; overflow:visible!important; background:transparent!important; box-shadow:none!important; margin:10px 0!important; }
      @keyframes workspaceButtonGlow { 0%,100% { box-shadow:0 7px 18px rgba(0,0,0,.24),0 0 0 1px rgba(190,158,239,.10),0 0 12px rgba(157,112,220,.10),inset 0 1px 0 rgba(255,255,255,.14); } 50% { box-shadow:0 9px 22px rgba(0,0,0,.28),0 0 0 2px rgba(205,176,255,.20),0 0 25px rgba(157,112,220,.28),inset 0 1px 0 rgba(255,255,255,.18); } }
      [data-testid="stExpander"] details > summary { min-height:72px!important; box-sizing:border-box!important; padding:19px 24px 19px 27px!important; border:1px solid rgba(205,176,255,.58)!important; border-radius:14px!important; background:linear-gradient(105deg,rgba(112,77,170,.99),rgba(65,72,119,.99) 58%,rgba(38,52,78,.99))!important; color:#fff!important; font-weight:780!important; letter-spacing:.018em!important; box-shadow:0 7px 18px rgba(0,0,0,.24),0 0 0 1px rgba(190,158,239,.10),0 0 12px rgba(157,112,220,.10),inset 0 1px 0 rgba(255,255,255,.14)!important; animation:workspaceButtonGlow 2.8s ease-in-out infinite!important; transition:transform .2s ease,box-shadow .2s ease,border-color .2s ease,filter .2s ease!important; cursor:pointer!important; }
      [data-testid="stExpander"] details > summary:hover { border-color:rgba(235,220,255,.95)!important; background:linear-gradient(105deg,rgba(139,96,205,1),rgba(79,89,143,1) 58%,rgba(48,67,99,1))!important; box-shadow:0 13px 30px rgba(0,0,0,.34),0 0 0 4px rgba(190,158,239,.18),0 0 32px rgba(157,112,220,.38)!important; transform:translateY(-3px) scale(1.004)!important; filter:brightness(1.13)!important; }
      @keyframes workspaceSpotlightGlowFirst { 0%,18%,82%,100% { box-shadow:0 12px 28px rgba(0,0,0,.30),0 0 0 2px rgba(225,203,255,.34),0 0 32px rgba(180,132,245,.48),inset 0 1px 0 rgba(255,255,255,.22); } 20%,80% { box-shadow:0 7px 18px rgba(0,0,0,.24),0 0 0 1px rgba(190,158,239,.10),inset 0 1px 0 rgba(255,255,255,.14); } }
      @keyframes workspaceSpotlightGlowSecond { 0%,18%,42%,58%,82%,100% { box-shadow:0 7px 18px rgba(0,0,0,.24),0 0 0 1px rgba(190,158,239,.10),inset 0 1px 0 rgba(255,255,255,.14); } 20%,40%,60%,80% { box-shadow:0 12px 28px rgba(0,0,0,.30),0 0 0 2px rgba(225,203,255,.34),0 0 32px rgba(180,132,245,.48),inset 0 1px 0 rgba(255,255,255,.22); } }
      @keyframes workspaceSpotlightGlowThird { 0%,38%,62%,100% { box-shadow:0 7px 18px rgba(0,0,0,.24),0 0 0 1px rgba(190,158,239,.10),inset 0 1px 0 rgba(255,255,255,.14); } 40%,60% { box-shadow:0 12px 28px rgba(0,0,0,.30),0 0 0 2px rgba(225,203,255,.34),0 0 32px rgba(180,132,245,.48),inset 0 1px 0 rgba(255,255,255,.22); } }
      @keyframes workspaceSpotlightSweepFirst { 0% { left:-42%;opacity:0; } 3% { opacity:.95; } 15% { opacity:.85; } 19% { left:112%;opacity:0; } 20%,80% { left:-42%;opacity:0; } 83% { opacity:.95; } 95% { opacity:.85; } 99%,100% { left:112%;opacity:0; } }
      @keyframes workspaceSpotlightSweepSecond { 0%,18% { left:-42%;opacity:0; } 21% { opacity:.95; } 35% { opacity:.85; } 39% { left:112%;opacity:0; } 40%,58% { left:-42%;opacity:0; } 61% { opacity:.95; } 75% { opacity:.85; } 79%,100% { left:112%;opacity:0; } }
      @keyframes workspaceSpotlightSweepThird { 0%,38% { left:-42%;opacity:0; } 41% { opacity:.95; } 55% { opacity:.85; } 59%,100% { left:112%;opacity:0; } }
      [data-testid="stExpander"] details > summary { position:relative!important; isolation:isolate!important; overflow:hidden!important; }
      [data-testid="stExpander"] details > summary:after { content:""; position:absolute; z-index:0; pointer-events:none; top:-55%; bottom:-55%; left:-42%; width:34%; transform:skewX(-22deg); background:linear-gradient(90deg,transparent 0%,rgba(255,255,255,.04) 20%,rgba(239,222,255,.62) 48%,rgba(255,255,255,.12) 72%,transparent 100%); filter:blur(2px); }
      [data-testid="stExpander"] details > summary > * { position:relative!important; z-index:1!important; }
      [data-testid="stExpander"]:nth-of-type(1) details > summary { animation:workspaceSpotlightGlowFirst 10s ease-in-out infinite!important; }
      [data-testid="stExpander"]:nth-of-type(2) details > summary { animation:workspaceSpotlightGlowSecond 10s ease-in-out infinite!important; }
      [data-testid="stExpander"]:nth-of-type(3) details > summary { animation:workspaceSpotlightGlowThird 10s ease-in-out infinite!important; }
      [data-testid="stExpander"]:nth-of-type(1) details > summary:after { animation:workspaceSpotlightSweepFirst 10s linear infinite!important; }
      [data-testid="stExpander"]:nth-of-type(2) details > summary:after { animation:workspaceSpotlightSweepSecond 10s linear infinite!important; }
      [data-testid="stExpander"]:nth-of-type(3) details > summary:after { animation:workspaceSpotlightSweepThird 10s linear infinite!important; }

      [data-testid="stExpander"] details > summary p,[data-testid="stExpander"] details > summary span { color:#fff!important; font-weight:760!important; }
      [data-testid="stExpander"] details > summary svg { color:#eadbff!important; }
      [data-testid="stExpander"] details[open] > summary { border-color:rgba(218,195,255,.58)!important; border-radius:13px 13px 9px 9px!important; background:linear-gradient(105deg,rgba(82,62,119,.98),rgba(43,53,79,.98))!important; box-shadow:0 5px 15px rgba(0,0,0,.20),inset 0 1px 0 rgba(255,255,255,.12)!important; }
      [data-testid="stExpander"] [data-testid="stExpanderDetails"] { margin-top:8px!important; border:1px solid rgba(158,139,194,.18)!important; border-radius:12px!important; background:rgba(13,17,27,.58)!important; padding:20px!important; }
      @keyframes dtButtonSheen { 0% { left:-130%; opacity:0; } 18% { opacity:.8; } 100% { left:140%; opacity:0; } }
      @keyframes dtUploadBorder { 0%,100% { border-color:rgba(151,133,190,.35); box-shadow:0 0 0 0 rgba(167,130,224,0); } 50% { border-color:rgba(190,155,244,.85); box-shadow:0 0 0 3px rgba(167,130,224,.10); } }
      .stButton button,[data-testid="stDownloadButton"] button { position:relative!important; overflow:hidden!important; isolation:isolate!important; border-radius:10px!important; border:1px solid rgba(145,164,190,.26)!important; background:linear-gradient(110deg,rgba(255,255,255,.055),rgba(255,255,255,.025))!important; color:#e7edf6!important; box-shadow:0 3px 10px rgba(0,0,0,.12)!important; transition:transform .22s cubic-bezier(.2,.8,.2,1),border-color .22s ease,background .22s ease,box-shadow .22s ease!important; }
      .stButton button:after,[data-testid="stDownloadButton"] button:after { content:""; position:absolute; z-index:-1; pointer-events:none; top:-40%; bottom:-40%; left:-130%; width:48%; transform:skewX(-22deg); background:linear-gradient(90deg,transparent,rgba(255,255,255,.18),transparent); opacity:0; }
      .stButton button:hover { transform:translateY(-2px)!important; border-color:rgba(177,142,232,.72)!important; background:linear-gradient(110deg,rgba(111,78,158,.30),rgba(70,83,120,.22))!important; box-shadow:0 8px 20px rgba(0,0,0,.22),0 0 0 2px rgba(167,130,224,.08)!important; }
      .stButton button:hover:after { animation:dtButtonSheen .8s ease-out 1!important; }
      [data-testid="stDownloadButton"] button:hover { transform:translateY(-2px)!important; border-color:rgba(102,211,164,.7)!important; background:linear-gradient(110deg,rgba(35,128,91,.22),rgba(55,105,100,.16))!important; box-shadow:0 8px 20px rgba(0,0,0,.22),0 0 0 2px rgba(102,211,164,.08)!important; }
      [data-testid="stDownloadButton"] button:hover:after { animation:dtButtonSheen .8s ease-out 1!important; }
      [data-testid="stFileUploader"] button { border-radius:10px!important; transition:transform .2s ease,box-shadow .2s ease,border-color .2s ease!important; }
      [data-testid="stFileUploader"] button:hover { transform:translateY(-2px)!important; border-color:rgba(190,158,239,.85)!important; box-shadow:0 0 0 3px rgba(167,130,224,.12),0 7px 18px rgba(0,0,0,.2)!important; }
      [data-testid="stFileUploader"] section { transition:border-color .2s ease,box-shadow .2s ease!important; }
      [data-testid="stFileUploader"] section:hover { border-color:rgba(190,158,239,.65)!important; box-shadow:0 0 0 2px rgba(167,130,224,.07)!important; }
      @media(prefers-reduced-motion:reduce) { [data-testid="stExpander"],[data-testid="stExpander"] details > summary,.stButton button,[data-testid="stDownloadButton"] button,[data-testid="stFileUploader"] button { transition:none!important; animation:none!important; } }
    </style>
    """, unsafe_allow_html=True)
    page = st.query_params.get("page", "dashboard")
    if page == "game":
        if st.button("← Back to Meta Leads Dashboard", key="back_to_dashboard"):
            st.query_params["page"] = "dashboard"
            st.rerun()
        render_games_page()
        return
    if page == "chat":
        if st.button("← Back to Meta Leads Dashboard", key="back_from_team_chat"):
            st.query_params["page"] = "dashboard"
            st.rerun()
        render_team_chat()
        return
    # Premium sidebar navigation — visual layer only; existing page routes remain intact.
    st.markdown(r"""
    <style>
      [data-testid="stSidebar"]{background:linear-gradient(180deg,#11111b 0%,#171522 55%,#11121a 100%)!important;border-right:1px solid #30283e!important}
      [data-testid="stSidebar"] > div:first-child{padding-top:1.1rem}
      [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p{color:#e9e4f2}
      .dt-side-brand{display:flex;align-items:center;gap:11px;padding:8px 4px 20px;border-bottom:1px solid #30283e;margin-bottom:18px}
      .dt-side-logo{width:43px;height:43px;border-radius:14px;background:linear-gradient(140deg,#d0a8ff,#7739c6);display:grid;place-items:center;color:#fff;font-size:23px;font-weight:850;box-shadow:0 7px 25px #9c58ee44}
      .dt-side-name{font-size:15px;font-weight:800;color:#fff;letter-spacing:-.4px}.dt-side-sub{font-size:10px;color:#aaa2b8;margin-top:3px}
      .dt-side-label{font-size:10px;letter-spacing:1.5px;text-transform:uppercase;color:#897b9d;font-weight:800;margin:18px 0 7px}
      [data-testid="stSidebar"] .stButton>button{width:100%;text-align:left;justify-content:flex-start;border:1px solid transparent!important;background:transparent!important;color:#d8d2e2!important;border-radius:11px!important;padding:10px 12px!important;min-height:42px!important;transition:all .2s ease!important}
      [data-testid="stSidebar"] .stButton>button:hover{background:#30243f!important;border-color:#624586!important;color:#fff!important;transform:translateX(3px)!important;box-shadow:0 5px 18px #9b5de522!important}
      [data-testid="stSidebar"] .dt-side-foot{margin-top:28px;padding:12px;border:1px solid #3b3348;border-radius:13px;background:#211d2b;color:#e9e3f2;font-size:12px}
      .dt-date-shell{border-color:#59416f!important;background:linear-gradient(145deg,#292333,#1d1b26)!important}
      [data-testid="stFileUploader"]{background:linear-gradient(145deg,#24202e,#1d1d27)!important;border-color:#66517e!important}
      [data-testid="stFileUploader"]:hover{border-color:#c49aff!important;box-shadow:0 0 0 1px #b995f533,0 12px 30px #0004!important}
      .dt-upload-note{background:linear-gradient(100deg,#292238,#201e2a)!important;border-color:#49375e!important}
      @media(max-width:800px){[data-testid="stSidebar"]{min-width:0}}
    </style>
    """, unsafe_allow_html=True)
    with st.sidebar:
        st.markdown('<div class="dt-side-brand"><div class="dt-side-logo">D</div><div><div class="dt-side-name">Dreamztree</div><div class="dt-side-sub">Marketing Intelligence</div></div></div><div class="dt-side-label">Workspace</div>', unsafe_allow_html=True)
        if st.button("⌂  Dashboard", key="side_dashboard", use_container_width=True):
            st.query_params["page"] = "dashboard"; st.rerun()
        st.markdown('<a href="#executive-overview" style="display:block;padding:10px 12px;color:#d8d2e2;text-decoration:none;border-radius:10px">▦ &nbsp; Executive Overview</a><a href="#report-form" style="display:block;padding:10px 12px;color:#d8d2e2;text-decoration:none;border-radius:10px">▤ &nbsp; Reports</a><a href="#campaign-insights" style="display:block;padding:10px 12px;color:#d8d2e2;text-decoration:none;border-radius:10px">◇ &nbsp; Campaign Mapping</a>', unsafe_allow_html=True)
        if st.button("♧  Team Chat", key="side_chat", use_container_width=True):
            st.query_params["page"] = "chat"; st.rerun()
        if st.button("♧  Game Zone", key="side_game", use_container_width=True):
            st.query_params["page"] = "game"; st.rerun()
        st.markdown('<div class="dt-side-label">Account</div><div class="dt-side-foot">● &nbsp; Secure session<br><span style="color:#a69bb6">Dreamztree reporting workspace</span></div>', unsafe_allow_html=True)
        st.markdown('<div style="height:18px"></div>', unsafe_allow_html=True)
        if st.button("↪  Sign Out", key="side_sign_out", use_container_width=True):
            _delete_auth_cookie()
            if st.session_state.get("auth_method") == "supabase":
                try:
                    client = get_supabase_client()
                    if client is not None: client.auth.sign_out()
                except Exception: pass
            st.session_state["authenticated"] = False
            st.session_state.pop("authenticated_user", None); st.session_state.pop("auth_method", None)
            st.session_state.pop("supabase_access_token", None); st.session_state.pop("supabase_refresh_token", None)
            st.rerun()

    # Compact utility row: navigation shortcuts and reporting date share one line.
    game_col, chat_col, date_col = st.columns([1.0, 1.0, 1.35], vertical_alignment="center")
    with game_col:
        if st.button("🎮 Game Zone", key="open_game_zone_main", use_container_width=True):
            st.query_params["page"] = "game"; st.rerun()
    with chat_col:
        if st.button("💬 Team Chat", key="open_team_chat_main", use_container_width=True):
            st.query_params["page"] = "chat"; st.rerun()
    with date_col:
        st.markdown('<div class="dt-date-shell"><div class="dt-date-caption">Report Date</div>', unsafe_allow_html=True)
        date_value = st.date_input("Reporting date", value=datetime.today().date(), key="reporting_date_selector", label_visibility="collapsed", help="Choose the date used in report headings and downloaded files.")
        st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div id="report-form"></div><div id="campaign-insights"></div>', unsafe_allow_html=True)
    with st.expander("01  WORKSPACE SETTINGS     ·     Currency & campaign mapping", expanded=False):
        settings_left, settings_right = st.columns(2, gap="large")
        with settings_left:
            st.subheader("Currency conversion · USD to KWD")
            use_manual_rate = st.checkbox(
                "Use manual fallback rate instead",
                value=False,
                help="Enable this only if you need to use your company's rate or the automatic reference rate is unavailable.",
            )
            manual_factor = st.number_input(
                "Manual fallback rate (1 USD = KWD)",
                min_value=0.000001,
                value=MANUAL_FALLBACK_KWD_FACTOR,
                step=0.001,
                format="%.6f",
                disabled=not use_manual_rate,
            )
            if use_manual_rate:
                factor = float(manual_factor)
                st.warning(f"Manual fallback rate in use: 1 USD = {factor:.6f} KWD. This is not a live rate.")
                rate_source_label = "Manual fallback"
                rate_date_label = "Manually entered"
            else:
                try:
                    with st.spinner("Fetching latest published USD → KWD reference rate…"):
                        factor, rate_date_label = fetch_usd_kwd_rate()
                    rate_source_label = "Open ER API reference rate"
                    st.success(f"1 USD = {factor:.6f} KWD")
                    st.caption(f"Rate date: {rate_date_label} · Source: open.er-api.com · Cached for up to 24 hours.")
                except Exception as exc:
                    factor = float(manual_factor)
                    rate_source_label = "Manual fallback (API unavailable)"
                    rate_date_label = "Manually entered"
                    st.error("Could not fetch the exchange rate. The app is using the clearly labelled manual fallback below.")
                    st.warning(f"Fallback in use: 1 USD = {factor:.6f} KWD. Check your connection and verify this rate before using cost totals.")
                    st.caption(f"Technical detail: {type(exc).__name__}: {exc}")
        with settings_right:
            st.subheader("Campaign mapping")
            mapping_upload = st.file_uploader(
                "Optional campaign mapping file", type=["xlsx", "xls", "csv"], key="mapping_upload_settings"
            )
            st.caption("Mapping columns: Campaign, Staff, Course, Branch.")
    mappings = read_mapping_file(mapping_upload)
    st.markdown('<div class="dt-step"><span class="dt-step-num">02</span> Import campaign exports</div>', unsafe_allow_html=True)
    st.markdown("<div style='color:#a5a3b0;font-size:.82rem;margin:-3px 0 13px 35px'>Add today's file to build the report. Yesterday's file is optional for comparison.</div>", unsafe_allow_html=True)
    upload_today_col, upload_yesterday_col = st.columns(2, gap="large")
    with upload_today_col:
        with st.container(border=True):
            st.markdown('<div style="display:flex;align-items:center;gap:9px;margin-bottom:7px"><span style="color:#c6a4fa;font-size:1.2rem">▤</span><span style="font-weight:720;color:#f4effb">Today’s export</span><span style="font-size:.65rem;color:#d7baff;background:#382d47;padding:3px 7px;border-radius:20px">REQUIRED</span></div><div style="font-size:.75rem;color:#a6a1b1;margin-bottom:8px">Meta Ads · Excel workbook</div>', unsafe_allow_html=True)
            uploaded = st.file_uploader("Today's Meta Ads Excel report", type=["xlsx", "xls"], key="meta_excel", label_visibility="collapsed")
    with upload_yesterday_col:
        with st.container(border=True):
            st.markdown('<div style="display:flex;align-items:center;gap:9px;margin-bottom:7px"><span style="color:#a99abf;font-size:1.2rem">◷</span><span style="font-weight:720;color:#f4effb">Previous day</span><span style="font-size:.65rem;color:#b8b1c3;background:#34313b;padding:3px 7px;border-radius:20px">OPTIONAL</span></div><div style="font-size:.75rem;color:#a6a1b1;margin-bottom:8px">Compare leads, spend and campaign changes</div>', unsafe_allow_html=True)
            yesterday_uploaded = st.file_uploader("Yesterday's Meta Ads Excel report (optional)", type=["xlsx", "xls"], key="yesterday_meta_excel", help="Upload yesterday's export to compare leads, spend, and top-performing campaigns.", label_visibility="collapsed")
    with st.expander("02  WEEKLY INTELLIGENCE     ·     Campaign performance", expanded=False):
        st.caption("Upload a weekly Meta Ads Excel export to identify zero-result, low-lead, high-cost and best-performing campaigns. Campaign names are shown in every result table.")
        weekly_file = st.file_uploader("Weekly Meta Ads Excel report", type=["xlsx", "xls"], key="weekly_meta_excel", help="Upload an export covering the full week. If a campaign appears on multiple rows, its results and spend will be combined.")
        low_lead_limit = st.number_input("Flag campaigns with leads at or below", min_value=0, max_value=10000, value=5, step=1, key="weekly_low_lead_limit", help="Adjust this threshold to match your weekly expectations.")
        high_cpl_limit = st.number_input("Flag campaigns with CPL above (KWD)", min_value=0.0, value=3.0, step=0.25, format="%.3f", key="weekly_high_cpl_limit", help="A campaign is high-cost when its cost per result exceeds this threshold.")
        if weekly_file is not None:
            try:
                weekly_raw = pd.read_excel(weekly_file)
                weekly_cols = list(weekly_raw.columns)
                if len(weekly_cols) < 3:
                    st.error("The weekly Excel file must contain campaign, results and spend columns.")
                else:
                    weekly_norm = [normalize(x) for x in weekly_cols]
                    def weekly_find_col(predicate, fallback):
                        return next((weekly_cols[i] for i, value in enumerate(weekly_norm) if predicate(value)), weekly_cols[min(fallback, len(weekly_cols)-1)])
                    weekly_campaign_col = weekly_find_col(lambda x: "campaign" in x, 0)
                    weekly_result_col = weekly_find_col(lambda x: "result" in x and "initial" not in x, 1)
                    weekly_spend_col = weekly_find_col(lambda x: "spent" in x or "amount" in x, 2)
                    weekly_df = weekly_raw[[weekly_campaign_col, weekly_result_col, weekly_spend_col]].copy()
                    weekly_df.columns = ["Campaign", "Results", "Spent"]
                    weekly_df["Campaign"] = weekly_df["Campaign"].fillna("").astype(str).str.strip()
                    weekly_df["Results"] = pd.to_numeric(weekly_df["Results"], errors="coerce").fillna(0)
                    weekly_df["Spent"] = pd.to_numeric(weekly_df["Spent"], errors="coerce").fillna(0.0)
                    weekly_df = weekly_df[weekly_df["Campaign"] != ""]
                    weekly_df = weekly_df.groupby("Campaign", as_index=False).agg(Results=("Results", "sum"), Spent=("Spent", "sum"))
                    weekly_df["Results"] = weekly_df["Results"].round().astype(int)
                    weekly_df["Spend (KWD)"] = weekly_df["Spent"] * factor
                    weekly_df["CPL (KWD)"] = weekly_df.apply(lambda row: row["Spend (KWD)"] / row["Results"] if row["Results"] > 0 else None, axis=1)
                    weekly_assignments = weekly_df["Campaign"].apply(lambda name: infer_campaign(name, mappings))
                    weekly_df["Staff"] = weekly_assignments.apply(lambda item: item[0])
                    weekly_df["Branch"] = weekly_assignments.apply(lambda item: item[2])
                    zero_week = weekly_df[weekly_df["Results"] <= 0].copy()
                    low_week = weekly_df[(weekly_df["Results"] > 0) & (weekly_df["Results"] <= int(low_lead_limit))].copy()
                    high_week = weekly_df[(weekly_df["Results"] > 0) & (weekly_df["CPL (KWD)"] > float(high_cpl_limit))].copy()
                    best_week = weekly_df[weekly_df["Results"] > 0].sort_values(["CPL (KWD)", "Results"], ascending=[True, False]).head(10).copy()
                    wk1, wk2, wk3, wk4 = st.columns(4)
                    wk1.metric("Zero-result campaigns", f"{len(zero_week):,}")
                    wk2.metric("Low-lead campaigns", f"{len(low_week):,}")
                    wk3.metric("High-CPL campaigns", f"{len(high_week):,}")
                    wk4.metric("Campaigns analysed", f"{len(weekly_df):,}")
                    st.metric("Spend on zero-result campaigns", f"{zero_week['Spend (KWD)'].sum():,.3f} KD")
                    weekly_display_cols = ["Campaign", "Staff", "Branch", "Results", "Spent", "Spend (KWD)", "CPL (KWD)"]
                    def show_weekly_group(title, frame, empty_message):
                        st.markdown("#### " + title)
                        if frame.empty:
                            st.success(empty_message)
                        else:
                            display = frame[weekly_display_cols].copy().rename(columns={"Campaign": "Campaign name", "Results": "Leads", "Spent": "Spend (USD)"})
                            st.dataframe(display, use_container_width=True, hide_index=True)
                            safe_title = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
                            st.download_button("Download " + title.lower() + " (CSV)", frame[weekly_display_cols].to_csv(index=False).encode("utf-8-sig"), "dreamztree_" + safe_title + ".csv", "text/csv", key="weekly_download_" + safe_title)
                    show_weekly_group("Zero-result campaigns", zero_week, "No zero-result campaigns found.")
                    show_weekly_group("Low-lead campaigns", low_week, "No campaigns fall at or below this lead threshold.")
                    show_weekly_group("High-cost campaigns (CPL)", high_week, "No campaigns exceed this CPL threshold.")
                    show_weekly_group("Best-performing campaigns", best_week, "No campaigns with positive results were found.")
                    st.caption("Low-lead and high-CPL flags use your selected thresholds. Spend is converted using the app's current USD-to-KWD rate. The file is treated as a weekly total; duplicate campaign rows are combined.")
            except Exception as weekly_exc:
                st.error(f"Could not analyse the weekly Excel file: {weekly_exc}")
                st.caption("Check that the workbook contains campaign, results and amount spent columns.")
    if uploaded is None:
        st.markdown('<div class="dt-upload-note">✦ &nbsp; Your workspace is ready. Add today’s Excel export to generate the report; include the previous day for a performance comparison.</div>', unsafe_allow_html=True)
        with st.expander("03  CAMPAIGN LIBRARY     ·     Team & course mappings", expanded=False):
            st.dataframe(mappings, use_container_width=True, hide_index=True)
        st.download_button("↓  Download mapping template", mappings.to_csv(index=False).encode("utf-8-sig"), "dreamztree_campaign_mapping.csv", "text/csv")
        return
    try:
        raw = pd.read_excel(uploaded)
        original_cols = list(raw.columns)
        normalized_cols = [normalize(c) for c in original_cols]
        def find_col(predicate, fallback):
            for i, c in enumerate(normalized_cols):
                if predicate(c):
                    return original_cols[i]
            return original_cols[min(fallback, len(original_cols)-1)]
        campaign_col = find_col(lambda c: "campaign" in c, 0)
        result_col = find_col(lambda c: "result" in c and "initial" not in c, 1)
        spent_col = find_col(lambda c: "spent" in c or "amount" in c, 2)
        df = raw[[campaign_col, result_col, spent_col]].copy()
        df.columns = ["Campaign", "Results", "Spent"]
        df["Campaign"] = df["Campaign"].fillna("").astype(str)
        df["Results"] = pd.to_numeric(df["Results"], errors="coerce").fillna(0).astype(int)
        df["Spent"] = pd.to_numeric(df["Spent"], errors="coerce").fillna(0.0)

        # Preserve the complete uploaded campaign list before any lead-result filtering.
        # The workload dashboard uses this source so zero-result and other filtered rows remain visible.
        all_campaigns_df = df.copy().reset_index(drop=True)
        no_result_df = df[df["Results"] <= 0].copy().reset_index(drop=True)
        no_result_count = len(no_result_df)
        no_result_spend_usd = float(no_result_df["Spent"].sum())
        df = df[(df["Results"] > 0) & (df["Results"] <= 10000)].reset_index(drop=True)

        st.success(f"Loaded {len(df)} campaigns with {int(df['Results'].sum())} total results.")
        with st.container(border=True):
            st.markdown("### ⚠️ Campaigns with no results")
            if no_result_count:
                st.warning(
                    f"Attention: {no_result_count} campaign(s) generated zero results "
                    f"and spent ${no_result_spend_usd:,.2f} USD "
                    f"({no_result_spend_usd * factor:,.3f} KD). "
                    "These costs are excluded from the leads report but shown here for review."
                )
                nr1, nr2, nr3 = st.columns(3)
                nr1.metric("Zero-result campaigns", f"{no_result_count:,}")
                nr2.metric("Total spend · USD", f"${no_result_spend_usd:,.2f}")
                nr3.metric("Total spend · KWD", f"{no_result_spend_usd * factor:,.3f} KD")

                no_result_display = no_result_df[["Campaign", "Results", "Spent"]].copy()
                no_result_display["Cost (KWD)"] = no_result_display["Spent"] * factor
                no_result_display = no_result_display.rename(
                    columns={"Campaign": "Campaign name", "Results": "Results", "Spent": "Spend (USD)"}
                )
                no_result_display["Spend (USD)"] = no_result_display["Spend (USD)"].map(lambda v: f"${v:,.2f}")
                no_result_display["Cost (KWD)"] = no_result_display["Cost (KWD)"].map(lambda v: f"{v:,.3f} KD")
                st.dataframe(no_result_display, use_container_width=True, hide_index=True)
                st.download_button(
                    "Download no-result campaign list (CSV)",
                    no_result_df.assign(**{"Cost_KWD": no_result_df["Spent"] * factor})[
                        ["Campaign", "Results", "Spent", "Cost_KWD"]
                    ].to_csv(index=False).encode("utf-8-sig"),
                    f"dreamztree_no_result_campaigns_{date_value.strftime('%Y%m%d')}.csv",
                    "text/csv",
                )
            else:
                st.success("No campaigns with zero results were found in this export.")
        st.subheader("2. Review campaign assignments")
        assignments = []
        for _, r in df.iterrows():
            staff, course, branch, status = infer_campaign(r["Campaign"], mappings)
            assignments.append({"Campaign": r["Campaign"], "Results": int(r["Results"]), "Spent": float(r["Spent"]), "Staff": staff, "Course": course, "Branch": branch, "Status": status})
        assigned = pd.DataFrame(assignments)
        # A campaign can be included in branch/staff totals when Staff and Branch are known.
        # A missing Course is labelled "Unclassified course" in the report instead of excluding leads.
        initial_unresolved = assigned[(assigned["Staff"].astype(str).str.strip() == "") | (assigned["Branch"].astype(str).str.strip() == "") | (assigned["Course"].astype(str).str.strip() == "")]
        if not initial_unresolved.empty:
            st.warning(f"{len(initial_unresolved)} campaign(s) need review. Campaigns with Staff and Branch identified can still be included; missing courses will appear as 'Unclassified course'.")
            st.dataframe(initial_unresolved, use_container_width=True, hide_index=True)
        edited = st.data_editor(
            assigned,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Status": st.column_config.TextColumn("Mapping status", disabled=True),
                "Results": st.column_config.NumberColumn("Results", disabled=True),
                "Spent": st.column_config.NumberColumn("Amount spent", disabled=True, format="%.2f"),
            },
            num_rows="fixed",
            key="assignments_editor",
        )
        st.markdown('<div id="executive-overview"></div>', unsafe_allow_html=True)
        st.divider()
        with st.expander("Executive marketing intelligence", expanded=True):
            render_intelligence_dashboard(edited, factor, date_value)
        unresolved = edited[(edited["Staff"].astype(str).str.strip() == "") | (edited["Course"].astype(str).str.strip() == "") | (edited["Branch"].astype(str).str.strip() == "")]
        if not unresolved.empty:
            can_include = unresolved[(unresolved["Staff"].astype(str).str.strip() != "") & (unresolved["Branch"].astype(str).str.strip() != "")]
            needs_staff_branch = len(unresolved) - len(can_include)
            st.warning(f"{len(can_include)} campaign(s) with Staff and Branch identified can be included despite a missing course. {needs_staff_branch} campaign(s) still need Staff or Branch review.")
        # Complete campaign dashboard: build from every nonblank campaign row in the uploaded sheet,
        # not from the positive-results subset used by the lead report.
        st.markdown("### Campaign workload · Branch-wise and staff-wise")
        st.caption("Complete campaign inventory from the uploaded Excel sheet, including zero-result, zero-spend, and unmapped campaigns. Counts are source rows; repeated campaign names are not silently deduplicated.")

        campaign_view_rows = []
        for _source_index, _source_row in all_campaigns_df.iterrows():
            _campaign_name = str(_source_row.get("Campaign", "") or "").strip()
            if not _campaign_name:
                continue
            _staff, _course, _branch, _status = infer_campaign(_campaign_name, mappings)
            campaign_view_rows.append({
                "Campaign": _campaign_name,
                "Results": int(_source_row.get("Results", 0) or 0),
                "Spent": float(_source_row.get("Spent", 0) or 0),
                "Staff": str(_staff or "").strip() or "Unassigned",
                "Course": str(_course or "").strip() or "Unclassified course",
                "Branch": str(_branch or "").strip() or "Unassigned",
                "Mapping status": str(_status or ""),
                "Source row": int(_source_index) + 1,
            })
        campaign_view = pd.DataFrame(campaign_view_rows, columns=[
            "Campaign", "Results", "Spent", "Staff", "Course", "Branch", "Mapping status", "Source row"
        ])
        if not campaign_view.empty:
            campaign_view["Dashboard branch"] = campaign_view["Branch"].replace(
                {"Mangaf": "Kuwait", "Salmiya": "Kuwait"}
            )
        else:
            campaign_view["Dashboard branch"] = pd.Series(dtype=str)

        if campaign_view.empty:
            st.info("No nonblank campaign names were found in the uploaded sheet.")
        else:
            st.metric("Campaign rows in uploaded sheet", f"{len(campaign_view):,}")
            st.caption(
                f"Included: {int((campaign_view['Results'] <= 0).sum()):,} zero-result rows · "
                f"{int((campaign_view['Spent'] <= 0).sum()):,} zero-spend rows · "
                f"{int((campaign_view['Staff'] == 'Unassigned').sum()):,} unassigned staff · "
                f"{int((campaign_view['Branch'] == 'Unassigned').sum()):,} unassigned branches."
            )
            # Dedicated exception queue: retain campaigns with any unresolved field.
            _unmapped_mask = (
                campaign_view["Staff"].eq("Unassigned")
                | campaign_view["Course"].eq("Unclassified course")
                | campaign_view["Branch"].eq("Unassigned")
            )
            unmapped_details = campaign_view.loc[_unmapped_mask].copy()
            if not unmapped_details.empty:
                def _missing_mapping_fields(row):
                    missing = []
                    if row["Staff"] == "Unassigned": missing.append("Staff")
                    if row["Course"] == "Unclassified course": missing.append("Course")
                    if row["Branch"] == "Unassigned": missing.append("Branch")
                    return ", ".join(missing)
                unmapped_details["Unmapped fields"] = unmapped_details.apply(_missing_mapping_fields, axis=1)
            with st.expander(f"⚠️ Unmapped campaign details · {len(unmapped_details):,} need attention", expanded=not unmapped_details.empty):
                st.caption("Every campaign with at least one unidentified field is listed here. Campaign names, results and spend are retained even when all three mapping fields are unknown.")
                if unmapped_details.empty:
                    st.success("All campaign rows have Staff, Course and Branch mapped.")
                else:
                    _unmapped_cols = ["Campaign", "Unmapped fields", "Staff", "Course", "Branch", "Results", "Spent", "Mapping status", "Source row"]
                    _unmapped_display = unmapped_details[_unmapped_cols].rename(columns={"Campaign": "Campaign name", "Spent": "Spend (USD)"})
                    st.dataframe(_unmapped_display, use_container_width=True, hide_index=True)
                    st.download_button("Download unmapped campaign details (CSV)", _unmapped_display.to_csv(index=False).encode("utf-8-sig"), f"dreamztree_unmapped_campaigns_{date_value.strftime('%Y%m%d')}.csv", "text/csv", key="campaign_dashboard_download_unmapped")

            branch_totals = (
                campaign_view.groupby("Dashboard branch", dropna=False)
                .agg(Campaigns=("Campaign", "size"), Leads=("Results", "sum"), Spend_USD=("Spent", "sum"))
                .sort_values(["Campaigns", "Dashboard branch"], ascending=[False, True])
                .reset_index()
            )
            st.markdown("#### Campaigns by branch")
            st.dataframe(branch_totals.rename(columns={"Dashboard branch": "Branch", "Spend_USD": "Spend (USD)"}), use_container_width=True, hide_index=True)

            _branches = sorted(campaign_view["Dashboard branch"].dropna().unique().tolist())
            _selected_branch = st.selectbox("Branch", _branches, key="campaign_dashboard_branch")
            _branch_data = campaign_view[campaign_view["Dashboard branch"] == _selected_branch].copy()

            _staff_summary = (
                _branch_data.groupby("Staff", dropna=False)
                .agg(Campaigns=("Campaign", "size"), Courses=("Course", "nunique"), Leads=("Results", "sum"), Spend_USD=("Spent", "sum"))
                .sort_values(["Campaigns", "Staff"], ascending=[False, True])
                .reset_index()
            )
            st.markdown("#### Staff workload · " + _selected_branch)
            st.dataframe(_staff_summary.rename(columns={"Spend_USD": "Spend (USD)"}), use_container_width=True, hide_index=True)

            _staffs = sorted(_branch_data["Staff"].dropna().unique().tolist())
            _selected_staff = st.selectbox("Staff member", _staffs, key="campaign_dashboard_staff")
            _staff_data = _branch_data[_branch_data["Staff"] == _selected_staff].copy()
            _course_summary = (
                _staff_data.groupby("Course", dropna=False)
                .agg(Campaigns=("Campaign", "size"), Leads=("Results", "sum"), Spend_USD=("Spent", "sum"))
                .sort_values(["Campaigns", "Course"], ascending=[False, True])
                .reset_index()
            )
            st.markdown("#### Course breakdown · " + _selected_staff)
            st.dataframe(_course_summary.rename(columns={"Spend_USD": "Spend (USD)"}), use_container_width=True, hide_index=True)

            _selected_course = st.selectbox(
                "Course",
                ["All courses"] + sorted(_staff_data["Course"].dropna().unique().tolist()),
                key="campaign_dashboard_course",
            )
            _detail = _staff_data if _selected_course == "All courses" else _staff_data[_staff_data["Course"] == _selected_course]
            _detail_cols = ["Campaign", "Results", "Spent", "Staff", "Course", "Branch", "Mapping status", "Source row"]
            _detail_display = _detail[_detail_cols].rename(
                columns={"Campaign": "Campaign name", "Results": "Results", "Spent": "Spend (USD)"}
            ).sort_values(["Course", "Campaign name", "Source row"])
            st.markdown("#### Complete campaign details")
            st.caption(f"Showing {len(_detail_display):,} campaign row(s) for {_selected_staff} · {_selected_branch}.")
            st.dataframe(_detail_display, use_container_width=True, hide_index=True)
            st.download_button(
                "Download this campaign view (CSV)",
                _detail_display.to_csv(index=False).encode("utf-8-sig"),
                "dreamztree_campaign_workload.csv",
                "text/csv",
                key="campaign_dashboard_download",
            )

            st.markdown("#### All campaigns · uploaded sheet")
            _all_cols = ["Campaign", "Results", "Spent", "Staff", "Course", "Branch", "Mapping status", "Source row"]
            _all_display = campaign_view[_all_cols].sort_values(
                ["Branch", "Staff", "Course", "Campaign", "Source row"]
            ).rename(
                columns={"Campaign": "Campaign name", "Results": "Results", "Spent": "Spend (USD)"}
            )
            st.dataframe(_all_display, use_container_width=True, hide_index=True)
            st.download_button(
                "Download ALL campaigns from uploaded sheet (CSV)",
                _all_display.to_csv(index=False).encode("utf-8-sig"),
                f"dreamztree_all_campaigns_{date_value.strftime('%Y%m%d')}.csv",
                "text/csv",
                key="campaign_dashboard_download_all",
            )
            st.caption("This inventory is built from the original uploaded rows before the lead-report filters. Zero-result and unmapped campaigns remain listed. Mangaf and Salmiya are grouped under Kuwait in the branch view; original branch values are retained in the detailed export.")

        if st.button("Generate report", type="primary"):
            # Include every positive-result campaign, including brand-new campaigns
            # whose staff/branch cannot yet be inferred. Unknown campaigns are listed
            # separately instead of being silently dropped from the report totals.
            all_campaigns = edited.copy()
            all_campaigns["Staff"] = all_campaigns["Staff"].fillna("").astype(str).str.strip()
            all_campaigns["Branch"] = all_campaigns["Branch"].fillna("").astype(str).str.strip()
            all_campaigns["Course"] = all_campaigns["Course"].fillna("").astype(str).str.strip()
            all_campaigns["Course"] = all_campaigns["Course"].replace("", "Unclassified course")
            # Any course label containing "Hiring" is a hiring outcome
            # (for example Hiring, Medical Hiring, Coordinator Hiring, or Hiring GDA).
            # Keep these results separate from Meta lead totals, but report them by staff.
            _is_hiring_campaign = all_campaigns["Course"].str.contains(r"\bhiring\b", case=False, na=False)
            hiring_campaigns = all_campaigns[_is_hiring_campaign].copy()
            lead_campaigns = all_campaigns[~_is_hiring_campaign].copy()

            assigned = lead_campaigns[
                (lead_campaigns["Staff"] != "") & (lead_campaigns["Branch"] != "")
            ].copy()
            unassigned = lead_campaigns[
                (lead_campaigns["Staff"] == "") | (lead_campaigns["Branch"] == "")
            ].copy()
            grouped = assigned.groupby(["Branch", "Staff", "Course"], sort=False).agg(
                Results=("Results", "sum"), Spent=("Spent", "sum")
            ).reset_index()
            lines = [f"*📋 Leads Count  ·  {date_value.strftime('%d/%m/%Y')}*", ""]
            _report_branches = list(dict.fromkeys(BRANCH_ORDER + grouped["Branch"].dropna().astype(str).tolist() + hiring_campaigns["Branch"].dropna().astype(str).tolist()))
            for branch in _report_branches:
                bd = grouped[grouped["Branch"] == branch]
                branch_hiring_rows = hiring_campaigns[hiring_campaigns["Branch"].astype(str).str.strip() == str(branch).strip()]
                branch_all_rows = all_campaigns[all_campaigns["Branch"].astype(str).str.strip() == str(branch).strip()]
                if bd.empty and branch_hiring_rows.empty:
                    continue
                # Branch cost includes all ads in that branch, including hiring ads.
                branch_spent = pd.to_numeric(branch_all_rows["Spent"], errors="coerce").fillna(0).sum()
                branch_hiring_results = int(pd.to_numeric(branch_hiring_rows["Results"], errors="coerce").fillna(0).sum())
                lines.extend([f"*{branch}*  —  Cost: {round(branch_spent * factor, 2)} KD", "——————————"])
                if not bd.empty:
                    staff_order = STAFF_ORDER.get(branch, [])
                    extras = [s for s in bd["Staff"].unique() if s not in staff_order]
                    for staff in staff_order + extras:
                        for _, rr in bd[bd["Staff"] == staff].sort_values("Results", ascending=False).iterrows():
                            lines.append(f"{rr['Staff']}  -  {rr['Course']}  -  {int(rr['Results'])}")
                if branch_hiring_results:
                    lines.append(f"Hiring Results  -  {branch_hiring_results} (separate from leads)")
                lines.append("")
            if not unassigned.empty:
                unassigned_spend = float(unassigned["Spent"].sum())
                lines.extend(["*New / Unassigned Campaigns*  —  Cost: "
                              f"{round(unassigned_spend * factor, 2)} KD", "——————————"])
                for _, rr in unassigned.sort_values("Results", ascending=False).iterrows():
                    lines.append(
                        f"{rr['Campaign']}  -  {int(rr['Results'])} Leads  -  "
                        f"{round(float(rr['Spent']) * factor, 3)} KD"
                    )
                lines.append("")
            # Grand totals cover all campaigns, not just those with inferred assignments.
            grand_leads = int(pd.to_numeric(lead_campaigns["Results"], errors="coerce").fillna(0).sum())
            grand_spent = float(pd.to_numeric(all_campaigns["Spent"], errors="coerce").fillna(0).sum())
            # Use the same branch-to-market mapping for hiring as for leads.
            # This supports multiple Kuwait branches (including Abu Halifa) and
            # avoids assuming that every branch name is itself a market name.
            _branch_market_alias = {
                "mangaf": "Kuwait", "salmiya": "Kuwait", "abu halifa": "Kuwait",
                "abu khalifa": "Kuwait", "kuwait": "Kuwait",
                "bahrain": "Bahrain", "gufool": "Bahrain", "manama": "Bahrain",
                "al gufool": "Bahrain",
                "kerala": "Kerala", "konni": "Kerala", "kochi": "Kerala",
                "malappuram": "Kerala", "trivandrum": "Kerala",
            }
            _hiring_market_defaults = {"Kuwait": 0, "Bahrain": 0, "Kerala": 0}
            for _, _hire_row in hiring_campaigns.iterrows():
                _hire_branch = str(_hire_row.get("Branch", "")).strip().lower()
                _hire_market = _branch_market_alias.get(_hire_branch)
                if _hire_market is None:
                    continue
                _hiring_market_defaults[_hire_market] += int(
                    pd.to_numeric(pd.Series([_hire_row.get("Results", 0)]), errors="coerce").fillna(0).iloc[0]
                )
            # Show hiring outcomes separately, including the responsible staff member.
            hiring_assigned = hiring_campaigns[
                (hiring_campaigns["Staff"] != "") & (hiring_campaigns["Branch"] != "")
            ].copy()
            hiring_unassigned = hiring_campaigns[
                (hiring_campaigns["Staff"] == "") | (hiring_campaigns["Branch"] == "")
            ].copy()
            hiring_grouped = hiring_assigned.groupby(
                ["Branch", "Staff", "Course"], sort=False
            ).agg(Results=("Results", "sum")).reset_index()
            lines.extend(["", "*👥 Hiring Results by Staff*", ""])
            for branch in BRANCH_ORDER + [b for b in hiring_grouped["Branch"].unique() if b not in BRANCH_ORDER]:
                branch_hiring = hiring_grouped[hiring_grouped["Branch"] == branch]
                if branch_hiring.empty:
                    continue
                lines.extend([f"*{branch} — Hiring*", "——————————"])
                for _, hire_row in branch_hiring.sort_values("Results", ascending=False).iterrows():
                    lines.append(
                        f"{hire_row['Staff']}  -  {hire_row['Course']}  -  {int(hire_row['Results'])} Hiring"
                    )
                lines.append("")
            if not hiring_unassigned.empty:
                lines.extend(["*Unassigned Hiring Campaigns*", "——————————"])
                for _, hire_row in hiring_unassigned.iterrows():
                    lines.append(
                        f"{hire_row['Campaign']}  -  {int(hire_row['Results'])} Hiring"
                    )
                lines.append("")
            lines.extend(["——————————", f"*🏆 Grand Total  —  {grand_leads} Leads  |  Total Hiring: {int(pd.to_numeric(hiring_campaigns['Results'], errors='coerce').fillna(0).sum())}  |  Total Cost: {round(grand_spent * factor, 2)} KD*"])
            report = "\n".join(lines)
            # Persist this upload in session state so AI tools remain available after reruns.
            st.session_state["_dt_ai_report_context"] = {
                "date": date_value.strftime("%d/%m/%Y"),
                "upload_fingerprint": hashlib.sha256(uploaded.getvalue()).hexdigest(),
                "campaigns": lead_campaigns[["Campaign", "Results", "Spent", "Staff", "Course", "Branch"]].to_dict("records"),
                "hiring_campaigns": hiring_campaigns[["Campaign", "Results", "Staff", "Course", "Branch"]].to_dict("records"),
                "factor": float(factor),
                "yesterday": None,
            }
            if yesterday_uploaded is not None:
                try:
                    _hist_frame = load_campaign_report(yesterday_uploaded, mappings)
                    st.session_state["_dt_ai_report_context"]["yesterday"] = {
                        "leads": int(_hist_frame["Results"].sum()) if not _hist_frame.empty else 0,
                        "spend_kwd": float(_hist_frame["Spent"].sum()) * float(factor) if not _hist_frame.empty else 0.0,
                    }
                except Exception:
                    pass
            st.subheader("3. Generated report")
            st.code(report, language=None)
            st.markdown("### Daily Lead Generation Report")
            st.caption("Lead and spend figures are calculated from the Meta export. Enter hiring outcomes separately because they are not supplied by Meta Ads.")
            _market_alias = {
                "mangaf":"Kuwait","salmiya":"Kuwait","abu halifa":"Kuwait","abu khalifa":"Kuwait","kuwait":"Kuwait",
                "bahrain":"Bahrain","gufool":"Bahrain","manama":"Bahrain","al gufool":"Bahrain",
                "kerala":"Kerala","konni":"Kerala","kochi":"Kerala","malappuram":"Kerala","trivandrum":"Kerala"
            }
            _market_data = {"Kuwait":{"leads":0,"spend":0.0},"Bahrain":{"leads":0,"spend":0.0},"Kerala":{"leads":0,"spend":0.0}}
            for _,_rpt_row in all_campaigns.iterrows():
                _m = _market_alias.get(str(_rpt_row.get("Branch","")).strip().lower(),"Unassigned")
                if _m not in _market_data: _market_data[_m]={"leads":0,"spend":0.0}
                if not re.search(r"\bhiring\b", str(_rpt_row.get("Course", "")), flags=re.IGNORECASE):
                    _market_data[_m]["leads"] += int(float(_rpt_row.get("Results",0) or 0))
                # Hiring campaign spend remains part of the market's ad spend.
                _market_data[_m]["spend"] += float(_rpt_row.get("Spent",0) or 0)*float(factor)
            _market_names=["Kuwait","Bahrain","Kerala"]+(["Unassigned"] if "Unassigned" in _market_data else [])
            _market_rows=[(n,_market_data[n]["leads"],_market_data[n]["spend"]) for n in _market_names]

            # Hiring is a separate operational metric entered by market. It is
            # deliberately never added to Meta Ads lead results or ad spend.
            st.markdown("#### Enter hiring figures (separate from leads)")
            _hc=st.columns(3); _hiring={}
            for _i,_name in enumerate(["Kuwait","Bahrain","Kerala"]):
                with _hc[_i]:
                    _default_hiring = int(_hiring_market_defaults.get(_name, 0))
                    _hiring[_name]=st.number_input(
                        f"{_name} hiring count", min_value=0, step=1, value=_default_hiring,
                        key=f"dt_daily_hiring_v2_{_name.lower()}",
                        help="Pre-filled from campaigns whose course name contains 'Hiring'. Staff-level results are shown separately in the generated report. Hiring is never added to Meta Ads leads."
                    )

            _branch_rows=[]
            for _name in ["Mangaf","Salmiya"]:
                _num=int(pd.to_numeric(
                    lead_campaigns.loc[
                        lead_campaigns["Branch"].astype(str).str.strip().str.lower()==_name.lower(),
                        "Results"
                    ], errors="coerce"
                ).fillna(0).sum())
                _branch_rows.append((_name,_num))

            # Reconcile the report's market rows against the all-campaign grand
            # totals before creating downloadable files. Unassigned campaigns
            # remain visible as their own row instead of disappearing.
            _market_leads_total=sum(int(row[1]) for row in _market_rows)
            _market_spend_total=sum(float(row[2]) for row in _market_rows)
            if _market_leads_total != grand_leads or abs(_market_spend_total-grand_spent*factor) > 0.01:
                st.error("The market breakdown does not reconcile with the overall totals. Check campaign branch assignments before downloading.")
                st.stop()

            _report_preview_rows=[
                {"Market":name,"Leads":int(leads),"Hiring":int(_hiring.get(name,0)),"Ad Spend":f"{float(spend):.3f} KD"}
                for name,leads,spend in _market_rows
            ]
            _report_preview_rows.append({
                "Market":"Total",
                "Leads":grand_leads,
                "Hiring":sum(int(v) for v in _hiring.values()),
                "Ad Spend":f"{grand_spent*factor:.3f} KD"
            })
            st.markdown("#### Report preview")
            st.dataframe(pd.DataFrame(_report_preview_rows), use_container_width=True, hide_index=True)
            st.caption("Total Leads and Hiring are separate totals. Hiring is not included in the lead count.")
            _word_bytes,_pdf_bytes=build_daily_report_files(
                date_value, grand_leads, grand_spent*factor, _market_rows, _hiring, _branch_rows
            )
            _dl1,_dl2=st.columns(2)
            with _dl1:
                st.download_button("Download Daily Report (.docx)",_word_bytes,f"dreamztree_daily_leads_{date_value.strftime('%Y%m%d')}.docx","application/vnd.openxmlformats-officedocument.wordprocessingml.document",use_container_width=True)
            with _dl2:
                st.download_button("Download Daily Report (.pdf)",_pdf_bytes,f"dreamztree_daily_leads_{date_value.strftime('%Y%m%d')}.pdf","application/pdf",use_container_width=True)
            st.download_button("Download report (.txt)", report.encode("utf-8"), f"dreamztree_leads_{date_value.strftime('%Y%m%d')}.txt", "text/plain")
            st.download_button("Download reviewed mappings (.csv)", edited[["Campaign", "Staff", "Course", "Branch"]].to_csv(index=False).encode("utf-8-sig"), "dreamztree_campaign_mapping_updated.csv", "text/csv")
            st.caption(f"{len(unresolved)} campaign(s) require review if left incomplete.")
            st.caption(f"Exchange rate used: 1 USD = {factor:.6f} KWD · {rate_source_label} · Rate date: {rate_date_label}.")

            # Optional day-over-day comparison. Yesterday is processed with the same campaign
            # filters and mapping rules; today's figures use the reviewed assignments above.
            st.divider()
            st.subheader("Yesterday vs today")
            if yesterday_uploaded is None:
                st.info("Upload yesterday's Meta Ads Excel report above to compare lead volume, cost, and the highest-lead campaign.")
            else:
                try:
                    yesterday_assigned = load_campaign_report(yesterday_uploaded, mappings)
                    yesterday_valid, yesterday_leads, yesterday_cost, yesterday_top = summarize_campaign_performance(
                        yesterday_assigned, factor
                    )
                    today_valid, today_leads, today_cost, today_top = summarize_campaign_performance(
                        edited, factor
                    )

                    if yesterday_valid.empty:
                        st.warning("Yesterday's file did not contain campaigns with both Staff and Branch identified. Review its mapping before comparing.")
                    else:
                        lead_delta = today_leads - yesterday_leads
                        cost_delta = today_cost - yesterday_cost
                        lead_pct = (lead_delta / yesterday_leads * 100) if yesterday_leads else None
                        cost_pct = (cost_delta / yesterday_cost * 100) if yesterday_cost else None

                        st.markdown(
                            "### Exact daily totals",
                        )
                        st.caption("These are the actual totals for each uploaded day, not just the difference.")
                        day1, day2, day3, day4 = st.columns(4, gap="medium")
                        day1.metric("Yesterday · Leads", f"{yesterday_leads:,}")
                        day2.metric("Today · Leads", f"{today_leads:,}", f"{lead_delta:+,} leads")
                        day3.metric("Yesterday · Cost", f"{yesterday_cost:,.3f} KD")
                        day4.metric("Today · Cost", f"{today_cost:,.3f} KD", f"{cost_delta:+.3f} KD")

                        change1, change2 = st.columns(2, gap="medium")
                        change1.metric(
                            "Lead change",
                            f"{lead_delta:+,} leads",
                            f"{lead_pct:+.1f}% vs yesterday" if lead_pct is not None else "Yesterday total is zero",
                            delta_color="normal",
                        )
                        change2.metric(
                            "Cost change",
                            f"{cost_delta:+.3f} KD",
                            f"{cost_pct:+.1f}% vs yesterday" if cost_pct is not None else "Yesterday cost is zero",
                            delta_color="inverse",
                        )

                        if lead_delta > 0 and cost_delta < 0:
                            st.success("Good result: you generated more leads while spending less.")
                        elif lead_delta > 0 and cost_delta > 0:
                            st.info("Lead volume increased, but ad spend also increased. Check whether the extra leads justify the extra cost.")
                        elif lead_delta < 0 and cost_delta < 0:
                            st.warning("Both leads and spend decreased. Check whether the lower spend explains the lead drop.")
                        elif lead_delta < 0 and cost_delta > 0:
                            st.error("Attention: leads decreased while spend increased. Review campaign targeting, creative, and budgets.")
                        else:
                            st.info("Lead volume and spend are broadly unchanged. Review the campaign-level table below.")

                        top_left, top_right = st.columns(2, gap="large")
                        with top_left:
                            st.markdown("#### 🏆 Best campaign yesterday")
                            st.write(f"**{yesterday_top['Campaign']}**")
                            st.caption(
                                f"{int(yesterday_top['Results']):,} leads · "
                                f"{float(yesterday_top['Cost_KWD']):.3f} KD spend · "
                                f"{yesterday_top['Branch']} · {yesterday_top['Staff']}"
                            )
                        with top_right:
                            st.markdown("#### 🏆 Best campaign today")
                            if today_top is not None:
                                st.write(f"**{today_top['Campaign']}**")
                                st.caption(
                                    f"{int(today_top['Results']):,} leads · "
                                    f"{float(today_top['Cost_KWD']):.3f} KD spend · "
                                    f"{today_top['Branch']} · {today_top['Staff']}"
                                )
                            else:
                                st.write("No campaigns today have both Staff and Branch assigned.")

                        # Side-by-side campaign comparison makes day-over-day movement explicit.
                        def campaign_rollup(summary, prefix):
                            if summary.empty:
                                return pd.DataFrame(columns=["Campaign", f"{prefix} leads", f"{prefix} cost (KD)"])
                            return summary.groupby("Campaign", as_index=False).agg(
                                **{
                                    f"{prefix} leads": ("Results", "sum"),
                                    f"{prefix} cost (KD)": ("Cost_KWD", "sum"),
                                }
                            )

                        yesterday_rollup = campaign_rollup(yesterday_valid, "Yesterday")
                        today_rollup = campaign_rollup(today_valid, "Today")
                        campaign_compare = yesterday_rollup.merge(today_rollup, on="Campaign", how="outer").fillna(0)
                        if not campaign_compare.empty:
                            campaign_compare["Lead change"] = (
                                campaign_compare["Today leads"] - campaign_compare["Yesterday leads"]
                            ).astype(int)
                            campaign_compare["Cost change (KD)"] = (
                                campaign_compare["Today cost (KD)"] - campaign_compare["Yesterday cost (KD)"]
                            ).round(3)
                            campaign_compare = campaign_compare.sort_values(
                                ["Today leads", "Yesterday leads"], ascending=False
                            )
                            st.markdown("#### Exact leads and cost by campaign — yesterday vs today")
                            st.caption("Positive lead change means more leads today. Negative cost change means less money spent today.")
                            st.dataframe(
                                campaign_compare,
                                use_container_width=True,
                                hide_index=True,
                                column_config={
                                    "Yesterday leads": st.column_config.NumberColumn(format="%d"),
                                    "Today leads": st.column_config.NumberColumn(format="%d"),
                                    "Lead change": st.column_config.NumberColumn(format="%+d"),
                                    "Yesterday cost (KD)": st.column_config.NumberColumn(format="%.3f KD"),
                                    "Today cost (KD)": st.column_config.NumberColumn(format="%.3f KD"),
                                    "Cost change (KD)": st.column_config.NumberColumn(format="%+.3f KD"),
                                },
                            )
                            st.download_button(
                                "Download comparison CSV",
                                campaign_compare.to_csv(index=False).encode("utf-8-sig"),
                                f"dreamztree_campaign_comparison_{date_value.strftime('%Y%m%d')}.csv",
                                "text/csv",
                            )
                        st.caption(
                            "For a fair comparison, both uploads should cover one full day each. "
                            "Campaigns are included only when Staff and Branch are identified. "
                            "Zero-result campaigns are shown in the separate no-result section."
                        )
                except Exception as compare_exc:
                    st.error(f"Could not compare yesterday's report: {compare_exc}")
                    st.caption("Check that both files use the same Meta Ads export format and that the mapping is reviewed.")
        # Persistent AI workspace: rendered outside the Generate report button branch.
        ai_context = st.session_state.get("_dt_ai_report_context")
        if ai_context and ai_context.get("upload_fingerprint") == hashlib.sha256(uploaded.getvalue()).hexdigest():
            st.divider()
            st.subheader("✦ AI Marketing Intelligence")
            st.caption("Python calculates all figures. AI interprets the verified report data; no budgets are changed automatically.")
            ai_campaigns = pd.DataFrame(ai_context.get("campaigns", []))
            if not ai_campaigns.empty:
                ai_metrics = build_ai_metrics(ai_campaigns, float(ai_context.get("factor", 1.0)))
                ai_metrics["hiring"] = ai_context.get("hiring_campaigns", [])
                with st.container(border=True):
                    st.markdown("#### Smart alerts")
                    for alert in rule_based_insights(ai_metrics):
                        if alert["level"] == "high": st.error(alert["text"])
                        elif alert["level"] == "medium": st.warning(alert["text"])
                        else: st.info(alert["text"])
                with st.container(border=True):
                    st.markdown("#### Branch performance intelligence")
                    if ai_metrics["branches"]:
                        st.dataframe(pd.DataFrame(ai_metrics["branches"]), use_container_width=True, hide_index=True)
                    else:
                        st.info("Branch comparisons will appear when campaigns have recognised branch assignments.")
                with st.container(border=True):
                    st.markdown("#### Budget recommendations")
                    if ai_metrics["budget_recommendations"]:
                        st.dataframe(pd.DataFrame(ai_metrics["budget_recommendations"]), use_container_width=True, hide_index=True)
                    else:
                        st.info("No clear budget recommendation from this upload. More campaign history and lead-quality data would improve decisions.")
                    st.caption("Suggestions use relative cost-per-lead comparisons. Validate lead quality before changing budgets.")
                with st.container(border=True):
                    st.markdown("#### Lead forecasting & historical trend")
                    historical_files = st.file_uploader(
                        "Optional: upload previous daily Meta exports for trend analysis",
                        type=["xlsx", "xls"], accept_multiple_files=True, key="dt_ai_historical_exports",
                        help="Upload one Excel export per day. These files are used only for this session's trend calculations."
                    )
                    historical_daily = []
                    for hist_file in historical_files or []:
                        try:
                            hist_raw = pd.read_excel(hist_file)
                            hist_cols = list(hist_raw.columns)
                            hist_norm = [normalize(x) for x in hist_cols]
                            def _hist_col(pred, fallback):
                                return next((hist_cols[i] for i, value in enumerate(hist_norm) if pred(value)), hist_cols[min(fallback, len(hist_cols)-1)])
                            hc = _hist_col(lambda x: "campaign" in x, 0)
                            hr = _hist_col(lambda x: "result" in x and "initial" not in x, 1)
                            hs = _hist_col(lambda x: "spent" in x or "amount" in x, 2)
                            historical_daily.append({
                                "file": hist_file.name,
                                "leads": int(pd.to_numeric(hist_raw[hr], errors="coerce").fillna(0).sum()),
                                "spend_kwd": float(pd.to_numeric(hist_raw[hs], errors="coerce").fillna(0).sum()) * float(ai_context.get("factor", 1.0)),
                            })
                        except Exception as hist_exc:
                            st.warning(f"Could not read historical file {hist_file.name}: {hist_exc}")
                    yesterday_data = ai_context.get("yesterday")
                    daily_series = list(historical_daily)
                    if yesterday_data:
                        daily_series.append({"file": "Yesterday's upload", **yesterday_data})
                    daily_series.append({"file": "Today's upload", "leads": ai_metrics["totals"]["leads"], "spend_kwd": ai_metrics["totals"]["spend_kwd"]})
                    average_leads = round(sum(x["leads"] for x in daily_series) / len(daily_series))
                    average_spend = sum(x["spend_kwd"] for x in daily_series) / len(daily_series)
                    forecast = {
                        "next_day_leads": int(average_leads),
                        "next_7_day_leads": int(average_leads * 7),
                        "basis": f"{len(daily_series)} uploaded day(s)",
                    }
                    fc1, fc2, fc3 = st.columns(3)
                    fc1.metric("Indicative next-day leads", f"{forecast['next_day_leads']:,}")
                    fc2.metric("Indicative 7-day leads", f"{forecast['next_7_day_leads']:,}")
                    fc3.metric("Forecast basis", forecast["basis"])
                    st.caption("This is a simple average run-rate projection, not a trained predictive model. Upload at least 7 daily exports to support a more representative weekly review.")
                    if len(daily_series) >= 7:
                        st.dataframe(pd.DataFrame(daily_series), use_container_width=True, hide_index=True)
                    ai_metrics["historical_daily_average"] = {
                        "days_uploaded": len(daily_series),
                        "average_daily_leads": average_leads,
                        "average_daily_spend_kwd": round(average_spend, 3),
                        "indicative_next_7_day_leads": forecast["next_7_day_leads"],
                    }
                ai_config = get_ai_config()
                with st.container(border=True):
                    st.markdown("#### AI analyst & management summary")
                    if ai_config:
                        st.caption(f"AI provider connected: {ai_config['provider']} · Model: {ai_config['model']}")
                    else:
                        st.caption("Local analytics active · Add a Gemini or Groq API key for AI narrative analysis")

                    # Always-visible, deterministic campaign risk panel. This is
                    # calculated from the uploaded report, not generated by AI.
                    risk_rows = []
                    risk_baseline = ai_metrics.get("median_assigned_cpl_kwd")
                    for campaign_row in ai_metrics.get("campaigns", []):
                        leads = float(campaign_row.get("Results") or 0)
                        spend_kwd = float(campaign_row.get("Cost_KWD") or 0)
                        cpl = campaign_row.get("CPL_KWD")
                        reasons = []
                        if leads <= 0 and spend_kwd > 0:
                            reasons.append("Spend recorded · zero leads")
                        elif (risk_baseline is not None and cpl is not None
                              and float(risk_baseline) > 0
                              and float(cpl) > float(risk_baseline) * 1.75):
                            reasons.append("CPL > 1.75× report median")
                        if reasons:
                            risk_rows.append({
                                "Campaign": campaign_row.get("Campaign") or "Unnamed campaign",
                                "Staff": campaign_row.get("Staff") or "Unassigned",
                                "Branch": campaign_row.get("Branch") or "Unassigned",
                                "Leads": int(leads),
                                "Spend (KD)": round(spend_kwd, 3),
                                "CPL (KD)": round(float(cpl), 3) if cpl is not None else "—",
                                "Risk": " · ".join(reasons),
                            })
                    if risk_rows:
                        st.markdown("""
                        <div style="margin:18px 0 12px;padding:16px 18px;border-radius:16px;
                          border:1px solid rgba(248,113,113,.58);
                          background:linear-gradient(110deg,rgba(127,29,29,.34),rgba(69,26,45,.24));
                          box-shadow:0 0 0 1px rgba(248,113,113,.08),0 12px 30px rgba(0,0,0,.20);">
                          <div style="font-size:11px;font-weight:900;letter-spacing:1.4px;color:#fca5a5;text-transform:uppercase;">🚨 Attention required</div>
                          <div style="font-size:22px;font-weight:850;color:#fff;margin-top:4px;">Campaigns at risk</div>
                          <div style="font-size:13px;color:#fecaca;margin-top:4px;">These campaigns need review before additional budget is allocated.</div>
                        </div>
                        """, unsafe_allow_html=True)
                        st.error(f"🚨 {len(risk_rows)} campaign(s) flagged for review")
                        st.dataframe(pd.DataFrame(risk_rows), use_container_width=True, hide_index=True)
                    else:
                        st.success("No campaigns currently meet the report's high-risk flags.")

                    if st.button("Generate AI analysis", key="dt_ai_analyse"):
                        if ai_config:
                            prompt = (
                                "You are a careful performance marketing analyst for a multi-branch training academy. "
                                "Analyse only these verified figures. Provide an executive summary, strongest and weakest signals, "
                                "branch observations, campaign risks, practical budget recommendations, and a concise management summary "
                                "for the uploaded reporting period. If historical daily averages are supplied, include a weekly management summary; otherwise label it as a single-period summary. Do not invent causes, audiences, conversions, or missing data. "
                                "Label hypotheses clearly and do not call a single-day report a weekly report.\\n\\n"
                                + json.dumps(ai_metrics, ensure_ascii=False, default=str)
                            )
                            with st.spinner("Analysing campaign performance…"):
                                try:
                                    st.session_state["_dt_ai_analysis_result"] = generate_ai_response(ai_config['api_key'], prompt, model=ai_config['model'], provider=ai_config['provider'])
                                    st.session_state["_dt_ai_analysis_is_local"] = False
                                except Exception as exc:
                                    st.session_state["_dt_ai_analysis_result"] = build_local_management_summary(ai_metrics)
                                    st.session_state["_dt_ai_analysis_is_local"] = True
                                    st.session_state["_dt_ai_analysis_error"] = str(exc)
                        else:
                            st.session_state["_dt_ai_analysis_result"] = build_local_management_summary(ai_metrics)
                            st.session_state["_dt_ai_analysis_is_local"] = True
                    if st.session_state.get("_dt_ai_analysis_error") and st.session_state.get("_dt_ai_analysis_is_local"):
                        st.warning("AI providers were unavailable, so this summary was generated locally from verified report figures.")
                        st.caption(st.session_state.pop("_dt_ai_analysis_error"))
                    if st.session_state.get("_dt_ai_analysis_result"):
                        # Premium presentation layer for the AI report. This only
                        # changes rendering; the AI output and verified calculations stay intact.
                        st.markdown(r"""
                        <style>
                        .st-key-dt_ai_analysis_panel {
                          padding:clamp(16px,2.2vw,26px)!important;
                          border:1px solid rgba(148,163,184,.22)!important;
                          border-radius:22px!important;
                          background:
                            radial-gradient(ellipse at 0% 0%,rgba(59,130,246,.10),transparent 38%),
                            radial-gradient(ellipse at 100% 0%,rgba(139,92,246,.12),transparent 42%),
                            linear-gradient(145deg,rgba(29,33,43,.96),rgba(19,22,30,.98))!important;
                          box-shadow:0 18px 48px rgba(0,0,0,.24),inset 0 1px 0 rgba(255,255,255,.045)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h1,
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h2,
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h3 {
                          color:#f8fafc!important;letter-spacing:-.025em!important;
                          margin-top:1.35rem!important;margin-bottom:.8rem!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h2 {
                          padding:12px 15px!important;border-radius:13px!important;
                          border:1px solid rgba(139,92,246,.24)!important;
                          background:linear-gradient(100deg,rgba(124,58,237,.17),rgba(59,130,246,.08))!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] ul {
                          display:grid!important;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr))!important;
                          gap:10px!important;padding-left:0!important;list-style:none!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] li {
                          list-style:none!important;margin:0!important;padding:14px 15px 14px 17px!important;
                          border:1px solid rgba(148,163,184,.17)!important;border-radius:14px!important;
                          background:linear-gradient(135deg,rgba(51,65,85,.38),rgba(30,41,59,.25))!important;
                          color:#e7edf6!important;line-height:1.6!important;
                          box-shadow:inset 3px 0 0 rgba(96,165,250,.72),0 7px 18px rgba(0,0,0,.12)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] li::marker {content:""}
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] table {
                          width:100%!important;border-collapse:separate!important;border-spacing:0!important;
                          overflow:hidden!important;border:1px solid rgba(148,163,184,.22)!important;
                          border-radius:15px!important;background:rgba(15,23,42,.38)!important;
                          box-shadow:0 12px 28px rgba(0,0,0,.16)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] thead th {
                          background:linear-gradient(100deg,rgba(91,63,153,.72),rgba(35,91,133,.65))!important;
                          color:#fff!important;font-weight:800!important;border-bottom:1px solid rgba(255,255,255,.16)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] tbody td {
                          background:rgba(30,41,59,.42)!important;color:#e8edf5!important;
                          border-bottom:1px solid rgba(148,163,184,.12)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] tbody tr:nth-child(even) td {
                          background:rgba(51,65,85,.30)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] tbody tr:hover td {
                          background:rgba(59,130,246,.13)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] p {
                          color:#d6deea!important;line-height:1.7!important;
                        }
                        /* Distinct visual treatment for campaign risks and actions. */
                        .st-key-dt_ai_analysis_panel .dt-risk-title {
                          display:inline-flex;align-items:center;gap:8px;
                          padding:8px 13px;border-radius:10px;
                          color:#fecaca!important;font-weight:900!important;
                          background:linear-gradient(100deg,rgba(127,29,29,.42),rgba(69,26,45,.25));
                          border:1px solid rgba(248,113,113,.38);
                          box-shadow:0 0 22px rgba(239,68,68,.10);
                        }
                        .st-key-dt_ai_analysis_panel .dt-action-title {
                          display:inline-flex;align-items:center;gap:8px;
                          padding:8px 13px;border-radius:10px;
                          color:#bbf7d0!important;font-weight:900!important;
                          background:linear-gradient(100deg,rgba(20,83,45,.40),rgba(6,78,59,.22));
                          border:1px solid rgba(74,222,128,.30);
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h1:has(.dt-risk-title),
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h2:has(.dt-risk-title),
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h3:has(.dt-risk-title),
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h4:has(.dt-risk-title) {
                          background:linear-gradient(100deg,rgba(127,29,29,.12),transparent)!important;
                          border-color:rgba(248,113,113,.18)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h1:has(.dt-action-title),
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h2:has(.dt-action-title),
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h3:has(.dt-action-title),
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h4:has(.dt-action-title) {
                          background:linear-gradient(100deg,rgba(20,83,45,.16),transparent)!important;
                          border-color:rgba(74,222,128,.18)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h1:has(.dt-risk-title) + ul li,
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h2:has(.dt-risk-title) + ul li,
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h3:has(.dt-risk-title) + ul li,
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h4:has(.dt-risk-title) + ul li {
                          background:linear-gradient(135deg,rgba(127,29,29,.30),rgba(69,26,45,.22))!important;
                          border-color:rgba(248,113,113,.34)!important;
                          box-shadow:inset 3px 0 0 #f87171,0 9px 22px rgba(0,0,0,.18)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h1:has(.dt-action-title) + ul li,
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h2:has(.dt-action-title) + ul li,
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h3:has(.dt-action-title) + ul li,
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] h4:has(.dt-action-title) + ul li {
                          background:linear-gradient(135deg,rgba(20,83,45,.27),rgba(6,78,59,.18))!important;
                          border-color:rgba(74,222,128,.28)!important;
                          box-shadow:inset 3px 0 0 #4ade80,0 9px 22px rgba(0,0,0,.16)!important;
                        }
                        .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] strong {color:#fff!important}
                        @media(max-width:640px) {
                          .st-key-dt_ai_analysis_panel {padding:13px!important;border-radius:16px!important}
                          .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] ul {grid-template-columns:1fr!important}
                          .st-key-dt_ai_analysis_panel [data-testid="stMarkdownContainer"] table {font-size:12px!important}
                        }
                        </style>
                        """, unsafe_allow_html=True)
                        with st.container(key="dt_ai_analysis_panel"):
                            styled_analysis = str(st.session_state["_dt_ai_analysis_result"])
                            styled_analysis = styled_analysis.replace(
                                "Campaign Risks",
                                "<span class='dt-risk-title'>🚨 Campaign Risks</span>"
                            ).replace(
                                "Practical Budget Recommendations",
                                "<span class='dt-action-title'>✓ Practical Budget Recommendations</span>"
                            )
                            st.markdown(styled_analysis, unsafe_allow_html=True)
                    # Premium, compact AI report chat presentation. Functionality remains unchanged.
                    st.markdown(r"""
                    <style>
                    .st-key-dt_ai_chat_panel {
                      border:1px solid rgba(148,163,184,.20)!important;
                      border-radius:20px!important;
                      padding:clamp(14px,2vw,22px)!important;
                      background:linear-gradient(145deg,rgba(25,29,37,.96),rgba(17,20,26,.98))!important;
                      box-shadow:0 14px 34px rgba(0,0,0,.18),inset 0 1px 0 rgba(255,255,255,.035)!important;
                    }
                    .st-key-dt_ai_chat_panel [data-testid="stMarkdownContainer"] h3 {
                      letter-spacing:-.025em!important;margin-bottom:.25rem!important;color:#f8fafc!important;
                    }
                    .st-key-dt_ai_chat_panel [data-testid="stTextInput"] input {
                      border-radius:12px!important;border:1px solid rgba(148,163,184,.24)!important;
                      background:rgba(31,36,45,.86)!important;
                    }
                    .st-key-dt_ai_chat_panel [data-testid="stButton"] button {
                      border-radius:11px!important;transition:all .16s ease!important;
                    }
                    .st-key-dt_ai_chat_answer {
                      margin-top:12px!important;padding:16px 18px!important;
                      border-radius:15px!important;border:1px solid rgba(74,222,128,.20)!important;
                      background:linear-gradient(140deg,rgba(20,83,45,.18),rgba(15,23,42,.32))!important;
                    }
                    .st-key-dt_ai_chat_answer [data-testid="stMarkdownContainer"] p,
                    .st-key-dt_ai_chat_answer [data-testid="stMarkdownContainer"] li {
                      line-height:1.65!important;color:#e2e8f0!important;
                    }
                    .st-key-dt_ai_chat_answer [data-testid="stMarkdownContainer"] h1,
                    .st-key-dt_ai_chat_answer [data-testid="stMarkdownContainer"] h2,
                    .st-key-dt_ai_chat_answer [data-testid="stMarkdownContainer"] h3 {
                      color:#f8fafc!important;letter-spacing:-.02em!important;
                    }
                    @media(max-width:640px) {
                      .st-key-dt_ai_chat_panel,.st-key-dt_ai_chat_answer {padding:12px!important;border-radius:14px!important}
                    }
                    </style>
                    """, unsafe_allow_html=True)
                    with st.container(key="dt_ai_chat_panel"):
                        st.markdown("### Report Assistant")
                        st.caption("Ask questions about leads, campaign performance, staff, branches or spending. Answers are grounded in the uploaded report.")
                        suggested_questions = [
                            ("Staff with most leads", "Which staff member generated the most leads?"),
                            ("Campaigns with no leads", "Which campaigns spent money but generated no leads?"),
                            ("Lowest CPL", "Which branch has the lowest cost per lead?"),
                            ("Total report spend", "What is the total spend and total leads?")
                        ]
                        suggestion_cols = st.columns(4)
                        for suggestion_index, (button_label, query_text) in enumerate(suggested_questions):
                            if suggestion_cols[suggestion_index].button(button_label, key=f"dt_ai_suggest_{suggestion_index}"):
                                st.session_state["dt_ai_question"] = query_text
                                st.session_state["_dt_ai_submit_question"] = True
                                st.rerun()
                        question = st.text_input("Ask about this report", key="dt_ai_question", placeholder="e.g. Who has the Spa leads?")
                        quick_submit = st.session_state.pop("_dt_ai_submit_question", False)
                        submit_question = st.button("Ask AI", key="dt_ai_ask", type="primary") or quick_submit
                        if submit_question and question.strip():
                            local_answer = answer_report_question(ai_metrics, question)
                            if local_answer:
                                st.session_state["_dt_ai_chat_answer"] = local_answer
                                st.session_state["_dt_ai_chat_is_local"] = True
                                st.session_state.pop("_dt_ai_chat_error", None)
                            elif ai_config:
                                prompt = (
                                    "You are the Dreamztree report assistant. Respond professionally and accurately, using only the data below. "
                                    "Lead with the direct answer. For questions about a course, show the matching course/campaign, staff and branch, "
                                    "verified lead count, and exact campaign name(s) as evidence. For multiple matching rows, sum Results only and show "
                                    "each row. Never invent missing data, attribution, dates, or explanations. If data is incomplete or ambiguous, state it. "
                                    "Use concise headings and bullets; avoid filler. Show calculations only when helpful. "
                                    "Keep assigned and unassigned figures clearly distinguished.\\n\\nREPORT DATA:\\n"
                                    + json.dumps(ai_metrics, ensure_ascii=False, default=str)
                                    + "\\n\\nUSER QUESTION:\\n" + question.strip()
                                )
                                with st.spinner("Reviewing report data…"):
                                    try:
                                        st.session_state["_dt_ai_chat_answer"] = generate_ai_response(ai_config['api_key'], prompt, model=ai_config['model'], provider=ai_config['provider'])
                                        st.session_state["_dt_ai_chat_is_local"] = False
                                        st.session_state.pop("_dt_ai_chat_error", None)
                                    except Exception as exc:
                                        st.session_state["_dt_ai_chat_answer"] = build_local_management_summary(ai_metrics)
                                        st.session_state["_dt_ai_chat_is_local"] = True
                                        st.session_state["_dt_ai_chat_error"] = str(exc)
                            else:
                                st.session_state["_dt_ai_chat_answer"] = (
                                    "I can calculate common report metrics locally. Try questions about staff lead totals, course leads, "
                                    "branch CPL, campaign performance, total spend, or unassigned campaigns."
                                )
                                st.session_state["_dt_ai_chat_is_local"] = True
                        if st.session_state.get("_dt_ai_chat_error") and st.session_state.get("_dt_ai_chat_is_local"):
                            st.warning("AI service unavailable. Displaying a locally calculated summary.")
                            st.caption(st.session_state.pop("_dt_ai_chat_error"))
                        if st.session_state.get("_dt_ai_chat_answer"):
                            with st.container(key="dt_ai_chat_answer"):
                                st.markdown(st.session_state["_dt_ai_chat_answer"])
                                st.caption("Verified local calculation" if st.session_state.get("_dt_ai_chat_is_local") else "AI-generated answer · Based on uploaded report")
                        if st.button("Clear AI answers", key="dt_ai_clear"):
                            for key in ["_dt_ai_analysis_result", "_dt_ai_chat_answer", "_dt_ai_analysis_error", "_dt_ai_chat_error"]:
                                st.session_state.pop(key, None)
                            st.rerun()


    except Exception as e:
        st.error(f"Could not process this Excel file: {e}")
        st.exception(e)

if __name__ == "__main__":
    main()
