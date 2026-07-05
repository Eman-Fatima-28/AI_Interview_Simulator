"""
backend/analytics/facial.py
─────────────────────────────
Optional facial analysis using OpenCV + MediaPipe.

Features:
  - Eye contact detection (gaze direction)
  - Facial expression classification (smile, neutral, stressed)
  - Blink rate (nervousness indicator)
  - Head movement tracking

IMPORTANT: This module is OPTIONAL.
  - Requires: opencv-python-headless, mediapipe
  - Falls back gracefully if not installed
  - Can be disabled by not calling analyze_frame()

Usage:
    from backend.analytics.facial import FacialAnalyzer
    analyzer = FacialAnalyzer()
    if analyzer.is_available():
        result = analyzer.analyze_frame(frame_bytes)
"""

from __future__ import annotations
from dataclasses import dataclass, field
from loguru import logger


@dataclass
class FacialAnalysisResult:
    """Output of per-frame facial analysis."""
    face_detected:      bool  = False
    eye_contact:        bool  = False          # looking at camera
    blink_detected:     bool  = False
    expression:         str   = "neutral"      # neutral | smile | stressed | confused
    head_pose:          str   = "forward"      # forward | left | right | up | down
    eye_open_ratio:     float = 1.0            # 0=closed, 1=fully open
    confidence_signal:  float = 5.0            # 1-10, derived from face signals


@dataclass
class SessionFacialStats:
    """Aggregated stats across all frames in an interview session."""
    total_frames:      int   = 0
    frames_with_face:  int   = 0
    eye_contact_pct:   float = 0.0
    avg_blink_rate:    float = 0.0
    dominant_expr:     str   = "neutral"
    avg_confidence:    float = 5.0
    expressions:       dict  = field(default_factory=dict)


class FacialAnalyzer:
    """
    Real-time facial analysis using MediaPipe FaceMesh.

    Detects:
      - Face presence
      - Eye gaze direction (eye contact with camera)
      - Blink rate (high blink rate → nervousness)
      - Smile detection
      - Head pose (euler angles)
    """

    def __init__(self):
        self._available = False
        self._mp_face   = None
        self._mp_draw   = None
        self._face_mesh = None
        self._try_load()

    def _try_load(self):
        """Attempt to load MediaPipe. Silently skip if unavailable."""
        try:
            import mediapipe as mp
            import cv2  # noqa: F401 – just check it's importable

            self._mp_face   = mp.solutions.face_mesh
            self._mp_draw   = mp.solutions.drawing_utils
            self._face_mesh = self._mp_face.FaceMesh(
                static_image_mode=False,
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self._available = True
            logger.info("FacialAnalyzer: MediaPipe FaceMesh loaded")

        except ImportError:
            logger.warning(
                "Facial analysis unavailable – install opencv-python-headless & mediapipe"
            )
        except Exception as e:
            logger.warning(f"Facial analysis load failed: {e}")

    def is_available(self) -> bool:
        """Return True if MediaPipe loaded successfully."""
        return self._available

    def analyze_frame(self, frame_bytes: bytes) -> FacialAnalysisResult:
        """
        Analyze a single JPEG/PNG video frame.

        Args:
            frame_bytes: raw image bytes (JPEG or PNG)

        Returns:
            FacialAnalysisResult with all computed signals
        """
        if not self._available:
            return FacialAnalysisResult()

        try:
            import cv2
            import numpy as np

            # Decode image
            arr   = np.frombuffer(frame_bytes, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame is None:
                return FacialAnalysisResult()

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = self._face_mesh.process(rgb)

            if not results.multi_face_landmarks:
                return FacialAnalysisResult(face_detected=False)

            landmarks = results.multi_face_landmarks[0].landmark
            h, w = frame.shape[:2]

            eye_contact  = self._check_eye_contact(landmarks, w, h)
            blink        = self._check_blink(landmarks)
            expression   = self._estimate_expression(landmarks)
            head_pose    = self._estimate_head_pose(landmarks)
            eye_ratio    = self._eye_open_ratio(landmarks)
            confidence   = self._derive_confidence(eye_contact, blink, expression)

            return FacialAnalysisResult(
                face_detected=True,
                eye_contact=eye_contact,
                blink_detected=blink,
                expression=expression,
                head_pose=head_pose,
                eye_open_ratio=eye_ratio,
                confidence_signal=confidence,
            )

        except Exception as e:
            logger.error(f"Frame analysis error: {e}")
            return FacialAnalysisResult()

    # ─────────────────────────────────────────
    # Private signal extractors
    # ─────────────────────────────────────────
    @staticmethod
    def _check_eye_contact(landmarks, w: int, h: int) -> bool:
        """
        Estimate eye contact by checking if both irises are
        roughly centred in their eye regions.
        MediaPipe iris landmark indices: left=468-472, right=473-477
        """
        try:
            left_iris_x  = landmarks[468].x
            right_iris_x = landmarks[473].x
            # If both irises are within the middle 60% of frame width → eye contact
            return 0.2 < left_iris_x < 0.8 and 0.2 < right_iris_x < 0.8
        except (IndexError, AttributeError):
            return True   # assume eye contact if can't compute

    @staticmethod
    def _check_blink(landmarks) -> bool:
        """
        Detect blink using the Eye Aspect Ratio (EAR).
        EAR < 0.2 → eye is closed (blink).
        Landmarks: upper/lower eyelid pairs.
        """
        try:
            # Left eye vertical distance
            vert = abs(landmarks[159].y - landmarks[145].y)
            # Left eye horizontal distance
            horiz = abs(landmarks[33].x - landmarks[133].x)
            ear = vert / max(horiz, 1e-6)
            return ear < 0.2
        except (IndexError, AttributeError):
            return False

    @staticmethod
    def _estimate_expression(landmarks) -> str:
        """
        Rough expression from mouth corner positions.
        Smile: corners above centre; Stressed: corners below.
        """
        try:
            # Mouth corners
            left_corner  = landmarks[61]
            right_corner = landmarks[291]
            # Mouth centre (lip midpoint)
            centre_y = (landmarks[0].y + landmarks[17].y) / 2

            avg_corner_y = (left_corner.y + right_corner.y) / 2
            delta = centre_y - avg_corner_y

            if delta > 0.01:   # corners above mouth centre
                return "smile"
            elif delta < -0.01:
                return "stressed"
            return "neutral"
        except (IndexError, AttributeError):
            return "neutral"

    @staticmethod
    def _estimate_head_pose(landmarks) -> str:
        """
        Estimate head orientation from nose tip vs face centre.
        """
        try:
            nose = landmarks[1]
            if nose.x < 0.4:
                return "right"
            if nose.x > 0.6:
                return "left"
            if nose.y < 0.4:
                return "up"
            if nose.y > 0.6:
                return "down"
            return "forward"
        except (IndexError, AttributeError):
            return "forward"

    @staticmethod
    def _eye_open_ratio(landmarks) -> float:
        """Return average eye openness ratio 0.0–1.0."""
        try:
            vert  = abs(landmarks[159].y - landmarks[145].y)
            horiz = abs(landmarks[33].x - landmarks[133].x)
            ear   = vert / max(horiz, 1e-6)
            return round(min(1.0, max(0.0, ear / 0.3)), 2)
        except (IndexError, AttributeError):
            return 1.0

    @staticmethod
    def _derive_confidence(eye_contact: bool, blink: bool, expression: str) -> float:
        """Composite confidence signal from facial cues."""
        score = 6.0
        if eye_contact:
            score += 1.5
        if expression == "smile":
            score += 1.0
        elif expression == "stressed":
            score -= 1.5
        if blink:
            score -= 0.5   # single blink, minor signal
        return round(max(1.0, min(10.0, score)), 1)

    def aggregate_session(self, results: list[FacialAnalysisResult]) -> SessionFacialStats:
        """Aggregate per-frame results into session-level statistics."""
        total = len(results)
        if total == 0:
            return SessionFacialStats()

        faces    = sum(1 for r in results if r.face_detected)
        contacts = sum(1 for r in results if r.eye_contact)
        blinks   = sum(1 for r in results if r.blink_detected)

        exprs: dict[str, int] = {}
        for r in results:
            exprs[r.expression] = exprs.get(r.expression, 0) + 1

        dominant = max(exprs, key=exprs.get) if exprs else "neutral"
        avg_conf = round(sum(r.confidence_signal for r in results) / total, 1)

        return SessionFacialStats(
            total_frames=total,
            frames_with_face=faces,
            eye_contact_pct=round(contacts / max(1, faces) * 100, 1),
            avg_blink_rate=round(blinks / max(1, faces / 30) * 60, 1),  # blinks/min
            dominant_expr=dominant,
            avg_confidence=avg_conf,
            expressions=exprs,
        )


# ──────────────────────────────────────────────
# Module-level singleton
# ──────────────────────────────────────────────
_facial_analyzer: FacialAnalyzer | None = None


def get_facial_analyzer() -> FacialAnalyzer:
    global _facial_analyzer
    if _facial_analyzer is None:
        _facial_analyzer = FacialAnalyzer()
    return _facial_analyzer
