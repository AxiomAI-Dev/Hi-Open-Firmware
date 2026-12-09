"""Bounded identification-only Klipper peer, usable inside an isolated guest."""
import json
import zlib

SCENARIOS = ("identify", "incomplete", "incompatible", "crc", "sequence", "truncated",
             "silent", "delay", "loss", "shutdown")
BOOTLOADER_LEAVE = bytes.fromhex("1b0100010e1104")
REASON = "Command request"


class VirtualMCU:
    def __init__(self, wire, blob, source, clock, scenario="identify"):
        if scenario not in SCENARIOS:
            raise ValueError("Unknown MCU scenario")
        self.wire = wire
        self.bootstrap = wire.MessageParser()
        self.parser = wire.MessageParser()
        self.parser.process_identify(blob)
        self.blob, self.source, self.now, self.scenario = blob, source, clock, scenario
        if scenario == "incompatible":
            candidate = json.loads(zlib.decompress(blob))
            del candidate["config"]["CLOCK_FREQ"]
            candidate["version"] = "fixture-incompatible"
            self.blob = zlib.compress(json.dumps(candidate).encode())
        self.frequency = self.parser.get_constant_int("CLOCK_FREQ")
        self.events = []
        self.open()

    def open(self):
        self.origin = self.now()
        self.state = "waiting"
        self.expected = None
        self.buffer = bytearray()
        self.complete = False
        self.log("link-open")

    def log(self, kind, **data):
        if len(self.events) < 1024:
            self.events.append(dict(kind=kind, at=round(self.now() - self.origin, 6), **data))

    def report(self):
        return {"scenario": self.scenario, "state": self.state, "dictionary": self.source,
                "dictionary_modified": self.scenario in ("incomplete", "incompatible"),
                "contracts": [fmt for _, _, fmt in self.parser.get_messages()
                              if fmt.split()[0] in ("identify", "identify_response", "get_uptime", "uptime",
                                                   "get_clock", "clock", "shutdown", "emergency_stop")],
                "trace": self.events, "trace_limit_reached": len(self.events) == 1024}

    def ticks(self):
        return max(0, int((self.now() - self.origin) * self.frequency))

    def frame(self, payload, seq=None):
        seq = self.expected if seq is None else seq
        if len(payload) > self.wire.MESSAGE_PAYLOAD_MAX:
            raise ValueError("Payload exceeds Klipper frame bound")
        header = [self.wire.MESSAGE_MIN + len(payload), self.wire.MESSAGE_DEST | seq]
        body = header + payload
        return bytes(body + self.wire.crc16_ccitt(body) + [self.wire.MESSAGE_SYNC])

    def response(self, name, **params):
        parser = self.bootstrap if name == "identify_response" else self.parser
        payload = parser.messages_by_name[name].encode_by_name(**params)
        frame = self.frame(payload)
        self.log("tx", message=name, raw=frame.hex())
        return frame

    def ack(self):
        packet = self.frame([])
        self.log("tx", message="ack", raw=packet.hex())
        return packet

    def shutdown(self):
        if self.state != "clock-sync" or self.expected is None:
            return b""
        self.state = "shutdown"
        self.log("shutdown", reason=REASON)
        return self.response("shutdown", clock=self.ticks() & 0xffffffff, static_string_id=REASON)

    def receive(self, data):
        self.buffer.extend(data)
        replies = []
        while self.buffer:
            if self.state == "waiting" and self.buffer[0] == BOOTLOADER_LEAVE[0]:
                if len(self.buffer) < len(BOOTLOADER_LEAVE) and BOOTLOADER_LEAVE.startswith(self.buffer):
                    break
                if self.buffer.startswith(BOOTLOADER_LEAVE):
                    del self.buffer[:len(BOOTLOADER_LEAVE)]
                    self.log("rx", message="stk500v2-leave", raw=BOOTLOADER_LEAVE.hex())
                    continue
            if self.buffer[0] == self.wire.MESSAGE_SYNC:
                del self.buffer[0]
                self.log("rx", message="resync", raw="7e")
                continue
            size = self.wire.MESSAGE_MIN
            if len(self.buffer) < size:
                break
            length = self.buffer[0]
            if not size <= length <= self.wire.MESSAGE_MAX:
                self.log("reject", reason="invalid-length", raw=bytes(self.buffer[:1]).hex())
                del self.buffer[0]
                continue
            if len(self.buffer) < length:
                break
            packet = bytes(self.buffer[:length])
            del self.buffer[:length]
            if self.bootstrap.check_packet(packet) != len(packet):
                self.log("reject", reason="framing-or-crc", raw=packet.hex())
                continue
            frame = self.dispatch(packet)
            if frame:
                replies.append(frame)
        return b"".join(replies)

    def dispatch(self, packet):
        seq = packet[1] & self.wire.MESSAGE_SEQ_MASK
        if self.expected is None:
            # Model attachment to the session observed at the first valid frame.
            self.expected = seq
            self.log("sequence-start", sequence=seq)
        if seq != self.expected:
            self.log("reject", reason="sequence", raw=packet.hex(), expected=self.expected)
            return b"" if self.state == "link-lost" else self.ack()
        parser = self.parser if self.complete else self.bootstrap
        try:
            msg = parser.parse(packet)
        except (IndexError, self.wire.error):
            self.log("reject", reason="payload", raw=packet.hex())
            return b""
        name = msg["#name"]
        offset = msg.get("offset")
        self.log("rx", message=name, raw=packet.hex(), sequence=seq, offset=offset)
        if self.state in ("shutdown", "link-lost") or self.scenario == "silent":
            return b""
        if name == "identify" and not self.complete:
            if not 0 < msg["count"] <= 40 or not 0 <= offset <= len(self.blob):
                self.log("reject", reason="identify-range")
                return b""
            if self.scenario == "loss" and offset >= 80:
                self.state = "link-lost"
                self.log("fault", reason="loss")
                return b""
            if self.scenario in ("crc", "sequence", "truncated") and offset >= 40:
                return self.corrupt_reply(seq, offset)
            self.advance()
            fragment = self.blob[offset:offset + msg["count"]]
            if self.scenario == "incomplete" and offset >= 80:
                fragment = b""
            self.complete = not fragment
            self.state = "dictionary-sent" if self.complete else "identifying"
            self.log("fragment", offset=offset, bytes=len(fragment))
            return self.response("identify_response", offset=offset, data=fragment) + self.ack()
        if self.complete and name in ("get_uptime", "get_clock"):
            self.advance()
            ticks = self.ticks()
            self.state = "clock-sync"
            params = {"clock": ticks & 0xffffffff}
            if name == "get_uptime":
                params["high"] = ticks >> 32
            return self.response("uptime" if name == "get_uptime" else "clock", **params) + self.ack()
        if self.state == "clock-sync" and name == "emergency_stop":
            self.advance()
            return self.shutdown() + self.ack()
        self.log("reject", reason="outside-identification-contract", message=name)
        return b""

    def advance(self):
        self.expected = (self.expected + 1) & self.wire.MESSAGE_SEQ_MASK

    def corrupt_reply(self, seq, offset):
        payload = self.bootstrap.messages_by_name["identify_response"].encode_by_name(
            offset=offset, data=self.blob[offset:offset + 40])
        if self.scenario == "sequence":
            frame = self.frame(payload, (seq + 4) & self.wire.MESSAGE_SEQ_MASK)
        else:
            frame = self.frame(payload, (seq + 1) & self.wire.MESSAGE_SEQ_MASK)
            frame = frame[:-3] + bytes([frame[-3] ^ 1]) + frame[-2:] if self.scenario == "crc" else frame[:4]
        self.log("fault-tx", reason=self.scenario, raw=frame.hex())
        return frame
