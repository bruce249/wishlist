from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FeatureKind = Literal[
    "new_param_type",
    "parsing_rule",
    "help_formatting",
    "command_dispatch",
    "shell_completion",
    "context_or_envvar",
    "testing_utility",
    "other",
]


class TriageRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    issue_number: int
    summary: str
    feature_kind: FeatureKind
    is_behaviour_change: bool
    opt_in_possible: bool
    primary_module: str
    other_files: list[str] = Field(default_factory=list)
    testable_offline_with_clirunner: bool
    deterministic: bool
    est_added_lines: int
    interactions: list[str] = Field(default_factory=list)
    already_implemented_suspected: bool
    implemented_evidence: str = ""
    security_out_of_scope: bool
    scoped_subset: str
    risks: str = ""
    public_names: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def fill_nulls(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        for key in (
            "summary",
            "primary_module",
            "implemented_evidence",
            "scoped_subset",
            "risks",
        ):
            if data.get(key) is None:
                data[key] = ""
        for key in ("other_files", "interactions", "public_names"):
            if data.get(key) is None:
                data[key] = []
        return data
