"""Dropdown presets for hose, nozzles, friction, and length."""

# Hose inside diameter labels (informational; friction C is chosen separately).
HOSE_DIAMETERS: list[tuple[str, float]] = [
    ('1.5"', 1.5),
    ('1.75"', 1.75),
    ('2.0"', 2.0),
    ('2.5"', 2.5),
    ('3.0"', 3.0),
]

# Friction loss coefficient C in FL = C * (Q/100)^2 * (L/100) for single hose line.
# Values are typical training-book ranges; user should pick what matches their SOG / hose card.
FRICTION_COEFFICIENTS: list[tuple[str, float]] = [
    ('1.5" — typical ~24', 24.0),
    ('1.75" — typical ~15.5', 15.5),
    ('2.0" — typical ~8', 8.0),
    ('2.5" — typical ~2', 2.0),
    ('3.0" — typical ~0.8', 0.8),
]

# Hose length presets (feet).
HOSE_LENGTHS_FT: list[int] = [50, 100, 150, 200, 250, 300, 400, 500]

# Nozzle presets: (label, nozzle_pressure_psi, flow_gpm)
NOZZLE_TYPES: list[tuple[str, float, float]] = [
    ('Fog — 95 GPM @ 75 PSI', 75.0, 95.0),
    ('Fog — 125 GPM @ 100 PSI', 100.0, 125.0),
    ('Smooth bore 7/8" (~160 GPM @ 50 PSI)', 50.0, 160.0),
    ('Smooth bore 15/16" (~180 GPM @ 50 PSI)', 50.0, 180.0),
    ('Smooth bore 1" (~210 GPM @ 50 PSI)', 50.0, 210.0),
    ('Handheld master — 250 GPM @ 75 PSI', 75.0, 250.0),
]

# Elevation pressure: EP (psi) ≈ 0.5 * height_ft (nozzle above pump); negative if below.
PSI_PER_FOOT_ELEVATION = 0.5
