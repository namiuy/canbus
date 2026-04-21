"""Decodificador SAE J1939 para maquinaria agricola.

Referencia: SAE J1939-71 (Application Layer)
PGNs comunes para motor, transmision, GPS, diagnostico, PTO, hidraulica.

Cada SPN (Suspect Parameter Number) tiene su formula de conversion.
Los valores 0xFF o 0xFFFF significan "no disponible" en J1939.
"""


def decode_j1939(pgn, data_bytes):
    """Decodifica un PGN J1939 y retorna dict de SPNs decodificados.

    Args:
        pgn: PGN number (int)
        data_bytes: lista de bytes (ints 0-255)

    Returns:
        dict con SPNs decodificados: {"spn_name": {"value": x, "unit": "u"}, ...}
        o None si PGN no reconocido
    """
    decoder = PGN_DECODERS.get(pgn)
    if decoder is None:
        return None
    return decoder(data_bytes)


def _not_available(val, na_val):
    """Retorna True si el valor es 'not available' segun J1939."""
    return val >= na_val


# ============================================================
# Motor (EEC1, EEC2, ET1, EFLP, LFE, EEC3, IC1)
# ============================================================

def _decode_eec1(d):
    """PGN 61444 - Electronic Engine Controller 1."""
    result = {}
    # SPN 899: Engine Torque Mode (byte 0, bits 0-3)
    if d[0] != 0xFF:
        result["Torque Mode"] = {"value": d[0] & 0x0F, "unit": ""}

    # SPN 512: Driver Demand Torque (byte 1): val - 125 %
    if d[1] != 0xFF:
        result["Driver Demand %"] = {"value": d[1] - 125, "unit": "%"}

    # SPN 513: Actual Engine Torque (byte 2): val - 125 %
    if d[2] != 0xFF:
        result["Engine Torque %"] = {"value": d[2] - 125, "unit": "%"}

    # SPN 190: Engine Speed (bytes 3-4): val * 0.125 rpm
    rpm_raw = d[3] | (d[4] << 8)
    if not _not_available(rpm_raw, 0xFFFF):
        result["RPM Motor"] = {"value": round(rpm_raw * 0.125, 1), "unit": "rpm"}

    # SPN 1483: Source Address (byte 5)
    if d[5] != 0xFF:
        result["SA Controlador"] = {"value": d[5], "unit": ""}

    return result


def _decode_eec2(d):
    """PGN 61443 - Electronic Engine Controller 2."""
    result = {}
    # SPN 91: Accelerator Pedal Position (byte 1): val * 0.4 %
    if d[1] != 0xFF:
        result["Acelerador %"] = {"value": round(d[1] * 0.4, 1), "unit": "%"}

    # SPN 92: Engine Load (byte 2): val %
    if d[2] != 0xFF:
        result["Carga Motor %"] = {"value": d[2], "unit": "%"}

    return result


def _decode_et1(d):
    """PGN 65262 - Engine Temperature 1."""
    result = {}
    # SPN 110: Engine Coolant Temp (byte 0): val - 40 C
    if d[0] != 0xFF:
        result["Temp Coolant"] = {"value": d[0] - 40, "unit": "\u00b0C"}

    # SPN 174: Fuel Temp (byte 1): val - 40 C
    if d[1] != 0xFF:
        result["Temp Combustible"] = {"value": d[1] - 40, "unit": "\u00b0C"}

    # SPN 175: Engine Oil Temp (bytes 2-3): val * 0.03125 - 273 C
    oil_raw = d[2] | (d[3] << 8)
    if not _not_available(oil_raw, 0xFFFF):
        result["Temp Aceite"] = {"value": round(oil_raw * 0.03125 - 273, 1), "unit": "\u00b0C"}

    # SPN 176: Turbo Oil Temp (bytes 4-5): val * 0.03125 - 273 C
    turbo_raw = d[4] | (d[5] << 8)
    if not _not_available(turbo_raw, 0xFFFF):
        result["Temp Aceite Turbo"] = {"value": round(turbo_raw * 0.03125 - 273, 1), "unit": "\u00b0C"}

    # SPN 52: Engine Intercooler Temp (byte 6): val - 40 C
    if d[6] != 0xFF:
        result["Temp Intercooler"] = {"value": d[6] - 40, "unit": "\u00b0C"}

    return result


def _decode_eflp(d):
    """PGN 65263 - Engine Fluid Level/Pressure."""
    result = {}
    # SPN 94: Fuel Delivery Pressure (byte 0): val * 4 kPa
    if d[0] != 0xFF:
        result["Presion Combustible"] = {"value": d[0] * 4, "unit": "kPa"}

    # SPN 22: Extended Crankcase Blow-by Pressure (byte 1): val * 0.05 kPa
    if d[1] != 0xFF:
        result["Presion Carter"] = {"value": round(d[1] * 0.05, 2), "unit": "kPa"}

    # SPN 98: Engine Oil Level (byte 2): val * 0.4 %
    if d[2] != 0xFF:
        result["Nivel Aceite %"] = {"value": round(d[2] * 0.4, 1), "unit": "%"}

    # SPN 100: Engine Oil Pressure (byte 3): val * 4 kPa
    if d[3] != 0xFF:
        result["Presion Aceite"] = {"value": d[3] * 4, "unit": "kPa"}

    # SPN 101: Crankcase Pressure (bytes 4-5): val * 0.0078125 kPa
    crank_raw = d[4] | (d[5] << 8)
    if not _not_available(crank_raw, 0xFFFF):
        result["Presion Ciguenal"] = {"value": round(crank_raw * 0.0078125, 2), "unit": "kPa"}

    # SPN 109: Coolant Pressure (byte 6): val * 2 kPa
    if d[6] != 0xFF:
        result["Presion Coolant"] = {"value": d[6] * 2, "unit": "kPa"}

    # SPN 111: Coolant Level (byte 7): val * 0.4 %
    if d[7] != 0xFF:
        result["Nivel Coolant %"] = {"value": round(d[7] * 0.4, 1), "unit": "%"}

    return result


def _decode_lfe(d):
    """PGN 65266 - Fuel Economy (Liquid)."""
    result = {}
    # SPN 183: Fuel Rate (bytes 0-1): val * 0.05 L/h
    rate_raw = d[0] | (d[1] << 8)
    if not _not_available(rate_raw, 0xFFFF):
        result["Consumo"] = {"value": round(rate_raw * 0.05, 2), "unit": "L/h"}

    # SPN 184: Instantaneous Fuel Economy (bytes 2-3): val * 0.00195312 km/L
    econ_raw = d[2] | (d[3] << 8)
    if not _not_available(econ_raw, 0xFFFF):
        result["Economia Inst"] = {"value": round(econ_raw * 0.00195312, 3), "unit": "km/L"}

    # SPN 185: Average Fuel Economy (bytes 4-5): val * 0.00195312 km/L
    avg_raw = d[4] | (d[5] << 8)
    if not _not_available(avg_raw, 0xFFFF):
        result["Economia Prom"] = {"value": round(avg_raw * 0.00195312, 3), "unit": "km/L"}

    return result


def _decode_hours(d):
    """PGN 65253 - Engine Hours, Revolutions."""
    result = {}
    # SPN 247: Total Engine Hours (bytes 0-3): val * 0.05 hr
    hrs_raw = d[0] | (d[1] << 8) | (d[2] << 16) | (d[3] << 24)
    if hrs_raw != 0xFFFFFFFF:
        result["Horas Motor"] = {"value": round(hrs_raw * 0.05, 1), "unit": "hr"}

    # SPN 249: Total Engine Revolutions (bytes 4-7): val * 1000 rev
    rev_raw = d[4] | (d[5] << 8) | (d[6] << 16) | (d[7] << 24)
    if rev_raw != 0xFFFFFFFF:
        result["Rev Totales"] = {"value": rev_raw * 1000, "unit": "rev"}

    return result


def _decode_ic1(d):
    """PGN 65270 - Inlet/Exhaust Conditions 1."""
    result = {}
    # SPN 102: Boost Pressure (byte 0): val * 2 kPa
    if d[0] != 0xFF:
        result["Presion Turbo"] = {"value": d[0] * 2, "unit": "kPa"}

    # SPN 105: Intake Manifold Temp (byte 2): val - 40 C
    if d[2] != 0xFF:
        result["Temp Admision"] = {"value": d[2] - 40, "unit": "\u00b0C"}

    # SPN 173: Exhaust Gas Temp (bytes 5-6): val * 0.03125 - 273 C
    egt_raw = d[5] | (d[6] << 8)
    if not _not_available(egt_raw, 0xFFFF):
        result["Temp Escape"] = {"value": round(egt_raw * 0.03125 - 273, 1), "unit": "\u00b0C"}

    return result


# ============================================================
# Transmision (ETC1, ETC2, TCO1)
# ============================================================

def _decode_etc1(d):
    """PGN 61442 - Electronic Transmission Controller 1."""
    result = {}
    # SPN 522: Input Shaft Speed (bytes 0-1): val * 0.125 rpm
    in_raw = d[0] | (d[1] << 8)
    if not _not_available(in_raw, 0xFFFF):
        result["RPM Entrada Trans"] = {"value": round(in_raw * 0.125, 1), "unit": "rpm"}

    # SPN 523: Output Shaft Speed (bytes 2-3): val * 0.125 rpm
    out_raw = d[2] | (d[3] << 8)
    if not _not_available(out_raw, 0xFFFF):
        result["RPM Salida Trans"] = {"value": round(out_raw * 0.125, 1), "unit": "rpm"}

    return result


def _decode_etc2(d):
    """PGN 61445 - Electronic Transmission Controller 2."""
    result = {}
    # SPN 524: Selected Gear (byte 0): val - 125
    if d[0] != 0xFF:
        result["Marcha Selec"] = {"value": d[0] - 125, "unit": ""}

    # SPN 526: Current Gear (byte 3): val - 125
    if d[3] != 0xFF:
        result["Marcha Actual"] = {"value": d[3] - 125, "unit": ""}

    return result


def _decode_tco1(d):
    """PGN 65132 - Tachograph (vehicle speed)."""
    result = {}
    # SPN 84: Wheel-Based Vehicle Speed (bytes 6-7): val / 256 km/h
    spd_raw = d[6] | (d[7] << 8)
    if not _not_available(spd_raw, 0xFFFF):
        result["Velocidad Rueda"] = {"value": round(spd_raw / 256.0, 1), "unit": "km/h"}

    return result


# ============================================================
# Velocidad Vehiculo (CCVS)
# ============================================================

def _decode_ccvs(d):
    """PGN 65265 - Cruise Control/Vehicle Speed."""
    result = {}
    # SPN 84: Wheel-Based Vehicle Speed (bytes 1-2): val / 256 km/h
    spd_raw = d[1] | (d[2] << 8)
    if not _not_available(spd_raw, 0xFFFF):
        result["Velocidad"] = {"value": round(spd_raw / 256.0, 1), "unit": "km/h"}

    # SPN 595: Cruise Control Active (byte 3, bit 0)
    if d[3] != 0xFF:
        result["Cruise Control"] = {"value": "ON" if (d[3] & 0x01) else "OFF", "unit": ""}

    # SPN 86: Brake Switch (byte 3, bits 2-3)
    if d[3] != 0xFF:
        result["Freno"] = {"value": "ON" if (d[3] & 0x04) else "OFF", "unit": ""}

    return result


# ============================================================
# GPS / Navegacion (VP - Vehicle Position)
# ============================================================

def _decode_vp(d):
    """PGN 65267 - Vehicle Position."""
    result = {}
    # SPN 584: Latitude (bytes 0-3): val * 1e-7 - 210 degrees
    lat_raw = d[0] | (d[1] << 8) | (d[2] << 16) | (d[3] << 24)
    if lat_raw != 0xFFFFFFFF:
        result["Latitud"] = {"value": round(lat_raw * 1e-7 - 210.0, 7), "unit": "\u00b0"}

    # SPN 585: Longitude (bytes 4-7): val * 1e-7 - 210 degrees
    lon_raw = d[4] | (d[5] << 8) | (d[6] << 16) | (d[7] << 24)
    if lon_raw != 0xFFFFFFFF:
        result["Longitud"] = {"value": round(lon_raw * 1e-7 - 210.0, 7), "unit": "\u00b0"}

    return result


def _decode_vd(d):
    """PGN 65256 - Vehicle Direction/Speed."""
    result = {}
    # SPN 165: Compass Bearing (bytes 0-1): val / 128 degrees
    bear_raw = d[0] | (d[1] << 8)
    if not _not_available(bear_raw, 0xFFFF):
        result["Rumbo"] = {"value": round(bear_raw / 128.0, 1), "unit": "\u00b0"}

    # SPN 517: Navigation Speed (bytes 2-3): val / 256 km/h
    nav_raw = d[2] | (d[3] << 8)
    if not _not_available(nav_raw, 0xFFFF):
        result["Vel GPS"] = {"value": round(nav_raw / 256.0, 1), "unit": "km/h"}

    # SPN 586: Altitude (bytes 4-5): val * 0.125 - 2500 m
    alt_raw = d[4] | (d[5] << 8)
    if not _not_available(alt_raw, 0xFFFF):
        result["Altitud"] = {"value": round(alt_raw * 0.125 - 2500, 1), "unit": "m"}

    return result


# ============================================================
# PTO (Power Take-Off)
# ============================================================

def _decode_pto(d):
    """PGN 65091 - PTO Drive Engagement."""
    result = {}
    # SPN 984: PTO Engagement (byte 0, bits 0-1)
    if d[0] != 0xFF:
        engaged = (d[0] & 0x03)
        result["PTO Enganche"] = {"value": "ON" if engaged == 1 else "OFF", "unit": ""}

    # SPN 985: PTO Economy Mode (byte 0, bits 6-7)
    if d[0] != 0xFF:
        eco = (d[0] >> 6) & 0x03
        result["PTO Economia"] = {"value": "ON" if eco == 1 else "OFF", "unit": ""}

    return result


def _decode_pto_speed(d):
    """PGN 65264 - PTO Speed."""
    result = {}
    # SPN 1037: Front PTO Speed (bytes 0-1): val * 0.125 rpm
    front_raw = d[0] | (d[1] << 8)
    if not _not_available(front_raw, 0xFFFF):
        result["RPM PTO Front"] = {"value": round(front_raw * 0.125, 1), "unit": "rpm"}

    # SPN 1038: Rear PTO Speed (bytes 2-3): val * 0.125 rpm
    rear_raw = d[2] | (d[3] << 8)
    if not _not_available(rear_raw, 0xFFFF):
        result["RPM PTO Rear"] = {"value": round(rear_raw * 0.125, 1), "unit": "rpm"}

    return result


# ============================================================
# Diagnostico (DM1 - Active Diagnostic Trouble Codes)
# ============================================================

def _decode_dm1(d):
    """PGN 65226 - Active DTCs (DM1)."""
    result = {}
    # Lamp status (bytes 0-1)
    if d[0] != 0xFF:
        result["Lamp Protect"] = {"value": "ON" if (d[0] & 0x04) else "OFF", "unit": ""}
        result["Lamp Amber"] = {"value": "ON" if (d[0] & 0x10) else "OFF", "unit": ""}
        result["Lamp Red"] = {"value": "ON" if (d[0] & 0x40) else "OFF", "unit": ""}
    if d[1] != 0xFF:
        result["Lamp MIL"] = {"value": "ON" if (d[1] & 0x04) else "OFF", "unit": ""}

    # DTC (bytes 2-5): SPN (19 bits) + FMI (5 bits) + OC (7 bits)
    if len(d) >= 6 and d[2] != 0xFF:
        spn = d[2] | (d[3] << 8) | ((d[4] & 0xE0) << 11)
        fmi = d[4] & 0x1F
        oc = d[5] & 0x7F
        result["DTC SPN"] = {"value": spn, "unit": ""}
        result["DTC FMI"] = {"value": fmi, "unit": ""}
        result["DTC Count"] = {"value": oc, "unit": ""}

    return result


# ============================================================
# Hidraulica
# ============================================================

def _decode_ati(d):
    """PGN 65098 - Aux Temp / Hydraulic Oil Temp."""
    result = {}
    # SPN 177: Hydraulic Oil Temp (bytes 0-1): val * 0.03125 - 273 C
    hyd_raw = d[0] | (d[1] << 8)
    if not _not_available(hyd_raw, 0xFFFF):
        result["Temp Hidraulico"] = {"value": round(hyd_raw * 0.03125 - 273, 1), "unit": "\u00b0C"}

    return result


def _decode_afp(d):
    """PGN 65099 - Aux Pressure / Hydraulic Pressure."""
    result = {}
    # SPN 2911: Hydraulic Pressure (bytes 0-1): val * 0.1 kPa
    if len(d) >= 2:
        p_raw = d[0] | (d[1] << 8)
        if not _not_available(p_raw, 0xFFFF):
            result["Presion Hidraulico"] = {"value": round(p_raw * 0.1, 1), "unit": "kPa"}

    return result


# ============================================================
# Nivel de combustible
# ============================================================

def _decode_dd(d):
    """PGN 65276 - Dash Display."""
    result = {}
    # SPN 96: Fuel Level 1 (byte 1): val * 0.4 %
    if d[1] != 0xFF:
        result["Nivel Combustible"] = {"value": round(d[1] * 0.4, 1), "unit": "%"}

    # SPN 38: Washer Fluid Level (byte 0): val * 0.4 %
    if d[0] != 0xFF:
        result["Nivel Lavaparabrisas"] = {"value": round(d[0] * 0.4, 1), "unit": "%"}

    return result


def _decode_ambient(d):
    """PGN 65269 - Ambient Conditions."""
    result = {}
    # SPN 108: Barometric Pressure (byte 0): val * 0.5 kPa
    if d[0] != 0xFF:
        result["Presion Atm"] = {"value": round(d[0] * 0.5, 1), "unit": "kPa"}

    # SPN 171: Ambient Air Temp (bytes 3-4): val * 0.03125 - 273 C
    if len(d) >= 5:
        temp_raw = d[3] | (d[4] << 8)
        if not _not_available(temp_raw, 0xFFFF):
            result["Temp Ambiente"] = {"value": round(temp_raw * 0.03125 - 273, 1), "unit": "\u00b0C"}

    return result


# ============================================================
# Tabla PGN -> decoder
# ============================================================

PGN_DECODERS = {
    # Motor
    61444: _decode_eec1,      # Electronic Engine Controller 1
    61443: _decode_eec2,      # Electronic Engine Controller 2
    65262: _decode_et1,       # Engine Temperature 1
    65263: _decode_eflp,      # Engine Fluid Level/Pressure
    65266: _decode_lfe,       # Fuel Economy
    65253: _decode_hours,     # Engine Hours
    65270: _decode_ic1,       # Inlet/Exhaust Conditions 1

    # Transmision
    61442: _decode_etc1,      # Electronic Transmission Controller 1
    61445: _decode_etc2,      # Electronic Transmission Controller 2
    65132: _decode_tco1,      # Tachograph

    # Velocidad vehiculo
    65265: _decode_ccvs,      # Cruise Control/Vehicle Speed

    # GPS
    65267: _decode_vp,        # Vehicle Position
    65256: _decode_vd,        # Vehicle Direction/Speed

    # PTO
    65091: _decode_pto,       # PTO Drive Engagement
    65264: _decode_pto_speed, # PTO Speed

    # Diagnostico
    65226: _decode_dm1,       # Active DTCs

    # Hidraulica
    65098: _decode_ati,       # Hydraulic Oil Temp
    65099: _decode_afp,       # Hydraulic Pressure

    # Nivel combustible / display
    65276: _decode_dd,        # Dash Display
    65269: _decode_ambient,   # Ambient Conditions
}

# Nombre legible de cada PGN
PGN_NAMES = {
    61444: "EEC1 - Motor",
    61443: "EEC2 - Motor",
    65262: "ET1 - Temp Motor",
    65263: "EFLP - Fluidos Motor",
    65266: "LFE - Consumo",
    65253: "HOURS - Horas Motor",
    65270: "IC1 - Admision/Escape",
    61442: "ETC1 - Transmision",
    61445: "ETC2 - Transmision",
    65132: "TCO1 - Tacografo",
    65265: "CCVS - Vel Vehiculo",
    65267: "VP - Posicion GPS",
    65256: "VD - Direccion/Vel",
    65091: "PTO - Enganche",
    65264: "PTO - Velocidad",
    65226: "DM1 - Diagnostico",
    65098: "ATI - Temp Hidraulico",
    65099: "AFP - Presion Hidraulico",
    65276: "DD - Display",
    65269: "AMB - Condiciones Amb",
}
