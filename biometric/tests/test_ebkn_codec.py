"""EBKN message codec (specs/002-ebkn-faceid, T004)."""

from datetime import datetime

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from biometric.ebkn import codec


@override_settings(TIME_ZONE="Asia/Ho_Chi_Minh")
class CodecTests(SimpleTestCase):
    def roundtrip(self, built):
        return codec.parse(built)

    def test_request_response_event_roundtrip(self):
        cases = [
            (codec.build_request, "Request", "GetFirstGlog", {"BeginLogPos": "0"}),
            (codec.build_response, "Response", "Login", {"Result": "OK"}),
            (
                codec.build_event,
                "Event",
                "KeepAlive",
                {"DevTime": "2026-1-7-T10:16:40Z"},
            ),
            (
                codec.build_request,
                "Request",
                "SetUserData",
                {"UserID": "1001", "Type": "Set", "Name": codec.encode_name("An")},
            ),
        ]
        for builder, kind, name, fields in cases:
            message = self.roundtrip(builder(name, **fields))
            self.assertEqual((message.kind, message.name), (kind, name))
            self.assertEqual(message.fields, fields)

    def test_register_and_timelog_from_terminal(self):
        frame = (
            '<?xml version="1.0"?><Message><Request>Register</Request>'
            "<DeviceSerialNo>F500-0001</DeviceSerialNo><TerminalType>F500</TerminalType>"
            "</Message>"
        )
        message = codec.parse(frame.encode())
        self.assertEqual(message.name, "Register")
        self.assertEqual(message.get("DeviceSerialNo"), "F500-0001")

        frame = (
            "<Message><Event>TimeLog_v2</Event><LogId>12</LogId><UserCode>7</UserCode>"
            "<DateTime>2026-1-7-T08:01:02Z</DateTime><Status>Duty On</Status>"
            "<TransId>99</TransId></Message>"
        )
        message = codec.parse(frame)
        self.assertEqual(message.get("LogID"), "12")
        self.assertEqual(message.get("UserID"), "7")
        self.assertEqual(message.get("Time"), "2026-1-7-T08:01:02Z")
        self.assertEqual(message.get("AttendStat"), "Duty On")
        self.assertEqual(message.get("TransID"), "99")

    def test_alias_variants(self):
        for tag in ("LogID", "LogId", "ID"):
            message = codec.parse(
                f"<Message><Event>TimeLog</Event><{tag}>5</{tag}></Message>"
            )
            self.assertEqual(message.get("LogID"), "5")
        for tag in ("UserID", "UserCode", "UID"):
            message = codec.parse(
                f"<Message><Event>TimeLog</Event><{tag}>8</{tag}></Message>"
            )
            self.assertEqual(message.get("UserID"), "8")
        for tag in ("TransID", "TransId", "TID"):
            message = codec.parse(
                f"<Message><Event>TimeLog</Event><{tag}>3</{tag}></Message>"
            )
            self.assertEqual(message.get("TransID"), "3")

    def test_values_are_escaped(self):
        built = codec.build_response("Register", Result="<OK>&")
        self.assertIn("&lt;OK&gt;&amp;", built)
        self.assertEqual(codec.parse(built).get("Result"), "<OK>&")

    def test_time_is_local_not_utc(self):
        moment = codec.parse_device_time("2026-1-7-T08:01:02Z")
        self.assertEqual(
            moment,
            timezone.make_aware(
                datetime(2026, 1, 7, 8, 1, 2), timezone.get_default_timezone()
            ),
        )
        self.assertEqual(moment.utcoffset().total_seconds(), 7 * 3600)
        self.assertEqual(codec.format_device_time(moment), "2026-1-7-T08:01:02Z")
        for text in ("2026-01-07T08:01:02", "2026-01-07 08:01:02", "2026-1-7T8:1:2Z"):
            self.assertEqual(codec.parse_device_time(text), moment)

    def test_bad_time_is_refused(self):
        for text in ("", "yesterday", "2026-13-40-T99:00:00Z"):
            with self.assertRaises(codec.CodecError):
                codec.parse_device_time(text)

    def test_name_is_utf16le_base64(self):
        name = "Nguyễn Văn Đức"
        encoded = codec.encode_name(name)
        self.assertEqual(
            encoded, __import__("base64").b64encode(name.encode("utf-16-le")).decode()
        )
        self.assertEqual(codec.decode_name(encoded), name)
        padded = (
            __import__("base64")
            .b64encode((name + "\x00\x00").encode("utf-16-le"))
            .decode()
        )
        self.assertEqual(codec.decode_name(padded), name)

    def test_entity_expansion_and_dtd_refused(self):
        laughs = (
            '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
            '<!ENTITY lol2 "&lol;&lol;&lol;">]><Message><Event>&lol2;</Event></Message>'
        )
        with self.assertRaises(codec.CodecError):
            codec.parse(laughs)
        xxe = (
            '<?xml version="1.0"?><!DOCTYPE m [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
            "<Message><Event>&x;</Event></Message>"
        )
        with self.assertRaises(codec.CodecError):
            codec.parse(xxe)

    @override_settings(HORILLA_EBKN_MAX_MESSAGE_BYTES=100)
    def test_oversized_frame_refused(self):
        frame = "<Message><Event>TimeLog</Event><X>" + "a" * 200 + "</X></Message>"
        with self.assertRaises(codec.CodecError):
            codec.parse(frame)

    def test_not_a_message(self):
        for frame in ("not xml", "<Other/>", "<Message><Foo>1</Foo></Message>"):
            with self.assertRaises(codec.CodecError):
                codec.parse(frame)
