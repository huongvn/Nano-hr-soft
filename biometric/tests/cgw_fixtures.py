"""Builders for the Canopi Gateway tests (specs/005-cgw-lift-gateway, T007)."""

from biometric.ebkn.session import hash_token
from biometric.models import (
    BiometricDevices,
    CgwGateway,
    EbknTerminal,
    LiftBoard,
    LiftFloor,
)

GW_SERIAL = "CGW-00000000F001"
FID_SERIAL = "FHUI-FID-1"
LIFT_SERIAL = "LIFT-00000000000FF001"
TOKEN = "fhui-token"


def make_gateway(serial=GW_SERIAL, state="approved", company=None, token=TOKEN):
    return CgwGateway.objects.create(
        serial=serial,
        name=serial,
        state=state,
        company_id=company,
        token_hash=hash_token(token) if token else "",
    )


def make_child_fid(gateway, serial=FID_SERIAL, state="approved", online=True):
    device = BiometricDevices.objects.create(
        name=serial,
        machine_type="ebkn",
        device_direction="system",
        company_id=gateway.company_id,
    )
    return EbknTerminal.objects.create(
        device=device,
        serial_no=serial,
        state=state,
        gateway=gateway,
        online_via_gateway=online,
        terminal_type="F500",
    )


def make_board(gateway, serial=LIFT_SERIAL, state="approved", online=True):
    return LiftBoard.objects.create(
        gateway=gateway,
        serial=serial,
        device_key=serial.split("-", 1)[1],
        name="Main lift",
        state=state,
        online=online,
        company_id=gateway.company_id,
    )


def make_floors(board, floors=((1, "Lobby", True), (5, "Floor 4"), (7, "Floor 6"))):
    made = {}
    for item in floors:
        door, name = item[0], item[1]
        lobby = item[2] if len(item) > 2 else False
        made[door] = LiftFloor.objects.create(
            board=board, door_id=door, name=name, is_lobby=lobby
        )
    return made
