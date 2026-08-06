import unittest

from razer_cooling_pad.protocol import (
    CommandFailed,
    build_fixed_rpm_report,
    decode_response,
)


class ProtocolTests(unittest.TestCase):
    def test_builds_known_800_rpm_report(self):
        report = build_fixed_rpm_report(800)
        self.assertEqual(len(report), 91)
        self.assertEqual(report[:13], bytes.fromhex("00 00 02 00 00 00 03 0d 01 01 05 10 00"))
        self.assertEqual(report[89], 0x1B)
        self.assertEqual(report[90], 0x00)

    def test_rounds_requested_rpm_to_50_rpm_step(self):
        report = build_fixed_rpm_report(812)
        self.assertEqual(report[11], 16)

    def test_rejects_out_of_range_rpm(self):
        with self.assertRaisesRegex(ValueError, "500.*3200"):
            build_fixed_rpm_report(3300)

    def _successful_response(self, rpm=800):
        response = bytearray(build_fixed_rpm_report(rpm))
        response[1] = 0x02
        return response

    def test_decodes_successful_rpm_response(self):
        decoded = decode_response(bytes(self._successful_response()))
        self.assertEqual(decoded.status, 0x02)
        self.assertEqual(decoded.rpm, 800)

    def test_rejects_failed_device_response(self):
        response = bytearray(build_fixed_rpm_report(800))
        response[1] = 0x03
        with self.assertRaisesRegex(CommandFailed, "failure"):
            decode_response(bytes(response))

    def test_rejects_bad_checksum(self):
        response = self._successful_response()
        response[89] ^= 0x01
        with self.assertRaisesRegex(CommandFailed, "checksum"):
            decode_response(bytes(response))

    def test_rejects_malformed_response_header_and_reserved_fields(self):
        fields = (
            (0, 1, "report ID"),
            (2, 3, "transaction"),
            (7, 0x0E, "class"),
            (8, 2, "command"),
            (12, 1, "padding"),
            (90, 1, "reserved"),
        )
        for index, value, message in fields:
            with self.subTest(index=index):
                response = self._successful_response()
                response[index] = value
                if 3 <= index <= 88:
                    response[89] = 0
                    for byte in response[3:89]:
                        response[89] ^= byte
                with self.assertRaisesRegex(CommandFailed, message):
                    decode_response(bytes(response))

    def test_rejects_response_rpm_outside_supported_range(self):
        response = self._successful_response()
        response[11:13] = bytes((9, 0))  # 450 RPM
        response[89] = 0
        for byte in response[3:89]:
            response[89] ^= byte
        with self.assertRaisesRegex(CommandFailed, "RPM"):
            decode_response(bytes(response))

    def test_rejects_response_that_does_not_match_requested_rpm(self):
        response = self._successful_response(850)
        with self.assertRaisesRegex(CommandFailed, "requested"):
            decode_response(bytes(response), expected_rpm=800)


if __name__ == "__main__":
    unittest.main()
