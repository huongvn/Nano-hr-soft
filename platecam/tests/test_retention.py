"""Retention job and compose wiring (T019)."""

import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import yaml
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from biometric.models import EbknLog
from horilla.scheduling import get_registered_jobs
from horilla.testkit.factories import make_company
from platecam import worker
from platecam.models import PlateCapture, PlateVehicle
from platecam.ocr import OcrReading
from platecam.scheduler import trim_plate_captures

from .fixtures import (
    jpeg_bytes,
    make_camera,
    make_log,
    make_pairing,
    make_terminal,
    make_vehicle,
    temp_media,
)


class RetentionTests(TestCase):
    def setUp(self):
        temp_media(self)
        self.company = make_company("Retention Ltd")
        self.terminal = make_terminal("RET-FID", company=self.company)
        self.camera = make_camera("Gate", self.company)
        make_pairing(self.camera, self.terminal, "recognition")
        make_vehicle(self.company, "30A-123.45")

    def make_saved_capture(self, user_id="1001"):
        make_log(self.terminal, user_id=user_id)
        with patch("platecam.worker.fetch_snapshot", return_value=jpeg_bytes()), patch(
            "platecam.worker.recognize_image",
            return_value=OcrReading("30A-123.45", 0.9, box=(0, 0, 30, 15)),
        ):
            worker.run_until_idle()
        return PlateCapture.objects.order_by("pk").last()

    @override_settings(HORILLA_PLATE_RETENTION_DAYS=90)
    def test_job_deletes_old_captures_and_files_and_keeps_the_rest(self):
        old = self.make_saved_capture("1001")
        new = self.make_saved_capture("1002")
        old_paths = [old.image.path, old.crop.path]
        PlateCapture.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=120)
        )
        self.assertEqual(trim_plate_captures(), 1)
        self.assertFalse(PlateCapture.objects.filter(pk=old.pk).exists())
        for path in old_paths:
            self.assertFalse(os.path.exists(path))
        self.assertTrue(PlateCapture.objects.filter(pk=new.pk).exists())
        self.assertTrue(os.path.exists(new.image.path))
        self.assertEqual(EbknLog.objects.count(), 2)
        self.assertEqual(PlateVehicle.objects.count(), 1)
        self.assertEqual(trim_plate_captures(), 0)

    @override_settings(HORILLA_PLATE_RETENTION_DAYS=30)
    def test_setting_controls_the_period(self):
        capture = self.make_saved_capture()
        PlateCapture.objects.filter(pk=capture.pk).update(
            created_at=timezone.now() - timedelta(days=40)
        )
        self.assertEqual(trim_plate_captures(), 1)

    def test_job_is_registered_with_the_platecam_prefix(self):
        ids = {job.job_id for job in get_registered_jobs()}
        self.assertIn("platecam.trim_plate_captures", ids)


class ComposeWiringTests(SimpleTestCase):
    def _compose(self, name):
        class ComposeLoader(yaml.SafeLoader):
            pass

        def _untag(loader, tag_suffix, node):
            if isinstance(node, yaml.MappingNode):
                return loader.construct_mapping(node, deep=True)
            if isinstance(node, yaml.SequenceNode):
                return loader.construct_sequence(node, deep=True)
            return loader.construct_scalar(node)

        ComposeLoader.add_multi_constructor("!", _untag)
        text = (Path(settings.BASE_DIR) / name).read_text(encoding="utf-8")
        return yaml.load(text, Loader=ComposeLoader)

    def _env(self, service):
        env = service["environment"]
        if isinstance(env, list):
            env = dict(item.split("=", 1) for item in env)
        return env

    def test_platecam_worker_service_is_wired(self):
        dev = self._compose("docker-compose.yml")
        prod = self._compose("docker-compose.prod.yml")
        self.assertIn("platecam_worker", str(dev["services"]["platecam"]["command"]))
        self.assertEqual(
            str(self._env(dev["services"]["platecam"])["HORILLA_SKIP_RELEASE_TASKS"]),
            "1",
        )
        self.assertIn("platecam", prod["services"])
        self.assertEqual(prod["services"]["platecam"]["deploy"]["replicas"], 1)
        self.assertEqual(prod["services"]["platecam"]["ports"], [])
        self.assertEqual(
            str(
                prod["services"]["platecam"]["environment"][
                    "HORILLA_SKIP_RELEASE_TASKS"
                ]
            ),
            "1",
        )
        self.assertTrue(
            any(
                "platecam_models" in str(v)
                for v in prod["services"]["platecam"]["volumes"]
            )
        )
        self.assertIn("platecam_models", dev["volumes"])
        for compose in (dev, prod):
            self.assertTrue(
                any(
                    "platecam_models" in str(v)
                    for v in compose["services"]["web"]["volumes"]
                )
            )
