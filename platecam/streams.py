"""
RTSP streams kept open by the worker (specs/006-plate-cameras, R13): opening one takes
seconds, during which the vehicle drives on. Each stream has a thread that keeps
reading, so a photo is the next frame and never an old one from a buffer.
"""

import logging
import os
import threading

from django.conf import settings

logger = logging.getLogger(__name__)

RETRY_SECONDS = 5
# Read by OpenCV when it opens a stream: no buffering, TCP (its own default).
FFMPEG_OPTIONS = "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay"

_streams = {}
_lock = threading.Lock()


def _key(camera):
    return (camera.address, camera.username, camera.password)


def open_video(url, timeout):
    """A cv2 capture with FFmpeg's own timeouts: a dead camera must not hang."""
    import cv2

    os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", FFMPEG_OPTIONS)
    limit = int(timeout * 1000)
    return cv2.VideoCapture(
        url,
        cv2.CAP_FFMPEG,
        [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
            limit,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC,
            limit,
            # Every decoding thread holds back one frame: 16 of them are 0.6 seconds.
            cv2.CAP_PROP_N_THREADS,
            1,
        ],
    )


class Stream:
    def __init__(self, url):
        self.url = url
        self.ready = threading.Event()
        self._stop = threading.Event()
        self._changed = threading.Condition()
        self._wanted = 0  # photos asked for and not taken yet
        self._number = 0
        self._frame = None
        threading.Thread(target=self._run, name="platecam-stream", daemon=True).start()

    def stop(self):
        self._stop.set()
        self.ready.clear()

    def next_frame(self, timeout):
        """The next frame of the stream, or None when there is none in time."""
        if not self.ready.is_set():
            return None
        with self._changed:
            seen = self._number
            self._wanted += 1
            try:
                if self._changed.wait_for(lambda: self._number != seen, timeout):
                    return self._frame
                return None
            finally:
                self._wanted -= 1

    def _run(self):
        timeout = float(getattr(settings, "HORILLA_PLATE_SNAPSHOT_TIMEOUT", 5.0))
        while not self._stop.is_set():
            video = None
            try:
                video = open_video(self.url, timeout)
                if video.isOpened():
                    self._read(video)
            except Exception as error:
                # The raw error may quote the address with its password (FR-017).
                logger.warning("Plate camera stream failed: %s", type(error).__name__)
            finally:
                self.ready.clear()
                if video is not None:
                    video.release()
            self._stop.wait(RETRY_SECONDS)

    def _read(self, video):
        while not self._stop.is_set() and video.grab():
            self.ready.set()
            # Converting a frame costs more than skipping it: only when asked.
            if self._wanted:
                ok, frame = video.retrieve()
                if ok:
                    with self._changed:
                        self._frame = frame
                        self._number += 1
                        self._changed.notify_all()


def keep(cameras):
    """Keep exactly the streams of these cameras open."""
    from platecam.snapshots import rtsp_url

    wanted = {_key(camera): camera for camera in cameras}
    with _lock:
        for key in set(_streams) - set(wanted):
            _streams.pop(key).stop()
        for key in set(wanted) - set(_streams):
            _streams[key] = Stream(rtsp_url(wanted[key]))


def stop_all():
    keep([])


def next_frame(camera, timeout):
    stream = _streams.get(_key(camera))
    return stream.next_frame(timeout) if stream else None


def wait_ready(camera, timeout):
    stream = _streams.get(_key(camera))
    return bool(stream and stream.ready.wait(timeout))
