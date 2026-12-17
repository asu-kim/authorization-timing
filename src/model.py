"""Timed authorization requests for one checkpointed job. All timestamps are in ms."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from heapq import heappop, heappush
import json
from pathlib import Path

SCENARIO = json.loads((Path(__file__).resolve().parents[1] / "scenarios/one-task.json").read_text())
POLICIES = ("cached", "completion", "report", "nominal", "fixed")
SCOPE = ("controller", "write", "output-mailbox")


def costs(config, key):
    value = config[key]
    return [value] * config["segments"] if isinstance(value, int) else value


@dataclass(frozen=True)
class TaskTrace:
    finish: int
    visible: int
    report: int | None


def task_trace(config, fault):
    """Plant side only. The injected fault and future events stay outside the controller."""
    if not 0 <= fault <= config["segments"]:
        raise ValueError("fault must be zero or a segment index")
    success, failure = costs(config, "success_ms"), costs(config, "failure_ms")
    if len(success) != len(failure) or len(success) != config["segments"]:
        raise ValueError("each segment needs a success cost and a failure cost")
    elapsed, report = 0, None
    for segment, (s, f) in enumerate(zip(success, failure), start=1):
        if segment == fault:
            elapsed += f
            report = elapsed + config.get("report_delay_ms", 0)
        elapsed += s
    delay = config.get("completion_delay_ms", 0)
    if fault == 0:
        delay = config.get("healthy_completion_delay_ms", delay)
    return TaskTrace(elapsed, elapsed + delay, report)


@dataclass(frozen=True)
class Decision:
    job: int
    epoch: int
    evaluated: int | Fraction
    positive: bool
    scope: tuple = SCOPE


def gate(time, decision, known_negative, config):
    if known_negative or not decision.positive:
        return "denied"
    if time - decision.evaluated > config["fresh_ms"]:
        return "stale"
    if time > config["deadline_ms"]:
        return "deadline"
    return "dispatch"


class Controller:
    """Consumes only local, currently visible events and design-time parameters."""

    def __init__(self, policy, deadline_ms, fresh_ms):
        if policy not in POLICIES:
            raise ValueError(f"unknown policy {policy}")
        self.policy = policy
        self.config = {"deadline_ms": deadline_ms, "fresh_ms": fresh_ms}
        self.job = 1
        self.decision = Decision(self.job, 0, 0, True)
        self.epoch_floor = 0
        self.known_negative = False
        self.computed = self.queried = self.pending = False
        self.ignored = self.release_count = 0
        self.ready = self.release = self.release_evaluation = None
        self.reason = "unfinished"

    def observe_decision(self, decision):
        if (decision.job != self.job or decision.scope != SCOPE
                or decision.epoch < self.epoch_floor):
            self.ignored += 1
            return
        self.pending = False
        self.epoch_floor = decision.epoch
        # There is no reinstatement in these traces. A denial wins same-version ties.
        self.known_negative |= not decision.positive
        self.decision = decision

    def revoke(self, epoch):
        if epoch < self.epoch_floor:
            return
        self.epoch_floor = epoch
        self.known_negative = True

    def act(self, time, observations):
        """Dispatch once if eligible, otherwise return whether to issue a new request."""
        if self.release is not None:
            return False
        self.computed |= "complete" in observations
        if self.computed:
            self.reason = gate(time, self.decision, self.known_negative, self.config)
            if self.reason in ("dispatch", "deadline") and self.ready is None:
                self.ready = time
            if self.reason == "dispatch":
                self.release, self.release_evaluation = time, self.decision.evaluated
                self.release_count += 1
                return False
        if self.queried or self.known_negative or time > self.config["deadline_ms"]:
            return False
        trigger = {"cached": None, "completion": "complete", "report": "report",
                   "nominal": "timer", "fixed": "timer"}[self.policy]
        if trigger in observations and (self.policy != "nominal" or not self.computed):
            self.queried = self.pending = True
            return True
        return False


def simulate(policy, fault, latency, case="persistent", config=SCENARIO, placement="midpoint"):
    """Environment delivers task observations, remote changes and transport events.

    Only the driver knows the injected failure, future completion or reply timing.
    At a given time process remote policy changes, evaluation, applicable notifications,
    and existing replies before testing the gate and the local timer. A zero-delay
    request creates a second evaluation/delivery step at the same physical time.
    """
    trace = task_trace(config, fault)
    controller = Controller(policy, config["deadline_ms"], config["fresh_ms"])
    queue = []
    priorities = {"withdraw": 0, "evaluate": 1, "notify": 2, "older-job": 3,
                  "older-epoch": 3, "reply": 3, "complete": 4, "report": 4, "timer": 5}

    def schedule(time, event):
        heappush(queue, (time, priorities[event], event))

    schedule(trace.visible, "complete")
    if trace.report is not None:
        schedule(trace.report, "report")
    if policy == "nominal":
        # A timer threshold is part of the controller configuration. An uncertain
        # workload supplies this explicitly and never reveals the realized costs.
        schedule(config.get("nominal_ms", sum(costs(config, "success_ms"))), "timer")
    if policy == "fixed":
        schedule(config.get("fixed_ms", 6), "timer")
    if case in ("known-revoke", "older-job", "older-epoch"):
        schedule(trace.visible, "notify")
    if case in ("older-job", "older-epoch"):
        schedule(trace.visible, case)
    if case == "unseen-revoke":
        schedule(trace.visible, "withdraw")
    if case == "deny":
        schedule(0, "withdraw")
    offset = {"send": 0, "midpoint": Fraction(latency, 2), "receipt": latency}[placement]
    send = evaluated = received = response = None
    remote_positive = True
    at_release = None
    while queue:
        time = queue[0][0]
        observed = set()
        while queue and queue[0][0] == time:
            _, _, event = heappop(queue)
            if event == "withdraw":
                remote_positive = False
            elif event == "evaluate":
                evaluated = time
                job = 0 if case == "wrong-job-only" else 1
                scope = ("controller", "read", "other") if case == "wrong-scope-only" else SCOPE
                response = Decision(job, 1, time, remote_positive, scope)
            elif event == "notify":
                remote_positive = False
                controller.revoke(2)
                observed.add("notify")
            elif event == "reply":
                received = time
                controller.observe_decision(response)
                observed.add("reply")
            elif event == "older-job":
                controller.observe_decision(Decision(0, 3, time, True))
                observed.add("reply")
            elif event == "older-epoch":
                controller.observe_decision(Decision(1, 1, time - 1, True))
                observed.add("reply")
            else:
                observed.add(event)
        if observed and controller.act(time, observed):
            send = time
            if case != "timeout":
                schedule(send + offset, "evaluate")
                schedule(send + latency, "reply")
                if case == "withdraw-in-flight":
                    schedule(send + Fraction(latency, 2), "withdraw")
        if at_release is None and controller.release is not None:
            at_release = remote_positive
    if controller.pending and controller.reason == "stale":
        controller.reason = "timeout"
    return dict(source="analytical", unit="ms", policy=policy, fault=fault, case=case,
                latency=latency, placement=placement, persistent=int(case in (
                    "persistent", "timeout", "wrong-job-only", "wrong-scope-only")),
                report=trace.report, compute=trace.finish, observed_compute=trace.visible,
                send=send, evaluation=evaluated, receive=received, requests=int(controller.queried),
                usable_positive=int(controller.ready is not None), decision_epoch=controller.decision.epoch,
                ignored_replies=controller.ignored, ready=controller.ready, dispatch=controller.release,
                release_count=controller.release_count, release_evaluation=controller.release_evaluation,
                reason=controller.reason, deadline_miss=int(controller.ready is not None and
                    controller.ready > config["deadline_ms"]), stale_release=int(controller.release is not None
                    and controller.release - controller.release_evaluation > config["fresh_ms"]),
                remote_at_gate=int(remote_positive if at_release is None else at_release))
