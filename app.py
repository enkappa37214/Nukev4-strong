import streamlit as st
import pandas as pd
from fpdf import FPDF
import inspect
import math
import locale
import streamlit.components.v1 as components 
from datetime import datetime  # Add this line


# Set locale for consistent number formatting
try:
    locale.setlocale(locale.LC_ALL, 'en_US.UTF-8')
except locale.Error:
    locale.setlocale(locale.LC_ALL, 'C')

# ==========================================================
# 1. CONFIGURATION & CONSTANTS
# ==========================================================
st.set_page_config(page_title="Nukeproof Mega v4 (L) - Formula Expert", page_icon="⚡", layout="centered")

# Force Scroll to Top on Refresh
components.html(
    """
    <script>
        window.parent.document.querySelector("section.main").scrollTo(0, 0);
    </script>
    """, 
    height=0
)

# Dropdowns without typing: no text cursor, no phone keyboard (needs Streamlit 1.60 or newer)
NO_TYPING = {"filter_mode": None} if "filter_mode" in inspect.signature(st.selectbox).parameters else {}

def pick_from_list(label, options, **kwargs):
    return st.selectbox(label, options, **kwargs, **NO_TYPING)

# Short lists: one-tap buttons across the full width. Older Streamlit versions get radio buttons.
def pick_button(label, options, **kwargs):
    if "required" in inspect.signature(st.segmented_control).parameters:
        return st.segmented_control(label, options, required=True, width="stretch", **kwargs)
    return st.radio(label, options, horizontal=True, **kwargs)

# Fork valves you own, shown as buttons. Add a name from FORK_VALVE_SPECS if you buy another.
FORK_VALVES_OWNED = ["Purple", "Gold", "Bronze", "Blue"]

# Outside temperature buttons (°C) -> the temperature the pressures are calculated for
OUTSIDE_TEMPS = {"Below 0": -5.0, "0-10": 5.0, "10-25": 17.0, "Above 25": 30.0}
# Same buttons -> how warm it is indoors when you pump up inside (°C)
INSIDE_TEMPS = {"Below 0": 20.0, "0-10": 20.0, "10-25": 20.0, "Above 25": 25.0}

# --- ENGINEERING CONSTANTS ---
CONFIG = {
    "SHOCK_STROKE_MM": 62.5,
    "LEV_RATIO_START": 2.90,
    "LEV_RATIO_COEFF": 0.00816,
    "MOD_FRICTION_CORRECTION": 1.00, 
    "REBOUND_CLICKS_SHOCK": 13,   
    "COMP_CLICKS_SHOCK": 17,      
    "FORK_PSI_BASE_OFFSET": 65.0,
    "FORK_PSI_PER_KG": 0.88,
    "NEOPOS_PSI_DROP": 2.0,
    "REBOUND_CLICKS_FORK": 19,    
    "ATMOSPHERE_PSI": 14.7,       # Gauge -> absolute pressure
    "TIRE_DROP_COOL_PSI": 1.5,    # On-trail tire drop at 0-10°C (starting point, adjust by feel)
    "TIRE_DROP_FREEZING_PSI": 2.0, # Below 0°C. Dry trails take 1 psi more, so 3 in total
}

# --- KINEMATIC CONSTANTS (Mega v4 Specifics) ---
KINEMATIC_MAP = {
    "KICKBACK_REB_OFFSET": 2,    # Clicks to open Rebound (Faster)
}

# --- DATA DICTIONARIES ---

STYLES = {
    "Flow / Park":       {"sag": 30.0, "bias": 63, "lsc_offset": -3, "desc": "Max Support. Forward bias."},
    "Dynamic":           {"sag": 31.0, "bias": 65, "lsc_offset": 0, "desc": "Balanced Enduro bias."},
    "Alpine Epic":       {"sag": 32.0, "bias": 65, "lsc_offset": -1, "desc": "Efficiency focus. Neutral bias."},
    "Trail":             {"sag": 33.0, "bias": 65, "lsc_offset": 0, "desc": "Chatter focus."},
    "Steep / Tech":      {"sag": 34.0, "bias": 68, "lsc_offset": -2, "desc": "Geometry focus. Rearward bias."},
    "Plush":             {"sag": 35.0, "bias": 65, "lsc_offset": 4, "desc": "Comfort max."}
}

FORK_VALVE_SPECS = {
    # Linear / Support Series (Soft to Hard)
    "Purple":   {"support": 2, "ramp": 2}, 
    "Gold":     {"support": 5, "ramp": 5}, 
    "Orange":   {"support": 7, "ramp": 6}, 
    "Green":    {"support": 8, "ramp": 8}, 
    "Titanium": {"support": 10, "ramp": 10}, 
    # Progressive / Traction Series (Soft to Hard)
    "Bronze":   {"support": 2, "ramp": 9}, 
    "Blue":     {"support": 3, "ramp": 7}, 
    "Red":      {"support": 6, "ramp": 7}, 
}

# Next softer valve in the same series (none for the softest ones)
SOFTER_FORK_VALVE = {
    "Titanium": "Green", "Green": "Orange", "Orange": "Gold", "Gold": "Purple",
    "Red": "Blue", "Blue": "Bronze",
}

SOFTER_SHOCK_VALVE = {"Green": "Orange", "Orange": "Gold"}

SHOCK_VALVE_SPECS = {
    "Gold":   {"support": 3, "ramp": 3},
    "Orange": {"support": 5, "ramp": 5},
    "Green":  {"support": 8, "ramp": 8},
}

# Shock CTS choice by riding style and kitted rider weight (kg):
# (Gold -> Orange, Orange -> Green). None = Green is never recommended.
# Judgement based on Formula's valve descriptions and published tests, not Formula figures.
SHOCK_CTS_CUTOFFS = {
    "Plush":         (90, None),
    "Trail":         (75, 100),
    "Alpine Epic":   (75, 100),
    "Steep / Tech":  (75, 100),
    "Dynamic":       (65, 90),
    "Flow / Park":   (65, 90),
}
SHOCK_CTS_OVERLAP_KG = 5   # Either side of a cutoff both valves are fine
SHOCK_CTS_KG_PER_CLICK = 5 # Beyond the overlap: 1 compression click per 5 kg

TIRE_CASINGS = {
    "Standard (EXO/SnakeSkin)": 0.0,
    "Reinforced (DD/SuperGravity)": -1.0,
    "Downhill (DH/2-Ply)": -2.0
}
TIRE_WIDTHS = {
    "2.3\" - 2.4\"": 0.0,
    "2.5\" - 2.6\"": -1.5
}
TIRE_INSERTS = {
    "None": {"f": 0.0, "r": 0.0},
    "Rear Only": {"f": 0.0, "r": -1.5},
    "Both": {"f": -1.5, "r": -1.5}
}

# --- DIAGNOSTIC KNOWLEDGE BASE ---
DIAGNOSTIC_PROBLEMS = {
    "None (Fresh Setup)": {"action": "none", "msg": ""},
    
    # --- FRONT END ---
    "Front: Washing out in corners": {
        "diagnosis": "Fork staying too high, tire not loading.",
        "action": "soften_fork_lsc",
        "value": 2,
        "msg": "Opened Fork LSC (+2) to help load the front tire."
    },
    "Front: Diving under braking": {
        "diagnosis": "Fork collapsing under mass transfer.",
        "action": "stiffen_fork_lsc",
        "value": -2,
        "msg": "Closed Fork LSC (-2) to add chassis support."
    },
    "Front: Harsh Spiking (Roots/Rocks)": { 
        "diagnosis": "High-speed oil flow restricted. Valve is too stiff.",
        "action": "softer_fork_valve", 
        "value": "Gold", 
        "msg": "⚠️ **Hardware Limit:** Clickers cannot fix high-speed spiking."
    },
    
    # --- REAR END ---
    "Rear: Bucking on jumps (OTB)": {
        "diagnosis": "Shock releasing energy too fast.",
        "action": "slow_shock_reb",
        "value": -2,
        "msg": "Slowed Shock Rebound (-2) to control return energy."
    },
        "Rear: Harsh Bottom Out": { 
        "diagnosis": "Spring rate insufficient for hit size.",
        "action": "increase_spring_dynamic", 
        "value": 0.05, # Represents a 5% increase
        "msg": "⚠️ **Hardware Limit:** Hydraulics overwhelmed. You need more spring: see the Sprindex amount under Rear Shock."
    },
    "Rear: Top-stroke harshness": { 
        "diagnosis": "Excessive preload fighting initial movement.",
        "action": "check_preload",
        "value": 0,
        "msg": "⚠️ **Setup Check:** Ensure Spring Preload is < 2 turns. If sag is low, go down a spring rate."
    },

    "Rear: Harsh on braking bumps": {
        "diagnosis": "Fast repeated hits: valve too firm, or rebound too slow to recover between them.",
        "action": "braking_bumps",
        "value": 1,
        "msg": "Opened Shock Rebound (+1) so the rear recovers between hits."
    },

    # --- CHASSIS ---
    "Chassis: Dead / No Pop": {
        "diagnosis": "System over-damped, absorbing all energy.",
        "action": "speed_global_reb",
        "value": 2,
        "msg": "Opened Rebound F&R (+2) to bring the life back."
    },
    "Chassis: Pitching Forward (Seesaw)": { 
        "diagnosis": "Rear pushing front down (Rebound imbalance).",
        "action": "balance_pitch",
        "value": 0,
        "msg": "Slowed Rear Rebound (-2) and Sped up Fork Rebound (+1) to level the chassis."
    }
}

# ==========================================================
# STATE MANAGEMENT (PERSISTENT)
# ==========================================================

# 1. Define Defaults
DEFAULTS = {
    "rider_kg": 70.0,
    "bike_kg": 16.4,
    "unsprung_kg": 5.5,
    "is_rec": False,
    "outside_band": "10-25",
    "pump_location": "Inside",
    "trail_condition": "Dry",
    "pump_altitude": 250,    # Advanced: no effect while both heights are equal
    "lowest_altitude": 250,
    "style_select": "Trail",
    "previous_style": "Trail",
    "sag_slider": 33.0,
    "bias_slider": 65,
    "spring_override": "auto",
    "neopos_override": "1",
    "valve_override": "Auto",
    "shock_valve_override": "Auto",
    "tire_casing_front": "Reinforced (DD/SuperGravity)",
    "tire_casing_rear": "Reinforced (DD/SuperGravity)",
    "tire_width": "2.3\" - 2.4\"",
    "tire_insert": "None",
    "is_tubeless": True,
    "problem_select": "None (Fresh Setup)"
}

# 2. Type Converters (URL strings -> Python Types)
def safe_float(val, default):
    try: num = float(val)
    except (ValueError, TypeError): return default
    return num if math.isfinite(num) else default

def safe_int(val, default):
    try: return int(val)
    except (ValueError, TypeError): return default

def safe_bool(val, default):
    if isinstance(val, str):
        return val.lower() == "true"
    return bool(val) if val is not None else default

# Old temperature choices in shared links -> a temperature in the same band
OLD_TEMPERATURE_LINKS = {"Standard (>10°C)": 20.0, "Cool (0-10°C)": 5.0, "Freezing (<0°C)": -5.0}

def outside_band_from_old_link(query_params):
    # Links saved with an exact temperature, or with the first version's bands, open on the matching button
    degrees = OLD_TEMPERATURE_LINKS.get(query_params.get("temperature"), OUTSIDE_TEMPS[DEFAULTS["outside_band"]])
    degrees = safe_float(query_params.get("outside_temp"), degrees)
    if degrees < 0: return "Below 0"
    if degrees <= 10: return "0-10"
    return "10-25" if degrees <= 25 else "Above 25"

# Allowed values for anything that can arrive through a shared link
NUMBER_LIMITS = {
    "rider_kg": (40.0, 140.0), "bike_kg": (10.0, 30.0), "unsprung_kg": (2.0, 10.0),
    "sag_slider": (30.0, 35.0), "bias_slider": (55, 70), "pump_altitude": (0, 3000), "lowest_altitude": (0, 3000),
}

def allowed_choices(key):
    return {
        "outside_band": list(OUTSIDE_TEMPS),
        "pump_location": ["Inside", "Outside"],
        "trail_condition": ["Dry", "Wet", "Mud"],
        "style_select": list(STYLES),
        "previous_style": list(STYLES),
        "spring_override": ["Auto"] + [str(r) for r in range(300, 650, 5)],
        "neopos_override": ["Auto", "0", "1", "2", "3"],
        "valve_override": ["Auto"] + FORK_VALVES_OWNED,
        "shock_valve_override": ["Auto"] + list(SHOCK_VALVE_SPECS),
        "tire_casing_front": list(TIRE_CASINGS),
        "tire_casing_rear": list(TIRE_CASINGS),
        "tire_width": list(TIRE_WIDTHS),
        "tire_insert": list(TIRE_INSERTS),
        "problem_select": list(DIAGNOSTIC_PROBLEMS),
    }.get(key)

def clean_value(key, value):
    if key in NUMBER_LIMITS:
        low, high = NUMBER_LIMITS[key]
        return min(high, max(low, value))
    choices = allowed_choices(key)
    if choices is not None and value not in choices:
        return DEFAULTS[key]
    return value

# 3. The "Load Game" Function
def initialize_state():
    # A. Check URL for saved data
    query_params = st.query_params
    new_keys = [key for key in DEFAULTS if key not in st.session_state]
    
    # B. Load each key: URL Priority -> Default Fallback
    # Floats
    if "rider_kg" not in st.session_state:
        st.session_state.rider_kg = safe_float(query_params.get("rider_kg"), DEFAULTS["rider_kg"])
    if "bike_kg" not in st.session_state:
        st.session_state.bike_kg = safe_float(query_params.get("bike_kg"), DEFAULTS["bike_kg"])
    if "unsprung_kg" not in st.session_state:
        st.session_state.unsprung_kg = safe_float(query_params.get("unsprung_kg"), DEFAULTS["unsprung_kg"])
    if "sag_slider" not in st.session_state:
        st.session_state.sag_slider = safe_float(query_params.get("sag_slider"), DEFAULTS["sag_slider"])
        
    # Integers
    if "pump_altitude" not in st.session_state:
        st.session_state.pump_altitude = safe_int(query_params.get("pump_altitude"), DEFAULTS["pump_altitude"])
    if "lowest_altitude" not in st.session_state:
        st.session_state.lowest_altitude = safe_int(query_params.get("lowest_altitude"), DEFAULTS["lowest_altitude"])
    if "bias_slider" not in st.session_state:
        st.session_state.bias_slider = safe_int(query_params.get("bias_slider"), DEFAULTS["bias_slider"])

    # Booleans
    if "is_rec" not in st.session_state:
        st.session_state.is_rec = safe_bool(query_params.get("is_rec"), DEFAULTS["is_rec"])
    if "is_tubeless" not in st.session_state:
        st.session_state.is_tubeless = safe_bool(query_params.get("is_tubeless"), DEFAULTS["is_tubeless"])

    # Strings (Direct Load)
    if "outside_band" not in st.session_state:
        st.session_state.outside_band = query_params.get("outside_band") or outside_band_from_old_link(query_params)
    text_keys = [
        "pump_location", "trail_condition", "style_select", "previous_style",
        "spring_override", "neopos_override", "valve_override", "shock_valve_override",
        "tire_casing_front", "tire_casing_rear", "tire_width", "tire_insert", "problem_select"
    ]
    for key in text_keys:
        if key not in st.session_state:
            val = query_params.get(key, DEFAULTS[key])
            st.session_state[key] = val

    # C. Replace out-of-range or unknown values, so a bad link cannot crash the app
    for key in new_keys:
        st.session_state[key] = clean_value(key, st.session_state[key])

# 4. The "Save" Function (Run this on every interaction)
def sync_to_url():
    # Update URL with current Session State
    params = {}
    for key in DEFAULTS.keys():
        if key in st.session_state:
            params[key] = st.session_state[key]
    st.query_params.update(params)
    for old_key in ("temperature", "outside_temp", "room_temp", "altitude", "chainring_size"):  # no longer used
        if old_key in st.query_params:
            del st.query_params[old_key]

def reset_form_callback():
    st.query_params.clear()
    st.session_state.clear()

def update_style_logic():
    if not st.session_state.get('is_rec', False):
        s_key = st.session_state.style_select
        if s_key in STYLES:
            st.session_state.sag_slider = STYLES[s_key]["sag"]
            st.session_state.bias_slider = STYLES[s_key]["bias"]
    sync_to_url() # Force Save

def update_rec_logic():
    if st.session_state.is_rec:
        st.session_state.previous_style = st.session_state.style_select
        st.session_state.style_select = "Trail"
        st.session_state.sag_slider = 35.0
    else:
        st.session_state.style_select = st.session_state.get("previous_style", "Trail")
        update_style_logic()
    sync_to_url() # Force Save

# Initialize State (Load Game)
initialize_state()
# Save State (Ensure URL matches loaded state immediately)
sync_to_url()

# CSS / Styling
COLORS = {
    "petrol": "#005F60",
    "bg": "#0E1117",
    "card": "#262730",
    "text": "#FAFAFA",
    "accent": "#D4AF37",
    "alert": "#FF4B4B"
}

st.markdown(f"""
<style>
    .stApp {{ background-color: {COLORS['bg']}; color: {COLORS['text']}; }}
    h1, h2, h3 {{ color: {COLORS['petrol']} !important; }}
    div[data-testid="stMetricValue"] {{ color: {COLORS['accent']} !important; font-weight: 700; }}
    .stSelectbox div[data-baseweb="select"] > div {{ background-color: {COLORS['card']}; }}
    div[role="dialog"] {{ background-color: {COLORS['card']}; }}
    .stSlider [data-baseweb="slider"] {{ color: {COLORS['petrol']}; }}
    div[data-testid="stButtonGroup"] [role="radio"] {{ min-height: 2.75rem; }}
    .stButton>button {{ border: 1px solid {COLORS['accent']}; }}
</style>
""", unsafe_allow_html=True)

# ==========================================================
# 2. HELPER FUNCTIONS
# ==========================================================

# Recovery Mode = Trail setup with these two differences (plus the 35% sag preset)
RECOVERY_SHOCK_LSC_OPEN = 3   # extra shock compression clicks from closed (softer)
RECOVERY_PSI_BELOW_KG = 10    # fork floor: rider kg - 10 = low end of the Selva V manual chart (psi)

def get_temperature_band(outside_temp):
    if outside_temp > 10: return "Standard (>10°C)"
    if outside_temp >= 0: return "Cool (0-10°C)"
    return "Freezing (<0°C)"

def pump_pressure(riding_psi, riding_temp, pump_temp):
    # Gas law, constant volume: what to pump at pump_temp to have riding_psi at riding_temp
    absolute = riding_psi + CONFIG["ATMOSPHERE_PSI"]
    return absolute * (pump_temp + 273.15) / (riding_temp + 273.15) - CONFIG["ATMOSPHERE_PSI"]

def altitude_shift(pump_altitude, lowest_altitude):
    # psi to add when pumping so the gauge pressure is right at the lowest point of the ride
    def air_psi(metres):
        return CONFIG["ATMOSPHERE_PSI"] * (1 - 2.25577e-5 * metres) ** 5.25588
    return air_psi(lowest_altitude) - air_psi(pump_altitude)

def get_descent_note(style, is_recovery, outside_temp):
    if is_recovery or style != "Flow / Park": return None
    note = "**Long lift or shuttle descents:** the shock oil warms up and damping gets lighter. Check the rear after 2 or 3 runs. If it feels livelier, close Shock Rebound 1 click."
    if outside_temp < 0:
        note += " The extra rebound clicks for freezing weather may become too fast once the shock is warm."
    return note

def get_cold_notes(outside_temp, fork_valve, shock_valve):
    notes = []
    if outside_temp <= 10:
        parts = []
        for name, valve, softer_map in (("fork", fork_valve, SOFTER_FORK_VALVE), ("shock", shock_valve, SOFTER_SHOCK_VALVE)):
            softer = softer_map.get(valve)
            if softer: parts.append(f"{name}: {valve} to {softer}")
            else: parts.append(f"{name}: {valve} is already the softest in its series")
        notes.append("**High-speed compression:** cold oil is thicker, and the clicks may not cure harshness on fast hits. If it stays harsh, consider a softer CTS valve (" + "; ".join(parts) + ").")
    if outside_temp < 0:
        notes.append("**Long cold spells:** if it stays below 0°C for weeks, consider a softer tire compound and a lighter damping oil. Check with Formula before changing the oil.")
    return notes

def get_fork_cts(style, weight, is_recovery):
    if is_recovery: style = "Trail"
    if style == "Flow / Park": return "Blue"
    if style == "Trail": return "Gold"
    if style == "Steep / Tech": 
        return "Orange" if weight > 85 else "Gold"
    if style == "Alpine Epic":
        return "Purple" if weight < 75 else "Gold"
    if style == "Plush":
        return "Purple"
    return "Gold"

def get_shock_cts_ideal(style, weight, is_recovery):
    if is_recovery: style = "Trail"
    to_orange, to_green = SHOCK_CTS_CUTOFFS[style]
    if weight < to_orange: return "Gold"
    if to_green is not None and weight > to_green: return "Green"
    return "Orange"

def get_shock_cts_offset(style, weight, is_recovery, valve):
    # Compression clicks that make up for a fitted valve that is too soft (-) or too firm (+).
    # 0 inside the valve's own weight range, including the overlap; then phased in.
    if is_recovery: style = "Trail"
    to_orange, to_green = SHOCK_CTS_CUTOFFS[style]
    ideal = get_shock_cts_ideal(style, weight, is_recovery)
    if valve == ideal: return 0

    def full(other):
        return int(abs(SHOCK_VALVE_SPECS[valve]["support"] - SHOCK_VALVE_SPECS[other]["support"]) * 1.5)
    def phased(kg_outside):
        return math.ceil(max(0.0, kg_outside) / SHOCK_CTS_KG_PER_CLICK)

    if valve == "Gold":
        return -min(full("Green"), phased(weight - to_orange - SHOCK_CTS_OVERLAP_KG))
    if valve == "Orange":
        if ideal == "Gold":
            return min(full(ideal), phased(to_orange - SHOCK_CTS_OVERLAP_KG - weight))
        return -min(full(ideal), phased(weight - to_green - SHOCK_CTS_OVERLAP_KG))
    # Green
    if to_green is None:  # never recommended for this style: always corrected
        return min(full("Gold"), full("Orange") + phased(to_orange - SHOCK_CTS_OVERLAP_KG - weight))
    return min(full("Gold"), phased(to_green - SHOCK_CTS_OVERLAP_KG - weight))

def get_neopos_count(weight, style, is_recovery):
    if is_recovery: style = "Trail"
    val = 1
    if style in ["Flow / Park", "Steep / Tech"]: val += 1
    if style == "Plush": val = 0
    if weight > 85: val += 1
    if weight < 65: val = 0
    return max(0, min(3, val))

def calculate_setup(rider_kg, bike_kg, unsprung_kg, style_key, sag_target, bias_manual, pump_altitude, lowest_altitude, outside_temp, pump_location, room_temp, trail_condition, is_recovery, neopos_select, spring_override, fork_valve_override, shock_valve_override, tire_casing_front, tire_casing_rear, tire_width, tire_insert, is_tubeless, problem_select):
    if is_recovery: style_key = "Trail"  # also covers shared links that carry another style
    s_data = STYLES[style_key]
    
    # --- 1. CONFIGURATION ---
    neopos_rec = get_neopos_count(rider_kg, style_key, is_recovery)
    
    # CTS Selection
    fork_valve_ideal = get_fork_cts(style_key, rider_kg, is_recovery)
    shock_valve_ideal = get_shock_cts_ideal(style_key, rider_kg, is_recovery)
    
    # Fork Active
    if fork_valve_override == "Auto":
        fork_valve_active = fork_valve_ideal
        fork_valve_mismatch = False
    else:
        fork_valve_active = fork_valve_override
        fork_valve_mismatch = (fork_valve_active != fork_valve_ideal)
        
    # Shock Active
    if shock_valve_override == "Auto":
        shock_valve_active = shock_valve_ideal
    else:
        shock_valve_active = shock_valve_override
    lsc_shock_valve_offset = get_shock_cts_offset(style_key, rider_kg, is_recovery, shock_valve_active)
    shock_valve_mismatch = (lsc_shock_valve_offset != 0)  # both valves are fine in the overlap

    if neopos_select == "Auto": 
        neopos_installed = neopos_rec
    else: 
        neopos_installed = int(neopos_select)

    # --- 2. HYDRAULIC HANDSHAKE (Deltas) ---
    # Fork
    fork_ideal_scores = FORK_VALVE_SPECS.get(fork_valve_ideal, FORK_VALVE_SPECS["Gold"])
    fork_active_scores = FORK_VALVE_SPECS.get(fork_valve_active, FORK_VALVE_SPECS["Gold"])
    fork_support_delta = fork_active_scores["support"] - fork_ideal_scores["support"]
    fork_ramp_delta = fork_active_scores["ramp"] - fork_ideal_scores["ramp"]

    # Shock
    shock_ideal_scores = SHOCK_VALVE_SPECS.get(shock_valve_ideal, SHOCK_VALVE_SPECS["Orange"])
    shock_active_scores = SHOCK_VALVE_SPECS.get(shock_valve_active, SHOCK_VALVE_SPECS["Orange"])
    shock_support_delta = shock_active_scores["support"] - shock_ideal_scores["support"]

    # --- 3. SHOCK CALCULATIONS ---
    effective_bias_pct = bias_manual 
    total_mass_kg = rider_kg + bike_kg
    sprung_mass_kg = total_mass_kg - unsprung_kg
    rear_load_kg = sprung_mass_kg * (effective_bias_pct / 100.0)
    rear_load_lbs = rear_load_kg * 2.20462
    
    final_sag_pct = sag_target
    sag_mm = CONFIG["SHOCK_STROKE_MM"] * (final_sag_pct / 100.0)
    lr_at_sag = CONFIG["LEV_RATIO_START"] - (CONFIG["LEV_RATIO_COEFF"] * sag_mm)
    
    spring_force_lbs = rear_load_lbs * lr_at_sag
    shock_compress_in = sag_mm / 25.4
    raw_rate = spring_force_lbs / shock_compress_in
    mod_rate = raw_rate * CONFIG["MOD_FRICTION_CORRECTION"]
    ideal_rate_exact = int(mod_rate)
    
    if spring_override == "Auto":
        active_rate = ideal_rate_exact
        rate_mismatch = 0
    else:
        active_rate = int(spring_override)
        rate_mismatch = active_rate - ideal_rate_exact
        
    sag_actual_pct = final_sag_pct * (ideal_rate_exact / active_rate)

    # --- ADVANCED WEATHER LOGIC ---
    reb_adj_shock = 0
    lsc_adj_shock = 0
    reb_adj_fork = 0
    lsc_adj_fork = 0
    tire_psi_adj = 0.0
    temperature = get_temperature_band(outside_temp)
    pump_temp = room_temp if pump_location == "Inside" else outside_temp

    # 1. Temperature Logic
    if temperature == "Cool (0-10°C)":
        reb_adj_shock += 2; lsc_adj_shock += 1
        reb_adj_fork += 2; lsc_adj_fork += 1
        tire_psi_adj -= CONFIG["TIRE_DROP_COOL_PSI"]
    elif temperature == "Freezing (<0°C)":
        reb_adj_shock += 5; lsc_adj_shock += 3
        reb_adj_fork += 5; lsc_adj_fork += 2
        tire_psi_adj -= CONFIG["TIRE_DROP_FREEZING_PSI"]

    # 2. Condition Logic
    if trail_condition == "Wet":
        lsc_adj_shock += 1; lsc_adj_fork += 1  
        tire_psi_adj -= 1.0
    elif trail_condition == "Mud":
        lsc_adj_shock += 2; lsc_adj_fork += 2  
        tire_psi_adj -= 2.0
    
    if temperature == "Freezing (<0°C)" and trail_condition == "Dry":
        tire_psi_adj -= 1.0

    # --- DIAGNOSTIC LAYER (Post-Physics) ---
    diag_shock_reb = 0
    diag_shock_lsc = 0
    diag_fork_reb = 0
    diag_fork_lsc = 0
    diag_msg = None
    hardware_msg = None
    
    if problem_select != "None (Fresh Setup)":
        task = DIAGNOSTIC_PROBLEMS.get(problem_select, {})
        action = task.get("action", "")
        val = task.get("value", 0)
        diag_msg = task.get("msg", "")
        
        # Parse Actions
        if action == "soften_fork_lsc": diag_fork_lsc += val
        elif action == "stiffen_fork_lsc": diag_fork_lsc += val
        elif action == "slow_shock_reb": diag_shock_reb += val
        elif action == "speed_global_reb":
            diag_shock_reb += val
            diag_fork_reb += val
        elif action == "balance_pitch":
            diag_shock_reb -= 2
            diag_fork_reb += 1
        elif action == "braking_bumps":
            diag_shock_reb += val
            softer = SOFTER_SHOCK_VALVE.get(shock_valve_active)
            if softer:
                diag_msg += f" Shock: switch from {shock_valve_active} to the softer {softer} CTS Valve."
            else:
                diag_shock_lsc += 2
                diag_msg += f" {shock_valve_active} is already the softest shock valve, so Shock Compression is opened too (+2)."
        # Hardware Flags
        if action == "increase_spring_dynamic":
            # Calculate 5% of ideal rate, rounded to nearest 5 lbs for Sprindex
            adjustment = round((ideal_rate_exact * val) / 5) * 5
            adjustment = max(10, adjustment) 
            hardware_msg = f"⚠️ **Hardware Limit:** Increase Sprindex by **{adjustment} lbs** to stop harsh bottom-out."
        elif action == "softer_fork_valve":
            softer = SOFTER_FORK_VALVE.get(fork_valve_active)
            if softer:
                diag_msg += f" Switch from {fork_valve_active} to a softer CTS Valve: **{softer}**."
            else:
                diag_msg += f" {fork_valve_active} is already the softest CTS Valve in its series: check that pressure is not too high and rebound not too slow."
            hardware_msg = diag_msg
        elif action == "check_preload":
            hardware_msg = diag_msg

    # --- KINEMATIC LOGIC LAYER (NEW) ---
    kinematic_notes = []

    # KICKBACK & CHAIN GROWTH (Return Speed)
    # Physics: High chain tension fights return. Speed up rebound to compensate.
    kickback_reb_mod = 0
    if style_key in ["Steep / Tech", "Plush"]:
        kickback_reb_mod = KINEMATIC_MAP["KICKBACK_REB_OFFSET"]
        kinematic_notes.append(f"Kickback Mgmt (+{kickback_reb_mod} Reb)")
    
    # --- FINAL DAMPING APPLY ---
    # Shock Rebound
    # 6 clicks from closed (Formula MOD manual start) at 450 lbs/in, 1 click per 50 lbs/in, rounded to nearest
    reb_clicks = 6 - math.floor((active_rate - 450) / 50 + 0.5)
    reb_clicks += reb_adj_shock + diag_shock_reb
    # Apply Kinematics
    reb_clicks += kickback_reb_mod
    if diag_msg and problem_select == "Rear: Harsh on braking bumps" and reb_clicks > CONFIG["REBOUND_CLICKS_SHOCK"]:
        diag_msg = diag_msg.replace("Opened Shock Rebound (+1) so the rear recovers between hits.", "Shock Rebound is already fully open.")
    reb_clicks = max(1, min(CONFIG["REBOUND_CLICKS_SHOCK"], reb_clicks))
    
    # Shock Compression
    lsc_spring_comp = int(rate_mismatch / 25) 
    neopos_delta = neopos_installed - neopos_rec
    lsc_chassis_bal = 0
    if neopos_delta < 0: lsc_chassis_bal = -abs(neopos_delta)

    base_lsc = 9 + s_data["lsc_offset"] + lsc_spring_comp + lsc_chassis_bal + lsc_shock_valve_offset
    if final_sag_pct > 32.0: base_lsc -= 1
    
    base_lsc += lsc_adj_shock + diag_shock_lsc
    
    if is_recovery: base_lsc += RECOVERY_SHOCK_LSC_OPEN
    lsc_clicks = max(1, min(CONFIG["COMP_CLICKS_SHOCK"], base_lsc))

        # Fork
    base_psi = CONFIG["FORK_PSI_BASE_OFFSET"] + ((rider_kg - 75) * CONFIG["FORK_PSI_PER_KG"])
    neopos_correction = int(fork_ramp_delta / 3) 
    
    # 1. Enforce physical hardware locks
    if neopos_select == "Auto":
        final_neopos_count = max(0, min(3, neopos_installed - neopos_correction))
    else:
        final_neopos_count = neopos_installed # Respect explicit user input
        
    # 2. Calculate pneumatic deficit
    ideal_neopos_target = max(0, min(3, neopos_rec - neopos_correction))
    effective_neopos_delta = final_neopos_count - ideal_neopos_target
    
    # 3. Apply PSI safety compensation
    psi_safety = 0
    if effective_neopos_delta < 0: 
        psi_safety = abs(effective_neopos_delta) * 3.0
        
    raw_psi = base_psi - (final_neopos_count * CONFIG["NEOPOS_PSI_DROP"]) + psi_safety

    psi_correction_factor = 1.0 - (fork_support_delta * 0.03)
    final_psi = raw_psi * psi_correction_factor
    if is_recovery: final_psi = max(final_psi, rider_kg - RECOVERY_PSI_BELOW_KG)
    
    # Fork Rebound
    fork_reb = 10 - int((final_psi - 70) / 10)
    fork_reb += reb_adj_fork + diag_fork_reb
    fork_reb = max(2, min(CONFIG["REBOUND_CLICKS_FORK"], fork_reb))
    
    # Fork Compression
    lsc_valve_offset = int(fork_support_delta * 1.5)
    lsc_neopos_offset = 0
    if effective_neopos_delta < 0: lsc_neopos_offset = -abs(effective_neopos_delta)
    if effective_neopos_delta > 0: lsc_neopos_offset = effective_neopos_delta
    
    fork_lsc = 12
    if fork_valve_ideal == "Gold": fork_lsc = 7
    if fork_valve_ideal == "Orange": fork_lsc = 5
    if fork_valve_ideal == "Blue": fork_lsc = 4
    if fork_valve_ideal == "Purple": fork_lsc = 10
    if fork_valve_ideal == "Bronze": fork_lsc = 8
    
    fork_lsc += lsc_neopos_offset + lsc_valve_offset
    fork_lsc += lsc_adj_fork + diag_fork_lsc
    fork_lsc = max(0, min(12, fork_lsc))

    
        # --- TIRES (REFINED WITH MASS BIAS) ---
    weight_offset = (rider_kg - 75.0) / 5.0
    
    # Neutral bias is 65%. 
    # For every 1% increase in rear bias, add 0.2 psi to rear and subtract 0.2 psi from front.
    bias_shift = (effective_bias_pct - 65.0) * 0.2
    
    base_f = 23.0 + weight_offset - bias_shift
    base_r = 26.0 + weight_offset + bias_shift
    
    # Apply Casing Modifications
    casing_mod_f = TIRE_CASINGS.get(tire_casing_front, 0.0)
    base_f += casing_mod_f
    casing_mod_r = TIRE_CASINGS.get(tire_casing_rear, 0.0)
    base_r += casing_mod_r
    
    # Apply Width and Insert Modifications
    width_mod = TIRE_WIDTHS.get(tire_width, 0.0)
    base_f += width_mod
    base_r += width_mod
    
    insert_mod = TIRE_INSERTS.get(tire_insert, {"f": 0.0, "r": 0.0})
    base_f += insert_mod["f"]
    base_r += insert_mod["r"]
    
    # Tube Correction
    if not is_tubeless:
        base_f += 4.0
        base_r += 4.0
        
    # Style Specific Tweaks
    if style_key == "Flow / Park":
        base_f += 2.0; base_r += 2.0
    elif style_key == "Steep / Tech":
        base_f -= 1.0; base_r -= 1.0
    elif style_key == "Alpine Epic":
        base_f += 1.0; base_r += 1.0
    
    # Environmental Adjustment
    base_f += tire_psi_adj
    base_r += tire_psi_adj
    
    # Clamping and Final Calculation
    final_f_psi = max(18.0, min(35.0, base_f))
    final_r_psi = max(18.0, min(35.0, base_r))

    # Calculate Total Adjustment Values for Visualization
    shock_reb_total_adj = reb_adj_shock
    shock_lsc_total_adj = lsc_adj_shock
    fork_reb_total_adj = reb_adj_fork
    fork_lsc_total_adj = lsc_adj_fork

    alt_psi = altitude_shift(pump_altitude, lowest_altitude)

    return {
        "mod_rate": ideal_rate_exact,
        "active_rate": active_rate,
        "sag_actual": sag_actual_pct,
        "shock_reb": reb_clicks,
        "shock_lsc": lsc_clicks,
        "shock_reb_adj": shock_reb_total_adj,
        "shock_lsc_adj": shock_lsc_total_adj,
        "fork_psi": final_psi,  # while riding
        "fork_pump": pump_pressure(final_psi, outside_temp, pump_temp) + alt_psi,
        "fork_cts": fork_valve_active,
        "shock_cts": shock_valve_active,
        "shock_cts_ideal": shock_valve_ideal,
        "fork_neopos": final_neopos_count,
        "neopos_rec": neopos_rec,
        "fork_reb": fork_reb,
        "fork_lsc": fork_lsc,
        "fork_reb_adj": fork_reb_total_adj,
        "fork_lsc_adj": fork_lsc_total_adj,
        "sag": final_sag_pct,
        "bias": effective_bias_pct,
        "fork_valve_mismatch": fork_valve_mismatch,
        "shock_valve_mismatch": shock_valve_mismatch,
        "shock_valve_offset": lsc_shock_valve_offset,
        "fork_support_delta": fork_support_delta,
        "shock_support_delta": shock_support_delta,
        "tire_front": final_f_psi,
        "tire_rear": final_r_psi,
        "tire_front_pump": pump_pressure(final_f_psi, outside_temp, pump_temp) + alt_psi,
        "tire_rear_pump": pump_pressure(final_r_psi, outside_temp, pump_temp) + alt_psi,
        "cold_notes": get_cold_notes(outside_temp, fork_valve_active, shock_valve_active),
        "altitude_psi": alt_psi,
        "descent_note": get_descent_note(style_key, is_recovery, outside_temp),
        "diag_msg": diag_msg,
        "hardware_msg": hardware_msg,
        "diag_shock_reb_val": diag_shock_reb,
        "diag_shock_lsc_val": diag_shock_lsc,
        "diag_fork_reb_val": diag_fork_reb,
        "diag_fork_lsc_val": diag_fork_lsc,
        "kinematic_notes": kinematic_notes
    }

# ==========================================================
# 3. UI MAIN
# ==========================================================
col_title, col_reset = st.columns([0.8, 0.2])
with col_title:
    st.title("Nukeproof Mega v4 Setup")
    st.caption("Formula Suspension Expert (2026 Spec)")
with col_reset:
    if st.button("Reset", on_click=reset_form_callback, type="secondary"):
        pass 

# --- INPUT SECTION ---
st.subheader("1. Configuration")
col_w1, col_w2, col_w3 = st.columns(3)
with col_w1:
    rider_kg = st.number_input("Rider Weight (kg)", 40.0, 140.0, step=0.5, key="rider_kg", help="Fully kitted weight.")
with col_w2:
    bike_kg = st.number_input("Bike Weight (kg)", 10.0, 30.0, step=0.1, key="bike_kg")
with col_w3:
    unsprung_kg = st.number_input("Unsprung Mass (kg)", 2.0, 10.0, key="unsprung_kg")

col_rec, col_trail = st.columns(2)
with col_rec:
    st.write("") 
    st.write("") 
    is_rec = st.toggle("Recovery Mode", help="Trail setup with softer rear compression. Rebound stays controlled, fork pressure stays up.", key="is_rec", on_change=update_rec_logic)
with col_trail:
    trail_condition = pick_button("Trail Condition", ["Dry", "Wet", "Mud"], key="trail_condition")

col_out, col_pump = st.columns(2)
with col_out:
    outside_band = pick_button("Outside Temp (°C)", list(OUTSIDE_TEMPS), key="outside_band", help="Temperature where you will ride.")
    outside_temp = OUTSIDE_TEMPS[outside_band]
with col_pump:
    pump_location = pick_button("Where do you pump up?", ["Inside", "Outside"], key="pump_location", help="Outside: let the bike cool down or warm up to the outside temperature first.")
room_temp = INSIDE_TEMPS[outside_band]

with st.expander("Advanced"):
    st.caption("Altitude: only needed when you pump up at a different height than you ride. Equal heights change nothing.")
    adv1, adv2 = st.columns(2)
    with adv1:
        pump_altitude = st.number_input("Pumped up at (m)", 0, 3000, step=50, key="pump_altitude")
    with adv2:
        lowest_altitude = st.number_input("Lowest point of the ride (m)", 0, 3000, step=50, key="lowest_altitude")

st.markdown("---")

st.subheader("2. Tuning")
col_style, col_sag, col_bias = st.columns(3)
with col_style:
    style_key = pick_from_list("Riding Style", list(STYLES.keys()), key="style_select", on_change=update_style_logic, disabled=st.session_state.is_rec)
with col_sag:
    target_sag = st.slider("Target Sag (%)", 30.0, 35.0, key="sag_slider", step=0.5, help="Nukeproof Kinematic Limit")
with col_bias:
    target_bias = st.slider("Rear Bias (%)", 55, 70, key="bias_slider", help="Applied to Sprung Mass")

st.markdown("---")
st.subheader("3. Tires")
t1, t2, t3, t4, t5 = st.columns(5)
with t1:
    tire_casing_front = pick_from_list("Front Casing", list(TIRE_CASINGS.keys()), key="tire_casing_front")
with t2:
    tire_casing_rear = pick_from_list("Rear Casing", list(TIRE_CASINGS.keys()), key="tire_casing_rear")
with t3:
    tire_width = pick_from_list("Width", list(TIRE_WIDTHS.keys()), key="tire_width")
with t4:
    tire_insert = pick_from_list("Inserts", list(TIRE_INSERTS.keys()), key="tire_insert")
with t5:
    st.write("") 
    st.write("") 
    is_tubeless = st.toggle("Tubeless", value=True, key="is_tubeless")

# [NEW] DIAGNOSTICS SECTION
st.markdown("---")
st.subheader("4. Diagnostics (Post-Ride)")
problem_select = pick_from_list(
    "Did you experience any issues?",
    list(DIAGNOSTIC_PROBLEMS.keys()),
    key="problem_select"
)

# ==========================================================
# 4. CALCULATIONS & OUTPUT
# ==========================================================

rec_neopos_peek = get_neopos_count(rider_kg, style_key, is_rec)

st.divider()
c1, c2 = st.columns(2)

st.info("""
**Damping Reference:** Settings are clicks from **FULLY CLOSED** (Clockwise ↻).  
**0** = Max Damping (Stiff). **Higher #** = Min Damping (Soft).

**Formula Mod:** Comp: 17 | Reb: 13 Clicks  
**Formula Selva V:** Comp: 12 | Reb: 19 Clicks
""")

# --- LEFT COLUMN (SHOCK) ---
with c1:
    st.subheader("Formula MOD (Coil)")
    
    spring_options = ["Auto"] + [str(r) for r in range(300, 650, 5)] 
    spring_override = pick_from_list("Spring Rate (lbs)", options=spring_options, key="spring_override")
    shock_valve_options = ["Auto"] + list(SHOCK_VALVE_SPECS.keys())
    shock_valve_select = pick_button("CTS Valve (Shock)", shock_valve_options, help="Soft to firm: Gold, Orange, Green.", key="shock_valve_override")

# --- RIGHT COLUMN (FORK) ---
with c2:
    st.subheader("Formula Selva V (Air)")
    
    neopos_select = st.select_slider(
        "Neopos (Installed)", 
        options=["Auto", "0", "1", "2", "3"], 
        help=f"Auto recommends: {rec_neopos_peek}.", 
        key="neopos_override"
    )
    fork_valve_select = pick_button(
        "CTS Valve (Fork)", 
        ["Auto"] + FORK_VALVES_OWNED, 
        help="Linear: Purple (softer), Gold. Progressive: Bronze (softer), Blue.",
        key="valve_override"
    )

# --- RUN CALCULATION ---
# [FIXED] Using correct variable names from UI
res = calculate_setup(
    rider_kg, bike_kg, unsprung_kg, style_key, target_sag, target_bias, 
    pump_altitude, lowest_altitude, outside_temp, pump_location, room_temp, trail_condition, is_rec, 
    neopos_select, spring_override, 
    fork_valve_select,   # Corrected from fork_valve_override
    shock_valve_select,  # Corrected from shock_valve_override
    tire_casing_front, tire_casing_rear, tire_width, tire_insert, 
    is_tubeless, problem_select
)

# --- DISPLAY RESULTS ---
st.markdown("### 🛞 Tire Pressure")
tp1, tp2 = st.columns(2)
tp1.metric(f"Front Tire (pump {pump_location.lower()})", f"{res['tire_front_pump']:.1f} psi")
tp2.metric(f"Rear Tire (pump {pump_location.lower()})", f"{res['tire_rear_pump']:.1f} psi")

altitude_used = pump_altitude != lowest_altitude
ride_place = f" at {lowest_altitude} m" if altitude_used else ""
if altitude_used:
    st.info(f"⛰️ **Altitude: {res['altitude_psi']:+.1f} psi** on tires and fork (pumped at {pump_altitude} m, lowest point {lowest_altitude} m).")
if pump_location == "Inside":
    st.info(f"**ℹ️ Pump inside** with the bike at about {room_temp:.0f}°C. Riding at about {outside_temp:.0f}°C{ride_place} this becomes: front {res['tire_front']:.1f} psi, rear {res['tire_rear']:.1f} psi, fork {res['fork_psi']:.1f} psi.")
elif altitude_used:
    st.info(f"**ℹ️ Pump outside** once the bike has cooled or warmed to the outside temperature. Riding{ride_place} this becomes: front {res['tire_front']:.1f} psi, rear {res['tire_rear']:.1f} psi, fork {res['fork_psi']:.1f} psi.")
else:
    st.info(f"**ℹ️ Pump outside** once the bike has cooled or warmed to the outside temperature. The pressures shown are the riding pressures.")

for note in res['cold_notes']:
    st.info(f"❄️ {note}")

if res['descent_note']:
    st.info(f"🚠 {res['descent_note']}")

st.markdown("---")

# Display Diagnostic Message
if res['diag_msg']:
    st.info(f"🔧 **Diagnostic Active:** {res['diag_msg']}")

with c1:
    st.metric("Spring Rate", f"{res['active_rate']} lbs", delta=f"Ideal: {res['mod_rate']} lbs", delta_color="off")
    if abs(res['sag_actual'] - res['sag']) > 2.0:
        st.caption(f"⚠️ **Geometry Shift:** Estimated Sag {res['sag_actual']:.1f}%")
    
    # [HARDWARE WARNING - SHOCK]
    if res['hardware_msg'] and "Sprindex" in res['hardware_msg']:
        st.error(res['hardware_msg'])
    elif res['hardware_msg'] and "Preload" in res['hardware_msg']:
        st.warning(res['hardware_msg'])

    st.metric("CTS Valve", res['shock_cts'])

    d1, d2 = st.columns(2)
    
    # Custom Delta String for Shock
    reb_parts = []
    if res['diag_shock_reb_val'] != 0: reb_parts.append(f"{res['diag_shock_reb_val']:+d} (Diag)")
    if res['shock_reb_adj'] != 0: reb_parts.append(f"{res['shock_reb_adj']:+d} (Winter)")
    d_reb_str = ", ".join(reb_parts) if reb_parts else None

    # Build Compression string with Kinematics
    d_lsc_str = []
    if res['diag_shock_lsc_val'] != 0: d_lsc_str.append(f"{res['diag_shock_lsc_val']:+d} (Diag)")
    if res['shock_lsc_adj'] != 0: d_lsc_str.append(f"{res['shock_lsc_adj']:+d} (Cond)")

    d1.metric("Rebound", f"{res['shock_reb']}", delta=d_reb_str)
    d2.metric("Compression", f"{res['shock_lsc']}", delta=", ".join(d_lsc_str) if d_lsc_str else None)
    
    if res['shock_valve_mismatch']:
        st.warning(f"⚠️ **Shock Compensation Active**")
        st.caption(f"Valve: {res['shock_cts']} (Ideal: {res['shock_cts_ideal']}). Compression offset to compensate: {res['shock_valve_offset']:+d}.")
    elif res['shock_cts'] != res['shock_cts_ideal']:
        st.caption(f"{res['shock_cts']} is fine here too: your weight is close to the change to {res['shock_cts_ideal']}.")

with c2:
    st.metric(f"Pressure (pump {pump_location.lower()})", f"{res['fork_pump']:.1f} psi", delta=f"Active: {res['fork_neopos']} Neopos")
    
    # [HARDWARE WARNING - FORK]
    if res['hardware_msg'] and "CTS Valve" in res['hardware_msg']:
        st.error(res['hardware_msg'])

    h1, h2 = st.columns(2)
    h1.metric("CTS Valve", res['fork_cts'])
    
    neo_label = f"{res['fork_neopos']}"
    if res['fork_neopos'] != res['neopos_rec']:
        neo_label += f" (Rec: {res['neopos_rec']})"
    h2.metric("Neopos Count", neo_label, delta_color="off")
    
    d3, d4 = st.columns(2)
    
    # Custom Delta String for Fork
    reb_parts = []
    if res['diag_fork_reb_val'] != 0: reb_parts.append(f"{res['diag_fork_reb_val']:+d} (Diag)")
    if res['fork_reb_adj'] != 0: reb_parts.append(f"{res['fork_reb_adj']:+d} (Winter)")
    f_reb_str = ", ".join(reb_parts) if reb_parts else None

    f_lsc_str = []
    if res['diag_fork_lsc_val'] != 0: f_lsc_str.append(f"{res['diag_fork_lsc_val']:+d} (Diag)")
    if res['fork_lsc_adj'] != 0: f_lsc_str.append(f"{res['fork_lsc_adj']:+d} (Cond)")

    d3.metric("Rebound", f"{res['fork_reb']}", delta=f_reb_str)
    d4.metric("Compression", f"{res['fork_lsc']}", delta=", ".join(f_lsc_str) if f_lsc_str else None)
    
    if res['fork_valve_mismatch']:
        st.warning(f"⚠️ **Valve Compensation Active**")
        action = "Lowered" if res['fork_support_delta'] > 0 else "Increased"
        st.caption(f"• PSI/LSC {action} for {res['fork_cts']} support.")
    
    if is_rec:
        st.info("Recovery: softer rear compression, fork pressure held up.")


# PDF Generation
def pdf_safe(text):
    # The PDF's built-in font only covers Latin-1: drop emoji and Markdown bold
    text = text.replace('\u26a0\ufe0f', '').replace('**', '').strip()
    return text.encode('latin-1', 'replace').decode('latin-1')

def generate_pdf(data):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", 'B', 16)
    pdf.cell(200, 10, "Nukeproof Mega v4 Setup Report", ln=True, align='C')
    pdf.set_font("Arial", size=11)
    pdf.ln(5)
    
    # 1. Base Configuration
    pdf.set_font("Arial", 'B', 12)
    pdf.cell(200, 8, "Configuration & Environment", ln=True)
    pdf.set_font("Arial", size=10)
    pdf.cell(200, 6, f"Rider: {rider_kg}kg | Bike: {bike_kg}kg | Unsprung: {unsprung_kg}kg", ln=True)
    pdf.cell(200, 6, f"Style: {style_key} | Outside: {outside_band} °C | Cond: {trail_condition}", ln=True)
    pump_text = f"Inside at about {room_temp:.0f}°C" if pump_location == "Inside" else "Outside, at riding temperature"
    pdf.cell(200, 6, f"Pumped up: {pump_text}", ln=True)
    if altitude_used:
        pdf.cell(200, 6, f"Altitude: pumped at {pump_altitude} m, lowest point {lowest_altitude} m ({data['altitude_psi']:+.1f} psi)", ln=True)
    pdf.cell(200, 6, f"Recovery: {'Active' if is_rec else 'Inactive'}", ln=True)
    
    # 2. Kinematics & Targets
    pdf.ln(4)
    pdf.set_font("Arial", 'B', 12)
    pdf.cell(200, 8, "Kinematics & Targets", ln=True)
    pdf.set_font("Arial", size=10)
    pdf.cell(200, 6, f"Target Sag: {target_sag}% | Rear Bias: {target_bias}%", ln=True)
    pdf.cell(200, 6, f"Estimated Actual Sag: {data['sag_actual']:.1f}%", ln=True)
    
    # 3. Tires
    pdf.ln(4)
    pdf.set_font("Arial", 'B', 12)
    pdf.cell(200, 8, "Tires & Wheels", ln=True)
    pdf.set_font("Arial", size=10)
    pdf.cell(200, 6, f"Front: pump to {data['tire_front_pump']:.1f} psi ({data['tire_front']:.1f} psi riding) | Casing: {tire_casing_front}", ln=True)
    pdf.cell(200, 6, f"Rear: pump to {data['tire_rear_pump']:.1f} psi ({data['tire_rear']:.1f} psi riding) | Casing: {tire_casing_rear}", ln=True)
    pdf.cell(200, 6, f"Width: {tire_width} | Inserts: {tire_insert} | Tubeless: {'Yes' if is_tubeless else 'No'}", ln=True)

    # 4. Diagnostics & Warnings
    if problem_select != "None (Fresh Setup)" or data['hardware_msg'] or data['diag_msg']:
        pdf.ln(4)
        pdf.set_font("Arial", 'B', 12)
        pdf.set_text_color(200, 0, 0)
        pdf.cell(200, 8, "Diagnostics & Warnings", ln=True)
        pdf.set_font("Arial", size=10)
        if problem_select != "None (Fresh Setup)":
            pdf.multi_cell(0, 6, f"Reported Issue: {problem_select}")
        if data['diag_msg']:
            pdf.multi_cell(0, 6, f"Action: {pdf_safe(data['diag_msg'])}")
        if data['hardware_msg'] and data['hardware_msg'] != data['diag_msg']:
            pdf.multi_cell(0, 6, f"Hardware Warning: {pdf_safe(data['hardware_msg'])}")
        pdf.set_text_color(0, 0, 0)
        
    # 5. Formula MOD
    pdf.ln(4)
    pdf.set_font("Arial", 'B', 12)
    pdf.cell(200, 8, "Formula MOD (Rear Shock)", ln=True)
    pdf.set_font("Arial", size=10)
    pdf.cell(200, 6, f"Spring Rate: {data['active_rate']} lbs (Ideal: {data['mod_rate']} lbs)", ln=True)
    pdf.cell(200, 6, f"CTS Valve: {data['shock_cts']} (Ideal: {data['shock_cts_ideal']})", ln=True)
    
    reb_str = f"{data['shock_reb']} clicks"
    total_shock_reb_adj = data['shock_reb_adj'] + data['diag_shock_reb_val']
    if total_shock_reb_adj != 0:
        reb_str += f" (includes {total_shock_reb_adj:+d} offset)"
    pdf.cell(200, 6, f"Rebound: {reb_str}", ln=True)
    
    lsc_str = f"{data['shock_lsc']} clicks"
    total_shock_lsc_adj = data['shock_lsc_adj'] + data['diag_shock_lsc_val']
    if total_shock_lsc_adj != 0:
        lsc_str += f" (includes {total_shock_lsc_adj:+d} offset)"
    pdf.cell(200, 6, f"Compression: {lsc_str}", ln=True)

    # 6. Formula Selva V
    pdf.ln(4)
    pdf.set_font("Arial", 'B', 12)
    pdf.cell(200, 8, "Formula Selva V (Fork)", ln=True)
    pdf.set_font("Arial", size=10)
    pdf.cell(200, 6, f"Pressure: pump to {data['fork_pump']:.1f} psi ({data['fork_psi']:.1f} psi riding)", ln=True)
    pdf.cell(200, 6, f"Neopos: {data['fork_neopos']} installed (Recommended: {data['neopos_rec']})", ln=True)
    pdf.cell(200, 6, f"CTS Valve: {data['fork_cts']}", ln=True)
    
    fork_reb_str = f"{data['fork_reb']} clicks"
    total_fork_reb_adj = data['fork_reb_adj'] + data['diag_fork_reb_val']
    if total_fork_reb_adj != 0:
        fork_reb_str += f" (includes {total_fork_reb_adj:+d} offset)"
    pdf.cell(200, 6, f"Rebound: {fork_reb_str}", ln=True)
    
    fork_lsc_str = f"{data['fork_lsc']} clicks"
    total_fork_lsc_adj = data['fork_lsc_adj'] + data['diag_fork_lsc_val']
    if total_fork_lsc_adj != 0:
        fork_lsc_str += f" (includes {total_fork_lsc_adj:+d} offset)"
    pdf.cell(200, 6, f"Compression: {fork_lsc_str}", ln=True)
    
    # 7. Cold Weather Notes
    if data['cold_notes']:
        pdf.ln(4)
        pdf.set_font("Arial", 'B', 12)
        pdf.cell(200, 8, "Cold Weather Notes", ln=True)
        pdf.set_font("Arial", size=10)
        for note in data['cold_notes']:
            pdf.multi_cell(0, 6, pdf_safe(note))

    if data['descent_note']:
        pdf.ln(4)
        pdf.set_font("Arial", size=10)
        pdf.multi_cell(0, 6, pdf_safe(data['descent_note']))

    # 8. Kinematic Notes
    if data['kinematic_notes']:
        pdf.ln(4)
        pdf.set_font("Arial", 'I', 10)
        notes_str = ", ".join(data['kinematic_notes'])
        pdf.multi_cell(0, 6, f"Applied Kinematic Adjustments: {notes_str}")

    return pdf.output(dest="S").encode("latin-1")

st.caption("Calculations valid for Nukeproof Mega v4 (Size L) + Formula Selva V 2025 + Formula Mod 2025")

# --- PDF EXPORT BUTTON ---
st.markdown("---")
try:
    pdf_bytes = generate_pdf(res)
    
    # Generate dynamic filename
    current_date = datetime.now().strftime("%Y-%m-%d") 
    unique_number = datetime.now().strftime("%H%M%S") 
    dynamic_filename = f"{current_date}_{unique_number}_nukeproof_setup_report.pdf"

    st.download_button(
        label="Export PDF Report",
        data=pdf_bytes,
        file_name=dynamic_filename,
        mime="application/pdf",
        type="primary"
    )
except Exception as e:
    st.error(f"PDF Generation Error: {e}")