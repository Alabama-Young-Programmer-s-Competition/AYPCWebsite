from typing import Annotated, Literal
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]
Source = Annotated[str, Field(min_length=1, max_length=65536)]
Language = Literal["python", "c", "cpp", "java"]
TimeLimit = Annotated[float, Field(ge=0.1, le=10)]
Memory = Annotated[int, Field(ge=16, le=512)]
Stamp = Annotated[int, Field(ge=0, le=4102444800000)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=65536, allow_inf_nan=False)

    @model_validator(mode="after")
    def safe_strings(self):
        for value in self.__dict__.values():
            if isinstance(value, str) and "\x00" in value:
                raise ValueError("NUL characters are unsupported")
        return self


class Integrity(Model):
    tabs: bool = False
    focus: bool = False
    fullscreen: bool = False
    paste: bool = False
    warnings: bool = False
    history: bool = False
    similarity: bool = False
    agreement: bool = False
    manual_review: bool = False
    paste_chars: int = Field(300, ge=10, le=65536)
    switches: int = Field(4, ge=2, le=50)
    exits: int = Field(3, ge=2, le=50)
    addition: int = Field(500, ge=50, le=65536)
    absence_seconds: int = Field(120, ge=30, le=600)
    match_percent: int = Field(85, ge=50, le=100)
    retention_days: int = Field(14, ge=1, le=90)

    @property
    def tracking(self):
        return any((self.tabs, self.focus, self.fullscreen, self.paste, self.history, self.manual_review, self.similarity))


class Activity(Model):
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,64}$")
    kind: Literal["leave", "return", "blur", "focus", "exit", "paste", "open", "edit"]
    at: Stamp
    problem_id: Name | None = None
    language: Language | None = None
    amount: int | None = Field(None, ge=0, le=10000000)
    source: str | None = None


class Batch(Model):
    events: list[Activity] = Field(min_length=1, max_length=32)


class Review(Model):
    status: Literal["reviewing", "resolved", "dismissed"]
    notes: str = Field("", max_length=2000)


class Settings(Model):
    integrity: Integrity = Field(default_factory=Integrity)
    hide_board: bool = False
    description: str = ""
    rules: str = ""
    logo: str = Field("", pattern=r"^(https://[^\s]+)?$", max_length=500)
    accent: str = Field("#2159ce", pattern="^#[0-9a-fA-F]{6}$")
    opens: Stamp = 0
    closes: Stamp = 0
    start: Stamp = 0
    duration: int = Field(120, ge=1, le=1440)
    practice: Stamp = 0
    freeze: Stamp = 0
    minimum: int = Field(1, ge=1, le=20)
    maximum: int = Field(3, ge=1, le=20)
    capacity: int = Field(100, ge=1, le=2000)
    self_register: bool = True
    approval: bool = False
    require_school: bool = True
    partial: bool = False
    penalty: int = Field(0, ge=0, le=1000)
    tiebreak: Literal["earliest", "solved", "fewest attempts"] = "earliest"
    languages: list[Language] = Field(default_factory=lambda: ["python", "c", "cpp", "java"], min_length=1, max_length=4)
    seconds: TimeLimit = 2
    memory: Memory = 128
    comparison: Literal["lines", "exact", "tokens"] = "lines"


class Competition(Model):
    name: Name
    config: Settings = Field(default_factory=Settings)


class Division(Model):
    name: Name
    eligibility: str = Field("", max_length=500)
    restricted: bool = False


class Team(Model):
    name: Name
    division_id: Name
    school: str = Field("", max_length=120)


class Join(Model):
    invite: Name


class Assignment(Model):
    user_id: Name
    enabled: bool


class Example(Model):
    stdin: str
    expected: str


class Problem(Model):
    files: dict[Literal["png","pdf"], Annotated[str, Field(max_length=1450000)]] = Field(default_factory=dict)
    language_seconds: dict[Language, TimeLimit] = Field(default_factory=dict)
    bonus_of: Name | None = None
    allowed_languages: list[Language] = Field(default_factory=list, max_length=4)
    prize: str = Field("", max_length=500)
    eligibility: str = Field("", max_length=500)
    prize_only: bool = False
    code: str = Field(default_factory=lambda: uuid4().hex[:20], pattern="^[A-Za-z0-9_-]{1,24}$")
    title: Name
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30000)]
    input_format: str = ""
    output_format: str = ""
    constraints: str = ""
    difficulty: Literal["Easy", "Medium", "Hard"] = "Easy"
    points: int = Field(100, ge=1, le=10000)
    divisions: list[Name] = Field(min_length=1, max_length=50)
    examples: list[Example] = Field(default_factory=list, max_length=10)
    tests: list[Example] = Field(min_length=1, max_length=100)
    reference_source: str = ""
    reference_language: Language = "python"
    seconds: TimeLimit | None = None
    memory: Memory | None = None
    published: bool = False
    practice: bool = False


class Submission(Model):
    problem_id: Name
    language: Language
    source: Source
    request_id: Name


class JavaReview(Model):
    decision: Literal["approve", "reject"]


class WorkerClaim(Model):
    reviewed_java: Literal[True] | None = None
    languages: list[Language] = Field(default_factory=lambda: ["python"], min_length=1, max_length=4)


class WorkerResult(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    job_id: Name
    lease: Name
    status: Literal["ok", "compilation error", "runtime error", "timeout", "memory limit", "output limit", "internal error"]
    stdout: str = Field("", max_length=65536)
    stderr: str = Field("", max_length=8192)
    elapsed: float = Field(0, ge=0, le=30)


class Action(Model):
    action: Literal["reopen", "register", "ready", "start", "extend", "end", "freeze", "unfreeze", "publish", "archive"]
    minutes: int = Field(15, ge=1, le=360)


class Notice(Model):
    message: Message


class Question(Notice):

    problem_id: Name | None = None


class Reply(Notice):
    parent_id: Name


class Answer(Model):
    answer: Message
    shared: bool = False
    resolved: bool = True
