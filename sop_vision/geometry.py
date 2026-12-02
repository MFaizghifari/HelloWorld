def point_in_polygon(pt, poly):
    """Ray casting. poly is a list of (x, y)."""
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def point_in_box(pt, box):
    x, y = pt
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def shrink_box(box, frac):
    """Shrink a box towards its centre by `frac` of its size on each side."""
    x1, y1, x2, y2 = box
    dx, dy = (x2 - x1) * frac, (y2 - y1) * frac
    return (x1 + dx, y1 + dy, x2 - dx, y2 - dy)
