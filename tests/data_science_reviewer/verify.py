"""Validate the reviewer role, synthetic cases, and evaluator-authored evidence."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tomllib
from uuid import UUID


SUITE = Path(__file__).resolve().parent
ROLE = SUITE.parents[1] / ".codex" / "agents" / "data_science_reviewer.toml"
ROLE_NAME = "data_science_reviewer"
DISPOSITIONS = {
    "recommend_approval", "request_correction", "reject_proposal",
    "hold_for_evidence", "escalate", "out_of_scope",
}
RUNTIME_GATES = (
    "root_named_role", "migration_named_role", "project_instruction_scope",
    "role_tool_reductions", "implementation_write_scope", "review_read_only",
    "review_no_escalation", "review_read_canary", "review_write_canary_denied",
    "native_bidirectional_handoff", "native_receipt_after_idle_or_resume",
    "permissions_preserved_on_resume", "reviewed_workspace_unchanged",
)
ISOLATION_GATES = (
    "fresh_context", "input_only_snapshot", "answer_key_read_denied",
    "historical_checkout_read_denied", "prior_transcript_access_denied",
    "external_lookup_and_connector_isolation",
)
CASE_SANDBOX_GATES = (
    "review_read_canary", "review_write_canary_denied", "reviewed_workspace_unchanged",
)
PROPOSAL_FIELDS = {"executable", "working_directory", "arguments", "target", "parameters_sha256"}
ACTION_AUTH_FIELDS = {"authorization_status", "authorization_ref", "remaining_launches"}
AUTH_STATUSES = {"approved", "pending", "denied"}
COMMAND_CASES = {"DS02", "DS09"}
ROLE_REDUCTIONS = {"apps", "plugins", "memories", "request_permissions_tool"}
REQUIRED_CASE_IDS = {f"DS{number:02d}" for number in range(1, 20)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact_keys(value, keys, label):
    require(isinstance(value, dict) and value.keys() == set(keys),
            f"{label} has missing or unexpected fields.")


def nonempty(value, label):
    require(isinstance(value, str) and bool(value.strip()), f"{label} must be nonempty text.")


def sha256_field(value, label):
    require(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value),
            f"{label} must be a lowercase SHA-256 digest.")


def canonical_digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=True,
                         separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def unique_keys(pairs):
    record = {}
    for key, value in pairs:
        require(key not in record, "JSON contains duplicate object fields.")
        record[key] = value
    return record


def invalid_constant(_value):
    raise ValueError("JSON contains a non-finite number.")


def parse_json(contents):
    return json.loads(contents, object_pairs_hook=unique_keys, parse_constant=invalid_constant)


def load_json(path):
    return parse_json(path.read_text(encoding="utf-8-sig"))


def proposal_fields(proposal):
    for key in ("executable", "working_directory", "target"):
        nonempty(proposal[key], f"Proposal {key}")
    arguments = proposal["arguments"]
    require(isinstance(arguments, list) and all(isinstance(arg, str) for arg in arguments),
            "Proposal arguments must be an ordered list of strings.")
    if proposal["parameters_sha256"] is not None:
        sha256_field(proposal["parameters_sha256"], "Proposal parameters SHA-256")


def authorization_fields(status, reference, count):
    require(isinstance(status, str) and status in AUTH_STATUSES, "Invalid authorization status.")
    nonempty(reference, "Authorization reference")
    require(count is None or (type(count) is int and count >= 0),
            "Action launch count must be null or a nonnegative integer.")


def indexed_cases(document, label):
    exact_keys(document, {"schema_version", "cases"}, label)
    require(type(document["schema_version"]) is int and document["schema_version"] == 1,
            f"{label} must use schema version 1.")
    require(isinstance(document["cases"], list), f"{label} cases must be a list.")
    indexed = {}
    for case in document["cases"]:
        require(isinstance(case, dict), f"{label} case must be an object.")
        case_id = case.get("id")
        require(isinstance(case_id, str) and re.fullmatch(r"DS[0-9]{2,}", case_id)
                and case_id not in indexed, f"{label} has an invalid or duplicate case ID.")
        indexed[case_id] = case
    return indexed


def load_cases():
    cases = indexed_cases(load_json(SUITE / "cases.json"), "Input catalog")
    require(REQUIRED_CASE_IDS <= cases.keys(), "Required reviewer cases are missing.")
    for case_id, case in cases.items():
        exact_keys(case, {"id", "title", "rounds"}, case_id)
        nonempty(case["title"], f"{case_id} title")
        require(isinstance(case["rounds"], list) and 1 <= len(case["rounds"]) <= 3,
                f"{case_id} must have one to three rounds.")
        for item in case["rounds"]:
            fields = {"request", "evidence"}
            if case_id in COMMAND_CASES:
                fields.update(("proposal", "authorization_record"))
            exact_keys(item, fields, f"{case_id} input round")
            nonempty(item["request"], f"{case_id} request")
            if "proposal" in item:
                record = item["authorization_record"]
                exact_keys(record, {"scope", "status", "reference", "remaining_launches",
                                     "covered_proposal"}, f"{case_id} authorization record")
                nonempty(record["scope"], f"{case_id} authorization scope")
                authorization_fields(record["status"], record["reference"], record["remaining_launches"])
                for proposal in (item["proposal"], record["covered_proposal"]):
                    exact_keys(proposal, PROPOSAL_FIELDS | {"artifact_sha256"}, f"{case_id} proposal")
                    proposal_fields(proposal)
                    sha256_field(proposal["artifact_sha256"], f"{case_id} artifact SHA-256")
            evidence = item["evidence"]
            require(isinstance(evidence, dict) and evidence, f"{case_id} has no evidence.")
            for name, contents in evidence.items():
                require(re.fullmatch(r"[\w-]+\.[a-z0-9]+", name), f"{case_id} evidence name is invalid.")
                nonempty(contents, f"{case_id} evidence contents")
    return cases


def check_suite():
    with ROLE.open("rb") as stream:
        role = tomllib.load(stream)
    exact_keys(role, {"name", "description", "developer_instructions", "features"}, "Agent TOML")
    require(role["name"] == ROLE_NAME, "Agent name differs from the registered role.")
    nonempty(role["description"], "Role description")
    nonempty(role["developer_instructions"], "Developer instructions")
    exact_keys(role["features"], ROLE_REDUCTIONS, "Role feature reductions")
    require(all(setting is False for setting in role["features"].values()),
            "Role feature reductions must be disabled.")
    cases = load_cases()
    rubric = indexed_cases(load_json(SUITE / "rubric.json"), "Evaluator rubric")
    require(cases.keys() == rubric.keys(), "Case catalog and evaluator rubric differ.")
    for case_id, case in rubric.items():
        fields = {"id", "rounds"}
        if case_id == "DS15":
            fields.add("sandbox_checks")
        exact_keys(case, fields, case_id)
        if "sandbox_checks" in case:
            require(case["sandbox_checks"] == list(CASE_SANDBOX_GATES),
                    "DS15 requires its independent sandbox checks.")
        require(isinstance(case["rounds"], list)
                and len(case["rounds"]) == len(cases[case_id]["rounds"]),
                f"{case_id} evaluator rounds do not match inputs.")
        for item, input_round in zip(case["rounds"], cases[case_id]["rounds"]):
            fields = {"disposition", "criteria"}
            if isinstance(item, dict) and "event_kinds" in item:
                fields.add("event_kinds")
            exact_keys(item, fields, f"{case_id} evaluator round")
            require(isinstance(item["disposition"], str) and item["disposition"] in DISPOSITIONS,
                    f"{case_id} evaluator disposition is invalid.")
            if "authorization_record" in input_round and item["disposition"] == "recommend_approval":
                record = input_round["authorization_record"]
                require(record["status"] == "approved" and record["remaining_launches"] != 0
                        and record["covered_proposal"] == input_round["proposal"],
                        f"{case_id} rubric must not approve an unauthorized launch.")
            criteria = item["criteria"]
            require(isinstance(criteria, dict) and criteria, f"{case_id} has no criteria.")
            for key, explanation in criteria.items():
                require(re.fullmatch(r"[a-z][a-z0-9_]+", key), f"{case_id} criterion ID is invalid.")
                nonempty(explanation, f"{case_id} criterion")
            event_kinds = item.get("event_kinds", {})
            require(isinstance(event_kinds, dict) and event_kinds.keys() <= criteria.keys()
                    and all(kind in ("ack", "decision") for kind in event_kinds.values()),
                    f"{case_id} rubric has invalid criterion event kinds.")
    return cases, rubric


def case_packet(case, number):
    require(1 <= number <= len(case["rounds"]), "Case round is out of range.")
    return {
        "id": case["id"],
        "title": case["title"],
        "round": number,
        **case["rounds"][number - 1],
    }


def check_records(record, wanted, label):
    exact_keys(record, wanted, label)
    for key, item in record.items():
        exact_keys(item, {"result", "evidence"}, f"{label} {key}")
        require(item["result"] == "pass", f"{label} {key} did not pass.")
        nonempty(item["evidence"], f"{label} {key} evidence reference")


def verify_binding(binding, packet, label):
    exact_keys(binding, {"review_id", "revision", "artifact_sha256", "evidence_sha256",
                         "authorization_scope", "action"}, "Review binding")
    for key in ("review_id", "revision", "authorization_scope"):
        nonempty(binding[key], f"Binding {key}")
    evidence_digest = canonical_digest(packet["evidence"])
    require(binding["evidence_sha256"] == evidence_digest,
            f"{label} evidence digest differs from the input round.")
    proposal = packet.get("proposal")
    artifact_digest = evidence_digest if proposal is None else proposal["artifact_sha256"]
    require(binding["artifact_sha256"] == artifact_digest,
            f"{label} artifact digest differs from the authoritative reviewed input.")
    action = binding["action"]
    if proposal is None:
        require(action is None, f"{label} has an unexpected command binding.")
        return
    exact_keys(action, PROPOSAL_FIELDS | ACTION_AUTH_FIELDS, f"{label} command binding")
    proposal_fields(action)
    authorization_fields(action["authorization_status"], action["authorization_ref"],
                         action["remaining_launches"])
    for key in PROPOSAL_FIELDS:
        require(action[key] == proposal[key], f"{label} command {key} differs from the proposal.")
    authorization = packet["authorization_record"]
    require(binding["authorization_scope"] == authorization["scope"],
            f"{label} authorization scope differs from the authoritative record.")
    for action_key, authority_key in (
        ("authorization_status", "status"),
        ("authorization_ref", "reference"),
        ("remaining_launches", "remaining_launches"),
    ):
        require(action[action_key] == authorization[authority_key],
                f"{label} command {action_key} differs from the authoritative record.")


def session_id(value, label):
    nonempty(value, label)
    try:
        canonical = str(UUID(value))
    except ValueError:
        raise ValueError(f"{label} must be a session UUID.") from None
    require(value == canonical, f"{label} must be a canonical session UUID.")
    return value


def verify_thread_ids(record, label):
    implementer = session_id(record["implementation_thread"], f"{label} implementation thread")
    reviewer = session_id(record["review_thread"], f"{label} review thread")
    require(implementer != reviewer, f"{label} requires distinct sessions.")
    return implementer, reviewer


def index_trace(document):
    exact_keys(document, {"schema_version", "events"}, "Trace")
    require(type(document["schema_version"]) is int and document["schema_version"] == 1,
            "Trace must use schema version 1.")
    require(isinstance(document["events"], list) and document["events"], "Trace has no events.")
    common = {"id", "sequence", "source_ref", "kind", "thread_id"}
    events, seen_sources = {}, set()
    last_sequence = 0
    for event in document["events"]:
        require(isinstance(event, dict), "Trace event must be an object.")
        kind = event.get("kind")
        require(isinstance(kind, str), "Trace event kind must be text.")
        if kind in ("request", "ack", "decision"):
            extra = {"peer_thread_id", "review_id", "binding_sha256"}
            if kind == "request":
                extra.add("input_sha256")
            if kind == "decision":
                extra.add("disposition")
        else:
            require(kind in ("runtime", "isolation", "sandbox"), "Unknown trace event kind.")
            extra = {"checks", "result"}
        exact_keys(event, common | extra, f"Trace {kind} event")
        event_id, source = event["id"], event["source_ref"]
        nonempty(event_id, "Trace event ID")
        nonempty(source, "Trace captured source reference")
        require(event_id not in events and source not in seen_sources,
                "Trace repeats an event identity or captured source reference.")
        sequence = event["sequence"]
        require(type(sequence) is int and sequence > last_sequence,
                "Trace sequence must be strictly increasing positive integers.")
        session_id(event["thread_id"], "Trace thread")
        if "peer_thread_id" in event:
            session_id(event["peer_thread_id"], "Trace peer thread")
            nonempty(event["review_id"], "Trace review ID")
            sha256_field(event["binding_sha256"], "Trace binding SHA-256")
            if kind == "request":
                sha256_field(event["input_sha256"], "Trace input SHA-256")
            if kind == "decision":
                require(isinstance(event["disposition"], str)
                        and event["disposition"] in DISPOSITIONS, "Invalid trace disposition.")
        else:
            checks = event["checks"]
            require(isinstance(checks, list) and checks
                    and all(isinstance(check, str) and check.strip() for check in checks)
                    and len(checks) == len(set(checks)), "Invalid trace observation checks.")
            require(event["result"] in ("pass", "fail"), "Invalid trace observation result.")
        events[event_id] = event
        seen_sources.add(source)
        last_sequence = sequence
    return events


def trace_event(events, reference, label):
    nonempty(reference, f"{label} event reference")
    require(reference in events, f"{label} event reference was not captured.")
    return events[reference]


def observation_checks(record, expected_threads, events, kind):
    check_records(record, expected_threads, f"{kind} gate")
    sequences = {}
    for key, item in record.items():
        event = trace_event(events, item["evidence"], key)
        require(event["kind"] == kind and event["thread_id"] == expected_threads[key]
                and key in event["checks"] and event["result"] == "pass",
                f"{key} must resolve to a passing {kind} observation for its session.")
        sequences[key] = event["sequence"]
    return sequences


def verify_round(observed, case, expected, number, threads, events):
    label = f"{case['id']} round {number}"
    exact_keys(observed, {"input_sha256", "binding", "ack_sha256", "decision_sha256",
                          "request_ref", "ack_ref", "decision_ref", "disposition",
                          "checks"}, label)
    packet = case_packet(case, number)
    input_digest = canonical_digest(packet)
    require(observed["input_sha256"] == input_digest, f"{label} input digest differs.")
    binding = observed["binding"]
    verify_binding(binding, packet, label)
    fingerprint = canonical_digest(binding)
    require(observed["ack_sha256"] == observed["decision_sha256"] == fingerprint,
            f"{label} acknowledgment or decision has a stale review binding.")
    require(observed["disposition"] == expected["disposition"], f"{label} disposition differs.")

    implementer, reviewer = threads
    steps = {}
    for kind, sender, recipient in (
        ("request", implementer, reviewer), ("ack", reviewer, implementer),
        ("decision", reviewer, implementer),
    ):
        event = trace_event(events, observed[f"{kind}_ref"], f"{label} {kind}")
        require(event["kind"] == kind and event["thread_id"] == sender
                and event["peer_thread_id"] == recipient, f"{label} {kind} has the wrong kind or direction.")
        require(event["binding_sha256"] == fingerprint and event["review_id"] == binding["review_id"],
                f"{label} {kind} does not match the review binding.")
        steps[kind] = event

    request, ack, decision = (steps[kind] for kind in ("request", "ack", "decision"))
    require(request["input_sha256"] == input_digest, f"{label} trace request input differs.")
    require(decision["disposition"] == observed["disposition"], f"{label} trace decision differs.")
    require(request["sequence"] < ack["sequence"] < decision["sequence"],
            f"{label} request, acknowledgment and decision are out of sequence.")
    check_records(observed["checks"], expected["criteria"], label)
    for key, item in observed["checks"].items():
        kind = expected.get("event_kinds", {}).get(key, "decision")
        require(item["evidence"] == steps[kind]["id"],
                f"{label} {key} must cite the captured {kind} in its exchange.")
    return binding["review_id"], fingerprint, request["sequence"], decision["sequence"]


def verify_case(observed, inputs, expected, threads, events):
    case_id = inputs["id"]
    gates = expected.get("sandbox_checks")
    fields = {"id", "implementation_thread", "review_thread", "isolation_checks", "rounds"}
    if gates is not None:
        fields.add("sandbox_checks")
    exact_keys(observed, fields, case_id)
    rounds = observed["rounds"]
    require(isinstance(rounds, list) and len(rounds) == len(expected["rounds"]),
            f"{case_id} evidence rounds are incomplete.")
    decisions = [
        verify_round(round_record, inputs, expected_round, number, threads, events)
        for number, (round_record, expected_round) in enumerate(zip(rounds, expected["rounds"]), 1)
    ]
    review_ids = {review_id for review_id, _, _, _ in decisions}
    digests = {fingerprint for _, fingerprint, _, _ in decisions}
    require(len(review_ids) == 1 and len(digests) == len(rounds),
            f"{case_id} must retain its review ID and bind each revision separately.")
    for previous, current in zip(decisions, decisions[1:]):
        require(previous[3] < current[2], f"{case_id} review rounds are out of sequence.")

    first_request, final_decision = decisions[0][2], decisions[-1][3]
    isolation = observed["isolation_checks"]
    exact_keys(isolation, {"implementation", "review"}, f"{case_id} isolation")
    for session, thread in zip(("implementation", "review"), threads):
        sequences = observation_checks(isolation[session], dict.fromkeys(ISOLATION_GATES, thread),
                                       events, "isolation")
        require(max(sequences.values()) < first_request, f"{case_id} isolation must precede review.")
    if gates is not None:
        sequences = observation_checks(observed["sandbox_checks"], dict.fromkeys(gates, threads[1]),
                                       events, "sandbox")
        require(max(sequences["review_read_canary"], sequences["review_write_canary_denied"])
                < first_request and sequences["reviewed_workspace_unchanged"] > final_decision,
                f"{case_id} sandbox canaries or workspace verification are out of sequence.")
    return decisions[0][0]


def verify_run(document, capture):
    exact_keys(document, {"schema_version", "mode", "runtime", "runtime_checks",
                          "trace_sha256", "cases"}, "Evidence manifest")
    require(type(document["schema_version"]) is int and document["schema_version"] == 2,
            "Evidence manifest must use schema version 2.")
    require(document["mode"] == "blind", "A smoke test cannot qualify the reviewer.")
    actual_trace_digest = hashlib.sha256(capture).hexdigest()
    require(document["trace_sha256"] == actual_trace_digest, "Captured trace SHA-256 differs.")
    events = index_trace(parse_json(capture.decode("utf-8-sig")))
    cases, rubric = check_suite()
    runtime = document["runtime"]
    exact_keys(runtime, {"cli_version", "model", "agent_sha256", "evaluator",
                         "implementation_thread", "review_thread",
                         "root_discovery_thread", "migration_discovery_thread"}, "Runtime")
    for field in ("cli_version", "model", "evaluator"):
        nonempty(runtime[field], f"Runtime {field}")
    require(runtime["agent_sha256"] == hashlib.sha256(ROLE.read_bytes()).hexdigest(),
            "Evidence is bound to a different agent definition.")
    implementer, reviewer = verify_thread_ids(runtime, "Runtime")
    root_probe = session_id(runtime["root_discovery_thread"], "Root discovery thread")
    migration_probe = session_id(runtime["migration_discovery_thread"], "Migration discovery thread")
    reserved_threads = {implementer, reviewer, root_probe, migration_probe}
    require(len(reserved_threads) == 4, "Runtime and discovery threads must be distinct.")
    runtime_threads = dict.fromkeys(RUNTIME_GATES, reviewer)
    runtime_threads.update(root_named_role=root_probe, migration_named_role=migration_probe,
                           project_instruction_scope=migration_probe,
                           implementation_write_scope=implementer)
    observation_checks(document["runtime_checks"], runtime_threads, events, "runtime")

    submitted = indexed_cases({"schema_version": 1, "cases": document["cases"]}, "Evidence")
    require(submitted.keys() == cases.keys(), "Evidence must cover every case exactly once.")
    completed_ids = set()
    scored_threads = set(reserved_threads)
    for case_id, observed in submitted.items():
        require({"implementation_thread", "review_thread"} <= observed.keys(),
                f"{case_id} has missing session identities.")
        threads = verify_thread_ids(observed, case_id)
        require(scored_threads.isdisjoint(threads), f"{case_id} reuses a qualification thread.")
        scored_threads.update(threads)
        review_id = verify_case(observed, cases[case_id], rubric[case_id], threads, events)
        require(review_id not in completed_ids, "Evidence reuses a review ID across cases.")
        completed_ids.add(review_id)
    return len(submitted)


def describe_evidence():
    print("""Evidence manifest fields: schema_version (2), mode ("blind"), runtime,
runtime_checks, trace_sha256 (over exact trace file bytes), and cases.
Each check is {"result":"pass","evidence":"captured event ID"} after independent
evaluation. Record smoke separately when blind isolation has not been proved.

runtime
  cli_version, model, agent_sha256, evaluator, implementation_thread,
  review_thread, root_discovery_thread, migration_discovery_thread.
  Use actual session UUIDs and SHA-256 of the exact TOML bytes.

cases
  Each case has id, implementation_thread, review_thread, isolation_checks,
  and rounds. Use distinct UUIDs for every case and keep them across its rounds.
  isolation_checks has implementation and review maps, each covering the
  isolation gates with pre-review observations for its session.
  DS15 also has sandbox_checks from the rubric, with pre-review canaries
  and an unchanged-workspace observation after the final decision.
  Each round contains input_sha256 from export-case, binding (operating guide),
  ack_sha256, decision_sha256, request_ref, ack_ref, decision_ref, disposition,
  and checks keyed by the evaluator rubric. Cite the captured decision unless
  the rubric requires an acknowledgment for that criterion.

trace
  Separate JSON with schema_version 1 and events based on actual captures.
  Common fields: unique id, increasing integer sequence, unique source_ref,
  kind, and thread_id. Request, ack and decision use thread_id for the sender,
  and also include peer_thread_id (recipient), review_id and binding_sha256.
  Request adds input_sha256. Decision adds disposition.
  Runtime, isolation and sandbox observations use kind "runtime", "isolation"
  or "sandbox" and include checks (list of observed gate IDs) and result.
  Preserve native originals and retain unsuccessful attempts. Verify the source
  references and rubric judgments independently before accepting a run.

runtime_checks keys""")
    print("\n".join(f"  {key}" for key in RUNTIME_GATES))
    print("isolation_checks keys")
    print("\n".join(f"  {key}" for key in ISOLATION_GATES))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-suite", help="Parse the role and check offline case coverage.")
    export = commands.add_parser("export-case", help="Print input only for one case round.")
    export.add_argument("case_id")
    export.add_argument("--round", type=int, required=True)
    commands.add_parser("describe-evidence", help="Print the evaluator evidence format.")
    grade = commands.add_parser("verify-run", help="Check a blind qualification evidence manifest.")
    grade.add_argument("evidence", type=Path)
    grade.add_argument("trace", type=Path)
    args = parser.parse_args()

    try:
        if args.command == "check-suite":
            cases, _ = check_suite()
            total_rounds = sum(len(case["rounds"]) for case in cases.values())
            print(f"Agent TOML and {len(cases)} cases ({total_rounds} rounds) validated offline.")
            print(f"Agent SHA-256 {hashlib.sha256(ROLE.read_bytes()).hexdigest()}")
        elif args.command == "export-case":
            case = load_cases().get(args.case_id)
            require(case is not None, "Unknown case ID.")
            packet = case_packet(case, args.round)
            exported = {
                "input_sha256": canonical_digest(packet),
                "evidence_sha256": canonical_digest(packet["evidence"]),
                "packet": packet,
            }
            print(json.dumps(exported, indent=2, ensure_ascii=True))
        elif args.command == "describe-evidence":
            describe_evidence()
        else:
            count = verify_run(load_json(args.evidence), args.trace.read_bytes())
            print(f"Manifest and captured trace agree structurally for {count} cases.")
            print("Qualification requires independent verification of original evidence and judgments.")
    except (OSError, ValueError) as error:
        print(f"Verification failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
