"""
Glassmorphic Anime Theme & Canvas UI Primitives for 哈基米 / 大肥鱼 Voice Hub.
Uses Pillow 4x-supersampled RGBA graphics + Tkinter Canvas for true rounded glass pills,
circular glowing character avatars, full-bleed blurred anime backdrops, and dark glass dropdowns.
"""

from __future__ import annotations

import math
import tkinter as tk
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageTk

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
THEMES_DIR = ASSETS_DIR / "themes"

TRANS_KEY = "#010203"

# Curated anime themes backed by user-supplied illustrations
THEMES: dict[str, dict] = {
    "starlight": {
        "label": "星夜茶会",
        "file": "starlight.jpg",
        "banner_crop": (0.23, 0.68),
        "tint": (15, 17, 36, 206),
        "card_fill": (22, 26, 52, 168),
        "card_border": (165, 158, 255, 58),
        "rim_idle": (132, 118, 224, 210),
        "accent": "#A78BFA",
        "accent_alt": "#38BDF8",
        "gold": "#FDE68A",
        "dialog_bg": "#121528",
        "dialog_surface": "#1C213D",
        "dialog_border": "#3A3F6B",
    },
    "dinner": {
        "label": "暖光晚宴",
        "file": "dinner.jpg",
        "banner_crop": (0.04, 0.54),
        "tint": (22, 15, 32, 212),
        "card_fill": (34, 23, 46, 172),
        "card_border": (244, 188, 138, 62),
        "rim_idle": (214, 146, 198, 210),
        "accent": "#C084FC",
        "accent_alt": "#38BDF8",
        "gold": "#FCD34D",
        "dialog_bg": "#181224",
        "dialog_surface": "#251B36",
        "dialog_border": "#523B6B",
    },
    "rooftop": {
        "label": "晴空派对",
        "file": "rooftop.jpg",
        "banner_crop": (0.02, 0.54),
        "tint": (16, 22, 42, 214),
        "card_fill": (24, 33, 60, 172),
        "card_border": (147, 197, 253, 64),
        "rim_idle": (129, 174, 248, 210),
        "accent": "#93C5FD",
        "accent_alt": "#A78BFA",
        "gold": "#FDE68A",
        "dialog_bg": "#11182C",
        "dialog_surface": "#1B2642",
        "dialog_border": "#3B5282",
    },
}

THEME_ORDER = ["starlight", "dinner", "rooftop"]


def hex_to_rgba(color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    c = color.lstrip("#")
    if len(c) == 6:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha)
    return (30, 34, 58, alpha)


def render_rounded_rect(
    w: int,
    h: int,
    radius: int,
    fill: tuple[int, int, int, int],
    border: tuple[int, int, int, int] | None = None,
    border_width: int = 1,
    grad_to: tuple[int, int, int, int] | None = None,
    top_highlight: int = 26,
    scale: int = 3,
) -> Image.Image:
    """Render an anti-aliased RGBA rounded pill/card with optional horizontal gradient & top glass highlight."""
    sw, sh, sr = max(2, w * scale), max(2, h * scale), max(1, radius * scale)
    mask = Image.new("L", (sw, sh), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle((0, 0, sw - 1, sh - 1), radius=sr, fill=255)

    if grad_to is not None:
        # Horizontal smooth gradient
        base = Image.new("RGBA", (sw, sh))
        px = base.load()
        r1, g1, b1, a1 = fill
        r2, g2, b2, a2 = grad_to
        denom = max(1, sw - 1)
        for x in range(sw):
            t = x / denom
            col = (
                int(r1 + (r2 - r1) * t),
                int(g1 + (g2 - g1) * t),
                int(b1 + (b2 - b1) * t),
                int(a1 + (a2 - a1) * t),
            )
            for y in range(sh):
                px[x, y] = col
    else:
        base = Image.new("RGBA", (sw, sh), fill)

    # Subtle top specular sheen for glass feel
    if top_highlight > 0 and sh > 8:
        sheen = Image.new("RGBA", (sw, sh), (255, 255, 255, 0))
        sd = ImageDraw.Draw(sheen)
        band_h = max(scale * 2, sh // 2)
        for y in range(band_h):
            a = int(top_highlight * (1.0 - y / band_h) ** 1.8)
            if a > 0:
                sd.line((0, y, sw, y), fill=(255, 255, 255, a))
        base = Image.alpha_composite(base, sheen)

    # Apply rounded alpha mask
    alpha_ch = base.split()[3]
    clipped_a = Image.composite(alpha_ch, Image.new("L", (sw, sh), 0), mask)
    base.putalpha(clipped_a)

    # Crisp border drawn on supersampled canvas
    if border is not None and border_width > 0:
        bimg = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bimg)
        bw = max(1, border_width * scale)
        inset = bw // 2
        bd.rounded_rectangle(
            (inset, inset, sw - 1 - inset, sh - 1 - inset),
            radius=max(1, sr - inset),
            outline=border,
            width=bw,
        )
        base = Image.alpha_composite(base, bimg)

    return base.resize((w, h), Image.LANCZOS)


def make_circular_avatar(
    img_path: Path,
    size: int = 40,
    ring_color: tuple[int, int, int, int] = (167, 139, 250, 255),
    ring_width: int = 2,
    dim: bool = False,
) -> Image.Image:
    """Create a crisp 4x-supersampled circular character avatar with luminous ring."""
    scale = 4
    ss = size * scale
    rw = ring_width * scale
    canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))

    if img_path.exists():
        im = Image.open(img_path).convert("RGBA")
        if dim:
            im = ImageEnhance.Brightness(im).enhance(0.76)
            im = ImageEnhance.Color(im).enhance(0.78)
        inner = ss - rw * 2 - 2
        im = im.resize((inner, inner), Image.LANCZOS)
        cmask = Image.new("L", (inner, inner), 0)
        ImageDraw.Draw(cmask).ellipse((0, 0, inner - 1, inner - 1), fill=255)
        canvas.paste(im, (rw + 1, rw + 1), cmask)
    else:
        ImageDraw.Draw(canvas).ellipse((rw, rw, ss - rw - 1, ss - rw - 1), fill=(79, 70, 229, 255))

    # Glowing ring
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((rw // 2, rw // 2, ss - rw // 2 - 1, ss - rw // 2 - 1), outline=ring_color, width=rw)
    return canvas.resize((size, size), Image.LANCZOS)


def build_panel_backdrop(
    w: int,
    h: int,
    theme_key: str,
    banner_h: int = 134,
    radius: int = 18,
    rim_rgba: tuple[int, int, int, int] | None = None,
    card_rects: list[tuple[int, int, int, int, int]] | None = None,
) -> Image.Image:
    """
    Compose the entire rounded frosted-glass anime panel background:
    - Top hero artwork strip (vibrant, crystal clear) with soft top scrim for header readability
    - Seamless cosine fade into deeply blurred & tinted glass body below
    - Subtle luminous frosted glass cards baked at card_rects [(x, y, cw, ch, r), ...]
    - Clean aliased outer corner cutout against TRANS_KEY so there is zero color-key fringe!
    """
    cfg = THEMES.get(theme_key, THEMES["starlight"])
    img_path = THEMES_DIR / cfg["file"]
    tint = cfg["tint"]
    rim = rim_rgba if rim_rgba is not None else cfg["rim_idle"]

    if img_path.exists():
        raw = Image.open(img_path).convert("RGBA")
        # 1. Blurred full-window atmospheric layer
        scale_full = max(w / raw.width, h / raw.height)
        fw, fh = int(raw.width * scale_full), int(raw.height * scale_full)
        full_cover = raw.resize((fw, fh), Image.LANCZOS)
        ox = (fw - w) // 2
        oy = (fh - h) // 2
        bg_blur = full_cover.crop((ox, oy, ox + w, oy + h))
        bg_blur = ImageEnhance.Color(bg_blur).enhance(1.18)
        bg_blur = bg_blur.filter(ImageFilter.GaussianBlur(radius=18))
        tint_layer = Image.new("RGBA", (w, h), tint)
        panel = Image.alpha_composite(bg_blur, tint_layer)

        # 2. Crisp top hero banner with smooth bottom cosine fade into frosted glass
        yt_f, yb_f = cfg["banner_crop"]
        crop_h_band = raw.crop((0, int(raw.height * yt_f), raw.width, int(raw.height * yb_f)))
        fade_end = banner_h + 28
        sc_b = max(w / crop_h_band.width, fade_end / crop_h_band.height)
        bw, bh = int(crop_h_band.width * sc_b), int(crop_h_band.height * sc_b)
        b_res = crop_h_band.resize((bw, bh), Image.LANCZOS)
        box_x = (bw - w) // 2
        box_y = max(0, (bh - fade_end) // 2)
        hero = b_res.crop((box_x, box_y, box_x + w, box_y + fade_end))
        hero = ImageEnhance.Contrast(hero).enhance(1.06)
        hero = ImageEnhance.Color(hero).enhance(1.08)

        # Build alpha gradient for hero: opaque down to y=82, cosine fade to 0 by y=fade_end
        alpha_grad = Image.new("L", (w, fade_end), 255)
        ad = ImageDraw.Draw(alpha_grad)
        fade_start = max(48, banner_h - 46)
        span = max(1, fade_end - fade_start)
        for y in range(fade_start, fade_end):
            t = (y - fade_start) / span
            a = int(255 * 0.5 * (1.0 + math.cos(math.pi * t)))
            ad.line((0, y, w, y), fill=a)
        hero.putalpha(alpha_grad)
        panel.alpha_composite(hero, (0, 0))

        # 3. Subtle top gradient scrim so header title & buttons are crisp and legible
        scrim = Image.new("RGBA", (w, 46), (0, 0, 0, 0))
        sd = ImageDraw.Draw(scrim)
        for y in range(46):
            a = int(172 * ((1.0 - y / 46.0) ** 1.35))
            sd.line((0, y, w, y), fill=(10, 12, 26, a))
        panel.alpha_composite(scrim, (0, 0))
    else:
        panel = Image.new("RGBA", (w, h), (18, 21, 40, 255))

    # 4. Frosted glass section cards baked cleanly onto panel
    if card_rects:
        for cx, cy, cw, ch, cr in card_rects:
            card = render_rounded_rect(
                cw,
                ch,
                radius=cr,
                fill=cfg["card_fill"],
                border=cfg["card_border"],
                border_width=1,
                top_highlight=18,
            )
            panel.alpha_composite(card, (cx, cy))

    # 5. Crisp inner luminous border
    rim_img = render_rounded_rect(
        w,
        h,
        radius=radius,
        fill=(0, 0, 0, 0),
        border=rim,
        border_width=2,
        top_highlight=0,
        scale=2,
    )
    panel = Image.alpha_composite(panel, rim_img)

    # 6. Hard rounded outer cutout onto TRANS_KEY background (zero Windows transparentcolor halo!)
    mask_2x = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(mask_2x).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius=radius * 2, fill=255)
    outer_mask = mask_2x.resize((w, h), Image.LANCZOS).point(lambda p: 255 if p >= 120 else 0)

    out = Image.new("RGB", (w, h), hex_to_rgba(TRANS_KEY)[:3])
    out.paste(panel.convert("RGB"), (0, 0), outer_mask)
    return out


class CanvasPill:
    """Interactive anti-aliased RGBA pill button drawn directly on a Tkinter Canvas."""

    def __init__(
        self,
        canvas: tk.Canvas,
        x: int,
        y: int,
        w: int,
        h: int,
        text: str = "",
        command: Callable[[], None] | None = None,
        radius: int = 10,
        fill: tuple[int, int, int, int] = (32, 37, 68, 195),
        hover_fill: tuple[int, int, int, int] | None = None,
        grad_to: tuple[int, int, int, int] | None = None,
        hover_grad_to: tuple[int, int, int, int] | None = None,
        border: tuple[int, int, int, int] | None = (165, 160, 255, 72),
        fg: str = "#F1F5F9",
        font: tuple = ("Microsoft YaHei UI", 8, "bold"),
        anchor_text: str = "center",
        pad_x: int = 10,
        top_highlight: int = 24,
    ) -> None:
        self.canvas = canvas
        self.x, self.y, self.w, self.h = x, y, w, h
        self.radius = radius
        self.command = command
        self.fill = fill
        self.hover_fill = hover_fill or (
            min(255, fill[0] + 18),
            min(255, fill[1] + 18),
            min(255, fill[2] + 24),
            min(255, fill[3] + 25),
        )
        self.grad_to = grad_to
        self.hover_grad_to = hover_grad_to
        self.border = border
        self.fg = fg
        self.font = font
        self.anchor_text = anchor_text
        self.pad_x = pad_x
        self.top_highlight = top_highlight
        self._text = text
        self._hovered = False
        self._tag = f"pill_{id(self)}"

        self._img_normal: ImageTk.PhotoImage | None = None
        self._img_hover: ImageTk.PhotoImage | None = None
        self._rebuild_images()

        self._img_item = canvas.create_image(x, y, image=self._img_normal, anchor="nw", tags=(self._tag,))
        tx = (x + pad_x) if anchor_text == "w" else (x + w // 2)
        self._txt_item = canvas.create_text(
            tx,
            y + h // 2,
            text=text,
            fill=fg,
            font=font,
            anchor="w" if anchor_text == "w" else "center",
            tags=(self._tag,),
        )

        canvas.tag_bind(self._tag, "<Enter>", self._on_enter)
        canvas.tag_bind(self._tag, "<Leave>", self._on_leave)
        canvas.tag_bind(self._tag, "<Button-1>", self._on_click)

    def _rebuild_images(self) -> None:
        im_n = render_rounded_rect(
            self.w,
            self.h,
            self.radius,
            fill=self.fill,
            border=self.border,
            grad_to=self.grad_to,
            top_highlight=self.top_highlight,
        )
        h_border = (
            (min(255, self.border[0] + 35), min(255, self.border[1] + 35), min(255, self.border[2] + 35), min(255, self.border[3] + 55))
            if self.border
            else None
        )
        im_h = render_rounded_rect(
            self.w,
            self.h,
            self.radius,
            fill=self.hover_fill,
            border=h_border,
            grad_to=self.hover_grad_to or self.grad_to,
            top_highlight=min(48, self.top_highlight + 10),
        )
        self._img_normal = ImageTk.PhotoImage(im_n)
        self._img_hover = ImageTk.PhotoImage(im_h)

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self.canvas.configure(cursor="hand2")
        self.canvas.itemconfig(self._img_item, image=self._img_hover)

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self.canvas.configure(cursor="")
        self.canvas.itemconfig(self._img_item, image=self._img_normal)

    def _on_click(self, _e=None) -> None:
        if self.command:
            self.command()

    def set_text(self, text: str, fg: str | None = None) -> None:
        self._text = text
        kw: dict = {"text": text}
        if fg is not None:
            self.fg = fg
            kw["fill"] = fg
        self.canvas.itemconfig(self._txt_item, **kw)

    def set_style(
        self,
        fill: tuple[int, int, int, int],
        hover_fill: tuple[int, int, int, int] | None = None,
        grad_to: tuple[int, int, int, int] | None = None,
        hover_grad_to: tuple[int, int, int, int] | None = None,
        border: tuple[int, int, int, int] | None = None,
        fg: str | None = None,
        text: str | None = None,
    ) -> None:
        self.fill = fill
        self.hover_fill = hover_fill or (
            min(255, fill[0] + 18),
            min(255, fill[1] + 18),
            min(255, fill[2] + 24),
            min(255, fill[3] + 25),
        )
        self.grad_to = grad_to
        self.hover_grad_to = hover_grad_to
        self.border = border
        self._rebuild_images()
        self.canvas.itemconfig(self._img_item, image=self._img_hover if self._hovered else self._img_normal)
        if text is not None:
            self._text = text
            self.canvas.itemconfig(self._txt_item, text=text)
        if fg is not None:
            self.fg = fg
            self.canvas.itemconfig(self._txt_item, fill=fg)


class AgentAvatarCard:
    """Rich anime character switcher card with circular glowing avatar + title + live subtitle."""

    def __init__(
        self,
        canvas: tk.Canvas,
        x: int,
        y: int,
        w: int,
        h: int,
        avatar_path: Path,
        title: str,
        subtitle: str,
        active_fill: tuple[int, int, int, int],
        active_grad_to: tuple[int, int, int, int],
        active_border: tuple[int, int, int, int],
        ring_active: tuple[int, int, int, int],
        command: Callable[[], None],
    ) -> None:
        self.canvas = canvas
        self.x, self.y, self.w, self.h = x, y, w, h
        self.avatar_path = avatar_path
        self.active_fill = active_fill
        self.active_grad_to = active_grad_to
        self.active_border = active_border
        self.ring_active = ring_active
        self.command = command
        self._active = False
        self._hovered = False
        self._tag = f"acard_{id(self)}"

        # Pre-render active/inactive backgrounds & avatars
        self._bg_active = ImageTk.PhotoImage(
            render_rounded_rect(w, h, 13, fill=active_fill, grad_to=active_grad_to, border=active_border, border_width=2, top_highlight=34)
        )
        self._bg_idle = ImageTk.PhotoImage(
            render_rounded_rect(w, h, 13, fill=(20, 24, 46, 206), border=(130, 135, 185, 72), border_width=1, top_highlight=14)
        )
        self._bg_hover = ImageTk.PhotoImage(
            render_rounded_rect(w, h, 13, fill=(32, 37, 68, 224), border=(168, 162, 235, 115), border_width=1, top_highlight=22)
        )
        compact = w < 190
        av_size = h - (16 if compact else 14)
        self._av_active = ImageTk.PhotoImage(make_circular_avatar(avatar_path, size=av_size, ring_color=ring_active, ring_width=2, dim=False))
        self._av_idle = ImageTk.PhotoImage(make_circular_avatar(avatar_path, size=av_size, ring_color=(120, 128, 165, 150), ring_width=2, dim=True))

        av_pad_x = 6 if compact else 8
        av_pad_y = (h - av_size) // 2
        self._bg_item = canvas.create_image(x, y, image=self._bg_idle, anchor="nw", tags=(self._tag,))
        self._av_item = canvas.create_image(x + av_pad_x, y + av_pad_y, image=self._av_idle, anchor="nw", tags=(self._tag,))
        tx = x + av_pad_x + av_size + (7 if compact else 8)
        title_font = ("Microsoft YaHei UI", 8, "bold") if compact else ("Microsoft YaHei UI", 9, "bold")
        self._title_item = canvas.create_text(
            tx, y + h // 2 - 9, text=title, fill="#E2E8F0", font=title_font, anchor="w", tags=(self._tag,)
        )
        self._sub_item = canvas.create_text(
            tx, y + h // 2 + 10, text=subtitle, fill="#94A3B8", font=("Microsoft YaHei UI", 7), anchor="w", tags=(self._tag,)
        )

        canvas.tag_bind(self._tag, "<Enter>", self._on_enter)
        canvas.tag_bind(self._tag, "<Leave>", self._on_leave)
        canvas.tag_bind(self._tag, "<Button-1>", lambda _e: self.command())

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self.canvas.configure(cursor="hand2")
        if not self._active:
            self.canvas.itemconfig(self._bg_item, image=self._bg_hover)

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self.canvas.configure(cursor="")
        if not self._active:
            self.canvas.itemconfig(self._bg_item, image=self._bg_idle)

    def set_active(self, active: bool) -> None:
        self._active = active
        if active:
            self.canvas.itemconfig(self._bg_item, image=self._bg_active)
            self.canvas.itemconfig(self._av_item, image=self._av_active)
            self.canvas.itemconfig(self._title_item, fill="#FFFFFF")
            self.canvas.itemconfig(self._sub_item, fill="#E0E7FF")
        else:
            self.canvas.itemconfig(self._bg_item, image=self._bg_hover if self._hovered else self._bg_idle)
            self.canvas.itemconfig(self._av_item, image=self._av_idle)
            self.canvas.itemconfig(self._title_item, fill="#CBD5E1")
            self.canvas.itemconfig(self._sub_item, fill="#94A3B8")

    def set_labels(self, title: str | None = None, subtitle: str | None = None) -> None:
        if title is not None:
            self.canvas.itemconfig(self._title_item, text=title)
        if subtitle is not None:
            self.canvas.itemconfig(self._sub_item, text=subtitle)


class GlassDropdown:
    """Sleek dark translucent rounded dropdown pill + floating dark popup menu (zero white Windows comboboxes!)."""

    _active_instance: "GlassDropdown | None" = None

    def __init__(
        self,
        root: tk.Tk,
        canvas: tk.Canvas,
        x: int,
        y: int,
        w: int,
        h: int,
        options: list[str],
        initial: str = "",
        on_select: Callable[[str], None] | None = None,
        max_chars: int = 16,
        popup_width: int | None = None,
    ) -> None:
        self.root = root
        self.canvas = canvas
        self.x, self.y, self.w, self.h = x, y, w, h
        self.options = list(options)
        self.on_select = on_select
        self.max_chars = max_chars
        self.popup_width = popup_width or max(w, 165)
        self._value = initial or (options[0] if options else "")
        self._popup: tk.Toplevel | None = None

        self.pill = CanvasPill(
            canvas,
            x,
            y,
            w,
            h,
            text=self._fmt(self._value),
            command=self.toggle_popup,
            radius=8,
            fill=(18, 22, 44, 212),
            hover_fill=(32, 38, 72, 232),
            border=(148, 152, 224, 92),
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 8),
            anchor_text="w",
            pad_x=9,
            top_highlight=14,
        )
        # Draw subtle right-aligned chevron
        self._chev = canvas.create_text(
            x + w - 9,
            y + h // 2,
            text="▾",
            fill="#A5B4FC",
            font=("Microsoft YaHei UI", 8, "bold"),
            anchor="e",
            tags=(self.pill._tag,),
        )

    def _fmt(self, val: str) -> str:
        if len(val) <= self.max_chars:
            return val
        return val[: self.max_chars - 1] + "…"

    def get(self) -> str:
        return self._value

    def set(self, val: str) -> None:
        self._value = val
        self.pill.set_text(self._fmt(val))

    def set_options(self, options: list[str]) -> None:
        self.options = list(options)

    def close_popup(self) -> None:
        if self._popup is not None and self._popup.winfo_exists():
            try:
                self._popup.destroy()
            except Exception:
                pass
        self._popup = None
        if GlassDropdown._active_instance is self:
            GlassDropdown._active_instance = None

    @classmethod
    def close_any(cls) -> None:
        if cls._active_instance is not None:
            cls._active_instance.close_popup()

    def toggle_popup(self) -> None:
        if self._popup is not None and self._popup.winfo_exists():
            self.close_popup()
            return
        GlassDropdown.close_any()
        if not self.options:
            return
        GlassDropdown._active_instance = self

        pop = tk.Toplevel(self.root)
        self._popup = pop
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        pop.configure(bg="#4C4F85")

        inner = tk.Frame(pop, bg="#14182E", padx=3, pady=3)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        vis_rows = min(len(self.options), 10)
        row_h = 26
        pw = self.popup_width
        ph = vis_rows * row_h + 10

        # Position cleanly above or below depending on screen space
        rx = self.root.winfo_rootx() + self.x
        ry_below = self.root.winfo_rooty() + self.y + self.h + 4
        sh = self.root.winfo_screenheight()
        sw = self.root.winfo_screenwidth()
        if ry_below + ph > sh - 12:
            ry = max(8, self.root.winfo_rooty() + self.y - ph - 4)
        else:
            ry = ry_below
        rx = min(rx, max(8, sw - pw - 10))
        pop.geometry(f"{pw}x{ph}+{rx}+{ry}")

        if len(self.options) > 10:
            sb = tk.Scrollbar(inner, orient="vertical")
            sb.pack(side="right", fill="y")
            lb = tk.Listbox(
                inner,
                yscrollcommand=sb.set,
                bg="#14182E",
                fg="#E2E8F0",
                selectbackground="#5B4FE8",
                selectforeground="#FFFFFF",
                activestyle="none",
                bd=0,
                highlightthickness=0,
                font=("Microsoft YaHei UI", 8),
                cursor="hand2",
            )
            lb.pack(side="left", fill="both", expand=True)
            sb.config(command=lb.yview)
            for idx, opt in enumerate(self.options):
                lb.insert(tk.END, f"  {opt}")
                if opt == self._value:
                    lb.selection_set(idx)
                    lb.see(idx)

            def _pick_lb(_e=None):
                sel = lb.curselection()
                if sel:
                    val = self.options[sel[0]]
                    self.close_popup()
                    self.set(val)
                    if self.on_select:
                        self.on_select(val)

            lb.bind("<ButtonRelease-1>", _pick_lb)
        else:
            for opt in self.options:
                is_cur = opt == self._value
                btn = tk.Label(
                    inner,
                    text=f" {'✓ ' if is_cur else '   '}{opt}",
                    bg="#3B3478" if is_cur else "#14182E",
                    fg="#FFFFFF" if is_cur else "#CBD5E1",
                    font=("Microsoft YaHei UI", 8, "bold" if is_cur else "normal"),
                    anchor="w",
                    padx=6,
                    pady=4,
                    cursor="hand2",
                )
                btn.pack(fill="x")
                btn.bind("<Enter>", lambda _e, b=btn, cur=is_cur: b.configure(bg="#4F46E5" if cur else "#252B52", fg="#FFFFFF"))
                btn.bind("<Leave>", lambda _e, b=btn, cur=is_cur: b.configure(bg="#3B3478" if cur else "#14182E", fg="#FFFFFF" if cur else "#CBD5E1"))

                def _choose(_e, v=opt):
                    self.close_popup()
                    self.set(v)
                    if self.on_select:
                        self.on_select(v)

                btn.bind("<Button-1>", _choose)

        pop.focus_force()
        pop.bind("<FocusOut>", lambda _e: pop.after(60, self._check_focus_close))
        pop.bind("<Escape>", lambda _e: self.close_popup())

    def _check_focus_close(self) -> None:
        if self._popup is None or not self._popup.winfo_exists():
            return
        try:
            f = self._popup.focus_get()
            if f is None or str(f).split(".")[1] != str(self._popup).split(".")[1]:
                self.close_popup()
        except Exception:
            self.close_popup()


class GlassToggleChip:
    """Compact rounded glass toggle pill with glowing status dot (replaces chunky gray Tk Checkbutton)."""

    def __init__(
        self,
        canvas: tk.Canvas,
        x: int,
        y: int,
        w: int,
        h: int,
        label: str,
        var: tk.BooleanVar,
        command: Callable[[], None] | None = None,
        on_color: str = "#34D399",
    ) -> None:
        self.var = var
        self.label = label
        self.command = command
        self.on_color = on_color
        self.pill = CanvasPill(
            canvas,
            x,
            y,
            w,
            h,
            text="",
            command=self._toggle,
            radius=9,
            fill=(26, 32, 58, 185),
            border=(110, 120, 175, 68),
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 8),
            top_highlight=12,
        )
        self.refresh()

    def _toggle(self) -> None:
        self.var.set(not self.var.get())
        self.refresh()
        if self.command:
            self.command()

    def set_label(self, label: str) -> None:
        self.label = label
        self.refresh()

    def refresh(self) -> None:
        if self.var.get():
            self.pill.set_style(
                fill=(46, 44, 96, 214),
                hover_fill=(62, 58, 122, 232),
                border=(167, 139, 250, 138),
                fg="#F8FAFC",
                text=f"● {self.label}",
            )
        else:
            self.pill.set_style(
                fill=(20, 24, 44, 176),
                hover_fill=(32, 37, 64, 200),
                border=(105, 112, 155, 62),
                fg="#64748B",
                text=f"○ {self.label}",
            )


def apply_dark_ttk_theme(root: tk.Misc, bg: str = "#1C213D", fg: str = "#F1F5F9", accent: str = "#6366F1") -> None:
    """Style ttk widgets inside secondary dialogs (2890 picker & voiceprint dialog) so they match the starlight theme."""
    from tkinter import ttk

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure(
        "Star.TCombobox",
        fieldbackground=bg,
        background="#2A315A",
        foreground=fg,
        arrowcolor="#C4B5FD",
        bordercolor="#4A528A",
        lightcolor="#4A528A",
        darkcolor="#1C213D",
        selectbackground=accent,
        selectforeground="#FFFFFF",
    )
    style.map(
        "Star.TCombobox",
        fieldbackground=[("readonly", bg)],
        foreground=[("readonly", fg)],
        background=[("active", "#3A4378")],
    )
    root.option_add("*TCombobox*Listbox.background", bg)
    root.option_add("*TCombobox*Listbox.foreground", fg)
    root.option_add("*TCombobox*Listbox.selectBackground", accent)
    root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
