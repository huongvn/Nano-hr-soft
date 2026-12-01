"""Shared builders for the EBKN tests."""

from biometric.models import BiometricDevices, EbknTerminal


def make_terminal(serial="F500-0001", state=EbknTerminal.STATE_PENDING, **device):
    device.setdefault("name", f"Gate {serial}")
    device.setdefault("device_direction", "system")
    bio = BiometricDevices.objects.create(machine_type="ebkn", **device)
    return EbknTerminal.objects.create(device=bio, serial_no=serial, state=state)
