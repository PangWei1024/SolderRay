"""Camera intrinsics and planar registration. Pixels are in the corrected image."""
from dataclasses import dataclass
import json
from pathlib import Path

import cv2
import numpy as np

from . import aprilgrid


def read_image(path):
    data = np.fromfile(path, np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    if image is None:
        raise ValueError(f"无法读取图像 {Path(path).name}")
    return image


@dataclass
class Intrinsics:
    size: tuple
    matrix: np.ndarray
    distortion: np.ndarray
    rms: float
    views: int
    synthetic: bool = False
    board: str = ""

    def __post_init__(self):
        if (len(self.size) != 2 or any(type(n) is not int or n <= 0 for n in self.size)
                or self.matrix.shape != (3, 3) or self.distortion.shape != (5,)
                or not np.isfinite(self.matrix).all() or not np.isfinite(self.distortion).all()
                or min(self.matrix[0, 0], self.matrix[1, 1]) <= 0
                or not np.allclose(self.matrix[2], [0, 0, 1])
                or not np.isfinite(self.rms) or self.rms < 0 or self.views < 1):
            raise ValueError("无效的相机参数")

    def correct(self, image):
        if image.shape[1::-1] != self.size:
            raise ValueError(f"照片尺寸不匹配，标定尺寸为 {self.size[0]} × {self.size[1]}")
        return cv2.undistort(image, self.matrix, self.distortion)

    def save(self, path):
        data = dict(version=1, size=self.size, matrix=self.matrix.tolist(),
                    distortion=self.distortion.tolist(), rms=self.rms,
                    views=self.views, synthetic=self.synthetic, board=self.board)
        Path(path).write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or data.get("version") != 1 or type(data.get("synthetic")) is not bool:
            raise ValueError("不是 SolderRay 标定文件")
        return cls(tuple(data["size"]), np.array(data["matrix"], float),
                   np.array(data["distortion"], float), float(data["rms"]),
                   int(data["views"]), data["synthetic"], str(data.get("board", "")))


def calibrate(images, pattern, pitch, synthetic=False, progress=None, *, april=False):
    """images yields (label, BGR array). Report each view's pixel residual."""
    grid = np.zeros((pattern[0]*pattern[1], 3), np.float32)
    grid[:, :2] = np.mgrid[:pattern[0], :pattern[1]].T.reshape(-1, 2)*pitch
    found, names, skipped = [], [], []
    objects, signatures = [], []
    board = aprilgrid.BOARD if april else f"棋盘格 {pattern[0]}×{pattern[1]} · {pitch:g} mm"
    size = None
    preview = None
    for label, img in images:
        if progress:
            progress(label)
        if size is None:
            size = img.shape[1::-1]
        if size != img.shape[1::-1]:
            raise ValueError("照片尺寸不一致，请按相同相机和分辨率分组")
        if april:
            result = aprilgrid.detect(img)
            if result is None:
                skipped.append(label)
                continue
            xyz, pts, ids, signature = result
        else:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            ok, pts = cv2.findChessboardCornersSB(gray, pattern, flags=cv2.CALIB_CB_NORMALIZE_IMAGE)
            if not ok:
                skipped.append(label)
                continue
            xyz, signature = grid, pts
        if any(np.max(np.abs(signature-old)) < 1 for old in signatures):
            skipped.append(label)
            continue
        if preview is None:
            preview = (aprilgrid.annotate(img, pts, ids) if april else
                       cv2.drawChessboardCorners(img.copy(), pattern, pts, True))
        objects.append(xyz)
        signatures.append(signature)
        found.append(pts)
        names.append(label)
    if len(found) < 5:
        raise ValueError(f"{board} 仅识别 {len(found)} 张有效图，至少需 5 张不同姿态的照片。")
    rms, k, d, rotations, shifts = cv2.calibrateCamera(objects, found, size, None, None)
    errors = {}
    for label, corners, xyz, r, t in zip(names, found, objects, rotations, shifts):
        projected = cv2.projectPoints(xyz, r, t, k, d)[0]
        errors[label] = float(np.sqrt(np.mean(np.sum((projected-corners)**2, axis=2))))
    return Intrinsics(size, k, d.ravel(), rms, len(found), synthetic, board), preview, errors, skipped


def rectangle(bounds):
    x, y, w, h = bounds
    return np.float32([[x, y+h], [x+w, y+h], [x+w, y], [x, y]])


def registration(bounds, corners):
    """Map design XY (Y up) to TL, TR, BR, BL pixels (Y down)."""
    points = np.asarray(corners, np.float32)
    if (points.shape != (4, 2) or not np.isfinite(points).all()
            or not cv2.isContourConvex(points) or cv2.contourArea(points, oriented=True) < 64):
        raise ValueError("请从设计图左上角开始顺时针选择四个不同板角")
    edges = np.roll(points, -1, axis=0)-points
    lengths = np.linalg.norm(edges, axis=1)
    unit = edges / lengths[:, None]
    if min(lengths) < 5 or max(abs((unit*np.roll(unit, 1, axis=0)).sum(axis=1))) > .999:
        raise ValueError("板角过近或接近共线，请重新选点")
    return cv2.getPerspectiveTransform(rectangle(bounds), points)


def project(matrix, xy):
    return cv2.perspectiveTransform(np.asarray(xy, np.float64).reshape(-1, 1, 2), matrix)[:, 0]


def green_corners(img):
    """Candidate outer corners for a single green rectangular PCB."""
    mask = cv2.inRange(cv2.cvtColor(img, cv2.COLOR_BGR2HSV), (32, 40, 25), (94, 255, 255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    contours = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    h, w = mask.shape
    for c in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(c)
        if area < .02*w*h:
            break
        poly = cv2.approxPolyDP(c, .018*cv2.arcLength(c, True), True)
        if len(poly) != 4 or not cv2.isContourConvex(poly) or abs(cv2.contourArea(poly)/area-1) > .1:
            continue
        p = poly[:, 0].astype(np.float32)
        if (p < 2).any() or (p >= [w-2, h-2]).any():
            continue
        if cv2.contourArea(p, oriented=True) < 0:
            p = p[::-1]
        return np.roll(p, -p.sum(axis=1).argmin(), axis=0)
    raise ValueError("未找到完整的绿色矩形板框，请手动选点")


# Deterministic synthetic camera for offline development only.
DEMO_SIZE = (1280, 960)
DEMO_K = np.array([[1030., 0, 640], [0, 1020., 480], [0, 0, 1.]])
DEMO_D = np.array([-.15, .045, .001, -.001, 0.])


def chessboards():
    rng = np.random.default_rng(32)
    grid = np.zeros((7, 10, 4, 3), float)
    grid[:, :, :, :2] = (np.indices((7, 10))[::-1].transpose(1, 2, 0)[:, :, None, :]
                          + np.array([[0, 0], [1, 0], [1, 1], [0, 1]]) - [5, 3.5])*10
    for i in range(12):
        r = rng.uniform([-.45, -.45, -.3], [.45, .45, .3])
        t = rng.uniform([-22, -18, 120], [22, 18, 155])
        points = cv2.projectPoints(grid.reshape(-1, 3), r, t, DEMO_K, DEMO_D)[0]
        img = np.full((1920, 2560), 245, np.uint8)
        for n, square in enumerate(points.reshape(-1, 4, 2)):
            if (n//10 + n%10) % 2 == 0:
                cv2.fillConvexPoly(img, np.rint(square*32).astype(np.int32), 15, cv2.LINE_AA, shift=4)
        gray = cv2.resize(img, DEMO_SIZE, interpolation=cv2.INTER_AREA)
        yield f"模拟 {i+1:02}", cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
