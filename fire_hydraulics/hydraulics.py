"""Pump discharge pressure: PDP = NP + FL + EP."""

from __future__ import annotations

from .presets import PSI_PER_FOOT_ELEVATION


def friction_loss_psi(coefficient: float, flow_gpm: float, length_ft: float) -> float:
    """
    Friction loss for a single hose line (common fire-service form):
    FL = C * (Q/100)^2 * (L/100)
    """
    q = flow_gpm / 100.0
    l = length_ft / 100.0
    return coefficient * (q * q) * l


def elevation_pressure_psi(elevation_ft: float) -> float:
    """EP from vertical change (feet); positive when the nozzle is above the pump."""
    return PSI_PER_FOOT_ELEVATION * elevation_ft


def pump_discharge_pressure_psi(
    nozzle_pressure_psi: float,
    friction_loss_psi_value: float,
    elevation_pressure_psi_value: float,
) -> float:
    return nozzle_pressure_psi + friction_loss_psi_value + elevation_pressure_psi_value


def compute_line(
    *,
    nozzle_pressure_psi: float,
    flow_gpm: float,
    coefficient: float,
    hose_length_ft: float,
    elevation_ft: float,
) -> tuple[float, float, float, float]:
    """
    Returns (FL, EP, PDP, NP) given NP used for PDP.
    NP is echoed for clarity; FL uses Q and C,L.
    """
    np_ = nozzle_pressure_psi
    fl = friction_loss_psi(coefficient, flow_gpm, hose_length_ft)
    ep = elevation_pressure_psi(elevation_ft)
    pdp = pump_discharge_pressure_psi(np_, fl, ep)
    return (fl, ep, pdp, np_)
