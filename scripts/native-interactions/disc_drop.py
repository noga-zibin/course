"""Measure the movement of the reserve disc in an Android screen recording."""
import numpy as np


def reserve_motion(times, frames, board, source, end, scale):
    x, y = source
    left, _, right, _ = board
    advances = []
    for t, frame in zip(times, frames):
        if t < 0:
            continue
        r, g, b = np.moveaxis(frame[max(0, round(y-110*scale)):y+3, left:right], 2, 0)
        columns = np.nonzero((r>185) & (g>133) & (b<125))[1]
        if len(columns) <= 15:
            continue
        position = float(np.median(columns)) + left
        if position>x+4 and (not advances or position>=advances[-1][1]+1):
            advances.append((t, position))
    if len(advances)<3 or advances[-1][1]<x+(end[0]-x)*.75:
        raise RuntimeError('The yellow reserve disc did not make a full visible drag')
    gaps = np.diff([t for t, _ in advances])
    return {'drag_first_ms':round(float(advances[0][0]),1), 'drag_distinct_frames':len(advances),
            'drag_frame_gap_p95_ms':round(float(np.percentile(gaps,95)),1), 'drag_max_gap_ms':round(float(max(gaps)),1)}
