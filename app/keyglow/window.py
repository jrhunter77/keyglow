"""Main window."""
import copy

from gi.repository import Gio, GLib, Gtk, Pango

from . import APP_ID, APP_NAME, device
from .config import BUILTIN_PRESETS
from .effects import MAX_STOPS, MODES, RAINBOW, device_colors, summary
from .widgets import ColorPicker, KeyboardPreview, Swatch, _heading

LIVE_DELAY_MS = 400  # debounce: every apply also commits to the controller


def preset_segments(zones):
    segs = [device_colors(z) or ["000000"] for z in zones]
    return [segs[0]] if all(s == segs[0] for s in segs) else segs


def preset_summary(zones):
    return summary(zones[0]) if all(z == zones[0] for z in zones) else "Custom zones"


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        self.app = app
        self.settings = app.settings
        self.zones = copy.deepcopy(self.settings.zones)
        self.selected = {0, 1, 2, 3}
        self.cur = copy.deepcopy(self.zones[0])
        self.active_stop = 0
        self._busy = False
        self._live_id = 0
        self.set_default_size(1180, 820)
        self.set_icon_name(APP_ID)
        self.get_style_context().add_class("kg-main")
        self.connect("delete-event", self.on_delete)

        self._build_header()
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=16)
        self.add(outer)
        self.brightness = None

        if not app.rgb_mode:
            self._build_brightness_page(outer)
            self.refresh_device()
            GLib.timeout_add_seconds(2, self.refresh_device)
            return

        # --- preview
        card = _card()
        self.preview = KeyboardPreview()
        self.preview.zones = self.zones
        self.preview.selected = self.selected
        self.preview.connect("zone-clicked", self.on_zone_clicked)
        card.pack_start(self.preview, True, True, 0)
        bar = Gtk.Box(spacing=8)
        hint = Gtk.Label(label="Click a zone to edit it  ·  Ctrl+click to select several", xalign=0)
        hint.get_style_context().add_class("kg-dim")
        bar.pack_start(hint, False, False, 0)
        allz = Gtk.Button(label="Select all zones")
        allz.connect("clicked", lambda *_: self.select_zones({0, 1, 2, 3}))
        bar.pack_end(allz, False, False, 0)
        card.pack_start(bar, False, False, 0)
        outer.pack_start(card, True, True, 0)

        row = Gtk.Box(spacing=14)
        outer.pack_start(row, False, False, 0)

        # --- effect column
        left = _card(width=230)
        left.pack_start(_heading("EFFECT"), False, False, 0)
        self.effects = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.effects.get_style_context().add_class("kg-effects")
        for key, name, desc in MODES:
            r = Gtk.ListBoxRow()
            r.mode = key
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            n = Gtk.Label(label=name, xalign=0)
            n.get_style_context().add_class("kg-effect-name")
            d = Gtk.Label(label=desc, xalign=0)
            d.get_style_context().add_class("kg-dim")
            b.pack_start(n, False, False, 0)
            b.pack_start(d, False, False, 0)
            r.add(b)
            self.effects.add(r)
        self.effects.connect("row-selected", self.on_mode)
        left.pack_start(self.effects, False, False, 0)

        self.speed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, no_show_all=True)
        self.speed_box.pack_start(_heading("SPEED"), False, False, 4)
        self.speed_btns = _segmented([("fast", "Fast"), ("medium", "Medium"), ("slow", "Slow")], self.on_speed)
        self.speed_box.pack_start(self.speed_btns[0], False, False, 0)
        left.pack_start(self.speed_box, False, False, 0)

        self.dir_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, no_show_all=True)
        self.dir_box.pack_start(_heading("DIRECTION"), False, False, 4)
        self.dir_btns = _segmented([("left", "← Left"), ("right", "Right →")], self.on_direction)
        self.dir_box.pack_start(self.dir_btns[0], False, False, 0)
        left.pack_start(self.dir_box, False, False, 0)
        row.pack_start(left, False, False, 0)

        # --- colour column
        mid = _card()
        self.color_heading = _heading("COLOUR")
        mid.pack_start(self.color_heading, False, False, 0)
        self.picker = ColorPicker()
        self.picker.connect("changed", self.on_color)
        mid.pack_start(self.picker, False, False, 0)

        self.grad_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, no_show_all=True)
        self.grad_box.pack_start(_heading("GRADIENT STOPS"), False, False, 0)
        chips_row = Gtk.Box(spacing=6)
        self.chips = Gtk.Box(spacing=4)
        chips_row.pack_start(self.chips, False, False, 0)
        tools = Gtk.Box(spacing=0)
        tools.get_style_context().add_class("linked")
        self.add_btn = _icon_button("list-add-symbolic", "Add a colour stop", self.on_add_stop)
        self.del_btn = _icon_button("list-remove-symbolic", "Remove the selected stop", self.on_del_stop)
        tools.pack_start(self.add_btn, False, False, 0)
        tools.pack_start(self.del_btn, False, False, 0)
        chips_row.pack_start(tools, False, False, 0)
        rb = Gtk.Button(label="Rainbow")
        rb.get_style_context().add_class("kg-rainbow")
        rb.connect("clicked", self.on_rainbow)
        chips_row.pack_start(rb, False, False, 0)
        self.grad_box.pack_start(chips_row, False, False, 0)
        self.picker.extra.pack_start(self.grad_box, False, False, 0)
        row.pack_start(mid, False, False, 0)

        # --- presets column
        right = _card()
        right.pack_start(_heading("PRESETS"), False, False, 0)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        sc.set_min_content_height(250)
        pbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.builtin_list = self._preset_list()
        pbox.pack_start(self.builtin_list, False, False, 0)
        self.user_heading = _heading("MY PRESETS")
        pbox.pack_start(self.user_heading, False, False, 6)
        self.user_list = self._preset_list()
        pbox.pack_start(self.user_list, False, False, 0)
        sc.add(pbox)
        right.pack_start(sc, True, True, 0)
        save = Gtk.Button(label="Save current as preset…")
        save.connect("clicked", self.on_save_preset)
        right.pack_start(save, False, False, 0)
        row.pack_start(right, True, True, 0)

        # --- footer
        foot = Gtk.Box(spacing=10)
        self.status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.status.get_style_context().add_class("kg-dim")
        if app.backlight:
            bl = Gtk.Box(spacing=8)
            lbl = Gtk.Label(label="Backlight")
            lbl.get_style_context().add_class("kg-dim")
            bl.pack_start(lbl, False, False, 0)
            self.brightness = BrightnessControl(app)
            bl.pack_start(self.brightness, False, False, 0)
            foot.pack_start(bl, False, False, 0)
        foot.pack_start(self.status, True, True, 0)
        self.apply_btn = Gtk.Button(label="Apply to keyboard")
        self.apply_btn.get_style_context().add_class("kg-apply")
        self.apply_btn.connect("clicked", lambda *_: self.apply_now())
        foot.pack_end(self.apply_btn, False, False, 0)
        self.live = Gtk.Switch(active=self.settings.live, valign=Gtk.Align.CENTER)
        self.live.connect("notify::active", self.on_live_toggled)
        self.live.set_tooltip_text("Send every change to the keyboard as you edit")
        foot.pack_end(self.live, False, False, 0)
        ll = Gtk.Label(label="Live preview on keyboard")
        ll.get_style_context().add_class("kg-dim")
        foot.pack_end(ll, False, False, 0)
        outer.pack_start(foot, False, False, 0)

        self.rebuild_presets()
        self.load_selection()
        self.refresh_device()
        GLib.timeout_add_seconds(3, self.refresh_device)

    # ------------------------------------------------------------ building helpers
    def _build_header(self):
        hb = Gtk.HeaderBar(show_close_button=True)
        title = Gtk.Box(spacing=10)
        logo = Gtk.Image.new_from_icon_name(APP_ID, Gtk.IconSize.DND)
        logo.set_pixel_size(30)
        title.pack_start(logo, False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        name = Gtk.Label(label=APP_NAME, xalign=0)
        name.get_style_context().add_class("kg-brand")
        self.dev_label = Gtk.Label(xalign=0)
        self.dev_label.get_style_context().add_class("kg-devstatus")
        texts.pack_start(name, False, False, 0)
        texts.pack_start(self.dev_label, False, False, 0)
        title.pack_start(texts, False, False, 0)
        hb.set_custom_title(title)

        menu = Gio.Menu()
        sec = Gio.Menu()
        sec.append("Start at login (in tray)", "app.autostart")
        sec.append("Restore lighting at startup", "app.restore")
        menu.append_section(None, sec)
        sec = Gio.Menu()
        sec.append(f"About {APP_NAME}", "app.about")
        sec.append("Quit", "app.quit")
        menu.append_section(None, sec)
        mb = Gtk.MenuButton(menu_model=menu)
        mb.add(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
        hb.pack_end(mb)
        self.set_titlebar(hb)

    def _preset_list(self):
        lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        lb.get_style_context().add_class("kg-presets")
        lb.connect("row-activated", lambda _lb, row: self.app.apply_preset(row.preset))
        return lb

    def _preset_row(self, preset, deletable):
        r = Gtk.ListBoxRow()
        r.preset = preset
        box = Gtk.Box(spacing=10)
        box.pack_start(Swatch(56, 30, preset_segments(preset["zones"]), radius=7), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        n = Gtk.Label(label=preset["name"], xalign=0, ellipsize=Pango.EllipsizeMode.END)
        n.get_style_context().add_class("kg-effect-name")
        d = Gtk.Label(label=preset_summary(preset["zones"]), xalign=0)
        d.get_style_context().add_class("kg-dim")
        texts.pack_start(n, False, False, 0)
        texts.pack_start(d, False, False, 0)
        box.pack_start(texts, True, True, 0)
        if deletable:
            b = _icon_button("user-trash-symbolic", "Delete preset", lambda *_: self.delete_preset(preset["name"]))
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.set_valign(Gtk.Align.CENTER)
            box.pack_end(b, False, False, 0)
        r.add(box)
        return r

    def rebuild_presets(self):
        for lb in (self.builtin_list, self.user_list):
            for c in lb.get_children():
                c.destroy()
        for p in BUILTIN_PRESETS:
            self.builtin_list.add(self._preset_row(p, False))
        for p in self.settings.user_presets:
            self.user_list.add(self._preset_row(p, True))
        has_user = bool(self.settings.user_presets)
        self.user_heading.set_visible(has_user)
        self.user_list.set_visible(has_user)
        self.builtin_list.show_all()
        self.user_list.show_all()

    # ------------------------------------------------------------ state <-> controls
    def select_zones(self, zones):
        self.selected.clear()
        self.selected.update(zones)
        self.cur = copy.deepcopy(self.zones[min(self.selected)])
        self.active_stop = 0
        self.load_selection()

    def load_selection(self):
        self._busy = True
        cur = self.cur
        for r in self.effects.get_children():
            if r.mode == cur["mode"]:
                self.effects.select_row(r)
        self.speed_btns[1][cur["speed"]].set_active(True)
        self.dir_btns[1][cur["direction"]].set_active(True)
        self.active_stop = min(self.active_stop, len(cur["colors"]) - 1)
        self.picker.set_hex(cur["colors"][self.active_stop])
        self._busy = False
        self.update_visibility()
        self.rebuild_chips()
        self.preview.queue_draw()

    def update_visibility(self):
        mode = self.cur["mode"]
        animated = mode in ("breathing", "cycle", "wave")
        _reveal(self.speed_box, animated)
        _reveal(self.dir_box, mode == "wave")
        _reveal(self.grad_box, animated)
        self.picker.set_sensitive(mode != "off")
        self.color_heading.set_text("COLOUR" if mode == "steady" else
                                    "LIGHTS OFF" if mode == "off" else f"COLOUR · STOP {self.active_stop + 1}")
        n = len(self.cur["colors"])
        self.add_btn.set_sensitive(n < MAX_STOPS)
        self.del_btn.set_sensitive(n > 1)

    def rebuild_chips(self):
        for c in self.chips.get_children():
            c.destroy()
        self.chip_swatches = []
        group = None
        for i, c in enumerate(self.cur["colors"]):
            b = Gtk.RadioButton.new_from_widget(group)
            group = group or b
            b.set_mode(False)
            b.get_style_context().add_class("kg-chip")
            sw = Swatch(26, 26, [[c]], radius=6)
            b.add(sw)
            self.chip_swatches.append(sw)
            b.set_active(i == self.active_stop)
            b.connect("toggled", self.on_chip, i)
            self.chips.pack_start(b, False, False, 0)
        self.chips.show_all()

    def push(self):
        """Copy the edited config into every selected zone."""
        for i in self.selected:
            self.zones[i] = copy.deepcopy(self.cur)
        self.preview.queue_draw()
        self.schedule_live()

    # ------------------------------------------------------------ handlers
    def on_zone_clicked(self, _w, zone, additive):
        sel = set(self.selected)
        if additive:
            sel ^= {zone}
            if not sel:
                return
            # keep editing the zone we were on if it is still selected
            self.selected.clear()
            self.selected.update(sel)
            self.cur = copy.deepcopy(self.zones[min(sel)])
            self.load_selection()
        else:
            self.select_zones({zone})

    def on_mode(self, _lb, row):
        if self._busy or row is None:
            return
        self.cur["mode"] = row.mode
        if row.mode == "steady":
            self.active_stop = 0
            self.picker.set_hex(self.cur["colors"][0])
        self.update_visibility()
        self.rebuild_chips()
        self.push()

    def on_speed(self, key):
        if not self._busy:
            self.cur["speed"] = key
            self.push()

    def on_direction(self, key):
        if not self._busy:
            self.cur["direction"] = key
            self.push()

    def on_color(self, _p):
        if self._busy:
            return
        h = self.picker.get_hex()
        self.cur["colors"][self.active_stop] = h
        if self.active_stop < len(self.chip_swatches):
            self.chip_swatches[self.active_stop].set_segments([[h]])
        self.push()

    def on_chip(self, btn, i):
        if btn.get_active():
            self.active_stop = i
            self._busy = True
            self.picker.set_hex(self.cur["colors"][i])
            self._busy = False
            self.update_visibility()

    def on_add_stop(self, *_):
        cols = self.cur["colors"]
        if len(cols) < MAX_STOPS:
            cols.insert(self.active_stop + 1, cols[self.active_stop])
            self.active_stop += 1
            self.rebuild_chips()
            self.update_visibility()
            self.push()

    def on_del_stop(self, *_):
        cols = self.cur["colors"]
        if len(cols) > 1:
            del cols[self.active_stop]
            self.active_stop = max(0, self.active_stop - 1)
            self.load_selection()
            self.push()

    def on_rainbow(self, *_):
        self.cur["colors"] = list(RAINBOW)
        self.active_stop = 0
        self.load_selection()
        self.push()

    def on_live_toggled(self, *_):
        self.settings.live = self.live.get_active()
        self.settings.save()
        if self.settings.live:
            self.schedule_live()

    def schedule_live(self):
        if not self.live.get_active():
            return
        if self._live_id:
            GLib.source_remove(self._live_id)
        self._live_id = GLib.timeout_add(LIVE_DELAY_MS, self._live_fire)

    def _live_fire(self):
        self._live_id = 0
        self.apply_now()
        return False

    # ------------------------------------------------------------ actions
    def load_zones(self, zones):
        for i in range(4):
            self.zones[i] = copy.deepcopy(zones[i])
        self.cur = copy.deepcopy(self.zones[min(self.selected)])
        self.active_stop = 0
        self.load_selection()

    def apply_now(self):
        err = device.apply_zones(self.zones)
        if err:
            self.set_status(f"Couldn’t apply: {err}", error=True)
        else:
            self.settings.zones = copy.deepcopy(self.zones)
            self.settings.save()
            self.set_status("Applied to keyboard.")
        self.refresh_device()
        return err

    def set_status(self, text, error=False):
        ctx = self.status.get_style_context()
        (ctx.add_class if error else ctx.remove_class)("kg-error")
        self.status.set_text(text)

    def _build_brightness_page(self, outer):
        """Layout for laptops whose keyboard only has a single-colour backlight (no MS-1608)."""
        self.set_default_size(560, 280)
        card = _card()
        top = Gtk.Box(spacing=16)
        icon = Gtk.Image.new_from_icon_name(APP_ID, Gtk.IconSize.DIALOG)
        icon.set_pixel_size(72)
        top.pack_start(icon, False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        title = Gtk.Label(label="Keyboard backlight", xalign=0)
        title.get_style_context().add_class("kg-page-title")
        desc = Gtk.Label(xalign=0, wrap=True, max_width_chars=44,
                         label="This keyboard has a single-colour backlight, so brightness is the only "
                               "setting. The Fn keys still work and Keyglow follows them.")
        desc.get_style_context().add_class("kg-dim")
        texts.pack_start(title, False, False, 0)
        texts.pack_start(desc, False, False, 0)
        top.pack_start(texts, True, True, 0)
        card.pack_start(top, False, False, 0)
        card.pack_start(_heading("BRIGHTNESS"), False, False, 8)
        self.brightness = BrightnessControl(self.app, large=True)
        card.pack_start(self.brightness, False, False, 0)
        outer.pack_start(card, False, False, 0)
        self.status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.status.get_style_context().add_class("kg-dim")
        outer.pack_start(self.status, False, False, 0)

    def refresh_device(self):
        if self.brightness:
            self.brightness.sync()
        if not self.app.rgb_mode:
            ctx = self.dev_label.get_style_context()
            ctx.add_class("kg-dev-ok")
            self.dev_label.set_text(f"● Backlight · {self.app.backlight.name}")
            return True
        state, text = device.status()
        ctx = self.dev_label.get_style_context()
        for c in ("kg-dev-ok", "kg-dev-bad", "kg-dev-warn"):
            ctx.remove_class(c)
        ctx.add_class({"ok": "kg-dev-ok", "missing": "kg-dev-bad", "denied": "kg-dev-warn"}[state])
        self.dev_label.set_text("● " + text)
        return True

    def on_save_preset(self, *_):
        dlg = Gtk.Dialog(title="Save preset", transient_for=self, modal=True)
        dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        dlg.set_default_response(Gtk.ResponseType.OK)
        area = dlg.get_content_area()
        area.set_spacing(8)
        area.set_border_width(14)
        area.pack_start(Gtk.Label(label="Name for this lighting setup (all four zones):", xalign=0), False, False, 0)
        entry = Gtk.Entry(activates_default=True, max_length=40)
        entry.set_text(f"My preset {len(self.settings.user_presets) + 1}")
        area.pack_start(entry, False, False, 0)
        dlg.show_all()
        resp = dlg.run()
        name = entry.get_text().strip()
        dlg.destroy()
        if resp == Gtk.ResponseType.OK and name:
            self.settings.add_preset(name, self.zones)
            self.rebuild_presets()
            self.app.rebuild_tray()
            self.set_status(f"Saved preset “{name}”.")

    def delete_preset(self, name):
        self.settings.delete_preset(name)
        self.rebuild_presets()
        self.app.rebuild_tray()
        self.set_status(f"Deleted preset “{name}”.")

    def on_delete(self, *_):
        if self.app.indicator:
            self.hide()
            return True
        return False


class BrightnessControl(Gtk.Box):
    """Segmented level buttons for the kernel keyboard backlight; app.set_backlight does the write."""

    def __init__(self, app, large=False):
        super().__init__(spacing=0, homogeneous=True)
        self.app = app
        self._busy = False
        self.get_style_context().add_class("linked")
        if large:
            self.get_style_context().add_class("kg-levels")
        self.btns, group = {}, None
        for i, name in enumerate(app.backlight.level_names()):
            b = Gtk.RadioButton.new_with_label_from_widget(group, name)
            group = group or b
            b.set_mode(False)
            b.connect("toggled", self._toggled, i)
            self.pack_start(b, True, True, 0)
            self.btns[i] = b
        self.sync()

    def _toggled(self, btn, level):
        if self._busy or not btn.get_active():
            return
        err = self.app.set_backlight(level)
        if err:
            self.sync()

    def sync(self):
        cur = self.app.backlight.get()
        if cur in self.btns and not self.btns[cur].get_active():
            self._busy = True
            self.btns[cur].set_active(True)
            self._busy = False


def _reveal(widget, on):
    """Show or hide a no_show_all section; show_all() alone skips no_show_all widgets."""
    if on:
        widget.set_no_show_all(False)
        widget.show_all()
        widget.set_no_show_all(True)
    else:
        widget.hide()


def _card(width=-1):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.get_style_context().add_class("kg-card")
    if width > 0:
        box.set_size_request(width, -1)
    return box


def _icon_button(icon, tip, cb):
    b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
    b.set_tooltip_text(tip)
    b.connect("clicked", cb)
    return b


def _segmented(items, cb):
    box = Gtk.Box(spacing=0, homogeneous=True)
    box.get_style_context().add_class("linked")
    btns, group = {}, None
    for key, label in items:
        b = Gtk.RadioButton.new_with_label_from_widget(group, label)
        group = group or b
        b.set_mode(False)
        b.connect("toggled", lambda w, k=key: w.get_active() and cb(k))
        box.pack_start(b, True, True, 0)
        btns[key] = b
    return box, btns
