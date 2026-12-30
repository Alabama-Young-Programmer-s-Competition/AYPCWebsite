"""Fixed inputs for the disposable Ferry Tickets rehearsal. No external submissions."""
from pathlib import Path

from .cheerpj import FERRY_FIXTURE, require_loopback
from .worker import WorkerAPI

CASES = {"15 1": "29", "1 5": "0"}
SOLUTIONS = {
    "java": ("Main.java", FERRY_FIXTURE),
    "python": ("main.py", "people, spare = map(int, input().split())\nprint(max(0, 2 * people - spare))\n"),
    "c": ("main.c", r"""#include <stdio.h>
_Static_assert(__STDC_VERSION__ == 201710L, "C17 required");
int main(void) {
    int people, spare;
    if (scanf("%d%d", &people, &spare) != 2) return 1;
    int needed = 2 * people - spare;
    printf("%d\n", needed > 0 ? needed : 0);
    return 0;
}
"""),
    "cpp": ("main.cpp", r"""#include <algorithm>
#include <iostream>
static_assert(__cplusplus == 201703L);
int main() {
    int people, spare;
    if (!(std::cin >> people >> spare)) return 1;
    std::cout << std::max(0, 2 * people - spare) << '\n';
}
"""),
}
WRONG = "print(-1)\n"


def wasi_sandboxes():
    from .compiled import CFamilySandbox
    from .runtime import RUNTIME, runtime_files
    from .sandbox import PythonSandbox

    python = PythonSandbox(*runtime_files(RUNTIME))
    compiled = CFamilySandbox(Path(__file__).with_name(".llvm"))
    return {"python": python, "c": compiled, "cpp": compiled}


class RehearsalAPI(WorkerAPI):
    """Reject unexpected jobs before dispatching to any sandbox."""

    def __init__(self, origin, secret, languages):
        require_loopback(origin)
        super().__init__(origin, secret, allow_local=True, languages=languages)
        self.expected = None

    def post(self, path, payload):
        reply = super().post(path, payload)
        if path == "/claim" and reply is not None:
            language = reply.get("language")
            source = reply.get("source")
            if (language not in self.languages or (language, source) != self.expected
                    or (source != SOLUTIONS[language][1] and (language, source) != ("python", WRONG))
                    or reply.get("stdin") not in CASES):
                raise RuntimeError("Refused an unexpected rehearsal job.")
        return reply
