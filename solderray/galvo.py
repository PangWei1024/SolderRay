"""Virtual XY scanner. Coordinates are dimensionless, with no device interface."""
from dataclasses import dataclass

import numpy as np

from .vision import project


MIL_MM = 0.0254


def features(points):
    x, y = points.T
    return np.column_stack([np.ones_like(x), x, y, x*x, x*y, y*y,
                            x**3, x*x*y, x*y*y, y**3])


def grid(axis):
    return np.stack(np.meshgrid(axis, axis), axis=-1).reshape(-1, 2)


def checked(points):
    xy = np.asarray(points, dtype=float).reshape(-1, 2)
    if not np.isfinite(xy).all():
        raise ValueError("坐标包含无效值")
    return xy


@dataclass
class Projection:
    pcb: np.ndarray
    pixels: np.ndarray
    uv: np.ndarray
    landed: np.ndarray
    returned: np.ndarray


class VirtualGalvo:
    """Fit camera -> scanner using synthetic spot observations, not the inverse of truth."""
    def __init__(self, size, board_to_image):
        self.size = np.asarray(size, dtype=float)
        self.h = np.asarray(board_to_image, float).copy()
        if (self.h.shape != (3, 3) or not np.isfinite(self.h).all()
                or self.size.shape != (2,) or not np.all(self.size > 1)
                or np.linalg.matrix_rank(self.h) != 3):
            raise ValueError("无效的图像尺寸或板面变换")
        self.inv = np.linalg.inv(self.h)
        self.origin = self.size/2
        self.scale = self.size*np.array([.44, -.44])
        self.weights = None
        self.axis = np.linspace(-1., 1., 7)
        self.samples = grid(self.axis)
        self.probes = grid((self.axis[1:]+self.axis[:-1])/2)
        self.observed = None

    def forward(self, uv):
        """Independent synthetic optics: offset, skew, radial distortion, perspective."""
        uv = checked(uv)
        if np.any(abs(uv) > 1):
            raise ValueError("超出虚拟振镜范围，请将目标移至画面中央")
        u, v = uv.T
        r2 = u*u + v*v
        x = .035 + .975*u + .045*v + .038*u*r2
        y = -.024 - .032*u + 1.012*v + .032*v*r2
        return self.origin + self.scale*np.column_stack([x, y])/(1+.018*u-.012*v)[:, None]

    def calibrate(self):
        noise = np.random.default_rng(407).normal(0., .12, self.samples.shape)
        self.observed = self.forward(self.samples) + noise
        self.weights = np.linalg.lstsq(features((self.observed-self.origin)/self.scale),
                                        self.samples, rcond=None)[0]

    def inverse(self, pixels, calibrated=True):
        xy = (checked(pixels)-self.origin)/self.scale
        if not calibrated:
            return xy
        if self.weights is None:
            raise ValueError("请先运行虚拟振镜标定")
        return features(xy) @ self.weights

    def residuals(self, calibrated=True):
        # Pixel error for commands inferred at cell centres, disjoint from fit points.
        expected = self.forward(self.probes)
        landed = self.forward(self.inverse(expected, calibrated))
        return np.linalg.norm(landed-expected, axis=1)

    def project_mm(self, pcb, calibrated=True):
        pcb = checked(pcb)
        pixels = project(self.h, pcb/MIL_MM)
        uv = self.inverse(pixels, calibrated)
        landed = self.forward(uv)
        returned = project(self.inv, landed)*MIL_MM
        return Projection(pcb, pixels, uv, landed, returned)

    def from_pixels(self, pixels):
        return project(self.inv, checked(pixels))*MIL_MM
