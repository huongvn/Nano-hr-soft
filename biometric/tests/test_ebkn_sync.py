"""Push employees and faces to terminals (specs/002-ebkn-faceid, T023/T028)."""

import shutil
import tempfile
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import ProtectedError
from django.test import TestCase, override_settings

from biometric.ebkn import codec, gateway, sync
from biometric.models import (
    BiometricEmployees,
    EbknTerminal,
    EbknUserState,
    EbknUserSync,
    EmployeeFacePhoto,
)
from horilla.testkit.factories import make_company, make_employee

from .ebkn_fake import ScriptedTerminal, drain
from .ebkn_fixtures import make_terminal
from .test_ebkn_faces import noisy

MEDIA = tempfile.mkdtemp(prefix="fhui-ebkn-media-")


def ok_terminal(face_result="OK", reason=""):
    def respond(message):
        if message.name == "EnrollFaceByPhoto":
            return {"Result": face_result, "Reason": reason}
        return {"Result": "OK"}

    return respond


@override_settings(MEDIA_ROOT=MEDIA)
class SyncTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        cls.company = make_company("EBKN Sync Ltd")

    def setUp(self):
        wake = patch("biometric.ebkn.wake.wake")
        wake.start()
        self.addCleanup(wake.stop)
        self.employee = make_employee(
            company=self.company,
            email="an@sync.test",
            first_name="Nguyễn Văn",
            last_name="An",
        )
        self.terminal = make_terminal("GATE-1", state=EbknTerminal.STATE_APPROVED)
        self.mapping = BiometricEmployees.objects.create(
            device_id=self.terminal.device, user_id="1001", employee_id=self.employee
        )
        self.gw = gateway.Gateway()

    def online(self, responder=None):
        return ScriptedTerminal(
            self.gw, self.terminal.pk, "GATE-1", responder or ok_terminal()
        )

    def run_drain(self):
        async def go():
            return await sync.drain(self.gw, self.terminal.pk)

        return async_to_sync(go)()

    def add_face(self, seed_size=(600, 800)):
        return EmployeeFacePhoto.objects.update_or_create(
            employee=self.employee,
            defaults={
                "photo": SimpleUploadedFile(
                    "face.png", noisy(*seed_size), content_type="image/png"
                )
            },
        )[0]

    def queued(self):
        return list(EbknUserSync.objects.values_list("user_id", flat=True))

    # -- desired state ----------------------------------------------------

    def test_mapping_queues_and_pushes_the_user(self):
        self.assertEqual(self.queued(), ["1001"])
        term = self.online()
        self.assertEqual(self.run_drain()["synced"], 1)
        (sent,) = term.requests("SetUserData")
        self.assertEqual(sent.get("Type"), "Set")
        self.assertEqual(sent.get("UserID"), "1001")
        self.assertEqual(codec.decode_name(sent.get("Name")), "Nguyễn Văn An")
        self.assertEqual(sent.get("Enabled"), "Yes")
        self.assertEqual(sent.get("AllowNoCertificate"), "Yes")
        self.assertEqual(self.queued(), [])
        state = EbknUserState.objects.get(mapping=self.mapping)
        self.assertEqual((state.result, state.face), ("synced", "none"))

    def test_deactivated_employee_is_deleted(self):
        self.online()
        self.run_drain()
        self.employee.is_active = False
        self.employee.save()
        term = self.online()
        self.run_drain()
        self.assertEqual(
            [(m.get("Type"), m.get("UserID")) for m in term.requests("SetUserData")],
            [("Delete", "1001")],
        )

    def test_unassigned_and_deleted_employees_are_deleted(self):
        self.online()
        self.run_drain()
        self.mapping.delete()
        term = self.online()
        self.run_drain()
        self.assertEqual(term.requests("SetUserData")[0].get("Type"), "Delete")

        other = make_employee(company=self.company, email="b@sync.test", first_name="B")
        BiometricEmployees.objects.create(
            device_id=self.terminal.device, user_id="1002", employee_id=other
        )
        self.online()
        self.run_drain()
        try:
            other.delete()
        except ProtectedError as error:  # e.g. a payroll contract
            for row in error.protected_objects:
                row.delete()
            other.delete()
        term = self.online()
        self.run_drain()
        self.assertEqual(
            [(m.get("Type"), m.get("UserID")) for m in term.requests("SetUserData")],
            [("Delete", "1002")],
        )

    def test_three_offline_edits_push_the_end_state_once(self):
        for name in ("One", "Two", "Three"):
            self.employee.employee_first_name = name
            self.employee.save()
        row = EbknUserSync.objects.get()
        self.assertGreaterEqual(row.version, 3)
        term = self.online()
        self.run_drain()
        (sent,) = term.requests("SetUserData")
        self.assertEqual(codec.decode_name(sent.get("Name")), "Three An")

    def test_unrelated_employee_save_queues_nothing(self):
        self.online()
        self.run_drain()
        self.employee.phone = "0900000000"
        self.employee.save()
        self.assertEqual(self.queued(), [])

    @override_settings(HORILLA_EBKN_REQUEST_TIMEOUT=1)
    def test_transport_error_keeps_the_row(self):
        self.online(lambda message: None)
        self.assertEqual(self.run_drain()["failed"], 1)
        row = EbknUserSync.objects.get()
        self.assertEqual(row.attempts, 1)
        self.assertIn("GATE-1", row.last_error)

    def test_any_reply_to_delete_ends_it(self):
        self.online()
        self.run_drain()
        self.mapping.delete()
        self.online(lambda message: {"Result": "Fail"})
        self.assertEqual(self.run_drain()["deleted"], 1)
        self.assertEqual(self.queued(), [])

    def test_non_numeric_user_id_fails_without_sending(self):
        BiometricEmployees.objects.filter(pk=self.mapping.pk).update(user_id="A-1")
        EbknUserSync.objects.update(user_id="A-1")
        term = self.online()
        self.run_drain()
        self.assertEqual(term.requests("SetUserData"), [])
        self.assertIn("numbers", EbknUserSync.objects.get().last_error)

    # -- faces ------------------------------------------------------------

    def test_face_is_prepared_and_enrolled(self):
        self.add_face()
        term = self.online()
        self.run_drain()
        (enroll,) = term.requests("EnrollFaceByPhoto")
        self.assertLessEqual(int(enroll.get("PhotoSize")), 32 * 1024)
        self.assertEqual(len(term.requests("SetUserPhoto")), 1)
        state = EbknUserState.objects.get(mapping=self.mapping)
        self.assertEqual(state.face, "accepted")
        self.assertEqual(len(state.photo_digest), 64)

    def test_rejected_face_is_not_retried_until_the_photo_changes(self):
        self.add_face()
        self.online(ok_terminal("Fail", "No face detected"))
        self.run_drain()
        state = EbknUserState.objects.get(mapping=self.mapping)
        self.assertEqual(
            (state.face, state.face_reason), ("rejected", "No face detected")
        )
        self.assertEqual(self.queued(), [])  # the user itself is on the terminal

        sync.mark_employee(self.employee, with_photo=True)
        term = self.online()
        self.run_drain()
        self.assertEqual(term.requests("EnrollFaceByPhoto"), [])

        self.add_face(seed_size=(640, 820))  # a new photo
        term = self.online()
        self.run_drain()
        self.assertEqual(len(term.requests("EnrollFaceByPhoto")), 1)
        self.assertEqual(
            EbknUserState.objects.get(mapping=self.mapping).face, "accepted"
        )

    def test_device_not_ready_keeps_the_row(self):
        self.add_face()
        self.online(ok_terminal("Device Not Ready"))
        self.run_drain()
        self.assertEqual(self.queued(), ["1001"])

    def test_removed_face_recreates_the_user_without_one(self):
        face = self.add_face()
        self.online()
        self.run_drain()
        face.delete()
        term = self.online()
        self.run_drain()
        self.assertEqual(
            [m.get("Type") for m in term.requests("SetUserData")], ["Delete", "Set"]
        )
        self.assertEqual(term.requests("EnrollFaceByPhoto"), [])
        self.assertEqual(EbknUserState.objects.get(mapping=self.mapping).face, "none")

    def test_profile_photo_is_never_sent(self):
        self.employee.employee_profile = SimpleUploadedFile(
            "me.png", noisy(300, 400), content_type="image/png"
        )
        self.employee.save()
        sync.mark_employee(self.employee, with_photo=True)
        term = self.online()
        self.run_drain()
        self.assertEqual(term.requests("SetUserPhoto"), [])
        self.assertEqual(term.requests("EnrollFaceByPhoto"), [])

    # -- triggers ---------------------------------------------------------

    def test_queue_drains_when_the_terminal_is_trusted(self):
        term = self.online()
        term.conn.trusted = False

        async def approve_and_wait():
            await self.gw.on_trusted(term.conn)
            while self.gw._tasks:
                import asyncio

                await asyncio.gather(*list(self.gw._tasks), return_exceptions=True)

        term.conn.trusted = True
        async_to_sync(approve_and_wait)()
        self.assertEqual(len(term.requests("SetUserData")), 1)
        self.assertEqual(self.queued(), [])

    def test_poll_hook_drains_terminals_with_work(self):
        term = self.online()
        async_to_sync(drain)(self.gw, sync.drain_queued)
        self.assertEqual(len(term.requests("SetUserData")), 1)

    def test_other_brands_are_not_queued(self):
        from biometric.models import BiometricDevices

        zk = BiometricDevices.objects.create(name="ZK", machine_type="zk")
        EbknUserSync.objects.all().delete()
        BiometricEmployees.objects.create(
            device_id=zk, user_id="1", employee_id=self.employee
        )
        self.assertEqual(self.queued(), [])
