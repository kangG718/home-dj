"""저장된 사진 한 장에서 로컬 YOLOv5가 검출한 객체 이름을 읽는다."""

import os
import time
from functools import lru_cache
from pathlib import Path


def capture_photo(path) -> None:
    """Take one frame from the Mac camera, then release it before inference."""
    try:
        import cv2
    except ImportError as error:
        raise RuntimeError("카메라 촬영에는 OpenCV가 설치된 Edge 파이썬 환경이 필요합니다.") from error

    camera = cv2.VideoCapture()
    try:
        if not camera.open(0, cv2.CAP_AVFOUNDATION):
            raise OSError("맥 카메라를 열 수 없습니다. 터미널의 카메라 접근 권한을 확인해 주세요.")
        ready_at = time.monotonic() + 1
        deadline = ready_at + 5
        while time.monotonic() < deadline:
            ok, frame = camera.read()
            if ok and time.monotonic() >= ready_at:
                if not cv2.imwrite(str(path), frame):
                    raise OSError("촬영한 사진을 저장할 수 없습니다.")
                return
            time.sleep(0.04)
        raise OSError("카메라 화면을 읽을 수 없습니다.")
    except cv2.error as error:
        raise OSError("맥 카메라 촬영에 실패했습니다.") from error
    finally:
        camera.release()


@lru_cache(maxsize=1)
def _load_model(weights):
    # This path is inference-only. Use the installed packages and local checkpoint.
    os.environ["YOLO_OFFLINE"] = "true"
    os.environ["YOLO_AUTOINSTALL"] = "false"
    try:
        import torch
        from ultralytics import __version__  # noqa: F401
    except ImportError as error:
        raise RuntimeError("사진 검출에는 torch와 ultralytics가 설치된 Edge 파이썬 환경이 필요합니다.") from error

    source = Path(__file__).resolve().with_name("Edge_System")
    return torch.hub.load(
        str(source), "custom", path=str(weights), source="local", device="cpu", _verbose=False,
    )


def detect_photo_objects(path, weights, *, annotated_path=None) -> tuple[str, ...]:
    """Return distinct COCO class names and optionally write a separate annotated image."""
    photo = Path(path).expanduser()
    checkpoint = Path(weights).expanduser().resolve()
    if not photo.is_file():
        raise FileNotFoundError(f"사진 파일을 찾을 수 없습니다: {photo}")
    if not checkpoint.is_file() or checkpoint.suffix.lower() != ".pt":
        raise ValueError(f"로컬 YOLOv5 가중치(.pt)를 확인해 주세요: {checkpoint}")
    try:
        from PIL import Image, ImageOps
    except ImportError as error:
        raise RuntimeError("사진 검출에는 Pillow가 설치된 Edge 파이썬 환경이 필요합니다.") from error
    try:
        with Image.open(photo) as image:
            rgb = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError) as error:
        raise ValueError(f"사진을 읽을 수 없습니다: {photo.name}") from error

    model = _load_model(checkpoint)
    result = model(rgb)
    class_ids = result.xyxy[0][:, 5].int().tolist()
    if annotated_path is not None:
        # YOLO may hold a read-only array for a PIL input. Draw on a writable copy.
        result.ims[0] = result.ims[0].copy()
        Image.fromarray(result.render()[0]).save(annotated_path)
    return tuple(dict.fromkeys(result.names[i] for i in class_ids))
