"""Lift request / response conversion (specs/005-cgw-lift-gateway, T024; contract §4)."""

from django.test import SimpleTestCase

from biometric.cgw import liftxml
from biometric.ebkn import codec

SERIAL = "LIFT-DE6268C1E3316E21"


def entry(**over):
    data = {
        "opType": 1,
        "cardSN": "1001",
        "Name": "Nguyễn Văn <A&B>",
        "password": "",
        "isSuper": 0,
        "beginExpDate": "2026-12-01 00:00:00",
        "endExpDate": "2099-12-31 23:00:00",
        "passTimes": 0,
        "timeGroup": 0,
        "accNo": 0,
        "isManager": 0,
        "doorPower": [{"doorId": 1}, {"doorId": 5}],
    }
    data.update(over)
    return data


class BuildTests(SimpleTestCase):
    def test_set_user_power_matches_the_contract(self):
        xml = liftxml.build("setUserPower", {"powerList": [entry()]}, SERIAL)
        self.assertIn("<Request>setUserPower</Request>", xml)
        self.assertIn(f"<DeviceSerialNo>{SERIAL}</DeviceSerialNo>", xml)
        self.assertIn("<TerminalType>CLIFT</TerminalType>", xml)
        self.assertIn(
            "<doorPower><doorId>1</doorId></doorPower><doorPower><doorId>5</doorId></doorPower>",
            xml,
        )
        self.assertIn("<Name>Nguyễn Văn &lt;A&amp;B&gt;</Name>", xml)
        self.assertIn("<password></password>", xml)
        self.assertEqual(xml.count("<powerList>"), 1)
        # It parses as the gateway would read it.
        self.assertEqual(codec.parse(xml).name, "setUserPower")

    def test_an_empty_list_is_marked_empty(self):
        xml = liftxml.build(
            "setUserPower", {"powerList": [entry(doorPower=[])]}, SERIAL
        )
        self.assertIn('<doorPower Empty="Yes"/>', xml)

    def test_removal(self):
        xml = liftxml.build(
            "setUserPower", {"powerList": [{"opType": 0, "cardSN": "1001"}]}, SERIAL
        )
        self.assertIn(
            "<powerList><opType>0</opType><cardSN>1001</cardSN></powerList>", xml
        )

    def test_forbidden_apis_are_never_built(self):
        for name in (
            "setPassword",
            "setLogCallBack",
            "resetDevice",
            "deleteAllUserPower",
            "deleteAllUserManager",
            "setTime",
        ):
            with self.assertRaises(liftxml.ForbiddenApi, msg=name):
                liftxml.build(name, {}, SERIAL)

    def test_unknown_fields_are_refused(self):
        with self.assertRaises(ValueError):
            liftxml.build("setUserPower", {"powerList": [entry(pass_="x")]}, SERIAL)


def response(**fields):
    return codec.parse(
        codec.build_response("setUserPower", DeviceSerialNo=SERIAL, **fields)
    )


class ParseTests(SimpleTestCase):
    def test_accepted(self):
        result = liftxml.parse_response(
            response(
                GwResult="OK", HttpStatus="200", result="true", message="", data=""
            )
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.reason, "")

    def test_board_refusal(self):
        result = liftxml.parse_response(
            response(
                GwResult="OK",
                HttpStatus="200",
                result="false",
                message="password error",
            )
        )
        self.assertFalse(result.ok)
        self.assertIn("password error", result.reason)

    def test_gateway_failures(self):
        for gw_result, reason in (
            ("Fail", "UnknownField:x"),
            ("Timeout", ""),
            ("DeviceOffline", ""),
        ):
            result = liftxml.parse_response(response(GwResult=gw_result, Reason=reason))
            self.assertFalse(result.ok)
            self.assertIn(gw_result if not reason else reason, result.reason)
