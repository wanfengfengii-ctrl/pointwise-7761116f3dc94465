"""Request scenarios for subtitle handover. Run from the repository root."""
import argparse
import json
import unittest
from contextlib import closing, contextmanager
from http.client import HTTPConnection

from storage import Problem, canonical
from tests.fixture import BoothTest


@contextmanager
def booth():
    case = BoothTest()
    try:
        case.setUp()
        yield case
    finally:
        case.doCleanups()


@contextmanager
def lose_replies(case, operation):
    server = case.screen_server
    original = server.RequestHandlerClass

    class LostReply(original):
        def route(self, method, path, data):
            result = super().route(method, path, data)
            if data.get("operation") == operation:
                return None
            return result

    server.RequestHandlerClass = LostReply
    try:
        yield
    finally:
        server.RequestHandlerClass = original


def start(case, lose_second_reply=False):
    case.prepare()
    target = case.freeze("R1")
    case.step("N1")
    if lose_second_reply:
        case.controls.discard_reply("/present", "N2")
    case.step("N2")
    return target


def finish(case):
    case.step("N3")
    case.step("N4")
    case.step("K1", "K")
    case.step("K2", "K")


def handover(case):
    body = canonical({"session": case.session, "operation": "H"})
    port = case.desk_server.server_port
    with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as connection:
        connection.request("POST", "/handover", body, {"Content-Type": "application/json"})
        with connection.getresponse() as reply:
            return reply.status, json.load(reply)


def sequence_list(bundle):
    return [row["sequence"] for row in bundle["ledger"]["entries"]]


def carried_items(bundle):
    return [(item["operation"], item["text"]) for item in bundle["ledger"]["carried_corrections"]]


def read_v1(correction_first):
    with booth() as case:
        target = start(case)
        if correction_first:
            correction = case.correct(target)
        cut = case.snapshot()
        if not correction_first:
            correction = case.correct(target)
        finish(case)
        end = case.snapshot()
        sealed = case.post("/seal", operation="S")
        return cut, correction, end, sealed


class MotherEvidence(unittest.TestCase):
    def test_cut_snapshot_has_no_correction_order(self):
        first = read_v1(True)
        self.assertEqual(first, read_v1(False))
        cut, correction, end, sealed = first
        self.assertEqual([row["sequence"] for row in cut["displays"]], [1, 2])
        self.assertFalse(cut["finished"])
        self.assertEqual((correction["decision"], correction["prefix_sequences"]), ("supplement", [1, 2]))
        self.assertIsNone(correction["first"]["sequence"])
        self.assertTrue(end["finished"])
        self.assertEqual(end["displays"][3]["correction"], "E")
        self.assertEqual(sequence_list(sealed), [1, 2, 3, 4, 5, 6])


class HandoverScenarios(unittest.TestCase):
    def assert_pending(self, response):
        code, body = response
        self.assertEqual(code, 202, body)
        self.assertEqual(body["status"], "pending")

    def front(self, case):
        code, front = handover(case)
        self.assertEqual(code, 200, front)
        self.assertEqual(front["first"]["operation"], "H")
        return front

    def test_lost_reply_on_either_side_of_correction(self):
        for correction_first in (True, False):
            with self.subTest(correction_first=correction_first), booth() as case:
                target = start(case)
                if correction_first:
                    case.correct(target)
                with lose_replies(case, "H"):
                    self.assert_pending(handover(case))
                if not correction_first:
                    case.correct(target)
                finish(case)
                with self.assertRaises(Problem) as early_seal:
                    case.post("/seal", operation="S")
                self.assertEqual(early_seal.exception.status, 409)
                case.reopen()
                front = self.front(case)
                tail = case.post("/seal", operation="S")
                self.assertEqual(front["ledger"]["cutoff_sequence"], 2)
                self.assertEqual(sequence_list(front), [1, 2])
                self.assertEqual(sequence_list(tail), [3, 4, 5, 6])
                self.assertEqual(carried_items(front), [("E", case.notice)] if correction_first else [])
                self.assertEqual(tail["ledger"]["settlements"], {"E": 4} if correction_first else {})
                self.assertEqual(tail["ledger"]["front_number"], front["number"])
                self.assertNotEqual(front["number"], tail["number"])
                rows = front["ledger"]["entries"] + tail["ledger"]["entries"]
                self.assertEqual([row["text"] for row in rows],
                                 ["请", "左转", "进厅", case.notice, "灯光", "放映"])
                self.assertEqual(rows[3]["origin"]["correction"], "E")
                self.assertEqual(rows[3]["origin"]["corrected_frozen"], target)
                self.assertEqual(rows[3]["origin"]["revision"], "R0")
                case.reopen()
                for bundle in (front, tail):
                    self.assertEqual(case.desk("/closeout", query={"number": bundle["number"]}), bundle)
                self.assertEqual(self.front(case), front)
                self.assertEqual(case.post("/seal", operation="S"), tail)
                print(json.dumps({"correction_first": correction_first, "front": front, "tail": tail},
                                 ensure_ascii=False))

    def test_front_waits_for_its_own_receipts(self):
        for missing in ("N2", "E"):
            with self.subTest(missing=missing), booth() as case:
                target = start(case, lose_second_reply=missing == "N2")
                if missing == "E":
                    case.controls.discard_reply("/correct", "E")
                case.correct(target)
                with lose_replies(case, "H"):
                    self.assert_pending(handover(case))
                case.controls.discard_reply("/present", "K1")
                self.assertEqual(case.step("K1", "K")["status"], "pending")
                with lose_replies(case, "K1"):
                    with lose_replies(case, missing):
                        reply = handover(case)
                        if reply[0] == 200:
                            self.assertEqual(case.status(missing)["status"], "applied")
                        else:
                            self.assert_pending(reply)
                    self.assertEqual(case.status(missing)["status"], "applied")
                    front = self.front(case)
                    self.assertEqual(case.status("K1")["status"], "pending")
                self.assertEqual(sequence_list(front), [1, 2])
                self.assertEqual(carried_items(front), [("E", case.notice)])

    def test_already_displayed_supplement_stays_in_front(self):
        with booth() as case:
            target = start(case)
            case.correct(target)
            case.step("N3")
            case.step("N4")
            front = self.front(case)
            self.assertEqual(sequence_list(front), [1, 2, 3, 4])
            self.assertEqual(carried_items(front), [])
            self.assertEqual(front["ledger"]["entries"][3]["origin"]["correction"], "E")
            case.step("K1", "K")
            case.step("K2", "K")
            tail = case.post("/seal", operation="S")
            self.assertEqual(sequence_list(tail), [5, 6])
            self.assertEqual(tail["ledger"]["settlements"], {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("v1", "verify", "demo"))
    mode = parser.parse_args().mode
    if mode == "demo":
        suite = unittest.TestSuite([HandoverScenarios("test_lost_reply_on_either_side_of_correction")])
    else:
        cases = MotherEvidence if mode == "v1" else HandoverScenarios
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(cases)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.testsRun and result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
