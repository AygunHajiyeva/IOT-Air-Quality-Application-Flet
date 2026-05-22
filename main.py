
# -*- coding: utf-8 -*-
import threading
import asyncio
import time
import base64
import io
import httpx
import flet as ft
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from datetime import datetime

API_BASE = "http://127.0.0.1:8000"


def _fig_to_base64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=100)
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.read()).decode()


def make_line_chart(pm_items: list, co_items: list, dark: bool) -> str:
    bg = "#111827" if dark else "#F9FAFB"
    fg = "#F3F4F6" if dark else "#1F2937"
    grid_color = "#374151" if dark else "#E5E7EB"
    
    fig, ax = plt.subplots(figsize=(7, 3.2))
    fig.patch.set_facecolor(bg)
    ax.set_facecolor(bg)
    ax.tick_params(colors=fg, labelsize=8)
    
    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)
    for spine in ["left", "bottom"]:
        ax.spines[spine].set_color(grid_color)
        
    ax.grid(True, linestyle=":", alpha=0.5, color=grid_color)
    
    if pm_items:
        x = range(len(pm_items))
        y = [r["value"] for r in pm_items]
        ax.plot(x, y, color="#6366F1", marker="o", markersize=4, linewidth=2, label="PM2.5")
        ax.fill_between(x, y, color="#6366F1", alpha=0.15)
        
    if co_items:
        x = range(len(co_items))
        y = [r["value"] for r in co_items]
        ax.plot(x, y, color="#0D9488", marker="s", markersize=4, linewidth=2, label="CO2")
        ax.fill_between(x, y, color="#0D9488", alpha=0.15)
        
    ax.set_xlabel("Last 10 readings", color=fg, fontsize=9, labelpad=5)
    ax.set_ylabel("Value", color=fg, fontsize=9, labelpad=5)
    ax.legend(facecolor=bg, edgecolor=grid_color, labelcolor=fg, fontsize=8, loc="upper left")
    ax.set_title("Readings Over Time", color=fg, fontsize=10, weight="bold", pad=10)
    fig.tight_layout()
    return _fig_to_base64(fig)


def make_bar_chart(room_names: list, pm_values: list, dark: bool) -> str:
    bg = "#111827" if dark else "#F9FAFB"
    fg = "#F3F4F6" if dark else "#1F2937"
    grid_color = "#374151" if dark else "#E5E7EB"
    
    fig, ax = plt.subplots(figsize=(6, 3.2))
    fig.patch.set_facecolor(bg)
    ax.set_facecolor(bg)
    ax.tick_params(colors=fg, labelsize=8)
    
    for spine in ["top", "right"]:
        ax.spines[spine].set_visible(False)
    for spine in ["left", "bottom"]:
        ax.spines[spine].set_color(grid_color)
        
    ax.grid(True, axis="y", linestyle=":", alpha=0.5, color=grid_color)
    
    bar_colors = []
    for val in pm_values:
        if val > 75:
            bar_colors.append("#EF4444")
        elif val > 35:
            bar_colors.append("#F59E0B")
        else:
            bar_colors.append("#3B82F6")
            
    x = range(len(room_names))
    bars = ax.bar(x, pm_values, color=bar_colors, width=0.45, edgecolor="none", alpha=0.9)
    
    ax.set_xticks(list(x))
    ax.set_xticklabels([n.replace(" ", "\n") for n in room_names], fontsize=8, color=fg)
    ax.set_ylabel("PM2.5 (µg/m³)", color=fg, fontsize=9, labelpad=5)
    ax.set_title("Current PM2.5 Level by Room", color=fg, fontsize=10, weight="bold", pad=10)
    fig.tight_layout()
    return _fig_to_base64(fig)


def api(method: str, path: str, **kwargs):
    """Thin wrapper around httpx for synchronous API calls."""
    url = f"{API_BASE}{path}"
    resp = httpx.request(method, url, timeout=10, **kwargs)
    resp.raise_for_status()
    if resp.status_code == 204 or not resp.content:
        return None
    return resp.json()


# ---------------------------------------------------------------------------
# Shared state
# ---------------------------------------------------------------------------

class AppState:
    def __init__(self):
        self.user: dict | None = None  # {"user_id", "username", "role"}
        self.current_screen_index = 0
        self.active_screen = None


app_state = AppState()


def page_bg(dark: bool) -> str:
    return "#0B1120" if dark else "#F1F5F9"


def surface_bg(dark: bool) -> str:
    return "#162033" if dark else ft.Colors.WHITE


def panel_bg(dark: bool) -> str:
    return "#111827" if dark else "#F8FAFC"


def border_color(dark: bool) -> str:
    return "#334155" if dark else "#CBD5E1"


def text_color(dark: bool) -> str:
    return "#F8FAFC" if dark else "#0F172A"


def muted_color(dark: bool) -> str:
    return "#CBD5E1" if dark else "#475569"


def soft_shadow(dark: bool) -> ft.BoxShadow:
    return ft.BoxShadow(
        spread_radius=0,
        blur_radius=16,
        color=ft.Colors.with_opacity(0.35 if dark else 0.08, ft.Colors.BLACK),
        offset=ft.Offset(0, 8),
    )


# ---------------------------------------------------------------------------
# Reusable helpers
# ---------------------------------------------------------------------------

def make_appbar(page: ft.Page, title: str, show_logout: bool = True) -> ft.AppBar:
    def toggle_theme(_):
        page.theme_mode = (
            ft.ThemeMode.DARK
            if page.theme_mode == ft.ThemeMode.LIGHT
            else ft.ThemeMode.LIGHT
        )
        if app_state.user:
            show_main(page)
        else:
            show_login(page)

    dark = page.theme_mode == ft.ThemeMode.DARK
    actions = [
        ft.Container(
            content=ft.IconButton(
                ft.Icons.DARK_MODE if page.theme_mode == ft.ThemeMode.LIGHT else ft.Icons.LIGHT_MODE,
                tooltip="Toggle theme",
                on_click=toggle_theme,
                icon_color=ft.Colors.INDIGO if page.theme_mode == ft.ThemeMode.LIGHT else ft.Colors.AMBER,
            ),
            padding=ft.Padding.symmetric(horizontal=8),
        )
    ]
    if show_logout:
        def logout(_):
            if app_state.active_screen:
                app_state.active_screen.stop_refresh()
            app_state.user = None
            app_state.current_screen_index = 0
            app_state.active_screen = None
            page.controls.clear()
            page.overlay.clear()
            show_login(page)
            page.update()

        actions.append(
            ft.Container(
                content=ft.IconButton(
                    ft.Icons.LOGOUT_ROUNDED,
                    tooltip="Logout",
                    on_click=logout,
                    icon_color=ft.Colors.RED_400 if dark else ft.Colors.RED_600,
                ),
                padding=ft.Padding.only(left=4, right=16),
            )
        )

    return ft.AppBar(
        leading=ft.Icon(ft.Icons.ECO, color=ft.Colors.GREEN_400),
        title=ft.Text(title, weight=ft.FontWeight.BOLD, size=20, color=text_color(dark)),
        center_title=False,
        bgcolor=surface_bg(dark),
        elevation=2,
        actions=actions,
    )


def snack(page: ft.Page, msg: str, error: bool = False):
    page.snack_bar = ft.SnackBar(
        ft.Text(msg, color=ft.Colors.WHITE if error else None),
        bgcolor=ft.Colors.RED_600 if error else ft.Colors.GREEN_600,
    )
    page.snack_bar.open = True
    page.update()


# ---------------------------------------------------------------------------
# Auth screens
# ---------------------------------------------------------------------------

def show_login(page: ft.Page):
    page.title = "Air Quality Monitor — Login"
    dark = page.theme_mode == ft.ThemeMode.DARK
    page.bgcolor = page_bg(dark)
    
    username_tf = ft.TextField(
        label="Username", 
        autofocus=True,
        border_radius=10,
        prefix_icon=ft.Icons.PERSON_OUTLINE,
        width=300,
    )
    password_tf = ft.TextField(
        label="Password", 
        password=True, 
        can_reveal_password=True,
        border_radius=10,
        prefix_icon=ft.Icons.LOCK_OUTLINE,
        width=300,
    )
    remember_cb = ft.Checkbox(
        label="Remember me",
        fill_color=ft.Colors.INDIGO,
    )
    error_text = ft.Text("", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600, weight=ft.FontWeight.W_500)

    def do_login(_):
        error_text.value = ""
        try:
            user = api("POST", "/auth/login", json={
                "username": username_tf.value.strip(),
                "password": password_tf.value,
            })
            if app_state.active_screen:
                app_state.active_screen.stop_refresh()
            app_state.user = user
            app_state.current_screen_index = 0
            app_state.active_screen = None
            page.controls.clear()
            page.overlay.clear()
            show_main(page)
            page.update()
        except Exception as e:
            msg = str(e)
            if hasattr(e, "response") and e.response:
                try:
                    msg = e.response.json().get("detail", msg)
                except:
                    pass
            error_text.value = msg
            page.update()

    page.appbar = make_appbar(page, "IoT Air Quality Monitor", show_logout=False)
    page.controls.clear()
    
    card_content = ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Icon(ft.Icons.AIR, size=48, color=ft.Colors.INDIGO_400),
                    bgcolor=ft.Colors.with_opacity(0.1, ft.Colors.INDIGO),
                    padding=16,
                    border_radius=30,
                ),
                ft.Text("Welcome Back", size=24, weight=ft.FontWeight.BOLD, color=text_color(dark)),
                ft.Text("Sign in to monitor your home air quality", size=13, color=muted_color(dark)),
                ft.Divider(height=10, color="transparent"),
                username_tf,
                password_tf,
                ft.Row([remember_cb], alignment=ft.MainAxisAlignment.START, width=300),
                error_text,
                ft.ElevatedButton(
                    content=ft.Text("Sign In", size=15, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                    on_click=do_login, 
                    width=300,
                    height=45,
                    style=ft.ButtonStyle(
                        bgcolor=ft.Colors.INDIGO,
                        shape=ft.RoundedRectangleBorder(radius=10),
                    )
                ),
                ft.Row([
                    ft.TextButton("Create Account", on_click=lambda _: show_register(page)),
                    ft.TextButton("Forgot Password", on_click=lambda _: show_forgot(page)),
                ], alignment=ft.MainAxisAlignment.CENTER),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
        ),
        bgcolor=surface_bg(dark),
        border=ft.border.all(1, border_color(dark)),
        border_radius=16,
        padding=24,
        width=360,
        shadow=ft.BoxShadow(
            spread_radius=1,
            blur_radius=15,
            color=ft.Colors.with_opacity(0.15, ft.Colors.BLACK) if not dark else ft.Colors.with_opacity(0.4, ft.Colors.BLACK),
            offset=ft.Offset(0, 8),
        ),
    )
    
    page.add(
        ft.Container(
            content=card_content,
            alignment=ft.Alignment.CENTER,
            expand=True,
            padding=ft.Padding.only(top=40),
        )
    )
    page.update()


def show_register(page: ft.Page):
    page.title = "Air Quality Monitor — Register"
    dark = page.theme_mode == ft.ThemeMode.DARK
    page.bgcolor = page_bg(dark)
    
    username_tf = ft.TextField(
        label="Username", 
        autofocus=True,
        border_radius=10,
        prefix_icon=ft.Icons.PERSON_OUTLINE,
        width=300,
    )
    password_tf = ft.TextField(
        label="Password", 
        password=True, 
        can_reveal_password=True,
        border_radius=10,
        prefix_icon=ft.Icons.LOCK_OUTLINE,
        width=300,
    )
    confirm_tf  = ft.TextField(
        label="Confirm Password", 
        password=True, 
        can_reveal_password=True,
        border_radius=10,
        prefix_icon=ft.Icons.LOCK_OUTLINE,
        width=300,
    )
    error_text  = ft.Text("", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600, weight=ft.FontWeight.W_500)

    def do_register(_):
        error_text.value = ""
        username = username_tf.value.strip()
        password = password_tf.value
        confirm  = confirm_tf.value

        if len(username) < 3:
            error_text.value = "Username must be at least 3 characters."
            page.update()
            return
        if len(username) > 50:
            error_text.value = "Username must be 50 characters or fewer."
            page.update()
            return
        if len(password) < 6:
            error_text.value = "Password must be at least 6 characters."
            page.update()
            return
        if password != confirm:
            error_text.value = "Passwords do not match."
            page.update()
            return

        try:
            api("POST", "/auth/register", json={"username": username, "password": password})
            snack(page, "Account created! Please log in.")
            show_login(page)
        except Exception as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            if status == 409:
                error_text.value = "This username is already taken. Please choose another."
            elif status:
                error_text.value = "Registration failed. Please try again."
            else:
                error_text.value = "Could not connect to server. Please try again."
            page.update()

    page.appbar = make_appbar(page, "Register", show_logout=False)
    page.controls.clear()
    
    card_content = ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Icon(ft.Icons.PERSON_ADD_ALT_1_OUTLINED, size=48, color=ft.Colors.INDIGO_400),
                    bgcolor=ft.Colors.with_opacity(0.1, ft.Colors.INDIGO),
                    padding=16,
                    border_radius=30,
                ),
                ft.Text("Create Account", size=24, weight=ft.FontWeight.BOLD, color=text_color(dark)),
                ft.Text("Join to monitor air quality in real-time", size=13, color=muted_color(dark)),
                ft.Divider(height=10, color="transparent"),
                username_tf,
                password_tf,
                confirm_tf,
                error_text,
                ft.ElevatedButton(
                    content=ft.Text("Sign Up", size=15, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                    on_click=do_register, 
                    width=300,
                    height=45,
                    style=ft.ButtonStyle(
                        bgcolor=ft.Colors.INDIGO,
                        shape=ft.RoundedRectangleBorder(radius=10),
                    )
                ),
                ft.TextButton("Back to Login", on_click=lambda _: show_login(page)),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
        ),
        bgcolor=surface_bg(dark),
        border=ft.border.all(1, border_color(dark)),
        border_radius=16,
        padding=24,
        width=360,
        shadow=ft.BoxShadow(
            spread_radius=1,
            blur_radius=15,
            color=ft.Colors.with_opacity(0.15, ft.Colors.BLACK) if not dark else ft.Colors.with_opacity(0.4, ft.Colors.BLACK),
            offset=ft.Offset(0, 8),
        ),
    )
    
    page.add(
        ft.Container(
            content=card_content,
            alignment=ft.Alignment.CENTER,
            expand=True,
            padding=ft.Padding.only(top=40),
        )
    )
    page.update()


def show_forgot(page: ft.Page):
    page.title = "Air Quality Monitor — Forgot Password"
    dark = page.theme_mode == ft.ThemeMode.DARK
    page.bgcolor = page_bg(dark)
    
    username_tf = ft.TextField(
        label="Username", 
        autofocus=True,
        border_radius=10,
        prefix_icon=ft.Icons.PERSON_OUTLINE,
        width=300,
    )
    email_tf    = ft.TextField(
        label="Email",
        border_radius=10,
        prefix_icon=ft.Icons.EMAIL_OUTLINED,
        width=300,
    )

    def send_reset(_):
        snack(page, "Feature coming soon")

    page.appbar = make_appbar(page, "Forgot Password", show_logout=False)
    page.controls.clear()
    
    card_content = ft.Container(
        content=ft.Column(
            [
                ft.Container(
                    content=ft.Icon(ft.Icons.LOCK_OUTLINE, size=48, color=ft.Colors.INDIGO_400),
                    bgcolor=ft.Colors.with_opacity(0.1, ft.Colors.INDIGO),
                    padding=16,
                    border_radius=30,
                ),
                ft.Text("Reset Password", size=24, weight=ft.FontWeight.BOLD, color=text_color(dark)),
                ft.Text("Enter your account details to recover access", size=13, color=muted_color(dark)),
                ft.Divider(height=10, color="transparent"),
                username_tf,
                email_tf,
                ft.ElevatedButton(
                    content=ft.Text("Send Reset Link", size=15, weight=ft.FontWeight.BOLD, color=ft.Colors.WHITE),
                    on_click=send_reset, 
                    width=300,
                    height=45,
                    style=ft.ButtonStyle(
                        bgcolor=ft.Colors.INDIGO,
                        shape=ft.RoundedRectangleBorder(radius=10),
                    )
                ),
                ft.TextButton("Back to Login", on_click=lambda _: show_login(page)),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
        ),
        bgcolor=surface_bg(dark),
        border=ft.border.all(1, border_color(dark)),
        border_radius=16,
        padding=24,
        width=360,
        shadow=ft.BoxShadow(
            spread_radius=1,
            blur_radius=15,
            color=ft.Colors.with_opacity(0.15, ft.Colors.BLACK) if not dark else ft.Colors.with_opacity(0.4, ft.Colors.BLACK),
            offset=ft.Offset(0, 8),
        ),
    )
    
    page.add(
        ft.Container(
            content=card_content,
            alignment=ft.Alignment.CENTER,
            expand=True,
            padding=ft.Padding.only(top=40),
        )
    )
    page.update()


# ---------------------------------------------------------------------------
# Main app (post-login)
# ---------------------------------------------------------------------------

def show_main(page: ft.Page):
    if app_state.active_screen:
        app_state.active_screen.stop_refresh()
        app_state.active_screen = None

    is_admin = app_state.user["role"] == "admin"
    page.title = "IoT Air Quality Monitor"
    dark = page.theme_mode == ft.ThemeMode.DARK
    page.bgcolor = page_bg(dark)

    # Build NavigationRail destinations
    rail_destinations = [
        ft.NavigationRailDestination(icon=ft.Icons.DASHBOARD_ROUNDED, label="Dashboard"),
        ft.NavigationRailDestination(icon=ft.Icons.NOTIFICATIONS_ROUNDED, label="Alerts"),
        ft.NavigationRailDestination(icon=ft.Icons.HISTORY_ROUNDED, label="History"),
    ]
    if is_admin:
        rail_destinations.append(
            ft.NavigationRailDestination(icon=ft.Icons.SETTINGS_SUGGEST_ROUNDED, label="Config")
        )

    content_area = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO)

    selected_index = min(app_state.current_screen_index, len(rail_destinations) - 1)

    rail = ft.NavigationRail(
        destinations=rail_destinations,
        selected_index=selected_index,
        label_type=ft.NavigationRailLabelType.ALL,
        min_width=136,
        min_extended_width=184,
        bgcolor="#0a2e14" if dark else "#E8F5E9",
        indicator_color=ft.Colors.with_opacity(0.35, ft.Colors.GREEN_300) if dark else ft.Colors.GREEN_200,
        use_indicator=True,
    )

    screens = [
        DashboardScreen(page, content_area),
        AlertsScreen(page, content_area),
        HistoryScreen(page, content_area),
    ]
    if is_admin:
        screens.append(ConfigurationScreen(page, content_area))

    current_screen: list = [screens[selected_index]]

    AUTO_REFRESH = {0: 10, 1: 10, 2: 10}  # screen index -> seconds (Dashboard, Alerts, History)

    def on_rail_change(e):
        idx = rail.selected_index
        app_state.current_screen_index = idx
        current_screen[0].stop_refresh()
        current_screen[0] = screens[idx]
        app_state.active_screen = screens[idx]
        screens[idx].load()
        if idx in AUTO_REFRESH:
            screens[idx].schedule_refresh(AUTO_REFRESH[idx])
        page.update()

    rail.on_change = on_rail_change

    page.appbar = make_appbar(page, "IoT Air Quality Monitor")
    page.navigation_bar = None
    page.controls.clear()

    page.add(
        ft.Row(
            [
                rail,
                ft.VerticalDivider(width=1, color=border_color(dark)),
                ft.Container(
                    content=content_area,
                    padding=24,
                    expand=True,
                ),
            ],
            expand=True,
            spacing=0,
        )
    )
    app_state.active_screen = screens[selected_index]
    screens[selected_index].load()
    if selected_index in AUTO_REFRESH:
        screens[selected_index].schedule_refresh(AUTO_REFRESH[selected_index])
    page.update()


# ---------------------------------------------------------------------------
# Screen base
# ---------------------------------------------------------------------------

class Screen:
    def __init__(self, page: ft.Page, area: ft.Column):
        self.page = page
        self.area = area
        self._refresh_timer: threading.Timer | None = None
        self._active = True

    def load(self):
        pass

    def stop_refresh(self):
        self._active = False
        if self._refresh_timer is not None:
            self._refresh_timer.cancel()
            self._refresh_timer = None

    def schedule_refresh(self, seconds: float):
        self.stop_refresh()
        self._active = True

        def _fire():
            if not self._active:
                return
            try:
                self.load()
            except Exception:
                pass
            if self._active:
                self._refresh_timer = threading.Timer(seconds, _fire)
                self._refresh_timer.daemon = True
                self._refresh_timer.start()

        self._refresh_timer = threading.Timer(seconds, _fire)
        self._refresh_timer.daemon = True
        self._refresh_timer.start()

    def set_content(self, controls: list):
        self.area.controls = controls
        if threading.current_thread() is threading.main_thread():
            self.page.update()
        else:
            async def _upd():
                self.page.update()
            self.page.run_task(_upd)


# ---------------------------------------------------------------------------
# Screen 0 — Dashboard
# ---------------------------------------------------------------------------

class DashboardScreen(Screen):
    def load(self):
        dark = self.page.theme_mode == ft.ThemeMode.DARK
        fg = text_color(dark)
        muted = muted_color(dark)
        surface = surface_bg(dark)
        panel = panel_bg(dark)
        border = border_color(dark)
        try:
            dashboard_data = api("GET", "/dashboard")
            alerts_data    = api("GET", "/alerts")
            status_data    = api("GET", "/simulator/status") if app_state.user["role"] == "admin" else None
        except Exception as e:
            self.set_content([ft.Text(f"Error loading dashboard: {e}", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600)])
            return

        # Build active-alert lookup: room_name -> set of pollutant names with open alerts
        room_alert_pollutants: dict[str, set] = {}
        for a in alerts_data:
            rn = a.get("room_name", "")
            pn = a.get("pollutant_name", "")
            room_alert_pollutants.setdefault(rn, set()).add(pn)

        rooms: dict[str, dict] = {}
        for row in dashboard_data:
            room = row["room_name"]
            if room not in rooms:
                rooms[room] = {"device_name": row["device_name"], "readings": {}}
            rooms[room]["readings"][row["pollutant_name"]] = {
                "value": row["value"],
                "unit": row["unit"],
                "timestamp": row["timestamp"],
            }

        # Styled Room Cards
        cards = []
        for room_name, info in rooms.items():
            readings = info["readings"]
            pm_info = readings.get("PM2.5", {})
            co_info = readings.get("CO2", {})
            
            pm_val = pm_info.get("value", 0)
            co_val = co_info.get("value", 0)

            # Status is driven by active alerts — same source of truth as the Alerts screen
            active_pollutants = room_alert_pollutants.get(room_name, set())
            has_pm_alert = "PM2.5" in active_pollutants
            has_co_alert = "CO2"   in active_pollutants

            if has_pm_alert and pm_val > 75 or has_co_alert and co_val > 2000:
                status = "CRITICAL"
                status_color = ft.Colors.RED_600
                status_bg = ft.Colors.RED_50 if not dark else ft.Colors.with_opacity(0.15, ft.Colors.RED_900)
            elif active_pollutants:
                status = "WARNING"
                status_color = ft.Colors.AMBER_600
                status_bg = ft.Colors.AMBER_50 if not dark else ft.Colors.with_opacity(0.15, ft.Colors.AMBER_900)
            else:
                status = "EXCELLENT"
                status_color = ft.Colors.GREEN_600
                status_bg = ft.Colors.GREEN_50 if not dark else ft.Colors.with_opacity(0.15, ft.Colors.GREEN_900)
                    
            ts = pm_info.get("timestamp") or co_info.get("timestamp") or ""
            formatted_ts = ts[:19].replace("T", " ") if ts else "No data"
            
            pm_progress = min(1.0, pm_val / 150.0) if pm_val else 0.0
            pm_bar_color = ft.Colors.RED if pm_val > 75 else (ft.Colors.AMBER if pm_val > 35 else ft.Colors.BLUE)
            
            co_progress = min(1.0, co_val / 2500.0) if co_val else 0.0
            co_bar_color = ft.Colors.RED if co_val > 2000 else (ft.Colors.AMBER if co_val > 1000 else ft.Colors.TEAL)

            card_bg = surface
            card_border = border
            
            cards.append(
                ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Text(room_name, size=16, weight=ft.FontWeight.BOLD, color=fg),
                            ft.Container(
                                content=ft.Text(status, size=9, weight=ft.FontWeight.BOLD, color=status_color),
                                bgcolor=status_bg,
                                padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                                border_radius=12,
                            )
                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                        ft.Divider(height=12, color="transparent"),
                        
                        ft.Column([
                            ft.Row([
                                ft.Row([
                                    ft.Icon(ft.Icons.GRAIN, size=16, color=ft.Colors.BLUE_400),
                                    ft.Text("PM2.5", size=13, weight=ft.FontWeight.W_500, color=muted),
                                ]),
                                ft.Text(f"{pm_val:.1f} µg/m³" if pm_val else "—", size=13, weight=ft.FontWeight.BOLD),
                            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                            ft.ProgressBar(value=pm_progress, color=pm_bar_color, bgcolor="#334155" if dark else ft.Colors.BLUE_GREY_100, height=4),
                        ], spacing=4),
                        
                        ft.Divider(height=10, color="transparent"),
                        
                        ft.Column([
                            ft.Row([
                                ft.Row([
                                    ft.Icon(ft.Icons.CO2, size=18, color=ft.Colors.TEAL_400),
                                    ft.Text("CO2", size=13, weight=ft.FontWeight.W_500, color=muted),
                                ]),
                                ft.Text(f"{int(co_val)} ppm" if co_val else "—", size=13, weight=ft.FontWeight.BOLD),
                            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                            ft.ProgressBar(value=co_progress, color=co_bar_color, bgcolor="#334155" if dark else ft.Colors.BLUE_GREY_100, height=4),
                        ], spacing=4),
                        
                        ft.Divider(height=10, color="transparent"),
                        ft.Text(formatted_ts, size=11, color=muted),
                    ]),
                    bgcolor=card_bg,
                    border=ft.border.all(1, card_border),
                    border_radius=14,
                    padding=16,
                    width=230,
                    shadow=soft_shadow(dark),
                )
            )

        cards_row = ft.Row(cards, wrap=True, spacing=16)

        try:
            pm_data = api("GET", "/sensor_readings?limit=10&search=PM2.5&sort_by=timestamp&order=desc")
            co_data = api("GET", "/sensor_readings?limit=10&search=CO2&sort_by=timestamp&order=desc")
            pm_items = list(reversed(pm_data["items"]))
            co_items = list(reversed(co_data["items"]))
        except Exception:
            pm_items, co_items = [], []

        line_b64 = make_line_chart(pm_items, co_items, dark)
        bar_b64 = make_bar_chart(
            list(rooms.keys()),
            [info["readings"].get("PM2.5", {}).get("value", 0) or 0 for info in rooms.values()],
            dark,
        )

        charts_row = ft.Row([
            ft.Container(
                content=ft.Image(src=f"data:image/png;base64,{line_b64}", fit=ft.BoxFit.CONTAIN, height=280),
                expand=True,
                bgcolor=surface,
                border_radius=12,
                padding=12,
                border=ft.border.all(1, border),
                shadow=soft_shadow(dark),
            ),
            ft.Container(
                content=ft.Image(src=f"data:image/png;base64,{bar_b64}", fit=ft.BoxFit.CONTAIN, height=280),
                expand=True,
                bgcolor=surface,
                border_radius=12,
                padding=12,
                border=ft.border.all(1, border),
                shadow=soft_shadow(dark),
            ),
        ], spacing=16)

        summary_header = ft.Container(
            content=ft.Row(
                [
                    ft.Row(
                        [
                            ft.Container(
                                content=ft.Icon(ft.Icons.AIR_ROUNDED, color=ft.Colors.WHITE, size=28),
                                bgcolor=ft.Colors.TEAL_600,
                                width=54,
                                height=54,
                                border_radius=14,
                                alignment=ft.Alignment.CENTER,
                            ),
                            ft.Column(
                                [
                                    ft.Text("Dashboard", size=24, weight=ft.FontWeight.BOLD, color=fg),
                                    ft.Text("Live indoor air quality across every room", size=13, color=muted),
                                ],
                                spacing=2,
                                tight=True,
                            ),
                        ],
                        spacing=14,
                    ),
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Icon(ft.Icons.SENSORS_ROUNDED, size=18, color=ft.Colors.TEAL_400),
                                ft.Text(f"{len(rooms)} rooms monitored", size=12, weight=ft.FontWeight.BOLD, color=fg),
                            ],
                            spacing=8,
                        ),
                        bgcolor=panel,
                        border=ft.border.all(1, border),
                        padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                        border_radius=20,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                wrap=True,
            ),
            bgcolor=surface,
            border=ft.border.all(1, border),
            border_radius=14,
            padding=18,
            shadow=soft_shadow(dark),
        )

        controls = [
            summary_header,
            ft.Divider(height=12, color="transparent"),
            cards_row,
            ft.Divider(height=20, color="transparent"),
            charts_row,
        ]

        if status_data:
            running = status_data["running"]
            status_dot_color = ft.Colors.GREEN_400 if running else ft.Colors.RED_400
            
            simulator_panel = ft.Container(
                content=ft.Column([
                    ft.Text("Simulator Status", size=16, weight=ft.FontWeight.BOLD, color=fg),
                    ft.Divider(height=10, color="transparent"),
                    ft.Row([
                        ft.Container(
                            content=ft.Row([
                                ft.Container(width=10, height=10, bgcolor=status_dot_color, border_radius=5),
                                ft.Text("SIMULATOR ACTIVE" if running else "SIMULATOR OFFLINE", size=11, weight=ft.FontWeight.BOLD, color=status_dot_color),
                            ], spacing=8),
                            bgcolor=ft.Colors.with_opacity(0.1, status_dot_color),
                            padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                            border_radius=20,
                        ),
                        ft.Text(f"Total Readings: {status_data['total_readings']}", size=13, weight=ft.FontWeight.W_500, color=fg),
                        ft.Text(f"Last Event: {(status_data['last_reading_at'] or 'N/A')[:19].replace('T', ' ')}", size=13, color=muted),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, wrap=True)
                ]),
                bgcolor=surface,
                border_radius=12,
                padding=16,
                border=ft.border.all(1, border),
                margin=ft.Margin.only(top=16),
            )
            controls.append(simulator_panel)

        self.set_content(controls)


# ---------------------------------------------------------------------------
# Screen 1 — Active Alerts
# ---------------------------------------------------------------------------

class AlertsScreen(Screen):
    def load(self):
        dark = self.page.theme_mode == ft.ThemeMode.DARK
        fg = text_color(dark)
        muted = muted_color(dark)
        try:
            alerts = api("GET", "/alerts")
        except Exception as e:
            self.set_content([ft.Text(f"Error: {e}", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600)])
            return

        cards = []
        for a in alerts:
            alert_id = a["alert_id"]

            def make_clear(aid=alert_id):
                def do_clear(_):
                    try:
                        api("PUT", f"/alerts/{aid}", json={"cleared_by": app_state.user["username"]})
                    except Exception as ex:
                        if "409" not in str(ex):
                            snack(self.page, str(ex), error=True)
                    self.load()
                return do_clear

            val = a["value"]
            p_name = a.get("pollutant_name", "")
            alert_level = (a.get("alert_level") or "").lower()

            if alert_level:
                is_danger = alert_level == "danger"
            else:
                is_danger = False
                if p_name == "PM2.5" and val > 75:
                    is_danger = True
                elif p_name == "CO2" and val > 2000:
                    is_danger = True
                
            border_color = ft.Colors.RED_500 if is_danger else ft.Colors.AMBER_500
            icon_color = ft.Colors.RED_600 if is_danger else ft.Colors.AMBER_600
            bg_color = "#2E1C1C" if dark else "#FFF5F5"
            if not is_danger:
                bg_color = "#2E251C" if dark else "#FFFBEB"

            cards.append(
                ft.Container(
                    content=ft.Row([
                        ft.Row([
                            ft.Icon(
                                ft.Icons.ERROR_OUTLINE if is_danger else ft.Icons.WARNING_ROUNDED, 
                                color=icon_color, 
                                size=28
                            ),
                            ft.VerticalDivider(width=10, color="transparent"),
                            ft.Column([
                                ft.Text(
                                    f"Danger Alert: {a.get('room_name', '')}" if is_danger else f"Warning Alert: {a.get('room_name', '')}",
                                    size=15, 
                                    weight=ft.FontWeight.BOLD,
                                    color=ft.Colors.RED_300 if is_danger and dark else (ft.Colors.AMBER_300 if dark else ft.Colors.BLACK)
                                ),
                                ft.Text(
                                    f"Device {a.get('device_name', '')} detected high level of {p_name}: {val} {a.get('unit', '')}",
                                    size=13,
                                    color=muted,
                                ),
                                ft.Text(
                                    f"Triggered: {a.get('triggered_at', '')[:19].replace('T', ' ')}",
                                    size=11,
                                    color=muted,
                                )
                            ], spacing=2)
                        ], expand=True),
                        ft.ElevatedButton(
                            "Clear",
                            on_click=make_clear(),
                            style=ft.ButtonStyle(
                                bgcolor=ft.Colors.RED_600 if is_danger else ft.Colors.AMBER_600,
                                color=ft.Colors.WHITE,
                                shape=ft.RoundedRectangleBorder(radius=8),
                            )
                        )
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    bgcolor=bg_color,
                    border=ft.border.all(1, border_color),
                    border_radius=10,
                    padding=16,
                    margin=ft.Margin.only(bottom=10),
                )
            )

        if not cards:
            body = ft.Container(
                content=ft.Column([
                    ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE_ROUNDED, color=ft.Colors.GREEN_500, size=64),
                    ft.Text("No active alerts", size=18, weight=ft.FontWeight.BOLD, color=fg),
                    ft.Text("All rooms have safe air quality levels.", color=muted),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
                alignment=ft.Alignment.CENTER,
                padding=40,
                expand=True,
            )
        else:
            body = ft.Column(cards, scroll=ft.ScrollMode.AUTO)

        alert_ids = [a["alert_id"] for a in alerts]

        def clear_all(_):
            def _do():
                for aid in alert_ids:
                    try:
                        api("PUT", f"/alerts/{aid}", json={"cleared_by": app_state.user["username"]})
                    except Exception:
                        pass
                self.load()
            threading.Thread(target=_do, daemon=True).start()

        header_row = ft.Row(
            [
                ft.Text("Active Alerts", size=22, weight=ft.FontWeight.BOLD, color=fg),
                ft.ElevatedButton(
                    "Clear All",
                    icon=ft.Icons.DELETE_SWEEP_ROUNDED,
                    on_click=clear_all,
                    visible=bool(alerts),
                    style=ft.ButtonStyle(
                        bgcolor=ft.Colors.RED_700,
                        color=ft.Colors.WHITE,
                        shape=ft.RoundedRectangleBorder(radius=8),
                    ),
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        )

        self.set_content([
            header_row,
            ft.Divider(height=15, color="transparent"),
            body,
        ])


# ---------------------------------------------------------------------------
# Screen 2 — Historical Data
# ---------------------------------------------------------------------------

class HistoryScreen(Screen):
    def __init__(self, page, area):
        super().__init__(page, area)
        self._current_page = 0
        self._per_page = 10

    def load(self, reset_page: bool = False):
        dark = self.page.theme_mode == ft.ThemeMode.DARK
        fg = text_color(dark)
        muted = muted_color(dark)
        surface = surface_bg(dark)
        panel = panel_bg(dark)
        border = border_color(dark)
        if reset_page:
            self._current_page = 0
        try:
            offset = self._current_page * self._per_page
            result = api(
                "GET",
                f"/sensor_readings?limit={self._per_page}&offset={offset}",
            )
        except Exception as e:
            self.set_content([ft.Text(f"Error: {e}", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600)])
            return

        total = result["total"]
        items = result["items"]
        total_pages = max(1, (total + self._per_page - 1) // self._per_page)

        rows = [
            ft.DataRow(cells=[
                ft.DataCell(ft.Text(row.get("room_name", ""), weight=ft.FontWeight.W_500, color=fg)),
                ft.DataCell(ft.Text(row.get("device_name", ""), color=fg)),
                ft.DataCell(
                    ft.Container(
                        content=ft.Text(row.get("pollutant_name", ""), weight=ft.FontWeight.BOLD, color=fg),
                        padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                        border_radius=6,
                        bgcolor=ft.Colors.with_opacity(0.1, ft.Colors.INDIGO) if row.get("pollutant_name") == "PM2.5" else ft.Colors.with_opacity(0.1, ft.Colors.TEAL),
                    )
                ),
                ft.DataCell(ft.Text(f"{row['value']:.1f}", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataCell(ft.Text(row.get("unit", ""), color=muted)),
                ft.DataCell(ft.Text(str(row.get("timestamp", ""))[:19].replace("T", " "), color=muted)),
            ])
            for row in items
        ]

        table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Room", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Device", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Pollutant", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Value", weight=ft.FontWeight.BOLD, color=fg), numeric=True),
                ft.DataColumn(ft.Text("Unit", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Timestamp", weight=ft.FontWeight.BOLD, color=fg)),
            ],
            rows=rows,
            heading_row_color=panel,
            heading_row_height=48,
            column_spacing=24,
        ) if rows else ft.Text("No readings found.", color=muted)

        table_container = ft.Container(
            content=table,
            bgcolor=surface,
            border=ft.border.all(1, border),
            border_radius=12,
            padding=10,
        )

        page_buttons = []
        if self._current_page > 0:
            page_buttons.append(
                ft.ElevatedButton(
                    "Previous", 
                    icon=ft.Icons.NAVIGATE_BEFORE,
                    on_click=lambda _: self._go_page(self._current_page - 1),
                    style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6))
                )
            )
        page_buttons.append(
            ft.Container(
                content=ft.Text(f"Page {self._current_page + 1} / {total_pages}", weight=ft.FontWeight.BOLD, color=fg),
                padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            )
        )
        if self._current_page < total_pages - 1:
            page_buttons.append(
                ft.ElevatedButton(
                    "Next", 
                    icon=ft.Icons.NAVIGATE_NEXT,
                    on_click=lambda _: self._go_page(self._current_page + 1),
                    style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6))
                )
            )

        self.set_content([
            ft.Text("Historical Data", size=22, weight=ft.FontWeight.BOLD, color=fg),
            ft.Divider(height=15, color="transparent"),
            table_container,
            ft.Divider(height=10, color="transparent"),
            ft.Row(page_buttons, alignment=ft.MainAxisAlignment.CENTER),
        ])

    def _go_page(self, page_num: int):
        self._current_page = page_num
        self.load()


# ---------------------------------------------------------------------------
# Screen 3 — Device Management (Admin)
# ---------------------------------------------------------------------------

class ConfigurationScreen(Screen):
    def load(self):
        dark = self.page.theme_mode == ft.ThemeMode.DARK
        fg = text_color(dark)
        muted = muted_color(dark)
        surface = surface_bg(dark)
        border = border_color(dark)

        device_area = ft.Column(spacing=12)
        threshold_area = ft.Column(spacing=12)

        self.device_screen = DevicesScreen(self.page, device_area)
        self.threshold_screen = ThresholdsScreen(self.page, threshold_area)

        self.set_content([
            ft.Container(
                content=ft.Row(
                    [
                        ft.Row(
                            [
                                ft.Container(
                                    content=ft.Icon(ft.Icons.SETTINGS_SUGGEST_ROUNDED, color=ft.Colors.WHITE, size=28),
                                    bgcolor=ft.Colors.INDIGO_600,
                                    width=54,
                                    height=54,
                                    border_radius=14,
                                    alignment=ft.Alignment.CENTER,
                                ),
                                ft.Column(
                                    [
                                        ft.Text("Configuration", size=24, weight=ft.FontWeight.BOLD, color=fg),
                                        ft.Text("Add devices first, then choose a device when creating thresholds.", size=13, color=muted),
                                    ],
                                    spacing=2,
                                    tight=True,
                                ),
                            ],
                            spacing=14,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    wrap=True,
                ),
                bgcolor=surface,
                border=ft.border.all(1, border),
                border_radius=14,
                padding=18,
                shadow=soft_shadow(dark),
            ),
            ft.Divider(height=10, color="transparent"),
            device_area,
            ft.Divider(height=16, color="transparent"),
            threshold_area,
        ])

        self.device_screen.load()
        self.threshold_screen.load()
        self.device_screen.on_change = self.threshold_screen.load


class DevicesScreen(Screen):
    def load(self):
        dark = self.page.theme_mode == ft.ThemeMode.DARK
        fg = text_color(dark)
        muted = muted_color(dark)
        surface = surface_bg(dark)
        panel = panel_bg(dark)
        border = border_color(dark)
        try:
            devices = api("GET", "/devices")
            rooms = api("GET", "/rooms")
        except Exception as e:
            self.set_content([ft.Text(f"Error: {e}", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600)])
            return

        room_options = [ft.dropdown.Option(str(r["room_id"]), r["room_name"]) for r in rooms]

        def validate_device(name_tf: ft.TextField, room_dd: ft.Dropdown, err: ft.Text):
            name = (name_tf.value or "").strip()
            if not name:
                err.value = "Please enter a device name."
                self.page.update()
                return None
            if len(name) > 100:
                err.value = "Device name must be 100 characters or fewer."
                self.page.update()
                return None
            if not room_dd.value:
                err.value = "Please select a room."
                self.page.update()
                return None
            return {"device_name": name, "room_id": int(room_dd.value)}

        def open_add_dialog(_):
            name_tf = ft.TextField(label="Device Name", border_radius=10)
            room_dd = ft.Dropdown(label="Select existing room", options=room_options, border_radius=10)
            new_room_tf = ft.TextField(
                label="Or type new room name here",
                hint_text="Leave blank to use dropdown above",
                border_radius=10,
                prefix_icon=ft.Icons.ADD_HOME_ROUNDED,
            )
            err = ft.Text("", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600)

            def save(_):
                err.value = ""
                new_name = (new_room_tf.value or "").strip()
                if new_name:
                    try:
                        new_room = api("POST", "/rooms", json={"room_name": new_name})
                        room_dd.value = str(new_room["room_id"])
                    except Exception as ex:
                        err.value = f"Could not create room: {ex}"
                        self.page.update()
                        return
                elif not room_dd.value:
                    err.value = "Please select a room or enter a new room name."
                    self.page.update()
                    return

                payload = validate_device(name_tf, room_dd, err)
                if payload is None:
                    return
                try:
                    api("POST", "/devices", json=payload)
                    self._close_dlg(dlg)
                    self.load()
                    if hasattr(self, "on_change"):
                        self.on_change()
                except Exception as ex:
                    err.value = "Could not save device. Please check the details and try again."
                    self.page.update()

            dlg = ft.AlertDialog(
                title=ft.Text("Add Device", weight=ft.FontWeight.BOLD),
                content=ft.Container(
                    content=ft.Column([name_tf, room_dd, new_room_tf, err], tight=True, spacing=16),
                    width=380,
                    padding=10,
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda _: self._close_dlg(dlg)),
                    ft.ElevatedButton("Save", on_click=save, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8))),
                ],
            )
            self.page.overlay.append(dlg)
            dlg.open = True
            self.page.update()

        rows = []
        for d in devices:
            device_id = d["device_id"]

            def make_edit(dev=d):
                def edit(_):
                    name_tf = ft.TextField(label="Device Name", value=dev["device_name"], border_radius=10)
                    room_dd = ft.Dropdown(
                        label="Room",
                        options=room_options,
                        value=str(dev["room_id"]),
                        border_radius=10,
                    )
                    err = ft.Text("", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600)

                    def save(_):
                        err.value = ""
                        payload = validate_device(name_tf, room_dd, err)
                        if payload is None:
                            return
                        try:
                            api("PUT", f"/devices/{dev['device_id']}", json=payload)
                            self._close_dlg(dlg)
                            self.load()
                            if hasattr(self, "on_change"):
                                self.on_change()
                        except Exception as ex:
                            err.value = "Could not update device. Please check the details and try again."
                            self.page.update()

                    dlg = ft.AlertDialog(
                        title=ft.Text("Edit Device", weight=ft.FontWeight.BOLD),
                        content=ft.Container(
                            content=ft.Column([name_tf, room_dd, err], tight=True, spacing=16),
                            width=380,
                            padding=10,
                        ),
                        actions=[
                            ft.TextButton("Cancel", on_click=lambda _: self._close_dlg(dlg)),
                            ft.ElevatedButton("Save", on_click=save, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8))),
                        ],
                    )
                    self.page.overlay.append(dlg)
                    dlg.open = True
                    self.page.update()
                return edit

            def make_delete(did=device_id, dname=d["device_name"]):
                def delete(_):
                    def confirm(_):
                        try:
                            api("DELETE", f"/devices/{did}")
                            self._close_dlg(cdlg)
                            self.load()
                            if hasattr(self, "on_change"):
                                self.on_change()
                        except Exception as ex:
                            self._close_dlg(cdlg)
                            snack(self.page, str(ex), error=True)

                    cdlg = ft.AlertDialog(
                        title=ft.Text("Confirm Delete", weight=ft.FontWeight.BOLD),
                        content=ft.Text(f"Delete device '{dname}'?"),
                        actions=[
                            ft.TextButton("Cancel", on_click=lambda _: self._close_dlg(cdlg)),
                            ft.ElevatedButton("Delete", on_click=confirm, bgcolor=ft.Colors.RED_600, color=ft.Colors.WHITE, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8))),
                        ],
                    )
                    self.page.overlay.append(cdlg)
                    cdlg.open = True
                    self.page.update()
                return delete

            rows.append(ft.DataRow(cells=[
                ft.DataCell(ft.Text(str(d["device_id"]), weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataCell(ft.Text(d["device_name"], color=fg)),
                ft.DataCell(ft.Text(d["room_name"], color=fg)),
                ft.DataCell(ft.Row([
                    ft.IconButton(ft.Icons.EDIT_ROUNDED, tooltip="Edit", on_click=make_edit(), icon_color=ft.Colors.INDIGO),
                    ft.IconButton(ft.Icons.DELETE_OUTLINE_ROUNDED, tooltip="Delete", on_click=make_delete(),
                                  icon_color=ft.Colors.RED_500),
                ])),
            ]))

        table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("ID", weight=ft.FontWeight.BOLD, color=fg), numeric=True),
                ft.DataColumn(ft.Text("Name", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Room", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Actions", weight=ft.FontWeight.BOLD, color=fg)),
            ],
            rows=rows,
            heading_row_color=panel,
            heading_row_height=48,
        ) if rows else ft.Text("No devices.", color=muted)

        table_container = ft.Container(
            content=table,
            bgcolor=surface,
            border=ft.border.all(1, border),
            border_radius=12,
            padding=10,
        )

        self.set_content([
            ft.Row([
                ft.Text("Device Management", size=22, weight=ft.FontWeight.BOLD, color=fg),
                ft.FloatingActionButton(content=ft.Icon(ft.Icons.ADD, color=ft.Colors.WHITE), on_click=open_add_dialog, tooltip="Add Device", bgcolor=ft.Colors.INDIGO),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Divider(height=15, color="transparent"),
            table_container,
        ])

    def _close_dlg(self, dlg):
        dlg.open = False
        self.page.update()


# ---------------------------------------------------------------------------
# Screen 4 — Threshold Configuration (Admin)
# ---------------------------------------------------------------------------

class ThresholdsScreen(Screen):
    def __init__(self, page, area):
        super().__init__(page, area)
        self._search = ""

    def load(self):
        dark = self.page.theme_mode == ft.ThemeMode.DARK
        fg = text_color(dark)
        muted = muted_color(dark)
        surface = surface_bg(dark)
        panel = panel_bg(dark)
        border = border_color(dark)
        try:
            thresholds = api("GET", "/thresholds")
            pollutants = api("GET", "/pollutants")
            devices = api("GET", "/devices")
        except Exception as e:
            self.set_content([ft.Text(f"Error: {e}", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600)])
            return

        if self._search:
            q = self._search.lower()
            thresholds = [
                t for t in thresholds
                if q in t["room_name"].lower()
                or q in t["pollutant_name"].lower()
                or q in t["alert_level"].lower()
            ]

        poll_opts = [ft.dropdown.Option(str(p["pollutant_id"]), p["name"]) for p in pollutants]
        device_room_by_id = {str(d["device_id"]): d["room_id"] for d in devices}
        device_opts = [
            ft.dropdown.Option(str(d["device_id"]), f"{d['device_name']} - {d['room_name']}")
            for d in devices
        ]
        level_opts = [
            ft.dropdown.Option("warning", "Warning"),
            ft.dropdown.Option("danger", "Danger"),
        ]

        def validate_threshold(
            min_tf: ft.TextField,
            max_tf: ft.TextField,
            level_dd: ft.Dropdown,
            err: ft.Text,
            room_dd: ft.Dropdown | None = None,
            poll_dd: ft.Dropdown | None = None,
        ):
            if room_dd is not None and not room_dd.value:
                err.value = "Please select a room."
                self.page.update()
                return None
            if poll_dd is not None and not poll_dd.value:
                err.value = "Please select a pollutant."
                self.page.update()
                return None
            if not level_dd.value:
                err.value = "Please select an alert level."
                self.page.update()
                return None

            try:
                min_value = float((min_tf.value or "").strip())
                max_value = float((max_tf.value or "").strip())
            except ValueError:
                err.value = "Min and max values must be valid numbers."
                self.page.update()
                return None

            if min_value < 0:
                err.value = "Minimum value cannot be negative."
                self.page.update()
                return None
            if max_value <= 0:
                err.value = "Maximum value must be greater than 0."
                self.page.update()
                return None
            if max_value <= min_value:
                err.value = "Maximum value must be greater than minimum value."
                self.page.update()
                return None

            payload = {
                "min_value": min_value,
                "max_value": max_value,
                "alert_level": level_dd.value,
            }
            if room_dd is not None:
                payload["room_id"] = int(room_dd.value)
            if poll_dd is not None:
                payload["pollutant_id"] = int(poll_dd.value)
            return payload

        rows = []
        for t in thresholds:
            tid = t["threshold_id"]

            def make_edit(thr=t):
                def edit(_):
                    min_tf = ft.TextField(label="Min value", value=str(thr["min_value"]), border_radius=10)
                    max_tf = ft.TextField(label="Max value", value=str(thr["max_value"]), border_radius=10)
                    err    = ft.Text("", color=ft.Colors.RED_400 if dark else ft.Colors.RED_600)
                    level_badge_color = ft.Colors.RED_400 if thr["alert_level"] == "danger" else ft.Colors.AMBER_600
                    level_label = ft.Row([
                        ft.Text("Alert level:", size=13, color=muted),
                        ft.Text(thr["alert_level"].upper(), size=13, weight=ft.FontWeight.BOLD, color=level_badge_color),
                    ], spacing=6)

                    def save(_):
                        err.value = ""
                        try:
                            min_value = float((min_tf.value or "").strip())
                            max_value = float((max_tf.value or "").strip())
                        except ValueError:
                            err.value = "Min and max values must be valid numbers."
                            self.page.update()
                            return
                        if min_value < 0:
                            err.value = "Minimum value cannot be negative."
                            self.page.update()
                            return
                        if max_value <= 0:
                            err.value = "Maximum value must be greater than 0."
                            self.page.update()
                            return
                        if max_value <= min_value:
                            err.value = "Maximum value must be greater than minimum value."
                            self.page.update()
                            return
                        payload = {"min_value": min_value, "max_value": max_value, "alert_level": thr["alert_level"]}
                        try:
                            api("PUT", f"/thresholds/{thr['threshold_id']}", json=payload)
                            self._close_dlg(dlg)
                            self.load()
                        except Exception as ex:
                            err.value = "Could not update threshold. Please check the values and try again."
                            self.page.update()

                    dlg = ft.AlertDialog(
                        title=ft.Text("Edit Threshold", weight=ft.FontWeight.BOLD),
                        content=ft.Container(
                            content=ft.Column([
                                ft.Text(f"{thr['room_name']} / {thr['pollutant_name']}", size=14, weight=ft.FontWeight.BOLD, color=muted),
                                level_label,
                                min_tf, max_tf, err
                            ], tight=True, spacing=16),
                            width=380,
                            padding=10,
                        ),
                        actions=[
                            ft.TextButton("Cancel", on_click=lambda _: self._close_dlg(dlg)),
                            ft.ElevatedButton("Save", on_click=save, style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8))),
                        ],
                    )
                    self.page.overlay.append(dlg)
                    dlg.open = True
                    self.page.update()
                return edit

            level_bg = ft.Colors.RED_50 if t["alert_level"] == "danger" else ft.Colors.AMBER_50
            level_text_color = ft.Colors.RED_600 if t["alert_level"] == "danger" else ft.Colors.AMBER_600
            if dark:
                level_bg = ft.Colors.with_opacity(0.15, ft.Colors.RED_900) if t["alert_level"] == "danger" else ft.Colors.with_opacity(0.15, ft.Colors.AMBER_900)
                
            rows.append(ft.DataRow(cells=[
                ft.DataCell(ft.Text(t["room_name"], weight=ft.FontWeight.W_500, color=fg)),
                ft.DataCell(ft.Text(t["pollutant_name"], color=fg)),
                ft.DataCell(ft.Text(f"{t['min_value']:.1f}", color=fg)),
                ft.DataCell(ft.Text(f"{t['max_value']:.1f}", color=fg)),
                ft.DataCell(
                    ft.Container(
                        content=ft.Text(t["alert_level"].upper(), size=10, weight=ft.FontWeight.BOLD, color=level_text_color),
                        bgcolor=level_bg,
                        padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                        border_radius=12,
                    )
                ),
                ft.DataCell(ft.Row([
                    ft.IconButton(ft.Icons.EDIT_ROUNDED, tooltip="Edit", on_click=make_edit(), icon_color=ft.Colors.INDIGO),
                ])),
            ]))

        table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("Room", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Pollutant", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Min", weight=ft.FontWeight.BOLD, color=fg), numeric=True),
                ft.DataColumn(ft.Text("Max", weight=ft.FontWeight.BOLD, color=fg), numeric=True),
                ft.DataColumn(ft.Text("Level", weight=ft.FontWeight.BOLD, color=fg)),
                ft.DataColumn(ft.Text("Actions", weight=ft.FontWeight.BOLD, color=fg)),
            ],
            rows=rows,
            heading_row_color=panel,
            heading_row_height=48,
        ) if rows else ft.Text("No thresholds.", color=muted)

        table_container = ft.Container(
            content=table,
            bgcolor=surface,
            border=ft.border.all(1, border),
            border_radius=12,
            padding=10,
        )

        if not hasattr(self, "search_tf"):
            self.search_tf = ft.TextField(
                label="Search (room, pollutant, level)",
                value=self._search,
                expand=True,
                prefix_icon=ft.Icons.SEARCH,
                border_radius=10,
                on_submit=lambda e: self._on_search(e.control.value),
            )
        else:
            self.search_tf.value = self._search

        filter_bar = ft.Container(
            content=ft.Row([self.search_tf], spacing=12),
            bgcolor=ft.Colors.SURFACE_CONTAINER if dark else ft.Colors.BLUE_GREY_50,
            padding=14,
            border_radius=10,
            margin=ft.Margin.only(bottom=16),
        )

        self.set_content([
            ft.Text("Threshold Configuration", size=22, weight=ft.FontWeight.BOLD, color=fg),
            ft.Divider(height=15, color="transparent"),
            filter_bar,
            table_container,
        ])

    def _on_search(self, value: str):
        self._search = value
        self.load()

    def _close_dlg(self, dlg):
        dlg.open = False
        self.page.update()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def start_api_server():
    import uvicorn
    uvicorn.run("api:app", host="127.0.0.1", port=8000, log_level="warning")


def main(page: ft.Page):
    page.title = "IoT Air Quality Monitor"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.window.width = 1200
    page.window.height = 800
    
    page.theme = ft.Theme(
        color_scheme=ft.ColorScheme(
            primary=ft.Colors.INDIGO,
            primary_container=ft.Colors.INDIGO_100,
            secondary=ft.Colors.TEAL,
            secondary_container=ft.Colors.TEAL_100,
            surface=ft.Colors.WHITE,
            error=ft.Colors.RED_600,
        )
    )
    page.dark_theme = ft.Theme(
        color_scheme=ft.ColorScheme(
            primary=ft.Colors.INDIGO_300,
            primary_container=ft.Colors.INDIGO_900,
            secondary=ft.Colors.TEAL_300,
            secondary_container=ft.Colors.TEAL_900,
            surface="#1E293B",
            error=ft.Colors.RED_400,
        )
    )

    # Start FastAPI in background thread
    api_thread = threading.Thread(target=start_api_server, daemon=True)
    api_thread.start()

    # Wait briefly for the server to be ready
    for _ in range(20):
        try:
            httpx.get(f"{API_BASE}/rooms", timeout=1)
            break
        except Exception:
            time.sleep(0.3)

    show_login(page)


ft.app(target=main)

