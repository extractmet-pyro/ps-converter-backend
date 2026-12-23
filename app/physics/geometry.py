"""Horizontal cylinder geometry: level/volume by circular segments, wetted areas, tuyere submergence, mouth lip."""
import math

class Geometry:
    NT = 1024
    def __init__(self, g):
        self.shell_d = g["shell_inner_diameter_m"]; self.shell_l = g["shell_inner_length_m"]
        self.t_lin = g["working_lining_m"] + g["safety_lining_m"]
        self.t_tuy = g["tuyere_zone_extra_m"]
        self.t_end = g["end_wall_lining_m"]
        self.d = self.shell_d - 2 * self.t_lin
        self.r = self.d / 2
        self.l = self.shell_l - 2 * self.t_end
        if self.d <= 0.5 or self.l <= 0.5:
            raise ValueError("lining leaves no working volume")
        self.area = math.pi * self.r ** 2
        self.volume = self.area * self.l
        self.mouth_l = g["mouth_length_m"]; self.mouth_w = g["mouth_width_m"]
        self.mouth_area = self.mouth_l * self.mouth_w
        self.mouth_angle = math.radians(g["mouth_angle_deg"])       # from vertical, at zero tilt
        self.tuy_angle = math.radians(g["tuyere_angle_deg"])        # below horizontal centreline, at zero tilt
        self.n_tuy = int(g["tuyere_count"]); self.d_tuy = g["tuyere_diameter_m"]
        # uniform-in-area table: level fraction h/D as function of A/Atot
        n = self.NT; hs = [i / (4 * n) for i in range(4 * n + 1)]
        af = [self.seg_fraction(h) for h in hs]
        self.tab = []; j = 0
        for i in range(n + 1):
            a = i / n
            while j < len(af) - 2 and af[j + 1] < a: j += 1
            da = af[j + 1] - af[j]
            self.tab.append(hs[j] + (hs[j + 1] - hs[j]) * ((a - af[j]) / da if da > 0 else 0))

    @staticmethod
    def seg_fraction(hd):
        """Segment area / circle area for level fraction hd = h/D."""
        hd = min(1.0, max(0.0, hd)); x = 1 - 2 * hd
        return (math.acos(x) - x * math.sqrt(max(0.0, 1 - x * x))) / math.pi

    def level(self, vol):
        f = vol / self.volume
        if f >= 1: return self.d
        if f <= 0: return 0.0
        p = f * self.NT; i = int(p)
        return self.d * (self.tab[i] + (self.tab[i + 1] - self.tab[i]) * (p - i))

    def surface_width(self, h):
        return 2 * math.sqrt(max(0.0, h * (self.d - h)))

    def wetted(self, h):
        """Wetted barrel + end-wall area (m2) at level h."""
        x = max(-1.0, min(1.0, 1 - 2 * h / self.d))
        return self.d * math.acos(x) * self.l + 2 * self.area * self.seg_fraction(h / self.d)

    @property
    def inner_area(self):
        return math.pi * self.d * self.l + 2 * self.area - self.mouth_area

    @property
    def shell_area(self):
        return math.pi * self.shell_d * self.shell_l + math.pi * self.shell_d ** 2 / 2

    def tuyere_height(self, tilt_deg):
        """Tuyere tip height above vessel bottom. Positive tilt rotates the tuyere line up, out of the bath."""
        return self.r * (1 - math.sin(self.tuy_angle - math.radians(tilt_deg)))

    def lip_height(self, tilt_deg):
        """Height of the lower mouth lip above vessel bottom; positive tilt lowers the mouth."""
        half = math.asin(min(1.0, self.mouth_w / 2 / self.r))
        a = self.mouth_angle + math.radians(tilt_deg) + half
        return self.r * (1 + math.cos(min(math.pi, a)))
