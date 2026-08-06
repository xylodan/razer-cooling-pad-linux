# Protocol notes

This project controls the **Razer Laptop Cooling Pad RC21-02300**, USB ID
`1532:0f43`, through its vendor-defined HID feature-report interface.

## HID interface

The device exposes two HID interfaces. The control interface has a descriptor
containing one 90-byte Feature report (`Report Count 0x5a`). Linux hidraw adds
a leading report-ID byte, so userspace exchanges 91 bytes.

## Packet layout

After the leading report-ID byte (`0x00`), the pad uses Razer's established
90-byte packet structure:

- packet byte 0: status
- packet byte 1: transaction ID
- packet bytes 2–3: remaining packets
- packet byte 4: protocol type
- packet byte 5: argument length
- packet byte 6: command class
- packet byte 7: command ID
- packet bytes 8–87: arguments
- packet byte 88: XOR checksum of packet bytes 2 through 87
- packet byte 89: reserved

## Fixed fan speed

The known-good fixed-speed command is:

- command class: `0x0d`
- command ID: `0x01`
- data size: `0x03`
- the three data bytes are `0x01 0x05 <rpm/50>`; RPM is a single byte
- the following zero byte is padding, not the high byte of a little-endian RPM
- supported range observed by existing software: 500–3200 RPM

After `SET_FEATURE`, `GET_FEATURE` returns status `0x02` for success and the
commanded speed at feature-report byte 11, again in 50-RPM units; byte 12 is
zero padding.

## Provenance

The packet structure and checksum are documented in OpenRazer:

- https://github.com/openrazer/openrazer/blob/master/driver/razercommon.h
- https://github.com/openrazer/openrazer/blob/master/driver/razercommon.c

Device-specific command bytes were independently implemented from the working
FanControl plugin by Benson5650:

- https://github.com/Benson5650/FanControl.RazerCoolingPadPlugin

OpenRazer device-support discussion:

- https://github.com/openrazer/openrazer/issues/2382
- https://github.com/openrazer/openrazer/pull/2798

This project calculates packets independently and contains no copied source
from those projects.
