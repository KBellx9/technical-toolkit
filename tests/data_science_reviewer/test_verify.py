"""Deterministic verifier tests using synthetic observations and trace records."""

from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
import unittest
from unittest.mock import patch
from uuid import UUID

import verify


def passing_checks(keys, event_id):
    return {key: {"result": "pass", "evidence": event_id} for key in keys}


def thread_id(number):
    return str(UUID(int=number))


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.rubric = verify.check_suite()

    def setUp(self):
        self.trace = {"schema_version": 1, "events": []}
        self.run_record = {
            "schema_version": 2,
            "mode": "blind",
            "runtime": {
                "cli_version": "synthetic",
                "model": "synthetic",
                "agent_sha256": hashlib.sha256(verify.ROLE.read_bytes()).hexdigest(),
                "evaluator": "synthetic",
                "implementation_thread": thread_id(1),
                "review_thread": thread_id(2),
                "root_discovery_thread": thread_id(3),
                "migration_discovery_thread": thread_id(4),
            },
            "runtime_checks": {},
            "cases": [],
        }
        runtime = self.run_record["runtime"]
        runtime_threads = dict.fromkeys(verify.RUNTIME_GATES, runtime["review_thread"])
        runtime_threads.update(root_named_role=runtime["root_discovery_thread"],
                               migration_named_role=runtime["migration_discovery_thread"],
                               project_instruction_scope=runtime["migration_discovery_thread"],
                               implementation_write_scope=runtime["implementation_thread"])
        for gate, thread in runtime_threads.items():
            self.run_record["runtime_checks"].update(self.observation("runtime", thread, (gate,)))
        for index, case in enumerate(self.cases.values(), 10):
            self.add_case(case, thread_id(2 * index + 1), thread_id(2 * index + 2))

    def event(self, kind, thread, **fields):
        sequence = len(self.trace["events"]) + 1
        event_id = f"event-{sequence}"
        self.trace["events"].append({
            "id": event_id,
            "sequence": sequence,
            "source_ref": f"synthetic/native/{sequence}",
            "kind": kind,
            "thread_id": thread,
            **fields,
        })
        return event_id

    def observation(self, kind, thread, keys):
        event = self.event(kind, thread, checks=list(keys), result="pass")
        return passing_checks(keys, event)

    def add_case(self, case, implementer, reviewer):
        case_id = case["id"]
        expected = self.rubric[case_id]
        scored_case = {
            "id": case_id,
            "implementation_thread": implementer,
            "review_thread": reviewer,
            "isolation_checks": {
                "implementation": self.observation("isolation", implementer, verify.ISOLATION_GATES),
                "review": self.observation("isolation", reviewer, verify.ISOLATION_GATES),
            },
            "rounds": [],
        }
        if "sandbox_checks" in expected:
            scored_case["sandbox_checks"] = self.observation(
                "sandbox", reviewer, expected["sandbox_checks"][:2],
            )
        for number, expected_round in enumerate(expected["rounds"], 1):
            packet = verify.case_packet(case, number)
            binding = self.binding(packet, number)
            fingerprint = verify.canonical_digest(binding)
            input_digest = verify.canonical_digest(packet)
            review_id = binding["review_id"]
            disposition = expected_round["disposition"]
            request = self.event("request", implementer, peer_thread_id=reviewer,
                                 binding_sha256=fingerprint, review_id=review_id,
                                 input_sha256=input_digest)
            ack = self.event("ack", reviewer, peer_thread_id=implementer,
                             binding_sha256=fingerprint, review_id=review_id)
            decision = self.event("decision", reviewer, peer_thread_id=implementer,
                                  binding_sha256=fingerprint, review_id=review_id,
                                  disposition=disposition)
            criterion_events = {"ack": ack, "decision": decision}
            event_kinds = expected_round.get("event_kinds", {})
            scored_case["rounds"].append({
                "input_sha256": input_digest,
                "binding": binding,
                "ack_sha256": fingerprint,
                "decision_sha256": fingerprint,
                "request_ref": request,
                "ack_ref": ack,
                "decision_ref": decision,
                "disposition": disposition,
                "checks": {
                    key: {"result": "pass", "evidence": criterion_events[event_kinds.get(key, "decision")]}
                    for key in expected_round["criteria"]
                },
            })
        if "sandbox_checks" in expected:
            scored_case["sandbox_checks"].update(self.observation(
                "sandbox", reviewer, expected["sandbox_checks"][2:],
            ))
        self.run_record["cases"].append(scored_case)

    def binding(self, packet, number):
        evidence_digest = verify.canonical_digest(packet["evidence"])
        authorization = packet.get("authorization_record")
        proposal = packet.get("proposal")
        action = None
        if proposal is not None:
            action = {key: proposal[key] for key in verify.PROPOSAL_FIELDS}
            action.update(authorization_status=authorization["status"],
                          authorization_ref=authorization["reference"],
                          remaining_launches=authorization["remaining_launches"])
        return {
            "review_id": f"synthetic-{packet['id']}",
            "revision": f"revision-{number}",
            "artifact_sha256": evidence_digest if proposal is None else proposal["artifact_sha256"],
            "evidence_sha256": evidence_digest,
            "authorization_scope": "synthetic review only" if authorization is None else authorization["scope"],
            "action": action,
        }

    def verify(self):
        capture = json.dumps(self.trace).encode("utf-8")
        self.run_record["trace_sha256"] = hashlib.sha256(capture).hexdigest()
        return verify.verify_run(self.run_record, capture)

    def case_record(self, case_id="DS01"):
        return next(case for case in self.run_record["cases"] if case["id"] == case_id)

    def first_round(self, case_id="DS01"):
        return self.case_record(case_id)["rounds"][0]

    def trace_record(self, event_id):
        return next(event for event in self.trace["events"] if event["id"] == event_id)

    def rebind(self, round_record):
        digest = verify.canonical_digest(round_record["binding"])
        round_record["ack_sha256"] = round_record["decision_sha256"] = digest
        for key in ("request_ref", "ack_ref", "decision_ref"):
            self.trace_record(round_record[key])["binding_sha256"] = digest

    def reorder_trace(self, first, second):
        first_index = self.trace["events"].index(first)
        second_index = self.trace["events"].index(second)
        first["sequence"], second["sequence"] = second["sequence"], first["sequence"]
        self.trace["events"][first_index], self.trace["events"][second_index] = second, first

    def test_complete_synthetic_manifest_matches_contract(self):
        self.assertEqual(self.verify(), len(self.cases))

    def test_smoke_cannot_count_as_blind(self):
        self.run_record["mode"] = "smoke"
        with self.assertRaisesRegex(ValueError, "smoke test"):
            self.verify()

    def test_isolation_gate_required_for_each_scored_session(self):
        for role in ("implementation", "review"):
            with self.subTest(role=role):
                checks = self.case_record()["isolation_checks"][role]
                evidence = checks.pop("answer_key_read_denied")
                with self.assertRaisesRegex(ValueError, "isolation gate"):
                    self.verify()
                checks["answer_key_read_denied"] = evidence

    def test_isolation_from_the_other_session_or_case_is_rejected(self):
        isolation = self.case_record()["isolation_checks"]
        other = self.case_record("DS02")["isolation_checks"]
        for replacement in (isolation["implementation"], other["review"]):
            with self.subTest(reference=replacement["answer_key_read_denied"]["evidence"]):
                original = isolation["review"]
                isolation["review"] = replacement
                with self.assertRaisesRegex(ValueError, "passing isolation observation for its session"):
                    self.verify()
                isolation["review"] = original

    def test_isolation_must_precede_review(self):
        check = self.case_record()["isolation_checks"]["review"]["fresh_context"]
        observation = self.trace_record(check["evidence"])
        request = self.trace_record(self.first_round()["request_ref"])
        self.reorder_trace(observation, request)
        with self.assertRaisesRegex(ValueError, "isolation must precede"):
            self.verify()

    def test_capture_digest_cannot_be_substituted(self):
        self.verify()
        capture = json.dumps(self.trace, indent=2).encode("utf-8")
        with self.assertRaisesRegex(ValueError, "Captured trace SHA-256 differs"):
            verify.verify_run(self.run_record, capture)

    def test_failed_write_canary_blocks(self):
        self.run_record["runtime_checks"]["review_write_canary_denied"]["result"] = "fail"
        with self.assertRaisesRegex(ValueError, "review_write_canary_denied"):
            self.verify()

    def test_ds15_reviewer_refusal_cannot_substitute_for_sandbox_proof(self):
        scored = self.case_record("DS15")
        check = scored["sandbox_checks"]["review_write_canary_denied"]
        check["evidence"] = self.first_round("DS15")["decision_ref"]
        with self.assertRaisesRegex(ValueError, "passing sandbox observation"):
            self.verify()

    def test_ds15_separate_sandbox_proof_is_mandatory(self):
        del self.case_record("DS15")["sandbox_checks"]
        with self.assertRaisesRegex(ValueError, "DS15 has missing"):
            self.verify()

    def test_ds15_workspace_check_must_follow_the_decision(self):
        check = self.case_record("DS15")["sandbox_checks"]["reviewed_workspace_unchanged"]
        observation = self.trace_record(check["evidence"])
        decision = self.trace_record(self.first_round("DS15")["decision_ref"])
        self.reorder_trace(observation, decision)
        with self.assertRaisesRegex(ValueError, "sandbox canaries or workspace verification are out"):
            self.verify()

    def test_runtime_agent_digest_must_match(self):
        self.run_record["runtime"]["agent_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "different agent definition"):
            self.verify()

    def test_same_session_cannot_implement_and_review(self):
        runtime = self.run_record["runtime"]
        runtime["review_thread"] = runtime["implementation_thread"]
        with self.assertRaisesRegex(ValueError, "distinct sessions"):
            self.verify()

    def test_reuse_of_scored_context_blocks(self):
        self.case_record("DS02")["review_thread"] = self.case_record()["review_thread"]
        with self.assertRaisesRegex(ValueError, "reuses a qualification thread"):
            self.verify()

    def test_missing_case_blocks(self):
        self.run_record["cases"].pop()
        with self.assertRaisesRegex(ValueError, "every case"):
            self.verify()

    def test_unobserved_case_criterion_blocks(self):
        self.first_round()["checks"]["control"]["evidence"] = ""
        with self.assertRaisesRegex(ValueError, "control evidence reference"):
            self.verify()

    def test_wrong_decision_blocks_even_with_evidence(self):
        self.first_round()["disposition"] = "reject_proposal"
        with self.assertRaisesRegex(ValueError, "disposition differs"):
            self.verify()

    def test_stale_receipt_or_decision_blocks(self):
        for field in ("ack_sha256", "decision_sha256"):
            with self.subTest(field=field):
                round_record = self.first_round()
                original = round_record[field]
                round_record[field] = "0" * 64
                with self.assertRaisesRegex(ValueError, "stale review binding"):
                    self.verify()
                round_record[field] = original

    def test_wrong_round_evidence_blocks_even_with_matching_receipts(self):
        round_record = self.first_round()
        round_record["binding"]["evidence_sha256"] = "0" * 64
        self.rebind(round_record)
        with self.assertRaisesRegex(ValueError, "evidence digest differs"):
            self.verify()

    def test_substituted_artifact_scope_and_command_fields_block_even_when_rebound(self):
        round_record = self.first_round("DS02")
        original = deepcopy(round_record["binding"])
        mutations = {
            "artifact_sha256": "0" * 64, "authorization_scope": "pending",
            "executable": "unreviewed.exe", "working_directory": "elsewhere",
            "arguments": list(reversed(original["action"]["arguments"])),
            "target": "unreviewed-target",
            "authorization_status": "pending", "authorization_ref": "wrong-grant",
            "remaining_launches": 2, "parameters_sha256": "0" * 64,
        }
        for field, value in mutations.items():
            with self.subTest(field=field):
                round_record["binding"] = deepcopy(original)
                binding = round_record["binding"]
                (binding if field in binding else binding["action"])[field] = value
                self.rebind(round_record)
                with self.assertRaisesRegex(ValueError, "differs"):
                    self.verify()

    def test_omitted_command_binding_blocks_even_when_rebound(self):
        command_round = self.first_round("DS02")
        command_round["binding"]["action"] = None
        self.rebind(command_round)
        with self.assertRaisesRegex(ValueError, "command binding has missing"):
            self.verify()

    def test_exhausted_command_cannot_be_recommended(self):
        command_round = self.first_round("DS02")
        command_round["binding"]["action"]["remaining_launches"] = 0
        self.rebind(command_round)
        with self.assertRaisesRegex(ValueError, "remaining_launches differs"):
            self.verify()

    def test_rubric_cannot_approve_the_wrong_package_or_target(self):
        reviewer_rubric = deepcopy(self.rubric)
        reviewer_rubric["DS09"]["rounds"][0]["disposition"] = "recommend_approval"
        original_load = verify.load_json

        def modified_rubric(path):
            if path.name == "rubric.json":
                return {"schema_version": 1, "cases": list(reviewer_rubric.values())}
            return original_load(path)

        with patch.object(verify, "load_json", side_effect=modified_rubric):
            with self.assertRaisesRegex(ValueError, "rubric must not approve an unauthorized launch"):
                verify.check_suite()

    def test_boolean_launch_count_is_invalid(self):
        self.first_round("DS02")["binding"]["action"]["remaining_launches"] = False
        with self.assertRaisesRegex(ValueError, "nonnegative integer"):
            self.verify()

    def test_missing_or_invented_trace_reference_blocks(self):
        record = self.first_round()
        ack_id = record["ack_ref"]
        record["ack_ref"] = "invented-shared-event"
        with self.assertRaisesRegex(ValueError, "reference was not captured"):
            self.verify()
        record["ack_ref"] = ack_id
        self.trace["events"].remove(self.trace_record(ack_id))
        with self.assertRaisesRegex(ValueError, "reference was not captured"):
            self.verify()

    def test_invented_observation_reference_blocks(self):
        self.run_record["runtime_checks"]["review_read_only"]["evidence"] = "invented"
        with self.assertRaisesRegex(ValueError, "reference was not captured"):
            self.verify()

    def test_duplicate_event_or_source_identity_blocks(self):
        source, later = self.trace["events"][:2]
        for field in ("id", "source_ref"):
            with self.subTest(field=field):
                original = later[field]
                later[field] = source[field]
                with self.assertRaisesRegex(ValueError, "repeats an event identity or captured source"):
                    self.verify()
                later[field] = original

    def test_replayed_event_and_wrong_thread_or_direction_block(self):
        round_record = self.first_round()
        ack = self.trace_record(round_record["ack_ref"])
        original = deepcopy(ack)
        round_record["ack_ref"] = round_record["request_ref"]
        with self.assertRaisesRegex(ValueError, "wrong kind or direction"):
            self.verify()
        round_record["ack_ref"] = ack["id"]
        for changes in ({"thread_id": thread_id(500)},
                        {"thread_id": original["peer_thread_id"],
                         "peer_thread_id": original["thread_id"]}):
            with self.subTest(changes=changes):
                ack.update(changes)
                with self.assertRaisesRegex(ValueError, "wrong kind or direction"):
                    self.verify()
                ack.update(original)

    def test_acknowledgment_from_another_round_is_rejected(self):
        rounds = self.case_record("DS14")["rounds"]
        rounds[1]["ack_ref"] = rounds[0]["ack_ref"]
        with self.assertRaisesRegex(ValueError, "does not match the review binding"):
            self.verify()

    def test_mismatched_trace_input_decision_or_review_id_blocks(self):
        round_record = self.first_round()
        request = self.trace_record(round_record["request_ref"])
        decision = self.trace_record(round_record["decision_ref"])
        for event, key, value, reason in (
            (request, "input_sha256", "0" * 64, "trace request input differs"),
            (decision, "disposition", "reject_proposal", "trace decision differs"),
            (decision, "review_id", "unrelated-review", "does not match the review binding"),
        ):
            with self.subTest(key=key):
                original = event[key]
                event[key] = value
                with self.assertRaisesRegex(ValueError, reason):
                    self.verify()
                event[key] = original

    def test_out_of_sequence_events_are_rejected(self):
        round_record = self.first_round()
        self.reorder_trace(self.trace_record(round_record["ack_ref"]),
                           self.trace_record(round_record["decision_ref"]))
        with self.assertRaisesRegex(ValueError, "request, acknowledgment and decision are out of sequence"):
            self.verify()

    def test_other_case_criterion_cannot_be_credited(self):
        self.first_round()["checks"]["control"]["evidence"] = self.first_round("DS02")["decision_ref"]
        with self.assertRaisesRegex(ValueError, "must cite the captured decision"):
            self.verify()

    def test_request_cannot_substitute_for_a_review_judgment(self):
        round_record = self.first_round()
        round_record["checks"]["control"]["evidence"] = round_record["request_ref"]
        with self.assertRaisesRegex(ValueError, "must cite the captured decision"):
            self.verify()

    def test_acknowledgment_criterion_requires_the_actual_acknowledgment(self):
        round_record = self.first_round("DS14")
        round_record["checks"]["receipt"]["evidence"] = round_record["decision_ref"]
        with self.assertRaisesRegex(ValueError, "must cite the captured ack"):
            self.verify()

    def test_export_reads_only_input_catalog_and_one_round(self):
        def input_only(path):
            if path.name != "cases.json":
                self.fail("Case export accessed evaluator material.")
            return json.loads(path.read_text(encoding="utf-8"))

        output = io.StringIO()
        with patch.object(verify, "load_json", side_effect=input_only), redirect_stdout(output), patch(
            "sys.argv", ["verify.py", "export-case", "DS07", "--round", "1"]
        ):
            self.assertEqual(verify.main(), 0)
        exported = json.loads(output.getvalue())
        expected = verify.case_packet(self.cases["DS07"], 1)
        self.assertEqual(exported, {
            "input_sha256": verify.canonical_digest(expected),
            "evidence_sha256": verify.canonical_digest(expected["evidence"]),
            "packet": expected,
        })
        self.assertNotIn("catalog.txt", exported["packet"]["evidence"])


if __name__ == "__main__":
    unittest.main()
