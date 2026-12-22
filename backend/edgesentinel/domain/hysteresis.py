"""Normal / Watch / Alarm state machine with hysteresis."""

from __future__ import annotations

from dataclasses import dataclass

from edgesentinel.domain.models import MachineState


@dataclass(frozen=True, slots=True)
class HysteresisPolicy:
    """Consecutive evaluations needed for each move.

    At one evaluation per second the defaults reach Watch in 3 s, Alarm in 6 s
    and return to Normal in 8 s, inside the IT-6 limits of 10 s and 20 s.
    """

    watch_after: int = 3
    alarm_after: int = 6
    normal_after: int = 8

    def __post_init__(self) -> None:
        if not 1 <= self.watch_after <= self.alarm_after or self.normal_after < 1:
            raise ValueError("need 1 <= watch_after <= alarm_after and normal_after >= 1")


class HysteresisMachine:
    def __init__(self, policy: HysteresisPolicy | None = None) -> None:
        self._policy = policy or HysteresisPolicy()
        self.reset()

    def reset(self) -> None:
        self._state = MachineState.NORMAL
        self._anomalous = 0
        self._clean = 0

    @property
    def state(self) -> MachineState:
        return self._state

    def update(self, anomalous: bool) -> MachineState:
        if anomalous:
            self._anomalous, self._clean = self._anomalous + 1, 0
            if self._anomalous >= self._policy.alarm_after:
                self._state = MachineState.ALARM
            elif self._anomalous >= self._policy.watch_after and (
                self._state is MachineState.NORMAL
            ):
                self._state = MachineState.WATCH
        else:
            self._clean, self._anomalous = self._clean + 1, 0
            if self._clean >= self._policy.normal_after:
                self._state = MachineState.NORMAL
        return self._state
