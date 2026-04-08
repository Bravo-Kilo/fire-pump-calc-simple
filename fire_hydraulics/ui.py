"""Flet UI: PDP calculator, engine selection, SQLite saves."""

from __future__ import annotations

import sqlite3

import flet as ft

from fire_hydraulics import __version__
from fire_hydraulics import database as db
from fire_hydraulics.hydraulics import compute_line
from fire_hydraulics.presets import (
    FRICTION_COEFFICIENTS,
    HOSE_DIAMETERS,
    HOSE_LENGTHS_FT,
    NOZZLE_TYPES,
)

# Option key for "type your own" (avoid leading underscores — some Flet builds mishandle them).
CUSTOM_KEY = "user_custom"
LEGACY_CUSTOM_KEY = "__custom__"


def _is_custom_dropdown(dd: ft.Dropdown) -> bool:
    """Detect Custom… selection even if the control reports the option text instead of key."""
    v = dd.value
    if v in (None, ""):
        return False
    if v in (CUSTOM_KEY, LEGACY_CUSTOM_KEY):
        return True
    for o in dd.options or []:
        key = getattr(o, "key", None)
        text = getattr(o, "text", None)
        if key in (CUSTOM_KEY, LEGACY_CUSTOM_KEY) and (v == key or v == text):
            return True
    return False


def _opt_key_label(key: str, label: str) -> ft.dropdown.Option:
    return ft.dropdown.Option(key=key, text=label)


def main(page: ft.Page) -> None:
    page.title = f"Fire Hydraulics Calculator v{__version__}"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 20
    page.scroll = ft.ScrollMode.AUTO

    # Avoid clearing saved-setup dropdown / double-loading when applying a saved row programmatically.
    setup_apply_guard = {"active": False}

    db.init_db()
    if not db.list_engines():
        db.add_engine("Unassigned")

    # —— Result / intermediate values ——
    np_text = ft.Text("—", size=18, weight=ft.FontWeight.W_500)
    fl_text = ft.Text("—", size=18, weight=ft.FontWeight.W_500)
    ep_text = ft.Text("—", size=18, weight=ft.FontWeight.W_500)
    pdp_text = ft.Text("—", size=22, weight=ft.FontWeight.BOLD, color=ft.Colors.RED_700)

    # —— Engine ——
    engine_dd = ft.Dropdown(label="Fire engine", width=280)
    new_engine_tf = ft.TextField(
        label="New engine name",
        hint_text="e.g. Engine 42",
        dense=True,
        width=240,
    )

    def refresh_engines(select_id: int | None = None) -> None:
        engines = db.list_engines()
        engine_dd.options = [_opt_key_label(str(e.id), e.name) for e in engines]
        if engines:
            if select_id is not None and any(e.id == select_id for e in engines):
                engine_dd.value = str(select_id)
            elif engine_dd.value is None or not any(
                str(e.id) == engine_dd.value for e in engines
            ):
                engine_dd.value = str(engines[0].id)
        page.update()

    def _on_engine_select(_: ft.ControlEvent) -> None:
        if setup_apply_guard["active"]:
            return
        saved_setup_engine_dd.value = "none"
        refresh_saved_setup_layout_dropdown(None, layout_select_id="none")
        page.update()

    engine_dd.on_select = _on_engine_select

    # —— Saved line setups: engine first, then layouts for that engine only ——
    saved_setup_engine_dd = ft.Dropdown(
        label="Engine",
        width=260,
        hint_text="— Select engine —",
    )
    saved_setup_layout_dd = ft.Dropdown(
        label="Saved layout",
        width=320,
        hint_text="Layouts for selected engine",
    )

    def refresh_saved_setup_engine_dropdown(select_id: str | None = None) -> None:
        engines = db.list_engines()
        opts: list[ft.dropdown.Option] = [
            _opt_key_label("none", "— Select engine —"),
        ]
        for e in engines:
            opts.append(_opt_key_label(str(e.id), e.name))
        saved_setup_engine_dd.options = opts
        want = select_id if select_id is not None else saved_setup_engine_dd.value
        keys = [getattr(o, "key", None) for o in opts]
        if want and want in keys:
            saved_setup_engine_dd.value = want
        else:
            saved_setup_engine_dd.value = "none"
        page.update()

    def refresh_saved_setup_layout_dropdown(
        engine_id_str: str | None,
        layout_select_id: str | None = None,
    ) -> None:
        opts: list[ft.dropdown.Option] = [
            _opt_key_label("none", "— Select layout —"),
        ]
        if engine_id_str and engine_id_str != "none":
            eid = int(engine_id_str)
            for r in db.list_saved_line_setups():
                if int(r["engine_id"]) == eid:
                    opts.append(_opt_key_label(f"sl{r['id']}", r["setup_name"]))
        saved_setup_layout_dd.options = opts
        want = layout_select_id
        if want is None:
            want = saved_setup_layout_dd.value
        keys = [getattr(o, "key", None) for o in opts]
        if want and want in keys:
            saved_setup_layout_dd.value = want
        else:
            saved_setup_layout_dd.value = "none"
        page.update()

    def on_saved_engine_select(_: ft.ControlEvent) -> None:
        if setup_apply_guard["active"]:
            return
        eng = saved_setup_engine_dd.value or "none"
        refresh_saved_setup_layout_dropdown(
            eng if eng != "none" else None,
            layout_select_id="none",
        )
        page.update()

    def on_saved_layout_select(_: ft.ControlEvent) -> None:
        if setup_apply_guard["active"]:
            return
        v = saved_setup_layout_dd.value or ""
        if not v or v == "none":
            return
        if not v.startswith("sl"):
            return
        sid = int(v[2:])
        row = db.get_saved_line_setup(sid)
        if row is None:
            eng = saved_setup_engine_dd.value or "none"
            refresh_saved_setup_layout_dropdown(
                eng if eng != "none" else None,
                layout_select_id="none",
            )
            _snack("That saved layout is no longer available.")
            page.update()
            return
        apply_saved_line_setup_row(row)

    saved_setup_engine_dd.on_select = on_saved_engine_select
    saved_setup_layout_dd.on_select = on_saved_layout_select

    def _resolve_diameter_key(
        hose_label: str | None, diameter_inches: float | None
    ) -> tuple[str, str]:
        label = (hose_label or "").strip()
        for i, (lab, _) in enumerate(HOSE_DIAMETERS):
            if lab == label:
                return f"d{i}", ""
        for p in db.list_user_line_presets(db.CAT_DIAMETER):
            if p.label == label:
                return f"ud{p.id}", ""
        if diameter_inches is not None:
            return CUSTOM_KEY, str(diameter_inches)
        return CUSTOM_KEY, label or ""

    def _resolve_nozzle_key(
        nozzle_label: str, npv: float, qv: float
    ) -> tuple[str, str, str]:
        nl = (nozzle_label or "").strip()
        for i, (lab, n, q) in enumerate(NOZZLE_TYPES):
            if lab == nl:
                return f"n{i}", "", ""
        for p in db.list_user_line_presets(db.CAT_NOZZLE):
            if p.label == nl:
                return f"un{p.id}", "", ""
        for i, (lab, n, q) in enumerate(NOZZLE_TYPES):
            if abs(n - npv) < 0.06 and abs(q - qv) < 0.6:
                return f"n{i}", "", ""
        for p in db.list_user_line_presets(db.CAT_NOZZLE):
            if abs(p.num1 - npv) < 0.06 and abs((p.num2 or 0.0) - qv) < 0.6:
                return f"un{p.id}", "", ""
        return CUSTOM_KEY, str(npv), str(qv)

    def _resolve_c_key(coeff: float) -> tuple[str, str]:
        for i, (_, c) in enumerate(FRICTION_COEFFICIENTS):
            if abs(c - coeff) < 1e-4:
                return f"c{i}", ""
        for p in db.list_user_line_presets(db.CAT_FRICTION):
            if abs(p.num1 - coeff) < 1e-4:
                return f"uc{p.id}", ""
        return CUSTOM_KEY, str(coeff)

    def _resolve_len_key(length_ft: float) -> tuple[str, str]:
        for v in HOSE_LENGTHS_FT:
            if abs(float(v) - length_ft) < 0.06:
                return f"l{v}", ""
        for p in db.list_user_line_presets(db.CAT_LENGTH):
            if abs(p.num1 - length_ft) < 0.06:
                return f"ul{p.id}", ""
        return CUSTOM_KEY, str(length_ft)

    def _diameter_inches_snapshot() -> float | None:
        v = diam_dd.value or ""
        if _is_custom_dropdown(diam_dd):
            return _float_or(diam_custom.value, 0.0)
        if v.startswith("d") and v[1:].isdigit():
            i = int(v[1:])
            if 0 <= i < len(HOSE_DIAMETERS):
                return HOSE_DIAMETERS[i][1]
        if v.startswith("ud"):
            p = db.get_user_line_preset(int(v[2:]))
            if p:
                return p.num1
        return None

    def apply_saved_line_setup_row(row: sqlite3.Row) -> None:
        setup_apply_guard["active"] = True
        try:
            refresh_engines(select_id=int(row["engine_id"]))
            dk, dtxt = _resolve_diameter_key(
                row["hose_diameter_label"], row["diameter_inches"]
            )
            nk, npt, nqt = _resolve_nozzle_key(
                row["nozzle_label"] or "",
                float(row["nozzle_pressure_psi"]),
                float(row["flow_gpm"]),
            )
            ck, ctxt = _resolve_c_key(float(row["coefficient"]))
            lk, ltxt = _resolve_len_key(float(row["hose_length_ft"]))
            elev_tf.value = str(float(row["elevation_ft"]))
            diam_custom.value = dtxt
            nozzle_np_custom.value = npt
            nozzle_q_custom.value = nqt
            c_custom.value = ctxt
            len_custom.value = ltxt
            refresh_line_dropdowns(
                diam_value=dk,
                nozzle_value=nk,
                c_value=ck,
                len_value=lk,
            )
            _sync_custom_panels_from_dropdowns()
            eid_str = str(int(row["engine_id"]))
            refresh_saved_setup_engine_dropdown(select_id=eid_str)
            refresh_saved_setup_layout_dropdown(
                eid_str, layout_select_id=f"sl{row['id']}"
            )
            calculate()
        finally:
            setup_apply_guard["active"] = False
            page.update()

    named_setup_name_tf = ft.TextField(
        label="Named line setup",
        hint_text="e.g. bumper line",
        width=280,
        dense=True,
    )

    def save_named_line_setup_click(_: ft.ControlEvent) -> None:
        if not engine_dd.value:
            _snack("Choose a fire engine in Assignment (or add one) before saving a named setup.")
            page.update()
            return
        name = (named_setup_name_tf.value or "").strip()
        if not name:
            _snack("Enter a name for this line setup (e.g. bumper line).")
            page.update()
            return
        try:
            nlab, npv, qv = _nozzle_label_and_np_q()
            c = _coefficient()
            hl = _hose_length()
            el = _float_or(elev_tf.value, 0.0)
            sid = db.upsert_saved_line_setup(
                engine_id=int(engine_dd.value),
                setup_name=name,
                hose_diameter_label=_diameter_label(),
                diameter_inches=_diameter_inches_snapshot(),
                nozzle_label=nlab,
                nozzle_pressure_psi=npv,
                flow_gpm=qv,
                coefficient=c,
                hose_length_ft=hl,
                elevation_ft=el,
            )
            eid_str = str(int(engine_dd.value))
            refresh_saved_setup_engine_dropdown(select_id=eid_str)
            refresh_saved_setup_layout_dropdown(
                eid_str, layout_select_id=f"sl{sid}"
            )
            page.snack_bar = ft.SnackBar(ft.Text(f"Saved line setup “{name}”."))
            page.snack_bar.open = True
        except Exception as ex:  # noqa: BLE001
            _snack(str(ex))
        page.update()

    save_named_setup_btn = ft.OutlinedButton(
        "Save named line setup",
        icon=ft.Icons.SAVE_OUTLINED,
        on_click=save_named_line_setup_click,
    )

    # —— Dropdowns + custom fields + save-preset row ——
    diam_dd = ft.Dropdown(label="Hose diameter", width=300)
    diam_custom = ft.TextField(
        label="Custom diameter (inches)",
        keyboard_type=ft.KeyboardType.NUMBER,
        width=200,
    )
    diam_preset_name = ft.TextField(
        label="Name this preset",
        hint_text="e.g. 2\" preconnect",
        dense=True,
        width=240,
    )
    diam_save_btn = ft.OutlinedButton(
        "Save to list",
        icon=ft.Icons.BOOKMARK_ADD_OUTLINED,
    )
    diam_preset_row = ft.Row(
        [diam_preset_name, diam_save_btn],
        spacing=12,
    )
    diam_custom_section = ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "Custom hose diameter",
                    size=13,
                    weight=ft.FontWeight.W_500,
                    color=ft.Colors.GREY_800,
                ),
                ft.Row([diam_custom], wrap=True, spacing=12),
                diam_preset_row,
            ],
            spacing=8,
            tight=True,
        ),
        visible=False,
    )

    nozzle_dd = ft.Dropdown(label="Nozzle type", width=420)
    nozzle_np_custom = ft.TextField(
        label="NP (PSI)",
        keyboard_type=ft.KeyboardType.NUMBER,
        width=120,
    )
    nozzle_q_custom = ft.TextField(
        label="Flow (GPM)",
        keyboard_type=ft.KeyboardType.NUMBER,
        width=120,
    )
    nozzle_preset_name = ft.TextField(
        label="Name this preset",
        hint_text="e.g. Blitzfire 150 GPM",
        dense=True,
        width=240,
    )
    nozzle_save_btn = ft.OutlinedButton(
        "Save to list",
        icon=ft.Icons.BOOKMARK_ADD_OUTLINED,
    )
    nozzle_preset_row = ft.Row(
        [nozzle_preset_name, nozzle_save_btn],
        spacing=12,
    )
    nozzle_custom_section = ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "Custom nozzle (NP and flow)",
                    size=13,
                    weight=ft.FontWeight.W_500,
                    color=ft.Colors.GREY_800,
                ),
                ft.Row([nozzle_np_custom, nozzle_q_custom], wrap=True, spacing=12),
                nozzle_preset_row,
            ],
            spacing=8,
            tight=True,
        ),
        visible=False,
    )

    c_dd = ft.Dropdown(label="Friction coefficient C", width=380)
    c_custom = ft.TextField(
        label="Custom C",
        keyboard_type=ft.KeyboardType.NUMBER,
        width=160,
    )
    c_preset_name = ft.TextField(
        label="Name this preset",
        dense=True,
        width=240,
    )
    c_save_btn = ft.OutlinedButton(
        "Save to list",
        icon=ft.Icons.BOOKMARK_ADD_OUTLINED,
    )
    c_preset_row = ft.Row(
        [c_preset_name, c_save_btn],
        spacing=12,
    )
    c_custom_section = ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "Custom friction coefficient C",
                    size=13,
                    weight=ft.FontWeight.W_500,
                    color=ft.Colors.GREY_800,
                ),
                ft.Row([c_custom], wrap=True, spacing=12),
                c_preset_row,
            ],
            spacing=8,
            tight=True,
        ),
        visible=False,
    )

    len_dd = ft.Dropdown(label="Hose length (ft)", width=260)
    len_custom = ft.TextField(
        label="Custom length (ft)",
        keyboard_type=ft.KeyboardType.NUMBER,
        width=160,
    )
    len_preset_name = ft.TextField(
        label="Name this preset",
        hint_text="e.g. Long driveway lay",
        dense=True,
        width=240,
    )
    len_save_btn = ft.OutlinedButton(
        "Save to list",
        icon=ft.Icons.BOOKMARK_ADD_OUTLINED,
    )
    len_preset_row = ft.Row(
        [len_preset_name, len_save_btn],
        spacing=12,
    )
    len_custom_section = ft.Container(
        content=ft.Column(
            [
                ft.Text(
                    "Custom hose length",
                    size=13,
                    weight=ft.FontWeight.W_500,
                    color=ft.Colors.GREY_800,
                ),
                ft.Row([len_custom], wrap=True, spacing=12),
                len_preset_row,
            ],
            spacing=8,
            tight=True,
        ),
        visible=False,
    )

    def build_diameter_options() -> list[ft.dropdown.Option]:
        opts = [
            _opt_key_label(f"d{i}", lab) for i, (lab, _) in enumerate(HOSE_DIAMETERS)
        ]
        for p in db.list_user_line_presets(db.CAT_DIAMETER):
            opts.append(_opt_key_label(f"ud{p.id}", p.label))
        opts.append(_opt_key_label(CUSTOM_KEY, "Custom…"))
        return opts

    def build_nozzle_options() -> list[ft.dropdown.Option]:
        opts = [
            _opt_key_label(f"n{i}", lab) for i, (lab, _, _) in enumerate(NOZZLE_TYPES)
        ]
        for p in db.list_user_line_presets(db.CAT_NOZZLE):
            opts.append(_opt_key_label(f"un{p.id}", p.label))
        opts.append(_opt_key_label(CUSTOM_KEY, "Custom…"))
        return opts

    def build_friction_options() -> list[ft.dropdown.Option]:
        opts = [
            _opt_key_label(f"c{i}", lab) for i, (lab, _) in enumerate(FRICTION_COEFFICIENTS)
        ]
        for p in db.list_user_line_presets(db.CAT_FRICTION):
            opts.append(_opt_key_label(f"uc{p.id}", p.label))
        opts.append(_opt_key_label(CUSTOM_KEY, "Custom…"))
        return opts

    def build_length_options() -> list[ft.dropdown.Option]:
        opts = [_opt_key_label(f"l{v}", str(v)) for v in HOSE_LENGTHS_FT]
        for p in db.list_user_line_presets(db.CAT_LENGTH):
            opts.append(_opt_key_label(f"ul{p.id}", p.label))
        opts.append(_opt_key_label(CUSTOM_KEY, "Custom…"))
        return opts

    def refresh_line_dropdowns(
        *,
        diam_value: str | None = None,
        nozzle_value: str | None = None,
        c_value: str | None = None,
        len_value: str | None = None,
    ) -> None:
        dv = diam_value if diam_value is not None else diam_dd.value
        nv = nozzle_value if nozzle_value is not None else nozzle_dd.value
        cv = c_value if c_value is not None else c_dd.value
        lv = len_value if len_value is not None else len_dd.value

        diam_dd.options = build_diameter_options()
        nozzle_dd.options = build_nozzle_options()
        c_dd.options = build_friction_options()
        len_dd.options = build_length_options()

        def pick(opts: list[ft.dropdown.Option], want: str | None) -> str | None:
            keys = [getattr(o, "key", None) for o in opts]
            if want and want in keys:
                return want
            return keys[0] if keys else None

        diam_dd.value = pick(diam_dd.options, dv)
        nozzle_dd.value = pick(nozzle_dd.options, nv)
        c_dd.value = pick(c_dd.options, cv)
        len_dd.value = pick(len_dd.options, lv)

    elev_tf = ft.TextField(
        label="Elevation (+ft nozzle above pump)",
        value="0",
        keyboard_type=ft.KeyboardType.NUMBER,
        width=280,
        hint_text="0.5 PSI per ft",
    )

    save_label_tf = ft.TextField(
        label="Save label (optional)",
        hint_text="e.g. Side A attack line",
        width=320,
    )

    history_column = ft.Column(spacing=8)

    def _float_or(s: str, default: float = 0.0) -> float:
        s = (s or "").strip()
        if not s:
            return default
        return float(s)

    def _diameter_label() -> str:
        v = diam_dd.value or ""
        if _is_custom_dropdown(diam_dd):
            return diam_custom.value.strip() or "Custom"
        if v.startswith("ud"):
            p = db.get_user_line_preset(int(v[2:]))
            return p.label if p else "—"
        if v.startswith("d") and v[1:].isdigit():
            i = int(v[1:])
            if 0 <= i < len(HOSE_DIAMETERS):
                return HOSE_DIAMETERS[i][0]
        return "—"

    def _nozzle_label_and_np_q() -> tuple[str, float, float]:
        v = nozzle_dd.value or ""
        if _is_custom_dropdown(nozzle_dd):
            npv = _float_or(nozzle_np_custom.value, 100.0)
            qv = _float_or(nozzle_q_custom.value, 100.0)
            return ("Custom", npv, qv)
        if v.startswith("un"):
            p = db.get_user_line_preset(int(v[2:]))
            if p:
                return (p.label, p.num1, p.num2 or 0.0)
        if v.startswith("n") and v[1:].isdigit():
            i = int(v[1:])
            if 0 <= i < len(NOZZLE_TYPES):
                lab, npv, qv = NOZZLE_TYPES[i]
                return (lab, npv, qv)
        return ("—", 100.0, 100.0)

    def _coefficient() -> float:
        v = c_dd.value or ""
        if _is_custom_dropdown(c_dd):
            return _float_or(c_custom.value, 2.0)
        if v.startswith("uc"):
            p = db.get_user_line_preset(int(v[2:]))
            if p:
                return p.num1
        if v.startswith("c") and v[1:].isdigit():
            i = int(v[1:])
            if 0 <= i < len(FRICTION_COEFFICIENTS):
                return FRICTION_COEFFICIENTS[i][1]
        return 2.0

    def _hose_length() -> float:
        v = len_dd.value or ""
        if _is_custom_dropdown(len_dd):
            return max(0.0, _float_or(len_custom.value, 100.0))
        if v.startswith("ul"):
            p = db.get_user_line_preset(int(v[2:]))
            if p:
                return max(0.0, p.num1)
        if v.startswith("l") and len(v) > 1 and v[1:].isdigit():
            return float(v[1:])
        return 100.0

    def _set_diam_custom_visible(show: bool) -> None:
        diam_custom_section.visible = show

    def _set_nozzle_custom_visible(show: bool) -> None:
        nozzle_custom_section.visible = show

    def _set_c_custom_visible(show: bool) -> None:
        c_custom_section.visible = show

    def _set_len_custom_visible(show: bool) -> None:
        len_custom_section.visible = show

    def _sync_custom_panels_from_dropdowns() -> None:
        """Keep panels in sync (e.g. after reload); Flet may report text or key for Custom."""
        _set_diam_custom_visible(_is_custom_dropdown(diam_dd))
        _set_nozzle_custom_visible(_is_custom_dropdown(nozzle_dd))
        _set_c_custom_visible(_is_custom_dropdown(c_dd))
        _set_len_custom_visible(_is_custom_dropdown(len_dd))

    def _on_diam_change(_: ft.ControlEvent) -> None:
        _set_diam_custom_visible(_is_custom_dropdown(diam_dd))
        page.update()

    def _on_nozzle_change(_: ft.ControlEvent) -> None:
        _set_nozzle_custom_visible(_is_custom_dropdown(nozzle_dd))
        page.update()

    def _on_c_change(_: ft.ControlEvent) -> None:
        _set_c_custom_visible(_is_custom_dropdown(c_dd))
        page.update()

    def _on_len_change(_: ft.ControlEvent) -> None:
        _set_len_custom_visible(_is_custom_dropdown(len_dd))
        page.update()

    # Flet Dropdown fires `on_select` when the choice changes (not `on_change`).
    diam_dd.on_select = _on_diam_change
    nozzle_dd.on_select = _on_nozzle_change
    c_dd.on_select = _on_c_change
    len_dd.on_select = _on_len_change

    def _snack(msg: str) -> None:
        page.snack_bar = ft.SnackBar(ft.Text(msg))
        page.snack_bar.open = True

    def save_diameter_preset(_: ft.ControlEvent) -> None:
        try:
            inches = _float_or(diam_custom.value, 0.0)
            p = db.add_user_line_preset(
                category=db.CAT_DIAMETER,
                label=diam_preset_name.value,
                num1=inches,
                num2=None,
            )
            refresh_line_dropdowns(diam_value=f"ud{p.id}")
            _set_diam_custom_visible(False)
            diam_preset_name.value = ""
            page.snack_bar = ft.SnackBar(ft.Text("Diameter preset saved."))
            page.snack_bar.open = True
        except sqlite3.IntegrityError:
            _snack("A preset with that name already exists.")
        except Exception as ex:  # noqa: BLE001
            _snack(str(ex))
        page.update()

    def save_nozzle_preset(_: ft.ControlEvent) -> None:
        try:
            npv = _float_or(nozzle_np_custom.value, 100.0)
            qv = _float_or(nozzle_q_custom.value, 100.0)
            p = db.add_user_line_preset(
                category=db.CAT_NOZZLE,
                label=nozzle_preset_name.value,
                num1=npv,
                num2=qv,
            )
            refresh_line_dropdowns(nozzle_value=f"un{p.id}")
            _set_nozzle_custom_visible(False)
            nozzle_preset_name.value = ""
            page.snack_bar = ft.SnackBar(ft.Text("Nozzle preset saved."))
            page.snack_bar.open = True
        except sqlite3.IntegrityError:
            _snack("A preset with that name already exists.")
        except Exception as ex:  # noqa: BLE001
            _snack(str(ex))
        page.update()

    def save_friction_preset(_: ft.ControlEvent) -> None:
        try:
            cval = _float_or(c_custom.value, 2.0)
            p = db.add_user_line_preset(
                category=db.CAT_FRICTION,
                label=c_preset_name.value,
                num1=cval,
                num2=None,
            )
            refresh_line_dropdowns(c_value=f"uc{p.id}")
            _set_c_custom_visible(False)
            c_preset_name.value = ""
            page.snack_bar = ft.SnackBar(ft.Text("Friction preset saved."))
            page.snack_bar.open = True
        except sqlite3.IntegrityError:
            _snack("A preset with that name already exists.")
        except Exception as ex:  # noqa: BLE001
            _snack(str(ex))
        page.update()

    def save_length_preset(_: ft.ControlEvent) -> None:
        try:
            lf = max(0.0, _float_or(len_custom.value, 100.0))
            p = db.add_user_line_preset(
                category=db.CAT_LENGTH,
                label=len_preset_name.value,
                num1=lf,
                num2=None,
            )
            refresh_line_dropdowns(len_value=f"ul{p.id}")
            _set_len_custom_visible(False)
            len_preset_name.value = ""
            page.snack_bar = ft.SnackBar(ft.Text("Length preset saved."))
            page.snack_bar.open = True
        except sqlite3.IntegrityError:
            _snack("A preset with that name already exists.")
        except Exception as ex:  # noqa: BLE001
            _snack(str(ex))
        page.update()

    diam_save_btn.on_click = save_diameter_preset
    nozzle_save_btn.on_click = save_nozzle_preset
    c_save_btn.on_click = save_friction_preset
    len_save_btn.on_click = save_length_preset

    def calculate(_: ft.ControlEvent | None = None) -> None:
        try:
            _, npv, qv = _nozzle_label_and_np_q()
            c = _coefficient()
            hl = _hose_length()
            el = _float_or(elev_tf.value, 0.0)
            fl, ep, pdp, np_used = compute_line(
                nozzle_pressure_psi=npv,
                flow_gpm=qv,
                coefficient=c,
                hose_length_ft=hl,
                elevation_ft=el,
            )
            np_text.value = f"{np_used:.1f} PSI"
            fl_text.value = f"{fl:.1f} PSI"
            ep_text.value = f"{ep:.1f} PSI"
            pdp_text.value = f"{pdp:.1f} PSI"
        except Exception as ex:  # noqa: BLE001
            _snack(str(ex))
        page.update()

    def add_engine_click(_: ft.ControlEvent) -> None:
        try:
            e = db.add_engine(new_engine_tf.value)
            new_engine_tf.value = ""
            refresh_engines(select_id=e.id)
            refresh_saved_setup_engine_dropdown()
            eng = saved_setup_engine_dd.value or "none"
            refresh_saved_setup_layout_dropdown(
                eng if eng != "none" else None,
            )
        except Exception as ex:  # noqa: BLE001
            _snack(str(ex))
        page.update()

    def save_click(_: ft.ControlEvent) -> None:
        if not engine_dd.value:
            _snack("Select a fire engine.")
            page.update()
            return
        try:
            nlab, npv, qv = _nozzle_label_and_np_q()
            c = _coefficient()
            hl = _hose_length()
            el = _float_or(elev_tf.value, 0.0)
            fl, ep, pdp, np_used = compute_line(
                nozzle_pressure_psi=npv,
                flow_gpm=qv,
                coefficient=c,
                hose_length_ft=hl,
                elevation_ft=el,
            )
            db.save_calculation(
                engine_id=int(engine_dd.value),
                label=save_label_tf.value.strip() or None,
                hose_diameter_label=_diameter_label(),
                nozzle_label=nlab,
                coefficient=c,
                hose_length_ft=hl,
                elevation_ft=el,
                nozzle_pressure_psi=np_used,
                flow_gpm=qv,
                friction_loss_psi=fl,
                elevation_pressure_psi=ep,
                pump_discharge_pressure_psi=pdp,
            )
            page.snack_bar = ft.SnackBar(ft.Text("Saved to device database."))
            page.snack_bar.open = True
            refresh_history()
        except Exception as ex:  # noqa: BLE001
            _snack(str(ex))
        page.update()

    def refresh_history() -> None:
        history_column.controls.clear()
        rows = db.recent_calculations(15)
        if not rows:
            history_column.controls.append(
                ft.Text("No saved calculations yet.", italic=True, color=ft.Colors.GREY_600)
            )
        else:
            for r in rows:
                lbl = r["label"]
                title = f"{r['engine_name']} — PDP {r['pump_discharge_pressure_psi']:.1f} PSI"
                if lbl:
                    title = f"{lbl} · {title}"
                history_column.controls.append(
                    ft.Container(
                        content=ft.Column(
                            [
                                ft.Text(
                                    title,
                                    weight=ft.FontWeight.W_600,
                                ),
                                ft.Text(
                                    f"{r['nozzle_label'] or 'Nozzle'} · {r['hose_length_ft']:.0f} ft · saved {r['created_at'][:19]}",
                                    size=12,
                                    color=ft.Colors.GREY_700,
                                ),
                            ],
                            spacing=2,
                            tight=True,
                        ),
                        padding=10,
                        bgcolor=ft.Colors.GREY_100,
                        border_radius=8,
                    )
                )
        page.update()

    # Initial dropdown data + defaults
    refresh_line_dropdowns(
        diam_value="d1",
        nozzle_value="n0",
        c_value="c1",
        len_value="l200",
    )
    _sync_custom_panels_from_dropdowns()

    page.add(
        ft.Row(
            [
                ft.Text("Fire hydraulics (offline)", size=24, weight=ft.FontWeight.BOLD),
                ft.Container(expand=True),
                ft.Container(
                    content=ft.Text(
                        f"v{__version__}",
                        size=13,
                        weight=ft.FontWeight.W_500,
                        color=ft.Colors.GREY_800,
                    ),
                    padding=ft.padding.symmetric(horizontal=12, vertical=6),
                    bgcolor=ft.Colors.GREY_200,
                    border_radius=20,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        ft.Text(
            f"Running build {__version__} — if this does not match after an edit, stop the app fully and run python main.py again.",
            size=11,
            color=ft.Colors.GREY_600,
        ),
        ft.Text(
            "PDP = NP + FL + EP · FL = C × (Q/100)² × (L/100) · EP = 0.5 × elevation (ft)",
            size=13,
            color=ft.Colors.GREY_700,
        ),
        ft.Text(
            "Choose Custom… for one-off values; Save to list adds dropdown presets. Save named line setup stores engine + line for quick load.",
            size=12,
            color=ft.Colors.GREY_600,
            italic=True,
        ),
        ft.Divider(height=24),
        ft.Text("Saved line setups", weight=ft.FontWeight.W_600),
        ft.Text(
            "Choose an engine, then pick a saved layout for that engine only. Fields below fill in and PDP recalculates.",
            size=12,
            color=ft.Colors.GREY_700,
        ),
        ft.Row(
            [saved_setup_engine_dd, saved_setup_layout_dd],
            wrap=True,
            spacing=16,
            vertical_alignment=ft.CrossAxisAlignment.END,
        ),
        ft.Divider(height=24),
        ft.Text("Line setup", weight=ft.FontWeight.W_600),
        ft.Column(
            [diam_dd, diam_custom_section],
            spacing=8,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        ),
        ft.Column(
            [nozzle_dd, nozzle_custom_section],
            spacing=8,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        ),
        ft.Column(
            [c_dd, c_custom_section],
            spacing=8,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        ),
        ft.Column(
            [len_dd, len_custom_section, elev_tf],
            spacing=8,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        ),
        ft.Row(
            [named_setup_name_tf, save_named_setup_btn],
            wrap=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.END,
        ),
        ft.Divider(height=24),
        ft.Text("Assignment", weight=ft.FontWeight.W_600),
        ft.Row(
            [engine_dd, new_engine_tf, ft.FilledButton("Add engine", on_click=add_engine_click)],
            alignment=ft.MainAxisAlignment.START,
            vertical_alignment=ft.CrossAxisAlignment.END,
            wrap=True,
        ),
        ft.Divider(height=16),
        ft.Row(
            [
                ft.FilledButton("Calculate", icon=ft.Icons.CALCULATE, on_click=calculate),
                save_label_tf,
                ft.FilledTonalButton("Save result", icon=ft.Icons.SAVE, on_click=save_click),
            ],
            wrap=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.END,
        ),
        ft.Container(
            padding=16,
            margin=ft.margin.only(top=16),
            bgcolor=ft.Colors.BLUE_50,
            border_radius=12,
            content=ft.Column(
                [
                    ft.Text("Results", weight=ft.FontWeight.W_600),
                    ft.Row(
                        [
                            ft.Column(
                                [ft.Text("NP", size=12), np_text],
                                width=160,
                            ),
                            ft.Column(
                                [ft.Text("FL", size=12), fl_text],
                                width=160,
                            ),
                            ft.Column(
                                [ft.Text("EP", size=12), ep_text],
                                width=160,
                            ),
                        ],
                    ),
                    ft.Divider(),
                    ft.Row(
                        [
                            ft.Text("PDP", size=14, weight=ft.FontWeight.W_600),
                            pdp_text,
                        ],
                    ),
                ],
                spacing=8,
            ),
        ),
        ft.Divider(height=24),
        ft.Text("Recent saves", weight=ft.FontWeight.W_600),
        history_column,
    )

    refresh_engines()
    refresh_saved_setup_engine_dropdown()
    refresh_saved_setup_layout_dropdown(None)
    refresh_history()


def run() -> None:
    ft.app(target=main)
