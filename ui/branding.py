"""
Tysera v2 dark marine visual identity, sponsor slot management,
contextual EnvBI lead-generation banners, and Cloudflare Analytics injection.
Static CSS is strictly kept out of Python f-strings.
"""

import base64
import html
import json
import os
import streamlit as st
import streamlit.components.v1 as components

from i18n.translations import t

SPONSORS_CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config", "sponsors.json")

STATIC_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');

html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', sans-serif;
}

.hero-container {
    background: linear-gradient(135deg, #061117 0%, #0a1f33 50%, #0d2f4a 100%);
    border: 1px solid rgba(56, 232, 255, 0.28);
    border-radius: 16px;
    padding: 26px 32px;
    margin-bottom: 18px;
    box-shadow: 0 12px 32px -12px rgba(2, 75, 117, 0.5);
    position: relative;
    overflow: hidden;
}
.hero-container::after {
    content: "";
    position: absolute;
    top: -45%;
    right: -8%;
    width: 340px;
    height: 340px;
    background: radial-gradient(circle, rgba(56, 232, 255, 0.14) 0%, transparent 70%);
    pointer-events: none;
}
.hero-top-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    margin-bottom: 12px;
}
.hero-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: rgba(56, 232, 255, 0.12);
    color: #38e8ff;
    border: 1px solid rgba(56, 232, 255, 0.35);
    padding: 4px 12px;
    border-radius: 9999px;
    font-size: 0.76rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
}
.tysera-logo-pill {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    background: rgba(248, 250, 252, 0.94);
    padding: 6px 14px;
    border-radius: 10px;
    border: 1px solid rgba(56, 232, 255, 0.45);
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35);
}
.hero-title {
    font-size: 2.05rem;
    font-weight: 800;
    color: #ffffff;
    letter-spacing: -0.02em;
    margin: 0 0 8px 0;
    line-height: 1.18;
}
.hero-subtitle {
    font-size: 0.98rem;
    color: #cbd5e1;
    max-width: 860px;
    margin: 0;
    line-height: 1.55;
}

.partner-strip {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    background: rgba(13, 31, 45, 0.85);
    border: 1px solid rgba(245, 166, 35, 0.38);
    border-radius: 12px;
    padding: 10px 18px;
    margin-bottom: 18px;
}
.partner-strip-label {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #f5a623;
}
.partner-strip-name {
    font-size: 0.94rem;
    font-weight: 700;
    color: #f8fafc;
}
.partner-strip-desc {
    font-size: 0.82rem;
    color: #94a3b8;
}
.partner-cta-link {
    display: inline-block;
    background: rgba(245, 166, 35, 0.14);
    color: #fbbf24 !important;
    border: 1px solid rgba(245, 166, 35, 0.45);
    padding: 6px 14px;
    border-radius: 8px;
    font-size: 0.82rem;
    font-weight: 700;
    text-decoration: none !important;
}
.partner-cta-link:hover {
    background: rgba(245, 166, 35, 0.24);
}

.kpi-card {
    background: rgba(13, 31, 45, 0.78);
    border: 1px solid rgba(56, 232, 255, 0.14);
    border-radius: 14px;
    padding: 16px 18px;
    backdrop-filter: blur(10px);
    transition: transform 0.2s ease, border-color 0.2s ease;
    margin-bottom: 10px;
}
.kpi-card:hover {
    border-color: rgba(56, 232, 255, 0.45);
    transform: translateY(-2px);
}
.kpi-label {
    font-size: 0.76rem;
    text-transform: uppercase;
    color: #94a3b8;
    font-weight: 600;
    letter-spacing: 0.04em;
    margin-bottom: 6px;
}
.kpi-value {
    font-size: 1.55rem;
    font-weight: 800;
    color: #f8fafc;
    line-height: 1.15;
}
.kpi-desc {
    font-size: 0.76rem;
    color: #94a3b8;
    margin-top: 6px;
}

.step-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 0.8rem;
    font-weight: 700;
    color: #38e8ff;
    background: rgba(56, 232, 255, 0.1);
    border: 1px solid rgba(56, 232, 255, 0.28);
    padding: 6px 14px;
    border-radius: 8px;
    margin-bottom: 12px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
}

.capacity-container {
    background: rgba(255, 255, 255, 0.06);
    border-radius: 8px;
    height: 10px;
    width: 100%;
    overflow: hidden;
    margin: 8px 0;
}
.capacity-fill-safe {
    background: linear-gradient(90deg, #14b8a6, #38e8ff);
    height: 100%;
    border-radius: 8px;
}
.capacity-fill-warn {
    background: linear-gradient(90deg, #f5a623, #ef4444);
    height: 100%;
    border-radius: 8px;
}

.tysera-cta-box {
    background: linear-gradient(135deg, rgba(13, 31, 45, 0.92), rgba(6, 17, 23, 0.96));
    border: 1px solid rgba(20, 184, 166, 0.45);
    border-left: 4px solid #38e8ff;
    border-radius: 12px;
    padding: 16px 20px;
    margin: 18px 0 8px 0;
}
.tysera-cta-title {
    font-size: 0.98rem;
    font-weight: 700;
    color: #38e8ff;
    margin-bottom: 4px;
}
.tysera-cta-body {
    font-size: 0.86rem;
    color: #cbd5e1;
    line-height: 1.5;
    margin-bottom: 10px;
}
.tysera-cta-btn {
    display: inline-block;
    background: linear-gradient(90deg, #0284c7, #14b8a6);
    color: #ffffff !important;
    padding: 7px 15px;
    border-radius: 8px;
    font-size: 0.82rem;
    font-weight: 700;
    text-decoration: none !important;
}
.code-font {
    font-family: 'JetBrains Mono', monospace;
}
</style>
"""


def get_base64_image(image_path: str) -> str | None:
    if os.path.exists(image_path):
        with open(image_path, "rb") as img_file:
            return base64.b64encode(img_file.read()).decode()
    return None


def inject_theme_css(bg_base64: str | None):
    """Inject dynamic background CSS (when available) plus static Tysera v2 CSS."""
    if bg_base64:
        bg_css = f"""
        <style>
        [data-testid="stAppViewContainer"] {{
            background: linear-gradient(rgba(6, 17, 23, 0.88), rgba(6, 17, 23, 0.95)), url("data:image/jpeg;base64,{bg_base64}");
            background-size: cover;
            background-position: center bottom;
            background-repeat: no-repeat;
            background-attachment: fixed;
        }}
        [data-testid="stHeader"] {{
            background: rgba(6, 17, 23, 0.45);
            backdrop-filter: blur(8px);
        }}
        [data-testid="stSidebar"] {{
            background: rgba(10, 22, 34, 0.92);
            backdrop-filter: blur(16px);
            border-right: 1px solid rgba(56, 232, 255, 0.12);
        }}
        </style>
        """
        st.markdown(bg_css, unsafe_allow_html=True)
    st.markdown(STATIC_CSS, unsafe_allow_html=True)


def inject_cloudflare_analytics():
    """Inject cookieless Cloudflare Web Analytics beacon when CF_ANALYTICS_TOKEN is set."""
    token = os.environ.get("CF_ANALYTICS_TOKEN", "").strip()
    if token:
        safe_tok = html.escape(token, quote=True)
        components.html(
            f'<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
            f'data-cf-beacon=\'{{"token": "{safe_tok}"}}\'></script>',
            height=0,
        )


def load_active_sponsor(partner_slug: str | None = None) -> dict:
    """Resolve active sponsor slot from config/sponsors.json using ?partner=slug."""
    default_fallback = {
        "slug": "founding_slot",
        "name": "Founding Technology Partner",
        "category": "Sensors • Telemetry • Aquaculture Tech",
        "tagline": {
            "en": "Founding Partner Slot Open (€250/mo pilot) — Reach marine biologists, aquaculture & fisheries.",
        },
        "cta_label": {"en": "Sponsor BlueData Studio"},
        "cta_url": "https://tysera.com/en/#contact",
        "badge_color": "#f5a623",
        "is_open_slot": True,
    }
    try:
        with open(SPONSORS_CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        partners = cfg.get("partners", {})
        default_key = cfg.get("default_partner", "founding_slot")
        slug = (partner_slug or "").strip()
        return partners.get(slug) or partners.get(default_key) or default_fallback
    except (OSError, ValueError):
        return default_fallback


def render_hero_and_partner_strip(lang: str, logo_base64: str | None, sponsor: dict):
    """Render Tysera v2 hero header with frosted logo pill and native partner strip."""
    logo_pill_html = ""
    if logo_base64:
        logo_pill_html = (
            '<a href="https://tysera.com" target="_blank" class="tysera-logo-pill" title="Tysera EnvBI">'
            f'<img src="data:image/png;base64,{logo_base64}" alt="Tysera" style="height: 28px; width: auto; display: block;" />'
            "</a>"
        )

    hero_html = f"""
    <div class="hero-container">
        <div class="hero-top-row">
            <div class="hero-badge">🌊 {html.escape(t("hero_badge", lang))}</div>
            {logo_pill_html}
        </div>
        <h1 class="hero-title">{html.escape(t("hero_title", lang))}</h1>
        <p class="hero-subtitle">{html.escape(t("hero_subtitle", lang))}</p>
    </div>
    """
    st.markdown(hero_html, unsafe_allow_html=True)

    is_open = bool(sponsor.get("is_open_slot", True))
    badge_txt = t("partner_badge_open", lang) if is_open else t("partner_badge_prefix", lang)
    tagline_map = sponsor.get("tagline", {})
    tagline = tagline_map.get(lang) or tagline_map.get("en", "")
    cta_map = sponsor.get("cta_label", {})
    cta_label = cta_map.get(lang) or cta_map.get("en") or t("partner_cta", lang)
    cta_url = html.escape(sponsor.get("cta_url", "https://tysera.com/en/"), quote=True)
    badge_color = html.escape(sponsor.get("badge_color", "#f5a623"), quote=True)

    strip_html = f"""
    <div class="partner-strip" style="border-color: {badge_color}55;">
        <div>
            <div class="partner-strip-label" style="color: {badge_color};">🤝 {html.escape(badge_txt)} • {html.escape(sponsor.get("category", ""))}</div>
            <div class="partner-strip-name">{html.escape(sponsor.get("name", ""))}</div>
            <div class="partner-strip-desc">{html.escape(tagline)}</div>
        </div>
        <a href="{cta_url}" target="_blank" class="partner-cta-link">{html.escape(cta_label)}</a>
    </div>
    """
    st.markdown(strip_html, unsafe_allow_html=True)


def render_tysera_cta(title: str, body: str, btn_label: str, url: str | None = None, lang: str = "en"):
    """Render a contextual Tysera EnvBI upsell/consultation callout box."""
    target_url = url or ("https://tysera.com/" if lang == "pt" else "https://tysera.com/en/")
    cta_html = f"""
    <div class="tysera-cta-box">
        <div class="tysera-cta-title">🚀 {html.escape(title)}</div>
        <div class="tysera-cta-body">{body}</div>
        <a href="{html.escape(target_url, quote=True)}" target="_blank" class="tysera-cta-btn">{html.escape(btn_label)}</a>
    </div>
    """
    st.markdown(cta_html, unsafe_allow_html=True)


def render_footer(lang: str, logo_base64: str | None, metrics: dict):
    """Render Tysera v2 footer with community throughput and high-contrast logo badge."""
    logo_html = ""
    if logo_base64:
        logo_html = f"""
        <div style="display: flex; align-items: center; gap: 12px; margin-left: auto;">
            <span style="color: #94a3b8; font-size: 0.8rem; font-weight: 600;">{html.escape(t("footer_powered", lang))}</span>
            <a href="https://tysera.com" target="_blank" class="tysera-logo-pill">
                <img src="data:image/png;base64,{logo_base64}" alt="Tysera" style="height: 28px; width: auto; display: block;" />
            </a>
        </div>
        """

    stats_line = t(
        "footer_stats",
        lang,
        datasets=metrics.get("datasets_processed", 0),
        points=metrics.get("points_processed", 0),
    )

    footer_html = f"""
    <div style="display: flex; justify-content: space-between; align-items: center; padding: 22px 0 12px 0; border-top: 1px solid rgba(56, 232, 255, 0.16); margin-top: 36px; flex-wrap: wrap; gap: 16px;">
        <div style="color: #94a3b8; font-size: 0.82rem; line-height: 1.55;">
            <strong style="color: #f8fafc;">{html.escape(t("footer_title", lang))}</strong> • {html.escape(t("footer_desc", lang))}<br>
            <span style="color: #38e8ff;">{stats_line}</span>
        </div>
        {logo_html}
    </div>
    """
    st.markdown(footer_html, unsafe_allow_html=True)
