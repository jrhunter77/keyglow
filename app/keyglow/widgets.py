"""Custom widgets: colour wheel / picker, colour swatches and the animated keyboard preview."""
import colorsys
import math

import cairo
from gi.repository import Gdk, GObject, Gtk

from .effects import hex_to_rgb, preview_color, rgb_to_hex, sample

TAU = 2 * math.pi
QUICK_COLORS = ["ff0000", "ff6a00", "ffd000", "40ff00", "00ffa0", "00d0ff",
                "0040ff", "7a00ff", "ff00c8", "ff0060", "ffffff", "ffb070"]


def rounded_rect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class Swatch(Gtk.DrawingArea):
    """Rounded rectangle showing one or more gradient segments side by side: [[hex, ...], ...]."""

    def __init__(self, width, height, segments=(("ffffff",),), radius=6):
        super().__init__()
        self.set_size_request(width, height)
        self.segments, self.radius = segments, radius
        self.connect("draw", self.on_draw)

    def set_segments(self, segments):
        self.segments = segments
        self.queue_draw()

    def on_draw(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        rounded_rect(cr, 0.5, 0.5, w - 1, h - 1, self.radius)
        cr.save()
        cr.clip_preserve()
        n = len(self.segments)
        for i, seg in enumerate(self.segments):
            x0, x1 = w * i / n, w * (i + 1) / n
            if len(seg) == 1:
                cr.set_source_rgb(*hex_to_rgb(seg[0]))
            else:
                g = cairo.LinearGradient(x0, 0, x1, 0)
                for j, c in enumerate(seg):
                    g.add_color_stop_rgb(j / (len(seg) - 1), *hex_to_rgb(c))
                cr.set_source(g)
            cr.rectangle(x0, 0, x1 - x0 + 0.5, h)
            cr.fill()
        cr.restore()
        cr.set_source_rgba(1, 1, 1, 0.18)
        cr.set_line_width(1)
        cr.stroke()


class ColorWheel(Gtk.DrawingArea):
    """Hue (angle) / saturation (radius) disc; brightness is drawn as a dark overlay."""
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, size=208):
        super().__init__()
        self.set_size_request(size, size)
        self.h, self.s, self.v = 0.0, 0.0, 1.0
        self._disc = None
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_MOTION_MASK)
        self.connect("draw", self.on_draw)
        self.connect("button-press-event", self.on_pointer)
        self.connect("motion-notify-event", self.on_pointer)

    def _geometry(self):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        r = min(w, h) / 2 - 10
        return w / 2, h / 2, r

    def _disc_surface(self, r):
        sf = self.get_scale_factor()
        d = int(2 * r * sf)
        if self._disc and self._disc[0] == d:
            return self._disc[1]
        stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_RGB24, d)
        buf = bytearray(stride * d)
        c = d / 2
        for y in range(d):
            dy = c - (y + 0.5)
            row = y * stride
            for x in range(d):
                dx = x + 0.5 - c
                sat = min(math.hypot(dx, dy) / c, 1.0)
                r_, g_, b_ = colorsys.hsv_to_rgb((math.atan2(dy, dx) / TAU) % 1.0, sat, 1.0)
                i = row + 4 * x
                buf[i], buf[i + 1], buf[i + 2] = int(b_ * 255), int(g_ * 255), int(r_ * 255)
        surf = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_RGB24, d, d, stride)
        surf.set_device_scale(sf, sf)
        self._disc = (d, surf, buf)
        return surf

    def on_draw(self, _w, cr):
        cx, cy, r = self._geometry()
        cr.save()
        cr.arc(cx, cy, r, 0, TAU)
        cr.clip()
        cr.set_source_surface(self._disc_surface(r), cx - r, cy - r)
        cr.paint()
        cr.set_source_rgba(0, 0, 0, 1 - self.v)
        cr.paint()
        cr.restore()
        cr.arc(cx, cy, r + 0.5, 0, TAU)
        cr.set_source_rgba(1, 1, 1, 0.12)
        cr.set_line_width(1)
        cr.stroke()
        a = self.h * TAU
        mx, my = cx + math.cos(a) * self.s * r, cy - math.sin(a) * self.s * r
        cr.arc(mx, my, 9, 0, TAU)
        cr.set_source_rgb(*colorsys.hsv_to_rgb(self.h, self.s, self.v))
        cr.fill_preserve()
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(3)
        cr.stroke_preserve()
        cr.set_source_rgba(0, 0, 0, 0.5)
        cr.set_line_width(1)
        cr.stroke()

    def on_pointer(self, _w, ev):
        cx, cy, r = self._geometry()
        dx, dy = ev.x - cx, cy - ev.y
        self.h = (math.atan2(dy, dx) / TAU) % 1.0
        self.s = min(math.hypot(dx, dy) / r, 1.0)
        self.queue_draw()
        self.emit("changed")
        return True


class ColorPicker(Gtk.Box):
    """Wheel on the left; brightness, hex entry and quick swatches on the right.

    Widgets for the caller can be packed into `self.extra` (bottom of the right column).
    """
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__(spacing=18)
        self._busy = False
        self.wheel = ColorWheel()
        self.wheel.set_valign(Gtk.Align.START)
        self.wheel.connect("changed", self._from_wheel)
        self.pack_start(self.wheel, False, False, 0)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.pack_start(col, True, True, 0)

        col.pack_start(_heading("BRIGHTNESS"), False, False, 0)
        self.bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.bright.set_draw_value(False)
        self.bright.get_style_context().add_class("kg-bright")
        self.bright.connect("value-changed", self._from_bright)
        col.pack_start(self.bright, False, False, 0)

        hexrow = Gtk.Box(spacing=8)
        self.preview = Swatch(34, 34, radius=8)
        hexrow.pack_start(self.preview, False, False, 0)
        self.entry = Gtk.Entry(width_chars=9, max_length=7)
        self.entry.get_style_context().add_class("kg-hex")
        self.entry.connect("activate", self._from_entry)
        self.entry.connect("focus-out-event", lambda *_: self._from_entry() and False)
        hexrow.pack_start(self.entry, False, False, 0)
        col.pack_start(hexrow, False, False, 4)

        grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6,
                           min_children_per_line=6, column_spacing=4, row_spacing=4, homogeneous=True)
        for c in QUICK_COLORS:
            b = Gtk.Button(relief=Gtk.ReliefStyle.NONE)
            b.get_style_context().add_class("kg-quick")
            b.set_tooltip_text("#" + c.upper())
            b.add(Swatch(22, 22, [[c]], radius=11))
            b.connect("clicked", lambda _b, c=c: self.set_hex(c, emit=True))
            grid.add(b)
        col.pack_start(grid, False, False, 0)

        self.extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        col.pack_start(self.extra, False, False, 4)
        self.set_hex("ffffff")

    def get_hex(self):
        return rgb_to_hex(colorsys.hsv_to_rgb(self.wheel.h, self.wheel.s, self.wheel.v))

    def set_hex(self, h, emit=False):
        h = h.lower().lstrip("#")
        hh, s, v = colorsys.rgb_to_hsv(*hex_to_rgb(h))
        if s > 0:
            self.wheel.h = hh
        self.wheel.s, self.wheel.v = s, v
        self._sync(skip_entry=False)
        if emit:
            self.emit("changed")

    def _sync(self, skip_entry=True):
        self._busy = True
        h = self.get_hex()
        self.bright.set_value(round(self.wheel.v * 100))
        if not skip_entry or not self.entry.has_focus():
            self.entry.set_text("#" + h.upper())
        self.preview.set_segments([[h]])
        self.wheel.queue_draw()
        self._busy = False

    def _from_wheel(self, *_):
        if self.wheel.v < 0.05:  # picking a hue on a black wheel should show something
            self.wheel.v = 1.0
        self._sync()
        self.emit("changed")

    def _from_bright(self, *_):
        if self._busy:
            return
        self.wheel.v = self.bright.get_value() / 100
        self._sync()
        self.emit("changed")

    def _from_entry(self, *_):
        t = self.entry.get_text().strip().lstrip("#")
        if len(t) == 3:
            t = "".join(ch * 2 for ch in t)
        try:
            int(t, 16)
            ok = len(t) == 6
        except ValueError:
            ok = False
        if ok and t.lower() != self.get_hex():
            self.set_hex(t, emit=True)
        else:
            self.entry.set_text("#" + self.get_hex().upper())
        return False


def _heading(text):
    lbl = Gtk.Label(label=text, xalign=0)
    lbl.get_style_context().add_class("kg-heading")
    return lbl


# ---------------------------------------------------------------- keyboard preview

MAIN_W, NUM_GAP, NUM_W = 15.0, 0.4, 4.0
KB_W = MAIN_W + NUM_GAP + NUM_W
FROW_H = 0.7
ROWS = [  # main block key widths per row (each sums to 15)
    [1] * 13 + [2],
    [1.5] + [1] * 12 + [1.5],
    [1.75] + [1] * 11 + [2.25],
    [2.25] + [1] * 10 + [1.75, 1],
    [1.25, 1, 1.25, 1.25, 5.25, 1, 1, 1, 1, 1],
]


def _layout():
    keys = []  # (x, y, w, h) in key units
    fw = KB_W / 18
    for i in range(18):
        keys.append((i * fw, 0, fw, FROW_H))
    y = FROW_H + 0.25
    for r, widths in enumerate(ROWS):
        x = 0.0
        for w in widths:
            keys.append((x, y + r, w, 1))
            x += w
        for c in range(4):
            keys.append((MAIN_W + NUM_GAP + c, y + r, 1, 1))
    return keys, y + len(ROWS)


KEYS, KB_H = _layout()


def zone_of(x_units):
    """Zone index 0-3 for a horizontal key position. Assumed layout: 3 equal parts of the
    main block, numpad = zone 4 (zone 1 = leftmost is confirmed on hardware)."""
    if x_units >= MAIN_W:
        return 3
    return min(int(x_units / (MAIN_W / 3)), 2)


class KeyboardPreview(Gtk.DrawingArea):
    """Animated laptop keyboard. Click a zone to select it; Ctrl/Shift+click to add or remove."""
    __gsignals__ = {"zone-clicked": (GObject.SignalFlags.RUN_FIRST, None, (int, bool))}

    def __init__(self):
        super().__init__()
        self.zones = None
        self.selected = set()
        self._t0 = None
        self._last = 0
        self._geom = None
        self.set_size_request(640, 280)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("draw", self.on_draw)
        self.connect("button-press-event", self.on_press)
        self.add_tick_callback(self._tick)

    def _tick(self, _w, clock):
        t = clock.get_frame_time() / 1e6
        if t - self._last >= 1 / 40:
            self._last = t
            self.queue_draw()
        return True

    def on_press(self, _w, ev):
        if not self._geom or ev.button != 1:
            return False
        ox, oy, s = self._geom
        xu = (ev.x - ox) / s
        if -0.5 <= xu <= KB_W + 0.5:
            additive = bool(ev.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK))
            self.emit("zone-clicked", zone_of(min(max(xu, 0), KB_W - 0.01)), additive)
        return True

    def on_draw(self, _w, cr):
        if not self.zones:
            return
        w, h = self.get_allocated_width(), self.get_allocated_height()
        t = self.get_frame_clock().get_frame_time() / 1e6 if self.get_frame_clock() else 0
        label_h = 34
        pad = 0.6  # deck margin in key units
        s = min((w - 24) / (KB_W + 2 * pad), (h - label_h - 16) / (KB_H + 2 * pad))
        ox = (w - KB_W * s) / 2
        oy = (h - label_h - KB_H * s) / 2
        self._geom = (ox, oy, s)

        # laptop deck
        rounded_rect(cr, ox - pad * s, oy - pad * s, (KB_W + 2 * pad) * s, (KB_H + 2 * pad) * s, 0.5 * s)
        g = cairo.LinearGradient(0, oy - pad * s, 0, oy + (KB_H + pad) * s)
        g.add_color_stop_rgb(0, 0.115, 0.115, 0.14)
        g.add_color_stop_rgb(1, 0.07, 0.07, 0.085)
        cr.set_source(g)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.06)
        cr.set_line_width(1)
        cr.stroke()

        inset = 0.07
        for kx, ky, kw, kh in KEYS:
            cx = kx + kw / 2
            cfg = self.zones[zone_of(cx)]
            r, gg, b = preview_color(cfg, cx / KB_W, t)
            lum = max(r, gg, b)
            x, y = ox + (kx + inset) * s, oy + (ky + inset) * s
            kw_, kh_ = (kw - 2 * inset) * s, (kh - 2 * inset) * s
            if lum > 0.02:  # underglow
                rounded_rect(cr, x - 0.09 * s, y - 0.09 * s, kw_ + 0.18 * s, kh_ + 0.18 * s, 0.2 * s)
                cr.set_source_rgba(r, gg, b, 0.22)
                cr.fill()
            rounded_rect(cr, x, y, kw_, kh_, 0.14 * s)
            cap = cairo.LinearGradient(0, y, 0, y + kh_)
            base = (0.075, 0.075, 0.09)
            cap.add_color_stop_rgb(0, *(base[i] * 0.7 + (r, gg, b)[i] * 0.26 for i in range(3)))
            cap.add_color_stop_rgb(1, *(base[i] * 0.7 + (r, gg, b)[i] * 0.12 for i in range(3)))
            cr.set_source(cap)
            cr.fill_preserve()
            cr.set_source_rgba(r, gg, b, 0.35 + 0.6 * lum) if lum > 0.02 else cr.set_source_rgba(1, 1, 1, 0.07)
            cr.set_line_width(max(1.0, 0.04 * s))
            cr.stroke()
            if lum > 0.02 and kh > 0.9:  # lit legend
                rounded_rect(cr, x + 0.16 * s, y + 0.16 * s, min(0.3, kw - 0.4) * s, 0.09 * s, 0.04 * s)
                cr.set_source_rgba(min(1, r + 0.25), min(1, gg + 0.25), min(1, b + 0.25), 0.95)
                cr.fill()

        # zone selection outlines and labels
        bounds = [(0, MAIN_W / 3), (MAIN_W / 3, 2 * MAIN_W / 3), (2 * MAIN_W / 3, MAIN_W),
                  (MAIN_W + NUM_GAP, KB_W)]
        ly = oy + KB_H * s + pad * s + 8
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(12)
        for z, (x0, x1) in enumerate(bounds):
            sel = z in self.selected
            px0, px1 = ox + x0 * s, ox + x1 * s
            if sel:
                rounded_rect(cr, px0 - 0.12 * s, oy - 0.15 * s, (x1 - x0 + 0.24) * s, (KB_H + 0.3) * s, 0.25 * s)
                cr.set_source_rgba(1, 1, 1, 0.55)
                cr.set_line_width(1.5)
                cr.set_dash([5, 4])
                cr.stroke()
                cr.set_dash([])
            text = f"ZONE {z + 1}"
            ext = cr.text_extents(text)
            pw, ph = ext.x_advance + 22, 22
            px = (px0 + px1) / 2 - pw / 2
            rounded_rect(cr, px, ly, pw, ph, 11)
            if sel:
                grad = cairo.LinearGradient(px, 0, px + pw, 0)
                grad.add_color_stop_rgb(0, 0.93, 0.28, 0.6)
                grad.add_color_stop_rgb(1, 0.55, 0.36, 0.96)
                cr.set_source(grad)
            else:
                cr.set_source_rgba(1, 1, 1, 0.07)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 1 if sel else 0.55)
            cr.move_to(px + 11, ly + ph / 2 + ext.height / 2 - 1)
            cr.show_text(text)
