"""
Canopi Gateway (CGW) integration (specs/005-cgw-lift-gateway).

One CGW connects to `/cgw/` and carries a FaceID terminal (EBKN M50 XML, passed
through) and a lift board type 61 (vendor HTTP API converted 1:1 to XML). The
normative message contract is ../canopi-timekeeper-gw/docs/integration-nano-hr-soft.md
v1.0; Nano's side of it is specs/005-cgw-lift-gateway/contracts/cgw-nano.md.
"""
