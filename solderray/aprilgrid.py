"""Fixed 12 x 12 AprilGrid. Each decoded tag supplies one orientation-independent center."""
import cv2
import numpy as np

COLS = ROWS = 12
PITCH_MM = 10.0
MARKER_MM = 8.0
MIN_TAGS = 6
BOARD = "AprilGrid 36h11 · 12×12 · 中心距 10 mm · 黑框 8 mm"


def dictionary():
    return cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)


def detect(image):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(dictionary(), params)

    def variants():
        yield gray, False
        yield cv2.createCLAHE(2., (8, 8)).apply(gray), False
        # Some printed grids have dark junctions joining adjacent corners.
        separated = cv2.dilate(gray, np.ones((3, 3), np.uint8))
        yield cv2.resize(separated, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), True

    best = {}
    for pixels, scaled in variants():
        corners, labels, _ = detector.detectMarkers(pixels)
        if labels is None:
            continue
        counts = np.bincount(labels.ravel())
        unique = {int(i): c.reshape(4, 2) for i, c in zip(labels.ravel(), corners)
                  if 0 <= i < COLS*ROWS and counts[i] == 1}
        if len(unique) <= len(best):
            continue
        if scaled:
            for key, quad in unique.items():
                unique[key] = cv2.cornerSubPix(gray, quad*2+.5, (3, 3), (-1, -1),
                                               (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, .001))
        best = unique
        if len(best) == COLS*ROWS:
            break
    if len(best) < MIN_TAGS:
        return None
    ids = np.array(sorted(best))
    # Intersect diagonals in homogeneous coordinates, including tilted boards.
    corners = np.array([best[i] for i in ids], np.float64)
    a, b, c, d = np.moveaxis(np.pad(corners, ((0, 0), (0, 0), (0, 1)), constant_values=1), 1, 0)
    points = np.cross(np.cross(a, c), np.cross(b, d))
    if np.any(np.abs(points[:, 2]) < 1e-8):
        return None
    uv = (points[:, :2]/points[:, 2:]).astype(np.float32)
    xyz = np.zeros((len(ids), 3), np.float32)
    xyz[:, :2] = np.column_stack((ids % COLS, ids // COLS))*PITCH_MM
    h, mask = cv2.findHomography(xyz[:, :2], uv, cv2.RANSAC, 3.)
    if h is None or mask.sum() < MIN_TAGS:
        return None
    keep = mask.ravel().astype(bool)
    xyz, uv = xyz[keep], uv[keep]
    if len(np.unique(xyz[:, 0])) < 3 or len(np.unique(xyz[:, 1])) < 3:
        return None
    # Fixed reference points let us compare poses even when different IDs are visible.
    anchors = np.float32([[0, 0], [110, 0], [110, 110], [0, 110], [55, 55]])
    signature = cv2.perspectiveTransform(anchors[:, None], h)
    return xyz, uv[:, None], ids[keep], signature


def annotate(image, points, ids):
    marked = image.copy()
    for pt, tag in zip(points[:, 0], ids):
        x, y = np.rint(pt).astype(int)
        cv2.drawMarker(marked, (x, y), (40, 240, 90), cv2.MARKER_CROSS, 12, 2)
        cv2.putText(marked, str(tag), (x+5, y-5), cv2.FONT_HERSHEY_SIMPLEX, .4,
                    (0, 148, 255), 1, cv2.LINE_AA)
    return marked


def samples(size, matrix, distortion):
    """Render grid from known camera poses, then apply the demo lens distortion."""
    tags = dictionary()
    stride, edge = int(PITCH_MM*10), int(MARKER_MM*10)
    texture = np.full((ROWS*stride, COLS*stride), 255, np.uint8)
    for tag in range(COLS*ROWS):
        y, x = np.array(divmod(tag, COLS))*stride + (stride-edge)//2
        texture[y:y+edge, x:x+edge] = cv2.aruco.generateImageMarker(tags, tag, edge)
    w, h = size
    coords = np.indices((h, w), np.float32)[::-1].transpose(1, 2, 0).copy()
    lens = cv2.undistortPoints(coords.reshape(-1, 1, 2), matrix, distortion, P=matrix)
    corners = np.float32([[-60,-60,0], [60,-60,0], [60,60,0], [-60,60,0]])
    src = np.float32([[-.5,-.5], [1199.5,-.5], [1199.5,1199.5], [-.5,1199.5]])
    rng = np.random.default_rng(407)
    for i in range(12):
        r = rng.uniform([-.45,-.45,-.35], [.45,.45,.35])
        t = rng.uniform([-39,-32,145], [39,32,195])
        view = cv2.projectPoints(corners, r, t, matrix, None)[0]
        homography = cv2.getPerspectiveTransform(src, view.reshape(4, 2))
        xy = cv2.perspectiveTransform(lens, np.linalg.inv(homography)).reshape(h, w, 2)
        gray = cv2.remap(texture, xy, None, cv2.INTER_LINEAR, borderValue=255)
        yield f"AprilGrid {i+1:02}", cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
