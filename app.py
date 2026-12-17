import streamlit as st
from collections import Counter
import sqlite3
import os
import io
import base64
import textwrap
from datetime import datetime, timedelta, timezone
import socket
import urllib.parse
import qrcode

# ==========================================
# 1. 상수 및 기본 설정
# ==========================================
KST = timezone(timedelta(hours=9))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.path.join(BASE_DIR, 'coffee_orders.db')
BG_IMAGE_FILE = os.path.join(BASE_DIR, 'mug.jpg')
PROFILES_DIR = os.path.join(BASE_DIR, 'profiles')
os.makedirs(PROFILES_DIR, exist_ok=True)

st.set_page_config(page_title="오커무", page_icon="☕", layout="centered")

# 음료 온도 및 옵션 축약 표기 맵
TEMP_MAP = {'핫': 'H)', '아이스': 'I)'}
OPT_MAP = {
    '연하게': '-1샷',
    '샷 추가': '+1샷',
    '사이즈 업': 'UP',
    '디카페인': 'DECAF',
    '두유로 변경': '두유',
    '오트밀크로 변경': '오트밀크'
}

# ==========================================
# 2. 유틸리티 및 헬퍼 함수
# ==========================================
def get_round_prefix(round_num):
    round_int = max(1, int(round_num))
    res = ""
    while round_int > 0:
        round_int, rem = divmod(round_int - 1, 26)
        res = chr(65 + rem) + res
    return res

def queue_toast(msg, icon=":material/check_circle:"):
    st.session_state["queued_toast"] = (msg, icon)

def check_queued_toast():
    if "queued_toast" in st.session_state:
        msg, icon = st.session_state.pop("queued_toast")
        st.toast(msg, icon=icon)

@st.cache_data
def get_local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('8.8.8.8', 80))
            return s.getsockname()[0]
    except Exception:
        pass

    try:
        hostname = socket.gethostname()
        for ip in socket.gethostbyname_ex(hostname)[2]:
            if not ip.startswith('127.') and not ip.startswith('169.254.'):
                return ip
    except Exception:
        pass

    return '127.0.0.1'

@st.cache_data
def get_qr_b64(url):
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=1,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()

@st.cache_data
def get_image_b64(file_path, mtime):
    try:
        with open(file_path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except Exception:
        return None

@st.cache_data(ttl=60)
def get_profiles_map():
    mapping = {}
    if os.path.exists(PROFILES_DIR):
        try:
            for fname in os.listdir(PROFILES_DIR):
                name_part, ext = os.path.splitext(fname)
                if ext.lower().lstrip('.') in ['jpg', 'jpeg', 'png', 'webp', 'gif']:
                    mapping[name_part.strip()] = os.path.join(PROFILES_DIR, fname)
        except Exception:
            pass
    return mapping

# 프로필 뱃지 생성 (사진 또는 기본 아이콘)
@st.cache_data(ttl=60)
def get_profile_badge_html(name):
    clean_name = str(name).strip()
    p_map = get_profiles_map()
    file_path = p_map.get(clean_name)
    if file_path:
        try:
            mtime = os.path.getmtime(file_path)
            data = get_image_b64(file_path, mtime)
            if data:
                ext = os.path.splitext(file_path)[1].lower().lstrip('.')
                mime_type = "image/jpeg" if ext in ["jpg", "jpeg"] else f"image/{ext}"
                return (
                    f'<div class="profile-badge">'
                    f'<img src="data:{mime_type};base64,{data}" alt="{clean_name}">'
                    f'</div>'
                )
        except Exception:
            pass

    return (
        f'<div class="profile-badge">'
        f'<span>person</span>'
        f'</div>'
    )

def format_order_summary(row):
    base = f"{TEMP_MAP.get(row['온도'], row['온도'])} {row['메뉴']}"
    if not row['옵션']:
        return base
    opts = [OPT_MAP.get(o.strip(), o.strip()) for o in row['옵션'].split(',')]
    return f"{base}, {', '.join(opts)}"

def render_order_card(row, seq):
    opts = row['옵션']
    info_text = f"{row['온도']} {row['메뉴']}" + (f" · {opts.replace(', ', ' · ')}" if opts else "")
    user_name = row['이름']
    is_modified = row['수정여부']

    badge_html = get_profile_badge_html(user_name)
    modified_icon_html = '<span style="font-family:\'Material Symbols Rounded\';font-size:0.9rem;font-variation-settings:\'FILL\' 0,\'wght\' 300,\'opsz\' 20;color:#888;line-height:1;display:inline-block;user-select:none;">update</span>' if is_modified else ''
    first_icon_html = '<span style="font-family:\'Material Symbols Rounded\';font-size:0.9rem;font-variation-settings:\'FILL\' 0,\'wght\' 300,\'opsz\' 20;color:#888;line-height:1;display:inline-block;user-select:none;">thumb_up</span>' if seq == 1 else ''

    return (
        f'<div class="summary-box" style="margin-bottom:10px;margin-top:0;">'
        f'<div style="display:flex;align-items:center;gap:12px;">'
        f'{badge_html}'
        f'<div style="flex:1;min-width:0;">'
        f'<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:3px;">'
        f'<span style="display:inline-flex;align-items:center;gap:4px;"><span class="order-name">{user_name}</span>{modified_icon_html}{first_icon_html}</span>'
        f'<span class="order-time">{row["주문일시"][11:19]}</span>'
        f'</div>'
        f'<div class="order-info" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{info_text}</div>'
        f'</div>'
        f'</div>'
        f'</div>'
    )

# ==========================================
# 3. 데이터 처리 로직 (SQLite)
# ==========================================
def get_db_connection():
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn

@st.cache_resource
def _init_db_once():
    conn = get_db_connection()
    with conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                주문일시 TEXT NOT NULL,
                이름 TEXT NOT NULL,
                메뉴 TEXT NOT NULL,
                온도 TEXT NOT NULL,
                옵션 TEXT DEFAULT '',
                수정여부 INTEGER DEFAULT 0,
                마감여부 INTEGER DEFAULT 0,
                회차 REAL DEFAULT 1.0
            );
        """)
    conn.close()
    return True

def init_db():
    if not os.path.exists(DB_FILE):
        _init_db_once.clear()
    _init_db_once()

@st.cache_data(ttl=5)
def load_today_orders(today_str):
    init_db()
    conn = get_db_connection()
    try:
        rows = conn.execute("""
            SELECT 주문일시, 이름, 메뉴, 온도, 옵션, 수정여부, 회차
            FROM orders
            WHERE substr(주문일시, 1, 10) = ? AND 마감여부 = 0
            ORDER BY 주문일시 ASC, id ASC
        """, (today_str,)).fetchall()
    finally:
        conn.close()

    return [
        {
            '주문일시': str(r['주문일시']),
            '이름': str(r['이름']).strip(),
            '메뉴': str(r['메뉴']).strip(),
            '온도': str(r['온도']).strip(),
            '옵션': str(r['옵션'] or '').strip(),
            '수정여부': int(r['수정여부'] or 0) == 1,
            '회차': float(r['회차']) if r['회차'] is not None else 1.0,
        }
        for r in rows
    ]

def save_order(name, menu, temp, option):
    init_db()
    now = datetime.now(KST)
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    today_str = now.strftime("%Y-%m-%d")
    
    conn = get_db_connection()
    is_upd = False
    with conn:
        # 오늘 날짜이면서 아직 마감되지 않은 동일 사용자 주문 검색
        cursor = conn.execute("""
            SELECT id FROM orders 
            WHERE 이름 = ? AND substr(주문일시, 1, 10) = ? AND 마감여부 = 0
            ORDER BY id DESC LIMIT 1
        """, (name, today_str))
        row = cursor.fetchone()
        
        if row:
            order_id = row['id']
            conn.execute("""
                UPDATE orders 
                SET 주문일시 = ?, 메뉴 = ?, 온도 = ?, 옵션 = ?, 수정여부 = 1
                WHERE id = ?
            """, (now_str, menu, temp, option, order_id))
            is_upd = True
        else:
            cursor = conn.execute("""
                SELECT 회차, 마감여부 FROM orders
                WHERE substr(주문일시, 1, 10) = ?
            """, (today_str,))
            today_orders = cursor.fetchall()
            current_round = 1.0
            if today_orders:
                max_round = max([float(r['회차']) for r in today_orders if r['회차'] is not None] or [1.0])
                all_closed = all([int(r['마감여부']) == 1 for r in today_orders])
                current_round = max_round + 1.0 if all_closed else max_round

            conn.execute("""
                INSERT INTO orders (주문일시, 이름, 메뉴, 온도, 옵션, 수정여부, 마감여부, 회차)
                VALUES (?, ?, ?, ?, ?, 0, 0, ?)
            """, (now_str, name, menu, temp, option, current_round))
            
    conn.close()
    load_today_orders.clear()
    return is_upd

def reset_todays_orders():
    init_db()
    today_str = datetime.now(KST).strftime("%Y-%m-%d")
    conn = get_db_connection()
    with conn:
        conn.execute("""
            UPDATE orders 
            SET 마감여부 = 1
            WHERE substr(주문일시, 1, 10) = ? AND 마감여부 = 0
        """, (today_str,))
    conn.close()
    load_today_orders.clear()

# ==========================================
# 4. UI 템플릿 (CSS / JS / HTML)
# ==========================================
@st.cache_data(max_entries=2)
def get_home_template(bg_mtime=0):
    local_ip = get_local_ip()
    port = st.config.get_option('server.port') or 8501
    order_url = f"http://{local_ip}:{port}/?tab=order"
    qr_b64 = get_qr_b64(order_url)
    bg_b64 = get_image_b64(BG_IMAGE_FILE, bg_mtime) if bg_mtime else None
    bg_style = (
        f"background-image: url('data:image/jpeg;base64,{bg_b64}'); "
        "background-size: cover; background-position: center; background-repeat: no-repeat;"
    ) if bg_b64 else ""
    card_cls = "home-card has-bg" if bg_b64 else "home-card"
    return f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Dongle:wght@400&family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,100..700,0..1,-50..200&family=Noto+Sans+KR:wght@400;600;700&display=swap');
    body {{
        margin: 0;
        padding: 0;
        display: flex;
        justify-content: center;
        align-items: center;
        font-family: 'Noto Sans KR', sans-serif;
        background-color: transparent;
    }}
    .home-card {{
        width: 340px;
        height: 450px;
        border-radius: 18px;
        {bg_style}
        box-sizing: border-box;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }}
    .card-top {{
        width: 100%;
        box-sizing: border-box;
        padding: 22px 22px 0 24px;
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
    }}
    .card-title {{
        font-family: 'Dongle', sans-serif;
        font-weight: 400;
        font-size: 60px;
        line-height: 0.85;
        color: #333;
        margin: 0;
        user-select: none;
    }}
    .qr-box {{
        background-color: #ffffff;
        border-radius: 3px;
        padding: 2px 2px 5px 2px;
        display: flex;
        flex-direction: column;
        align-items: center;
        user-select: none;
    }}
    #qr-code-img {{
        width: 58px;
        height: 58px;
        display: block;
    }}
    .qr-label {{
        font-size: 10px;
        font-weight: 700;
        line-height: 1;
        letter-spacing: -0.01em;
        color: #222;
        margin-top: 2px;
        white-space: nowrap;
    }}
    .menu-bar {{
        width: 100%;
        box-sizing: border-box;
        padding: 0 6px 18px 6px;
        display: flex;
        align-items: center;
    }}
    .menu-item {{
        flex: 1;
        min-width: 0;
        box-sizing: border-box;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 6px;
        padding: 10px 2px;
        margin: 0;
        border: none;
        background: transparent;
        color: #333;
        font-family: inherit;
        text-decoration: none;
        cursor: pointer;
        user-select: none;
        -webkit-tap-highlight-color: transparent;
        transition: transform 0.1s ease;
    }}
    .menu-item:visited, .menu-item:active, .menu-item:hover {{
        color: #333;
        text-decoration: none;
    }}
    .menu-item:active {{
        transform: scale(0.95);
    }}
    .menu-icon {{
        position: relative;
        font-family: 'Material Symbols Rounded';
        font-size: 28px;
        line-height: 1;
        display: inline-block;
        color: #333;
        font-variation-settings: 'wght' 300, 'opsz' 28;
    }}
    .menu-icon.has-badge::after {{
        content: '';
        position: absolute;
        top: -4px;
        right: -4px;
        width: 5px;
        height: 5px;
        background-color: #FF3B30;
        border-radius: 50%;
    }}
    .menu-label {{
        font-size: 0.85rem;
        font-weight: 600;
        line-height: 1.2;
        letter-spacing: -0.02em;
        white-space: nowrap;
    }}
    .menu-divider {{
        width: 1px;
        height: 34px;
        background-color: rgba(0, 0, 0, 0.12);
        flex-shrink: 0;
        margin: 0 2px;
    }}
    @media (prefers-color-scheme: dark) {{
        .home-card:not(.has-bg) .card-title {{ color: #eee; }}
        .home-card:not(.has-bg) .menu-item,
        .home-card:not(.has-bg) .menu-item:visited,
        .home-card:not(.has-bg) .menu-item:active,
        .home-card:not(.has-bg) .menu-item:hover {{ color: #eee; }}
        .home-card:not(.has-bg) .menu-icon {{ color: #eee; }}
        .home-card:not(.has-bg) .menu-divider {{ background-color: rgba(255, 255, 255, 0.15); }}
        .home-card:not(.has-bg) .qr-box {{ filter: brightness(0.85); }}
    }}
    </style>
    <div class="{card_cls}">
        <div class="card-top">
            <span class="card-title">오커무</span>
            <div class="qr-box">
                <img id="qr-code-img" src="data:image/png;base64,{qr_b64}" alt="QR Order">
                <span class="qr-label">QR Order</span>
            </div>
        </div>
        <div class="menu-bar">
            <button type="button" class="menu-item" onclick="window.parent.document.querySelector('.st-key-btn_order button')?.click()">
                <span class="menu-icon">local_cafe</span>
                <span class="menu-label">커피 주문</span>
            </button>
            <div class="menu-divider"></div>
            <button type="button" class="menu-item" onclick="window.parent.document.querySelector('.st-key-btn_history button')?.click()">
                <span class="__HISTORY_ICON_CLS__">receipt</span>
                <span class="menu-label">주문 내역</span>
            </button>
            <div class="menu-divider"></div>
            <a href="__ROULETTE_URL__" target="_blank" rel="noopener noreferrer" class="menu-item">
                <span class="menu-icon">stadia_controller</span>
                <span class="menu-label">랜덤 추첨</span>
            </a>
        </div>
    </div>
    <script>
        const parentWin = window.parent;
        const parentDoc = parentWin.document;
        if (parentWin.__ocumooResetHandler) {{
            parentDoc.removeEventListener('click', parentWin.__ocumooResetHandler, true);
        }}
        parentWin.__ocumooResetHandler = (e) => {{
            const btn = e.target.closest('.btn-reset-orders');
            if (!btn) {{
                const activeBtn = parentDoc.querySelector('.btn-reset-orders.confirming');
                if (activeBtn) {{
                    parentWin.clearTimeout(parentWin.__ocumooResetTimer);
                    activeBtn.classList.remove('confirming');
                }}
                return;
            }}
            e.stopPropagation();
            e.preventDefault();
            if (btn.classList.contains('confirming')) {{
                parentWin.clearTimeout(parentWin.__ocumooResetTimer);
                btn.classList.remove('confirming');
                parentDoc.querySelector('.st-key-btn_reset button')?.click();
            }} else {{
                btn.classList.add('confirming');
                parentWin.clearTimeout(parentWin.__ocumooResetTimer);
                parentWin.__ocumooResetTimer = parentWin.setTimeout(() => {{
                    btn.classList.remove('confirming');
                }}, 3000);
            }}
        }};
        parentDoc.addEventListener('click', parentWin.__ocumooResetHandler, true);

        if (parentWin.__ocumooImeHandler) {{
            parentDoc.removeEventListener('pointerdown', parentWin.__ocumooImeHandler, true);
        }}
        parentWin.__ocumooImeHandler = (e) => {{
            const target = e.target.closest('[data-testid="stTextInput"]')?.querySelector('input');
            const active = parentDoc.activeElement;
            if (target && active?.tagName === 'INPUT' && active !== target) active.blur();
        }};
        parentDoc.addEventListener('pointerdown', parentWin.__ocumooImeHandler, true);
    </script>
    """

def get_home_html(roulette_url="https://pickerwheel.com/emb/", bg_mtime=0, has_orders=False):
    history_icon_cls = "menu-icon has-badge" if has_orders else "menu-icon"
    return (
        get_home_template(bg_mtime)
        .replace("__HISTORY_ICON_CLS__", history_icon_cls)
        .replace("__ROULETTE_URL__", roulette_url)
    )

APP_STYLES = """<style>
@import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,100..700,0..1,-50..200&family=Noto+Sans+KR:wght@400;600;700&display=swap');

/* 1. 공통 서체 (머티리얼 아이콘 제외 전체 적용) */
html, body,
[data-testid="stAppViewContainer"] *:not([translate="no"]),
[data-testid="stDialog"] *:not([translate="no"]):not([style*="Material Symbols"]):not(.profile-badge span),
[data-testid="stToastContainer"] *:not([translate="no"]) {
    font-family: 'Noto Sans KR', sans-serif !important;
}

/* 2. 입력 폼 배경 및 여백 설정 */
[data-testid="stForm"] {
    position: relative !important;
    background-color: #F2F6F7 !important;
    border-radius: 0 !important;
    width: calc(100% + 3rem) !important;
    margin-left: -1.5rem !important;
    margin-bottom: -1.5rem !important;
    padding-left: 1.5rem !important;
    padding-right: 1.5rem !important;
    padding-bottom: 1.5rem !important;
    border: none !important;
    box-sizing: border-box !important;
}
@media (prefers-color-scheme: dark) {
    [data-testid="stForm"] {
        background-color: #1E1E1E !important;
    }
}

/* 3. 바텀 시트(핸들바) 및 폼 제출 버튼 */
@keyframes sheetSlideUp {
    from { transform: translateY(100%); }
    to { transform: translateY(0); }
}
[data-testid="stDialog"] {
    background-color: rgba(0, 0, 0, 0.7) !important;
    padding: 2rem 0 0 0 !important;
    overflow-x: hidden !important;
    scrollbar-width: none !important;
}
[data-testid="stDialog"] > div {
    width: 400px !important;
    max-width: 100% !important;
    min-width: unset !important;
    margin: auto 0 0 0 !important;
    border-radius: 18px 18px 0 0 !important;
    animation: sheetSlideUp 0.28s cubic-bezier(0.16, 1, 0.3, 1) !important;
}
[data-testid="stDialog"] button[aria-label="Close"] {
    top: 0 !important;
    left: 50% !important;
    right: auto !important;
    transform: translateX(-50%) !important;
    padding: 10px 20px !important;
    box-shadow: none !important;
}
[data-testid="stDialog"] button[aria-label="Close"] svg {
    display: none !important;
}
[data-testid="stDialog"] button[aria-label="Close"]::before {
    content: "";
    display: block;
    width: 40px;
    height: 4px;
    border-radius: 999px;
    background-color: rgba(128, 128, 128, 0.38);
    transition: background-color 0.15s ease;
}
[data-testid="stDialog"] button[aria-label="Close"]:hover::before,
[data-testid="stDialog"] button[aria-label="Close"]:focus-visible::before {
    background-color: rgba(128, 128, 128, 0.62);
}
div[data-testid="stElementContainer"]:has([data-testid="stFormSubmitButton"]) {
    display: flex !important;
    justify-content: flex-end !important;
    width: 100% !important;
}
[data-testid="stFormSubmitButton"] { margin-top: 0.5rem !important; }
[data-testid="stFormSubmitButton"] button {
    background-color: #2D72DB !important;
    color: white !important;
    border: none !important;
    box-shadow: none !important;
    width: auto !important;
    height: 43px !important;
    padding: 0 24px !important;
    border-radius: 3px !important;
}
[data-testid="stFormSubmitButton"] button p {
    font-size: 1.15rem !important;
    font-weight: 700 !important;
}

/* 4. 메인 헤더 및 컨테이너 레이아웃 */
[data-testid="stHeader"] { background: transparent !important; }
.block-container {
    max-width: 500px !important;
    margin: 0 auto !important;
    padding-top: 4.5rem !important;
    padding-bottom: 2rem !important;
    padding-left: 1rem !important;
    padding-right: 1rem !important;
}
div[data-testid="stAppViewContainer"] {
    overflow-y: auto !important;
    overflow-x: hidden !important;
}

/* 5. 숨김 요소 및 위젯 안내 문구 숨김 */
div[data-testid="stElementContainer"]:has(style),
.st-key-btn_order, .st-key-btn_history, .st-key-btn_reset,
[data-testid="InputInstructions"] { display: none !important; }

/* 6. 주문내역 요약 및 카드 리스트 스타일 */
.order-list-container {
    margin-left: -1.5rem;
    margin-right: -1.5rem;
    margin-bottom: -1.5rem;
    background-color: #F2F6F7;
    display: flex;
    flex-direction: column;
    padding-bottom: 1.5rem;
}
.summary-item { color: #333; font-size: 0.9rem; font-weight: 400; margin-bottom: 6px; letter-spacing: -0.01em; }
.summary-item .qty { font-size: 0.9rem; font-weight: 400; color: #333; font-variant-numeric: tabular-nums; }
.summary-total { color: #333; font-size: 0.9rem; }
.summary-box {
    background: #ffffff;
    box-shadow: 0 2px 4px rgba(0,0,0,0.04), 0 8px 16px rgba(0,0,0,0.04);
    margin: 10px 0;
    border-radius: 17px;
    padding: 1rem 1.1rem;
    overflow: hidden;
}
.summary-header { display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 0.9rem; font-weight: 400; color: #333; margin-bottom: 6px; letter-spacing: -0.01em; }
.summary-order-no { display: flex; justify-content: space-between; align-items: center; font-size: 0.9rem; font-weight: 600; color: #888; margin: 13px 0 8px 0; letter-spacing: 0.2px; font-variant-numeric: tabular-nums; }
@keyframes confirmFadeIn {
    from { opacity: 0; transform: scale(0.92); }
    to { opacity: 1; transform: scale(1); }
}
.btn-reset-orders { display: inline-flex; align-items: center; user-select: none; cursor: pointer; }
.btn-reset-orders .reset-icon {
    font-family: 'Material Symbols Rounded';
    font-size: 1.3rem;
    font-weight: normal;
    font-variation-settings: 'FILL' 0, 'wght' 300, 'opsz' 20;
    line-height: 1;
}
.btn-reset-orders .reset-confirm { display: none; }
.btn-reset-orders.confirming .reset-icon { display: none; }
.btn-reset-orders.confirming .reset-confirm {
    display: inline-flex;
    align-items: center;
    background-color: #2D72DB;
    color: #ffffff;
    font-size: 0.75rem;
    font-weight: 600;
    line-height: 1;
    letter-spacing: -0.01em;
    padding: 4px 9px;
    border-radius: 999px;
    animation: confirmFadeIn 0.15s ease;
}

.order-name { font-size: 0.9rem; font-weight: 600; color: #333; }
.order-time { font-size: 0.7rem; color: #bbb; font-variant-numeric: tabular-nums; letter-spacing: 0.02em; }
.order-info { font-size: 0.8rem; line-height: 1.5; color: #333; letter-spacing: -0.01em; }

/* 프로필 뱃지 */
.profile-badge {
    width: 44px;
    height: 44px;
    border-radius: 50%;
    overflow: hidden;
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    background: #E4EEF9;
}
.profile-badge img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
}
.profile-badge span {
    font-family: 'Material Symbols Rounded';
    font-size: 1.7rem;
    color: #214D7E;
    font-variation-settings: 'wght' 300, 'FILL' 1, 'opsz' 24;
    line-height: 1;
    user-select: none;
}

@media (prefers-color-scheme: dark) {
    .order-list-container { background-color: #1E1E1E; }
    .summary-item { color: #ddd; }
    .summary-item .qty { color: #aaa; }
    .summary-total { color: #eee; }
    .summary-header { color: #888; }
    .summary-order-no { color: #aaa; }
    .summary-box {
        background: #2D2D2D;
        box-shadow: none;
    }
    .order-name { color: #eee; }
    .order-time { color: #666; }
    .order-info { color: #aaa; }
    .profile-badge { background: #2A3A52 !important; }
    .profile-badge span { color: #7AADEE !important; }
}

/* 7. Input & Pills 스타일 통일 */
[data-testid="stButtonGroup"], [data-testid="stTextInput"] {
    display: flex !important;
    flex-direction: column !important;
    align-items: flex-start !important;
    gap: 3px !important;
    margin-bottom: 7px !important;
}
[data-testid="stButtonGroup"] > label, [data-testid="stTextInput"] > label, [data-testid="stTextInput"] label p {
    font-size: 0.9rem !important;
    font-weight: normal !important;
    margin-bottom: 0 !important;
    color: #333 !important;
}
[data-testid="stButtonGroup"] > div, [data-testid="stTextInput"] > div { width: 100% !important; }

button[data-variant="pills"] {
    border: 1px solid #E5E7EB !important;
    color: #333 !important;
    background-color: #ffffff !important;
    min-height: 37px !important;
}
button[data-variant="pills"][data-selected] {
    background-color: #E4EEF9 !important;
    border-color: #E4EEF9 !important;
    color: #214D7E !important;
}

.stTextInput div[data-testid="stTextInputRootElement"] { background-color: #ffffff !important; }
.stTextInput div[data-testid="stTextInputRootElement"]:focus-within { border-color: #2D72DB !important; outline: none !important; box-shadow: none !important; }
.stTextInput input { font-size: 0.9rem !important; }

@media (prefers-color-scheme: dark) {
    [data-testid="stButtonGroup"] > label, [data-testid="stTextInput"] > label, [data-testid="stTextInput"] label p { color: #ccc !important; }
    .stTextInput div[data-testid="stTextInputRootElement"],
    .stTextInput div[data-testid="stTextInputRootElement"]:focus-within {
        background-color: #2D2D2D !important;
        border: 1px solid #444 !important;
    }
    button[data-variant="pills"] {
        background-color: #2D2D2D !important;
        border-color: #444 !important;
        color: #ccc !important;
    }
    button[data-variant="pills"][data-selected] {
        background-color: #555 !important;
        border-color: #777 !important;
        color: #fff !important;
    }
}

/* 8. 토스트 커스텀 스타일 */
[data-testid="stToastContainer"] {
    top: 1rem !important;
    left: 50% !important;
    right: auto !important;
    transform: translateX(-50%) !important;
    margin: 0 !important;
    z-index: 9999999 !important;
}
[data-testid="stToast"] {
    max-width: calc(100vw - 2rem) !important;
    padding: 0.5rem 1.25rem !important;
    align-items: center !important;
    background-color: rgba(45, 45, 45, 0.9) !important;
    border-radius: 3px !important;
}
[data-testid="stToast"] * { color: #ffffff !important; }
[data-testid="stToast"] span { font-variation-settings: 'FILL' 0, 'wght' 400, 'GRAD' 0, 'opsz' 24 !important; }
[data-testid="stToast"] button { background: transparent !important; align-self: center !important; }
</style>
"""

# ==========================================
# 5. 핵심 UI 컴포넌트 & 다이얼로그
# ==========================================
@st.fragment(run_every=timedelta(seconds=10))
def show_orders():
    today = datetime.now(KST)
    today_str = today.strftime("%Y-%m-%d")
    orders = load_today_orders(today_str)

    if not orders:
        st.toast("아직 접수된 주문이 없어요!", icon=":material/info:")
        return

    html_start = (
        '<div class="order-list-container">'
        '<div style="flex: 1; padding: 0 1rem 1.5rem 1rem; display: flex; flex-direction: column;">'
    )
    html_end = '</div></div>'

    summary_counts = Counter(format_order_summary(r) for r in orders).most_common()

    summary_items_html = "".join([
        f'<div class="summary-item" style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;">'
        f'<span style="flex:1;">{menu_label}</span>'
        f'<span class="qty">{qty}</span>'
        f'</div>'
        for menu_label, qty in summary_counts
    ])

    current_round = int(orders[-1]['회차'])
    total_qty = len(orders)
    round_char = get_round_prefix(current_round)
    order_no_str = f"NO : {today.strftime('%Y%m%d')}-{round_char}{total_qty}"

    body_html = textwrap.dedent(f'''
        <div style="margin-bottom: 10px; margin-top: 10px;">
            <div class="summary-order-no">
                <span>{order_no_str}</span>
                <span class="btn-reset-orders"><span class="reset-icon" translate="no">delete_sweep</span><span class="reset-confirm">비우기</span></span>
            </div>
            <div class="summary-box" style="margin-top: 0;">
                <div class="summary-header">
                    <span style="flex: 1;">메뉴명</span>
                    <span>수량</span>
                </div>
                <hr style="border: 0; border-top: 1px solid #EEEEEE; margin: 12px 0;">
                <div>{summary_items_html}</div>
                <hr style="border: 0; border-top: 1px solid #EEEEEE; margin: 12px 0;">
                <div class="summary-total" style="display: flex; justify-content: space-between; font-weight: 600; letter-spacing: -0.01em;">
                    <span>합계</span>
                    <span style="font-variant-numeric: tabular-nums;">{total_qty}</span>
                </div>
            </div>
        </div>
    ''')

    section_header_html = (
        '<div style="display:flex;align-items:center;gap:4px;color:#888;margin:10px 0 8px 0;">'
        '<span style="font-size:0.9rem;font-weight:600;letter-spacing:0.2px;">개인별 주문상세</span>'
        '</div>'
    )

    cards_html = section_header_html + "".join([render_order_card(row, idx) for idx, row in enumerate(orders, 1)])
    st.markdown(html_start + body_html + cards_html + html_end, unsafe_allow_html=True)

@st.dialog("주문정보 입력")
def show_order_modal():
    with st.form("order_form", clear_on_submit=True):
        name = st.text_input("이름 :red[*]", placeholder="이름을 입력하세요.", key="order_name", autocomplete="off")
        menu = st.text_input("메뉴 :red[*]", placeholder="메뉴를 입력하세요.", key="order_menu", autocomplete="off")
        temp = st.pills("음료 온도 :red[*]", ["핫", "아이스"])
        option = st.pills("선택 항목", ["산미", "연하게", "샷 추가", "사이즈 업", "디카페인", "두유로 변경", "오트밀크로 변경"], selection_mode="multi")
        
        submitted = st.form_submit_button("제출")

    if submitted:
        if not name.strip() or not menu.strip() or not temp:
            st.toast("필수 항목을 모두 입력해 주세요!", icon=":material/info:")
        else:
            is_upd = save_order(name.strip(), menu.strip(), temp, ", ".join(option) if option else "")
            msg = "주문이 성공적으로 업데이트되었습니다!" if is_upd else "주문이 성공적으로 접수되었습니다!"
            queue_toast(msg)
            st.rerun()

@st.dialog("주문내역")
def show_history_modal():
    show_orders()
    if st.button("reset", key="btn_reset"):
        reset_todays_orders()
        queue_toast("기존 주문내역이 모두 삭제되었습니다!")
        st.rerun()

def main():
    check_queued_toast()
    st.markdown(APP_STYLES, unsafe_allow_html=True)

    today_str = datetime.now(KST).strftime("%Y-%m-%d")
    orders = load_today_orders(today_str)
    candidates = list(dict.fromkeys(r['이름'].replace(',', ' ') for r in orders if r['이름']))

    if candidates:
        encoded_choices = urllib.parse.quote(','.join(candidates), safe=',')
        roulette_url = f"https://pickerwheel.com/emb/?choices={encoded_choices}"
    else:
        roulette_url = "https://pickerwheel.com/emb/"

    bg_mtime = os.path.getmtime(BG_IMAGE_FILE) if os.path.exists(BG_IMAGE_FILE) else 0
    st.iframe(get_home_html(roulette_url, bg_mtime, bool(orders)), height=470)
    st.markdown("<p style='text-align: center; color: #888; font-size: 0.75rem; margin: 0; pointer-events: none;'>ⓒ 2026-2027 pang83. All rights reserved.</p>", unsafe_allow_html=True)

    open_from_qr = st.query_params.get("tab") == "order"
    if open_from_qr:
        st.query_params.clear()

    order_clicked = st.button("order", key="btn_order")
    history_clicked = st.button("history", key="btn_history")

    if order_clicked or open_from_qr:
        show_order_modal()
    elif history_clicked:
        if not orders:
            st.toast("아직 접수된 주문이 없어요!", icon=":material/info:")
        else:
            show_history_modal()

if __name__ == "__main__":
    main()
